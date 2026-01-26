#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Ctrip 景点评论爬虫（详情页内的评论模块）

本文件在原有“按 city_id + ctrip_id 抓评论 / 导出 CSV”的基础上，增加了：

- 评论图片字段抓取：在 commentItem -> contentInfo -> commentImgList 下抓 a[@href] 列表，逗号拼接。
- DB 批量模式（按城市名跑）：
  - 输入城市名（例如：天津）
  - 先从 cities 表查 city_id
  - 再从 sight_list_pages 表取：status='completed' 且 comments_status='pending'
  - 逐条打开详情页抓评论（最多 100 页）
  - 大部分没有评论：仍输出一条“空评论记录”（comment_detail 为空字符串，comment_images 为空字符串）
  - 结果默认落到 etl/data/comments_{city_id}.jsonl（不改你现有 DB 结构/写库逻辑）

- 代理/headers 处理方式对齐 sight_spider 的思路：
  - 仍支持同级 headers.txt（用于 UA/cookie，若存在）
  - DB 批量模式可选 --auto：每条详情页前从 proxy_pool 获取一个代理（拿不到就直连继续）

用法示例：

1) 独立抓一个景点评论（原有模式）：
   python etl/comment_spider.py.bak --city_id chengdu104 --ctrip_id 4226 --pages 10

2) DB 批量模式（按城市名抓 pending 的评论任务）：
   python etl/comment_spider.py.bak --city 天津 --auto

说明：
- 本脚本只负责抓取与落盘；不修改你现有 DB 写评论表的逻辑。
- 若你后续希望将 jsonl 写入 MySQL 的评论表，可在单独 ETL 步骤中完成。
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import os
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from contextlib import asynccontextmanager

import sys

# Ensure project root (backend/) is importable when running as a script:
#   python etl/comment_spider.py.bak ...
_PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from selenium import webdriver
from selenium.common.exceptions import TimeoutException
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

# -----------------------------
# Block/anti-bot detection exception
# -----------------------------

class NeedRotateProxy(RuntimeError):
    """Signal that current page hit anti-bot / blocked state and needs proxy rotation."""

    def __init__(self, reason: str = "blocked"):
        super().__init__(reason)
        self.reason = reason

 # DB（复用你项目里的 async session）
try:
    from sqlalchemy import select, func
    from sqlalchemy.ext.asyncio import AsyncSession
    from app.db.base import get_session
    # ORM models
    from app.db.models.sight import City, Sight, Comment
    try:
        from app.db.models.sight import SightListPage  # type: ignore
    except Exception:
        SightListPage = None  # type: ignore
    # 可选：若 base.py 暴露了 engine，则用于最终 dispose（拿不到也不报错）
    try:
        from app.db.base import engine as _async_engine  # type: ignore
    except Exception:
        _async_engine = None
except Exception:  # pragma: no cover
    AsyncSession = None
    get_session = None
    select = None
    func = None
    City = None
    Sight = None
    Comment = None
    SightListPage = None
    _async_engine = None


class CtripCommentSpider:
    def __init__(self, driver, delay: float = 3.0, max_pages: Optional[int] = None):
        self.driver = driver
        self.delay = delay
        self.max_pages = max_pages

    # -----------------------------
    # 基础工具
    # -----------------------------

    def _sleep(self, sec: float) -> None:
        time.sleep(max(0.1, sec))

    def _wait(self, by: By, value: str, timeout: int = 20):
        return WebDriverWait(self.driver, timeout).until(
            EC.presence_of_element_located((by, value))
        )

    def _safe_text(self, el, by: By, value: str) -> str:
        try:
            t = el.find_element(by, value).text
            return (t or "").strip()
        except Exception:
            return ""

    def _get_comment_count(self) -> int:
        """Get comment count from base info.

        Path: baseInfoMain -> commentCount(p) -> hover-underline(span)
        Example text: "12544条点评"
        """
        try:
            el = self.driver.find_element(
                By.XPATH,
                "//div[@class='baseInfoMain']//p[@class='commentCount']/span[@class='hover-underline']",
            )
            t = (el.text or "").strip()
            m = re.search(r"(\d+)", t)
            return int(m.group(1)) if m else 0
        except Exception:
            return 0

    def _is_no_review_state(self) -> bool:
        """Detect the comment module title equals '暂无点评'."""
        try:
            title_el = self.driver.find_element(
                By.XPATH,
                "//*[@id='commentModule']/div[@class='moduleTitle']",
            )
            return (title_el.text or "").strip() == "暂无点评"
        except Exception:
            return False

    def _is_blocked_by_antibot(self) -> bool:
        """Blocked rule:

        If page shows '暂无点评' BUT baseInfo indicates comment_count > 0,
        it means anti-bot / blocked.
        """
        try:
            if not self._is_no_review_state():
                return False
            cnt = self._get_comment_count()
            return cnt > 0
        except Exception:
            return False

    # -----------------------------
    # 解析单条评论
    # -----------------------------

    def _parse_user_avatar(self, item) -> str:
        """解析头像：commentItem -> userInfo -> userImgBox -> img@src"""
        # 优先使用精确 class 匹配（页面 class 通常是唯一值）
        try:
            img = item.find_element(
                By.XPATH,
                ".//div[@class='userInfo']/div[@class='userImgBox']//img[@src]",
            )
            return (img.get_attribute("src") or "").strip()
        except Exception:
            # 兜底：若 class 发生复合（多 class）时再退回 token 匹配
            try:
                img = item.find_element(
                    By.XPATH,
                    ".//div[contains(concat(' ', normalize-space(@class), ' '), ' userInfo ')]"
                    "//div[contains(concat(' ', normalize-space(@class), ' '), ' userImgBox ')]"
                    "//img[@src]",
                )
                return (img.get_attribute("src") or "").strip()
            except Exception:
                return ""

    def _parse_user_score(self, item) -> str:
        """从 averageScore 中提取数字评分。

        目标文本形如："5分 超棒" 或包含 HTML 注释分隔。
        """
        try:
            score_wrap = item.find_element(By.XPATH, ".//span[contains(@class,'averageScore')]")
        except Exception:
            return ""

        text0 = (score_wrap.text or "").strip()
        m = re.search(r"(\d+)\s*分", text0)
        if m:
            return m.group(1)

        # 兜底：从 scoreIcon 的图片名解析，例如 gs-dianping-score-5.png
        try:
            img = score_wrap.find_element(By.XPATH, ".//img[contains(@class,'scoreIcon')]")
            src = (img.get_attribute("src") or "").strip()
            m2 = re.search(r"score-(\d+)\.png", src)
            if m2:
                return m2.group(1)
        except Exception:
            pass

        # 再兜底：抓 text 内的第一个数字
        m3 = re.search(r"\b(\d+)\b", text0)
        return m3.group(1) if m3 else ""

    def _parse_ip_location(self, item) -> str:
        """解析 IP 属地：'IP属地：黑龙江' -> '黑龙江'"""
        try:
            ip = item.find_element(
                By.XPATH,
                ".//div[contains(@class,'commentTime')]//span[contains(@class,'ipContent')]",
            )
            t = (ip.text or "").strip()
            if "：" in t:
                return t.split("：", 1)[1].strip()
            return t.replace("IP属地", "").replace(":", "").strip()
        except Exception:
            return ""

    def _parse_comment_date(self, item) -> str:
        """解析评论日期：commentTime 中通常以 YYYY-MM-DD 开头。"""
        try:
            ct = item.find_element(By.XPATH, ".//div[contains(@class,'commentTime')]")

            # ① 优先：取 commentTime 的第一个子节点文本（通常就是日期文本节点）
            try:
                raw0 = self.driver.execute_script(
                    "return (arguments[0] && arguments[0].childNodes && arguments[0].childNodes.length) ? arguments[0].childNodes[0].textContent : '';",
                    ct,
                )
                raw0 = (raw0 or "").strip()
                m0 = re.search(r"(\d{4}-\d{2}-\d{2})", raw0)
                if m0:
                    return m0.group(1)
            except Exception:
                pass

            # ② 兜底：用 textContent/innerText 做全量正则匹配
            for attr in ("textContent", "innerText"):
                try:
                    t = (ct.get_attribute(attr) or "").strip()
                    m = re.search(r"(\d{4}-\d{2}-\d{2})", t)
                    if m:
                        return m.group(1)
                except Exception:
                    continue

            # ③ 再兜底：Selenium .text
            t2 = (ct.text or "").strip()
            m2 = re.search(r"(\d{4}-\d{2}-\d{2})", t2)
            return m2.group(1) if m2 else ""
        except Exception:
            return ""

    def _parse_comment_images(self, item) -> str:
        """抓取评论图片列表：contentInfo -> commentImgList 下的 a[@href]。"""
        try:
            anchors = item.find_elements(
                By.XPATH,
                ".//div[contains(@class,'contentInfo')]//div[contains(@class,'commentImgList')]//a[@href]",
            )
            urls: List[str] = []
            for a in anchors:
                href = (a.get_attribute("href") or "").strip()
                if href:
                    urls.append(href)
            # 逗号拼接（不下载）
            return ",".join(urls)
        except Exception:
            return ""

    def _parse_one(self, sight_id: str, item) -> Dict[str, str]:
        # 先抓用户信息（按页面结构：userInfo -> userImgBox/img@src + userName 文本）
        user_avatar = self._parse_user_avatar(item)
        try:
            user_name = (item.find_element(By.XPATH, ".//div[@class='userInfo']/div[@class='userName']").text or "").strip()
        except Exception:
            # 兜底：token 匹配
            user_name = self._safe_text(
                item,
                By.XPATH,
                ".//div[contains(concat(' ', normalize-space(@class), ' '), ' userInfo ')]"
                "//div[contains(concat(' ', normalize-space(@class), ' '), ' userName ')]",
            )
        user_score = self._parse_user_score(item)
        comment_detail = self._safe_text(item, By.XPATH, ".//div[contains(@class,'commentDetail')]")
        comment_date = self._parse_comment_date(item)
        address_ip = self._parse_ip_location(item)
        comment_images = self._parse_comment_images(item)

        try:
            detail_url = (self.driver.current_url or "").strip()
        except Exception:
            detail_url = ""

        crawled_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        return {
            "sight_id": str(sight_id),
            "detail_url": detail_url,
            "user_name": user_name,
            "user_avatar": user_avatar,
            "user_score": user_score,
            "comment_detail": comment_detail,
            "comment_date": comment_date,
            "address_ip": address_ip,
            "comment_images": comment_images,
            "crawled_at": crawled_at,
        }

    def crawl_by_ids(self, city_id: str, ctrip_id: str, scene: str = "online") -> List[Dict[str, str]]:
        """通过 (city_id, ctrip_id) 拼接详情页 URL 并抓取评论。"""
        url = f"https://you.ctrip.com/sight/{city_id}/{ctrip_id}.html?scene={scene}"
        self.driver.get(url)
        self._sleep(self.delay)
        return self.crawl(sight_id=str(ctrip_id))

    # -----------------------------
    # 翻页
    # -----------------------------

    def _get_active_page_num(self) -> str:
        """获取当前激活页码文本，如 '5'；拿不到则返回空。"""
        try:
            el = self.driver.find_element(
                By.XPATH,
                "//div[contains(@class,'myPagination')]//li[contains(@class,'ant-pagination-item') and contains(@class,'ant-pagination-item-active')]//a",
            )
            return (el.text or "").strip()
        except Exception:
            return ""

    def _click_next(self) -> bool:
        """点击下一页。成功返回 True，否则 False。"""
        try:
            next_li = self.driver.find_element(
                By.XPATH,
                "//div[contains(@class,'myPagination')]//li[contains(@class,'ant-pagination-next')]",
            )
        except Exception:
            return False

        cls = (next_li.get_attribute("class") or "")
        aria_disabled = (next_li.get_attribute("aria-disabled") or "").lower()
        if "disabled" in cls or aria_disabled == "true":
            return False

        try:
            btn = next_li.find_element(By.XPATH, ".//a")
            self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", btn)
            self._sleep(0.6)
            btn.click()
            return True
        except Exception:
            return False

    # -----------------------------
    # 主流程
    # -----------------------------

    def crawl_pages(self, sight_id: str):
        """逐页抓取当前详情页中的评论列表（含翻页）。

        Yields:
            List[Dict[str, str]]: 当前页的评论记录列表（允许为空列表）。
        """
        try:
            self._wait(By.ID, "commentModule", timeout=25)
        except TimeoutException:
            # 没有评论模块：按要求，产出一页“空评论记录”
            yield [
                {
                    "sight_id": str(sight_id),
                    "detail_url": (getattr(self.driver, "current_url", "") or "").strip(),
                    "user_name": "",
                    "user_avatar": "",
                    "user_score": "",
                    "comment_detail": "",
                    "comment_date": "",
                    "address_ip": "",
                    "comment_images": "",
                    "crawled_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                }
            ]
            return

        # 反爬/风控命中判定：
        # - 若评论数 > 0 但评论模块标题显示“暂无点评”，判定被封，需要换代理重试
        # - 若评论数 == 0 且“暂无点评”，认为真实无评论，不触发换代理
        if self._is_blocked_by_antibot():
            raise NeedRotateProxy("NO_REVIEW_BLOCKED_WITH_COUNT")

        page = 1
        while True:
            if self.max_pages is not None and page > self.max_pages:
                break

            try:
                self._wait(By.XPATH, "//*[@id='commentModule']//div[@class='commentList']", timeout=25)
            except TimeoutException:
                # 模块存在但列表加载失败：仍产出一条空记录作为本页结果
                yield [
                    {
                        "sight_id": str(sight_id),
                        "detail_url": (getattr(self.driver, "current_url", "") or "").strip(),
                        "user_name": "",
                        "user_avatar": "",
                        "user_score": "",
                        "comment_detail": "",
                        "comment_date": "",
                        "address_ip": "",
                        "comment_images": "",
                        "crawled_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    }
                ]
                return

            items = self.driver.find_elements(
                By.XPATH,
                "//*[@id='commentModule']//div[@class='commentList']/div[@class='commentItem']",
            )

            page_records: List[Dict[str, str]] = []
            for it in items:
                try:
                    rec = self._parse_one(sight_id, it)
                    page_records.append(rec)
                except Exception:
                    continue

            # 若该页没有任何 commentItem，也产出一条空记录（满足“无评论也存 null/空”的需求）
            if not page_records:
                page_records = [
                    {
                        "sight_id": str(sight_id),
                        "detail_url": (getattr(self.driver, "current_url", "") or "").strip(),
                        "user_name": "",
                        "user_avatar": "",
                        "user_score": "",
                        "comment_detail": "",
                        "comment_date": "",
                        "address_ip": "",
                        "comment_images": "",
                        "crawled_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    }
                ]

            print(f"[COMMENT] page={page} items={len(items)} emit={len(page_records)} active={self._get_active_page_num()}")
            yield page_records

            before_active = self._get_active_page_num()
            before_first = ""
            try:
                if items:
                    before_first = (items[0].text or "").strip()[:40]
            except Exception:
                before_first = ""

            if not self._click_next():
                break

            try:
                WebDriverWait(self.driver, 20).until(
                    lambda d: self._get_active_page_num() != before_active
                    or (
                        d.find_elements(By.XPATH, "//*[@id='commentModule']//div[@class='commentList']/div[@class='commentItem']")
                        and (
                            d.find_elements(By.XPATH, "//*[@id='commentModule']//div[@class='commentList']/div[@class='commentItem']")[0].text
                            or ""
                        ).strip()[:40]
                        != before_first
                    )
                )
            except Exception:
                pass

            self._sleep(self.delay)
            page += 1

    def crawl(self, sight_id: str) -> List[Dict[str, str]]:
        """兼容旧接口：一次性返回所有页的评论记录。"""
        out: List[Dict[str, str]] = []
        for batch in self.crawl_pages(sight_id):
            out.extend(batch)
        return out

    # -----------------------------
    # CSV 输出（保留）
    # -----------------------------

    def save_csv(self, records: List[Dict[str, str]], path: str) -> str:
        fieldnames = [
            "sight_id",
            "detail_url",
            "user_name",
            "user_avatar",
            "user_score",
            "comment_detail",
            "comment_date",
            "address_ip",
            "comment_images",
            "crawled_at",
        ]
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=fieldnames)
            w.writeheader()
            for r in records:
                w.writerow({k: r.get(k, "") for k in fieldnames})
        return path


# -----------------------------
# selenium 启动 + headers.txt
# -----------------------------


def _find_chromedriver(script_dir: Path) -> str:
    driver_name = "chromedriver.exe" if os.name == "nt" else "chromedriver"
    driver_path = script_dir / driver_name
    if not driver_path.is_file():
        raise FileNotFoundError(f"Chromedriver not found in script directory: {driver_path}")
    return str(driver_path)


def _load_headers(script_dir: Path) -> dict:
    """从同级 headers.txt 读取请求头（Key: Value）。"""
    headers = {}
    headers_path = script_dir / "headers.txt"
    if not headers_path.is_file():
        return headers
    try:
        with open(headers_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or ":" not in line:
                    continue
                key, value = line.split(":", 1)
                headers[key.strip()] = value.strip()
    except Exception:
        pass
    return headers


def _apply_headers_and_cookies(driver, base_url: str, headers: dict, apply_cookie: bool = True) -> None:
    """Best-effort set UA and (optionally) cookie.

    IMPORTANT:
    - UA can be applied for both DIRECT and PROXY.
    - Cookie string from headers.txt MUST NOT be reused across different proxy IPs.
      So for proxy warmup, call this with apply_cookie=False.
    """
    try:
        # UA
        ua = None
        for k in headers:
            if k.lower() == "user-agent":
                ua = headers[k]
                break
        if ua:
            driver.execute_cdp_cmd("Network.setUserAgentOverride", {"userAgent": ua})

        if not apply_cookie:
            return

        # Cookie
        cookie_str = None
        for k in headers:
            if k.lower() == "cookie":
                cookie_str = headers[k]
                break

        if cookie_str:
            driver.get(base_url)
            time.sleep(1.0)
            for part in cookie_str.split(";"):
                part = part.strip()
                if not part or "=" not in part:
                    continue
                name, value = part.split("=", 1)
                try:
                    driver.add_cookie(
                        {"name": name.strip(), "value": value.strip(), "domain": ".ctrip.com", "path": "/"}
                    )
                except Exception:
                    pass
            driver.refresh()
            time.sleep(1.0)
    except Exception:
        pass
def _driver_warmup(driver, base_url: str, headers: dict, reuse_header_cookie: bool) -> bool:
    """Warmup: visit base_url to let browser generate cookies.

    For PROXY runs, set reuse_header_cookie=False to avoid cross-IP cookie reuse.
    Returns True if some cookies are collected.
    """
    try:
        # Apply UA always; apply header cookie only when allowed
        _apply_headers_and_cookies(driver, base_url, headers, apply_cookie=reuse_header_cookie)
        driver.get(base_url)
        time.sleep(1.2)
        # a second hop helps cookie population on some networks
        try:
            driver.get("https://www.ctrip.com/")
            time.sleep(1.2)
        except Exception:
            pass
        try:
            cookies = driver.get_cookies() or []
        except Exception:
            cookies = []
        return len(cookies) > 0
    except Exception:
        return False


def _is_blocked_on_detail(driver) -> bool:
    """Detail-page blocked detection:
    comment_count > 0 AND moduleTitle == '暂无点评' => blocked.
    """
    try:
        title_el = driver.find_element(By.XPATH, "//*[@id='commentModule']/div[@class='moduleTitle']")
        title = (title_el.text or "").strip()
        if title != "暂无点评":
            return False
        cnt_el = driver.find_element(
            By.XPATH,
            "//div[@class='baseInfoMain']//p[@class='commentCount']/span[@class='hover-underline']",
        )
        t = (cnt_el.text or "").strip()
        m = re.search(r"(\d+)", t)
        cnt = int(m.group(1)) if m else 0
        return cnt > 0
    except Exception:
        return False


def _start_driver(chromedriver_path: str, proxy: Optional[str], headless: bool) -> webdriver.Chrome:
    options = Options()
    options.add_experimental_option("excludeSwitches", ["enable-automation"])
    options.add_experimental_option("useAutomationExtension", False)
    if headless:
        options.add_argument("--headless=new")

    # 代理（不区分 http/https，按 selenium 的标准写法）
    if proxy:
        options.add_argument(f"--proxy-server=http://{proxy}")

    service = Service(chromedriver_path)
    return webdriver.Chrome(service=service, options=options)


def _fetch_proxy_from_local_pool(pool_url: str, timeout: float = 3.0) -> str:
    """直接从本地 proxy_pool 接口拿一个 proxy 字符串（ip:port）。

    不依赖其它文件，避免 import 路径混乱。
    """
    import urllib.request

    req = urllib.request.Request(pool_url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", errors="ignore").strip()

    # 兼容两种返回：
    # 1) 纯文本："1.2.3.4:8080"
    # 2) JSON：{"proxy":"1.2.3.4:8080", ...}
    if raw.startswith("{") and "proxy" in raw:
        try:
            obj = json.loads(raw)
            p = (obj.get("proxy") or "").strip()
            return p
        except Exception:
            return ""

    # 有的池子返回 HTML（302 redirect）等，直接判空
    if "<html" in raw.lower() or "redirect" in raw.lower():
        return ""

    # 兜底：正则提取
    m = re.search(r"(\d{1,3}(?:\.\d{1,3}){3}:\d{2,5})", raw)
    return m.group(1) if m else raw


# -----------------------------
# DB 批量模式
# -----------------------------
@asynccontextmanager
async def _session_ctx():
    """
    Wrap get_session() safely.
    - 显式 close session
    - 避免 __del__ 在 event loop 关闭后触发
    """
    if get_session is None:
        raise RuntimeError("get_session is not available")

    agen = get_session()  # async generator
    session = await agen.__anext__()
    try:
        yield session
    finally:
        try:
            await session.close()
        except Exception:
            pass
        try:
            await agen.aclose()
        except Exception:
            pass


async def _db_get_city_id(session: "AsyncSession", city_name: str) -> Optional[str]:
    if City is None or select is None:
        raise RuntimeError("ORM models not available; cannot query cities")

    res = await session.execute(
        select(City.city_id).where(City.city_name == city_name).limit(1)
    )
    v = res.scalar_one_or_none()
    return str(v) if v is not None else None


async def _db_list_comment_tasks(session: "AsyncSession", city_id: str, limit: int = 0) -> List[Tuple[int, str, str]]:
    if SightListPage is None or select is None:
        raise RuntimeError(
            "SightListPage ORM model not available. Please ensure app/db/models/sight.py defines SightListPage."
        )

    stmt = (
        select(SightListPage.id, SightListPage.ctrip_id, SightListPage.url)
        .where(
            SightListPage.city_id == city_id,
            SightListPage.status == "completed",
            SightListPage.comment_status == "pending",
        )
        .order_by(SightListPage.id.asc())
    )
    if limit and limit > 0:
        stmt = stmt.limit(int(limit))

    res = await session.execute(stmt)
    rows = res.all() or []

    out: List[Tuple[int, str, str]] = []
    for r in rows:
        try:
            out.append((int(r[0]), str(r[1]), str(r[2])))
        except Exception:
            continue
    return out


def _ensure_data_dir(script_dir: Path) -> Path:
    d = script_dir / "data"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _write_jsonl(path: Path, rows: List[Dict[str, str]]) -> None:
    with open(path, "a", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


async def run_db_mode(
    city_name: str,
    auto_proxy: bool,
    pool_url: str,
    headless: bool,
    delay: float,
    max_pages: int,
    limit: int,
) -> None:
    """
    DB 批量模式（严格写库版）：
    - city_name -> cities.city_id
    - sight_list_pages: status='completed' AND comment_status='pending'
    - 每个景点最多 max_pages 页
    - 每页抓完立即写入 comments 表并 commit
    - 每个景点结束后更新 sight_list_pages.comment_status='completed'
    """
    if AsyncSession is None or get_session is None or select is None or Comment is None or City is None or Sight is None:
        raise RuntimeError("DB mode requires sqlalchemy async session and ORM models from app.db.base.get_session and app.db.models.sight")

    script_dir = Path(__file__).parent.resolve()
    chromedriver_path = _find_chromedriver(script_dir)
    headers = _load_headers(script_dir)
    base_url = "https://you.ctrip.com/"

    driver = None

    async with _session_ctx() as session:  # type: ignore
        city_id = await _db_get_city_id(session, city_name)
        if not city_id:
            raise RuntimeError(f"city not found in DB: {city_name}")

        tasks = await _db_list_comment_tasks(session, city_id, limit=limit)
        print(f"[DB] city_name={city_name} city_id={city_id} tasks={len(tasks)}")

        try:
            for idx, (page_id, ctrip_id, url) in enumerate(tasks, 1):
                ok_any = False
                task_failed = False
                page_no = 0

                # -----------------------------
                # (1) DIRECT first
                # -----------------------------
                try:
                    if driver:
                        driver.quit()
                except Exception:
                    pass
                driver = _start_driver(chromedriver_path, proxy=None, headless=headless)
                spider = CtripCommentSpider(driver, delay=delay, max_pages=max_pages)

                print(f"[TASK] {idx}/{len(tasks)} page_id={page_id} ctrip_id={ctrip_id} mode=DIRECT")

                # Warmup DIRECT (allow reusing headers cookie if exists)
                try:
                    _driver_warmup(driver, base_url, headers, reuse_header_cookie=True)
                except Exception:
                    pass

                # Navigate to detail
                try:
                    driver.get(url)
                    time.sleep(max(0.5, delay))
                except Exception as e:
                    task_failed = True
                    try:
                        await session.rollback()
                    except Exception:
                        pass
                    print(
                        f"[DB][TASK_KEEP_PENDING] page_id={page_id} ctrip_id={ctrip_id} "
                        f"keep_pending=True reason=direct_navigate_failed err={repr(e)}"
                    )

                # If DIRECT not failed, validate blocked state
                if not task_failed:
                    try:
                        # If blocked by rule: comment_count>0 but moduleTitle='暂无点评'
                        if _is_blocked_on_detail(driver):
                            raise NeedRotateProxy("BLOCKED_DIRECT")

                        # Ensure parent sight exists (avoid FK 1452)
                        if Sight is None or select is None:
                            raise RuntimeError("ORM models not available; cannot verify sights")
                        parent = await session.execute(
                            select(Sight.ctrip_id).where(Sight.city_id == city_id, Sight.ctrip_id == int(ctrip_id)).limit(1)
                        )
                        if parent.scalar_one_or_none() is None:
                            task_failed = True
                            print(
                                f"[DB][SKIP_NO_SIGHT] city_id={city_id} ctrip_id={ctrip_id} not found in sights -> keep pending"
                            )
                        else:
                            # Clear existing comments only when parent exists
                            try:
                                await session.execute(
                                    select(Comment).where(Comment.city_id == city_id, Comment.sight_id == int(ctrip_id))
                                )
                                await session.execute(
                                    Comment.__table__.delete().where(
                                        Comment.city_id == city_id, Comment.sight_id == int(ctrip_id)
                                    )
                                )
                                await session.commit()
                            except Exception:
                                try:
                                    await session.rollback()
                                except Exception:
                                    pass

                        # Crawl + write page by page
                        for batch in spider.crawl_pages(sight_id=str(ctrip_id)):
                            page_no += 1

                            rows_to_insert = []
                            for r in batch:
                                content = (r.get("comment_detail") or "").strip()  # NOT NULL
                                img_urls = (r.get("comment_images") or "").strip()

                                us = (r.get("user_score") or "").strip()
                                try:
                                    user_score = float(us) if us else None
                                except Exception:
                                    user_score = None

                                cd = (r.get("comment_date") or "").strip()
                                comment_date = cd if cd else None

                                rows_to_insert.append(
                                    {
                                        "city_id": str(city_id),
                                        "sight_id": int(ctrip_id),
                                        "user_name": (r.get("user_name") or "").strip() or None,
                                        "content": content,
                                        "img_urls": img_urls or None,
                                        "user_score": user_score,
                                        "comment_date": comment_date,
                                        "address_ip": (r.get("address_ip") or "").strip() or None,
                                    }
                                )

                            if rows_to_insert:
                                try:
                                    objs = []
                                    for row in rows_to_insert:
                                        objs.append(
                                            Comment(
                                                city_id=row["city_id"],
                                                sight_id=row["sight_id"],
                                                user_name=row.get("user_name"),
                                                content=row["content"],
                                                img_urls=row.get("img_urls"),
                                                user_score=row.get("user_score"),
                                                comment_date=row.get("comment_date"),
                                                address_ip=row.get("address_ip"),
                                            )
                                        )
                                    session.add_all(objs)
                                    await session.commit()
                                    ok_any = True
                                except Exception as ie:
                                    msg = str(ie)
                                    try:
                                        await session.rollback()
                                    except Exception:
                                        pass
                                    if "Unknown column" in msg and "img_urls" in msg:
                                        task_failed = True
                                        print(
                                            f"[DB][SCHEMA_ERR] comments缺少列 img_urls，无法写入。"
                                            f" 请先做迁移/ALTER TABLE。 ctrip_id={ctrip_id} page={page_no} err={repr(ie)}"
                                        )
                                        break
                                    if "(1452" in msg or "foreign key constraint" in msg.lower():
                                        task_failed = True
                                        print(
                                            f"[DB][FK_ERR] sights缺少父记录，无法写入comments。 city_id={city_id} ctrip_id={ctrip_id} page={page_no} err={repr(ie)}"
                                        )
                                        break
                                    task_failed = True
                                    print(f"[DB][COMMENT_WRITE_ERR] ctrip_id={ctrip_id} page={page_no} err={repr(ie)}")
                                    break

                            print(f"[DB][COMMENT_WRITE] ctrip_id={ctrip_id} page={page_no} rows={len(rows_to_insert)}")

                    except NeedRotateProxy as bre:
                        # DIRECT blocked -> fallthrough to proxy retries (only when auto_proxy)
                        print(f"[DB][BLOCKED_DIRECT] ctrip_id={ctrip_id} reason={bre.reason} -> try_proxy={auto_proxy}")
                        if not auto_proxy:
                            task_failed = True
                    except Exception as e:
                        task_failed = True
                        try:
                            await session.rollback()
                        except Exception:
                            pass
                        print(f"[DB][COMMENT_ERR] ctrip_id={ctrip_id} page={page_no} err={repr(e)}")

                # -----------------------------
                # (2) If DIRECT blocked and --auto enabled, retry with proxies
                # -----------------------------
                if (not ok_any) and auto_proxy:
                    max_attempts = 12
                    attempt = 0
                    last_reason = ""

                    while attempt < max_attempts:
                        attempt += 1
                        proxy = _fetch_proxy_from_local_pool(pool_url)
                        if not proxy:
                            time.sleep(1.0)
                            continue

                        try:
                            if driver:
                                driver.quit()
                        except Exception:
                            pass

                        driver = _start_driver(chromedriver_path, proxy=proxy, headless=headless)
                        spider = CtripCommentSpider(driver, delay=delay, max_pages=max_pages)

                        print(
                            f"[TASK] {idx}/{len(tasks)} page_id={page_id} ctrip_id={ctrip_id} "
                            f"mode=PROXY attempt={attempt}/{max_attempts} proxy={proxy}"
                        )

                        # Warmup PROXY (DO NOT reuse headers cookie)
                        warmed = _driver_warmup(driver, base_url, headers, reuse_header_cookie=False)
                        if not warmed:
                            last_reason = "warmup_no_cookie"
                            print(f"[DB][PROXY_BAD] proxy={proxy} reason={last_reason}")
                            continue

                        # Navigate to detail
                        try:
                            driver.get(url)
                            time.sleep(max(0.5, delay))
                        except Exception as e:
                            last_reason = f"proxy_navigate_failed:{repr(e)}"
                            print(f"[DB][PROXY_BAD] proxy={proxy} reason={last_reason}")
                            continue

                        # Validate blocked
                        if _is_blocked_on_detail(driver):
                            last_reason = "blocked_proxy"
                            print(f"[DB][PROXY_BLOCKED] proxy={proxy} -> rotate")
                            continue

                        # Clear existing comments only once we have a usable proxy
                        # Ensure parent sight exists (avoid FK 1452)
                        if Sight is None or select is None:
                            raise RuntimeError("ORM models not available; cannot verify sights")
                        parent = await session.execute(
                            select(Sight.ctrip_id).where(Sight.city_id == city_id, Sight.ctrip_id == int(ctrip_id)).limit(1)
                        )
                        if parent.scalar_one_or_none() is None:
                            last_reason = "skip_no_sight"
                            task_failed = True
                            print(
                                f"[DB][SKIP_NO_SIGHT] city_id={city_id} ctrip_id={ctrip_id} not found in sights -> keep pending"
                            )
                            break
                        else:
                            # Clear existing comments only when parent exists
                            try:
                                await session.execute(
                                    select(Comment).where(Comment.city_id == city_id, Comment.sight_id == int(ctrip_id))
                                )
                                await session.execute(
                                    Comment.__table__.delete().where(
                                        Comment.city_id == city_id, Comment.sight_id == int(ctrip_id)
                                    )
                                )
                                await session.commit()
                            except Exception:
                                try:
                                    await session.rollback()
                                except Exception:
                                    pass

                        # Crawl + write
                        task_failed = False
                        page_no = 0
                        try:
                            for batch in spider.crawl_pages(sight_id=str(ctrip_id)):
                                page_no += 1

                                rows_to_insert = []
                                for r in batch:
                                    content = (r.get("comment_detail") or "").strip()  # NOT NULL
                                    img_urls = (r.get("comment_images") or "").strip()

                                    us = (r.get("user_score") or "").strip()
                                    try:
                                        user_score = float(us) if us else None
                                    except Exception:
                                        user_score = None

                                    cd = (r.get("comment_date") or "").strip()
                                    comment_date = cd if cd else None

                                    rows_to_insert.append(
                                        {
                                            "city_id": str(city_id),
                                            "sight_id": int(ctrip_id),
                                            "user_name": (r.get("user_name") or "").strip() or None,
                                            "content": content,
                                            "img_urls": img_urls or None,
                                            "user_score": user_score,
                                            "comment_date": comment_date,
                                            "address_ip": (r.get("address_ip") or "").strip() or None,
                                        }
                                    )

                                if rows_to_insert:
                                    try:
                                        objs = []
                                        for row in rows_to_insert:
                                            objs.append(
                                                Comment(
                                                    city_id=row["city_id"],
                                                    sight_id=row["sight_id"],
                                                    user_name=row.get("user_name"),
                                                    content=row["content"],
                                                    img_urls=row.get("img_urls"),
                                                    user_score=row.get("user_score"),
                                                    comment_date=row.get("comment_date"),
                                                    address_ip=row.get("address_ip"),
                                                )
                                            )
                                        session.add_all(objs)
                                        await session.commit()
                                        ok_any = True
                                    except Exception as ie:
                                        msg = str(ie)
                                        try:
                                            await session.rollback()
                                        except Exception:
                                            pass
                                        if "Unknown column" in msg and "img_urls" in msg:
                                            task_failed = True
                                            print(
                                                f"[DB][SCHEMA_ERR] comments缺少列 img_urls，无法写入。"
                                                f" 请先做迁移/ALTER TABLE。 ctrip_id={ctrip_id} page={page_no} err={repr(ie)}"
                                            )
                                            break
                                        if "(1452" in msg or "foreign key constraint" in msg.lower():
                                            task_failed = True
                                            print(
                                                f"[DB][FK_ERR] sights缺少父记录，无法写入comments。 city_id={city_id} ctrip_id={ctrip_id} page={page_no} err={repr(ie)}"
                                            )
                                            break
                                        task_failed = True
                                        print(f"[DB][COMMENT_WRITE_ERR] ctrip_id={ctrip_id} page={page_no} err={repr(ie)}")
                                        break

                                print(f"[DB][COMMENT_WRITE] ctrip_id={ctrip_id} page={page_no} rows={len(rows_to_insert)}")

                            if not task_failed:
                                break
                        except NeedRotateProxy as bre:
                            last_reason = f"blocked_during_crawl:{bre.reason}"
                            print(f"[DB][PROXY_BLOCKED] proxy={proxy} reason={last_reason} -> rotate")
                            continue
                        except Exception as e:
                            last_reason = f"crawl_err:{repr(e)}"
                            print(f"[DB][COMMENT_ERR] ctrip_id={ctrip_id} page={page_no} err={repr(e)}")
                            continue

                    if not ok_any and last_reason:
                        task_failed = True
                        print(f"[DB][TASK_KEEP_PENDING] page_id={page_id} ctrip_id={ctrip_id} keep_pending=True reason={last_reason}")

                # -----------------------------
                # (3) Finalize: update comment_status only if no failure
                # -----------------------------
                if task_failed:
                    print(
                        f"[DB][TASK_KEEP_PENDING] page_id={page_id} ctrip_id={ctrip_id} "
                        f"keep_pending=True ok_any={ok_any}"
                    )
                else:
                    try:
                        if SightListPage is None:
                            raise RuntimeError("SightListPage ORM model not available")
                        obj = await session.get(SightListPage, int(page_id))
                        if obj is not None and str(getattr(obj, "city_id", "")) == str(city_id) and str(getattr(obj, "ctrip_id", "")) == str(ctrip_id):
                            obj.comment_status = "completed"
                            await session.commit()
                        else:
                            # fallback: query by composite
                            res2 = await session.execute(
                                select(SightListPage).where(
                                    SightListPage.id == int(page_id),
                                    SightListPage.city_id == city_id,
                                    SightListPage.ctrip_id == str(ctrip_id),
                                ).limit(1)
                            )
                            obj2 = res2.scalar_one_or_none()
                            if obj2 is not None:
                                obj2.comment_status = "completed"
                                await session.commit()
                        print(
                            f"[DB][TASK_DONE] page_id={page_id} ctrip_id={ctrip_id} "
                            f"comment_status=completed ok_any={ok_any}"
                        )
                    except Exception as e:
                        try:
                            await session.rollback()
                        except Exception:
                            pass
                        print(f"[DB][TASK_DONE_ERR] page_id={page_id} ctrip_id={ctrip_id} err={repr(e)}")

        finally:
            try:
                if driver:
                    driver.quit()
            except Exception:
                pass

            # 可选：确保 aiomysql 连接在事件循环关闭前释放
            try:
                if _async_engine is not None:
                    await _async_engine.dispose()  # type: ignore
            except Exception:
                pass

# -----------------------------
# CLI
# -----------------------------


def main() -> None:
    parser = argparse.ArgumentParser(description="Ctrip comment spider")

    # 单景点模式（保留）
    parser.add_argument("--city_id", help="City ID, e.g. chengdu104")
    parser.add_argument("--ctrip_id", help="Ctrip sight ID, e.g. 4226")
    parser.add_argument("--pages", type=int, default=100, help="Max comment pages to crawl (default 100)")

    # DB 批量模式（新）
    parser.add_argument("--city", help="City name (中文), e.g. 天津")
    parser.add_argument("--auto", action="store_true", help="Enable proxy pool rotation for each detail page")
    parser.add_argument("--pool-url", default="http://127.0.0.1:5010/get/", help="Local proxy pool get endpoint")
    parser.add_argument("--limit", type=int, default=0, help="Limit tasks for DB mode (0 means no limit)")

    parser.add_argument("--headless", action="store_true", help="Run chrome in headless mode")
    parser.add_argument("--delay", type=float, default=2.0, help="Sleep seconds after navigation")
    parser.add_argument("--max-pages", type=int, default=100, help="Max comment pages in DB mode")

    args = parser.parse_args()

    # DB 模式优先
    if args.city:
        asyncio.run(
            run_db_mode(
                city_name=str(args.city),
                auto_proxy=bool(args.auto),
                pool_url=str(args.pool_url),
                headless=bool(args.headless),
                delay=float(args.delay),
                max_pages=int(args.pages),
                limit=int(args.limit or 0),
            )
        )
        return

    # 单景点模式（原有）
    if not args.city_id or not args.ctrip_id:
        raise SystemExit("Either use --city for DB mode, or provide --city_id and --ctrip_id")

    script_dir = Path(__file__).parent.resolve()
    output_dir = script_dir / "data"
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / f"comments_{args.city_id}_{args.ctrip_id}.csv"

    chromedriver_path = _find_chromedriver(script_dir)

    driver = _start_driver(chromedriver_path, proxy=None, headless=bool(args.headless))
    try:
        base_url = "https://you.ctrip.com/"
        headers = _load_headers(script_dir)
        driver.get(base_url)
        _apply_headers_and_cookies(driver, base_url, headers)

        spider = CtripCommentSpider(driver, delay=float(args.delay), max_pages=int(args.pages))
        records = spider.crawl_by_ids(args.city_id, args.ctrip_id, scene="online")
        spider.save_csv(records, str(output_path))

        print(f"[SUMMARY] Total records: {len(records)}")
        print(f"[SUMMARY] Output saved to: {output_path}")
    finally:
        driver.quit()


if __name__ == "__main__":
    main()
