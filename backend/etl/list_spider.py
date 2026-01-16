#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Ctrip 景点爬虫（仅抓取城市景点列表页的详情链接并入库 sight_list_pages）

目标：
- 以城市为参数，访问城市景点列表页，例如：
  - 成都: https://you.ctrip.com/sight/chengdu104.html
  - 北京: https://you.ctrip.com/sight/beijing1.html
- 仅爬取列表页中的详情页 URL（不抓取详情内容）
- 将每个详情链接（含 city_id, ctrip_id, url）upsert 到 MySQL 的 sight_list_pages 表中

说明：
- 本脚本面向学习/毕设使用，请控制请求频率，避免对站点造成压力。
"""

from __future__ import annotations

import argparse
import os
import random
import re

import time
from typing import Dict, List, Optional, Tuple

def normalize_ticket_price(text: str) -> str:
    """Normalize ticket price text.

    - “¥<!-- -->190” / “¥ 190” / “190” -> “¥190”
    - “免费/免费预约” -> “免费”
    - “门票” (descriptor only) -> "" (empty)
    """
    s = (text or "").strip()
    s = re.sub(r"\s+", "", s)
    if not s:
        return ""

    # Free variants
    if "免费" in s:
        return "免费"

    # Descriptor-only (no number)
    if s in {"门票", "门票起", "票价", "价格"}:
        return ""

    # Remove suffix like “起”
    s = s.replace("起", "")

    # Extract numeric price
    m = re.search(r"(¥)?(\d+(?:\.\d+)?)", s)
    if not m:
        return ""
    num = m.group(2)
    return f"¥{num}"

from selenium import webdriver
from selenium.common.exceptions import TimeoutException
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

# --- 新增：MySQL/Async SQLAlchemy 支持与后端路径兼容 ---
import asyncio
from contextlib import suppress

# 兼容：作为脚本从不同工作目录运行时，确保能 import backend/app
# 约定项目结构：backend/app/... 与 etl/ 或脚本目录同级/上级
try:
    from app.db.base import get_session, engine as async_engine  # type: ignore
    from app.db.models.sight import SightListPage, City  # type: ignore
except Exception:
    import sys

    _here = os.path.dirname(os.path.abspath(__file__))
    _candidates = [
        _here,
        os.path.abspath(os.path.join(_here, "..")),
        os.path.abspath(os.path.join(_here, "..", "backend")),
        os.path.abspath(os.path.join(_here, "..", "..")),
        os.path.abspath(os.path.join(_here, "..", "..", "backend")),
    ]
    for _p in _candidates:
        if _p not in sys.path:
            sys.path.insert(0, _p)

    from app.db.base import get_session, engine as async_engine  # type: ignore
    from app.db.models.sight import SightListPage, City  # type: ignore


# -----------------------------
# 配置与工具
# -----------------------------


CITY_CODE_MAP: Dict[str, str] = {
    # 你当前用到的
    "成都": "chengdu104",
    "北京": "beijing1",
    # 也可以自行扩展："上海": "shanghai2" ...
}

# 直接在这里维护你要跑的核心城市（更方便：改脚本就能换城市）
# 说明：这里填的是 cities 表中的 city_name（中文名），不是 city_id。
CITY_NAME_LIST: List[str] = [
    "北京",
    "上海",
    "广州",
    "深圳",
    "成都",
    "重庆",
    "天津",
    "武汉",
    "西安",
    "南京",
    "杭州",
    "苏州",
    "无锡",
    "宁波",
    "青岛",
    "厦门",
    "福州",
    "泉州",
    "长沙",
    "郑州",
    "合肥",
    "昆明",
    "武汉",
    "丽江",
    "贵阳",
    "桂林",
    "三亚",
    "海口",
    "哈尔滨",
    "乌鲁木齐",
]



class CtripSightSpider:
    """携程城市景点爬虫：仅抓取列表页详情链接并写入 sight_list_pages"""

    def __init__(
        self,
        city: str,
        delay: float = 1.0,
        max_pages: int = 2,
        headless: bool = False,
        headers_file: str = "headers.txt",
        driver_name: str = "chromedriver",
        disable_assets: bool = True,
        output_dir: str = "data",
    ):
        self.city = city
        self.delay = delay
        self.max_pages = max_pages
        self.headless = headless
        self.headers_file = headers_file
        self.driver_name = driver_name
        self.output_dir = output_dir
        self.disable_assets = disable_assets

        self.headers = self._load_headers(headers_file)
        self.user_agent = self.headers.get("User-Agent", "")
        self.cookie = self.headers.get("Cookie", "")

        self.city_code = self._resolve_city_code(city)
        self.list_url = f"https://you.ctrip.com/sight/{self.city_code}.html"

        self.driver: Optional[webdriver.Chrome] = None

    # --------- 组件：参数/文件 ---------

    def _resolve_city_code(self, city_name: str) -> str:
        """
        允许两种输入：
        1) 中文 city_name：如 北京/成都（走 CITY_CODE_MAP）
        2) 已经是携程 city_id：如 beijing1/chengdu104（直接返回）
        """
        name = (city_name or "").strip()
        if not name:
            raise ValueError("city_name 不能为空")

        # 如果已经像携程 city_id（英文+数字），直接认为是 city_code
        # e.g. beijing1, chengdu104, lijiang32
        if re.fullmatch(r"[a-zA-Z][a-zA-Z0-9]*\d+", name):
            return name

        if name in CITY_CODE_MAP:
            return CITY_CODE_MAP[name]

        raise ValueError(
            f"未知城市名: {city_name}。请先在脚本 CITY_CODE_MAP 中补充，"
            f"或确保 cities 表里有对应 city_name 并在 main 中完成 name->city_id 映射。"
        )

    def _load_headers(self, path: str) -> Dict[str, str]:
        """从同级目录 headers.txt 读取请求头（只用到 Cookie 与 User-Agent）。

        支持两种格式：
        1) 每行一个 Header：Key: Value
        2) 粘贴的多行 Header 文本
        """
        headers: Dict[str, str] = {}
        abs_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), path)
        if not os.path.exists(abs_path):
            return headers
        with open(abs_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or ":" not in line:
                    continue
                k, v = line.split(":", 1)
                headers[k.strip()] = v.strip()
        return headers

    def _sleep(self, base: float) -> None:
        """带抖动的延迟，降低触发限制的概率。"""
        jitter = random.uniform(0.4, 1.2)
        time.sleep(max(0.1, base * jitter))

    # --------- 组件：Driver ---------

    def start(self) -> None:
        """启动浏览器驱动"""
        if self.driver:
            return
        current_dir = os.path.dirname(os.path.abspath(__file__))

        # Windows 兼容：优先使用 chromedriver.exe
        candidate_names = [self.driver_name]
        if os.name == "nt" and not self.driver_name.lower().endswith(".exe"):
            candidate_names.insert(0, self.driver_name + ".exe")

        driver_path = None
        for name in candidate_names:
            p = os.path.join(current_dir, name)
            if os.path.exists(p):
                driver_path = p
                break
        if not driver_path:
            raise FileNotFoundError(
                f"未找到 ChromeDriver。请把 chromedriver 放在脚本同级目录：{current_dir}"
            )

        service = Service(driver_path)
        options = Options()

        # 强制 headless：用于多进程/大规模抓取更稳定
        if self.headless:
            options.add_argument("--headless=new")

        # 禁用图片/字体等静态资源，显著提速（如页面依赖图标字体可能影响少量元素定位）
        if getattr(self, "disable_assets", False):
            prefs = {
                "profile.managed_default_content_settings.images": 2,
                "profile.managed_default_content_settings.fonts": 2,
                # 可选：如果你发现页面样式不影响定位，可以继续禁用样式表
                # "profile.managed_default_content_settings.stylesheets": 2,
            }
            options.add_experimental_option("prefs", prefs)

        # 更快返回：不等待所有资源加载完成
        options.page_load_strategy = "eager"

        options.add_argument("--disable-blink-features=AutomationControlled")
        options.add_argument("--disable-logging")
        options.add_argument("--log-level=3")
        options.add_argument("--no-sandbox")
        options.add_argument("--disable-dev-shm-usage")

        if self.user_agent:
            options.add_argument(f"--user-agent={self.user_agent}")

        # 尽量保持可见浏览器（你要求项目完成前能正常弹出）
        self.driver = webdriver.Chrome(service=service, options=options)
        self.driver.set_page_load_timeout(45)

    def close(self) -> None:
        if self.driver:
            try:
                self.driver.quit()
            except Exception:
                pass
        self.driver = None

    # --------- 组件：页面基础操作 ---------

    def _open(self, url: str) -> None:
        assert self.driver is not None
        self.driver.get(url)

        # cookie 注入（如果提供了 Cookie）
        if self.cookie:
            try:
                self.driver.delete_all_cookies()
                for kv in self.cookie.split(";"):
                    kv = kv.strip()
                    if not kv or "=" not in kv:
                        continue
                    k, v = kv.split("=", 1)
                    # 仅注入 you.ctrip.com 域下 cookie
                    self.driver.add_cookie(
                        {"name": k.strip(), "value": v.strip(), "domain": ".ctrip.com"}
                    )
                self.driver.refresh()
            except Exception:
                # cookie 注入失败时不阻断
                pass

    def _wait(self, by: By, value: str, timeout: int = 20):
        assert self.driver is not None
        return WebDriverWait(self.driver, timeout).until(
            EC.presence_of_element_located((by, value))
        )

    # --------- 列表页：抓取详情链接 ---------

    def crawl_list_page_links(self) -> List[dict]:
        """抓取前 N 页列表中的详情页 URL。

        说明：
        - 仅返回去重后的详情链接列表
        - 翻页按钮由你提供的 ant-pagination next 按钮实现
        """
        assert self.driver is not None

        self._open(self.list_url)
        self._sleep(self.delay)

        all_links: List[dict] = []
        seen = set()

        for page_idx in range(1, self.max_pages + 1):
            # 等待列表出现（类名会变化，用 contains）
            try:
                self._wait(By.XPATH, "//div[contains(@class,'titleModule_name')]")
            except TimeoutException:
                raise TimeoutException(
                    f"列表页加载超时（第 {page_idx} 页）。可能被限制/需要验证码/网络不稳定：{self.list_url}"
                )

            card_titles = self.driver.find_elements(
                By.XPATH,
                "//div[contains(@class,'titleModule_name')]",
            )

            page_new = 0
            for card in card_titles:
                try:
                    a = card.find_element(By.XPATH, ".//a[@href]")
                    href = (a.get_attribute("href") or "").strip()
                    if not href:
                        continue

                    # 从 href 提取 ctrip_id 做去重键
                    m = re.search(r"/(\d+)\.html", href)
                    ctrip_id = m.group(1) if m else href
                    if ctrip_id in seen:
                        continue
                    seen.add(ctrip_id)

                    # 票价：价格模块类名形如 priceView_real-price-view__l7J6R / priceView_real-price-text__xmmuA
                    # 其中 "__" 后缀是工具生成的，会变化，因此用 contains(@class,'priceView_real-price-view') 等前缀匹配。
                    # 同时价格往往不在 titleModule_name 的直接父级下，因此先定位“卡片容器”再在容器内找价格。
                    price_text = ""
                    # 先定位卡片容器（后面 ticket/location 都在容器里找）
                    try:
                        container = card.find_element(By.XPATH, "ancestor::li[1]")
                    except Exception:
                        container = card.find_element(By.XPATH, "ancestor::div[2]")

                    # ticket_price：优先取 real-price-text（如：¥ 190 / ¥190），否则再退回到 price-desc-text（如：免费/免费预约）
                    ticket_price = ""
                    try:
                        # 先定位到价格容器
                        price_box = container.find_element(
                            By.XPATH,
                            ".//div[contains(@class,'priceView_box')]"
                            "//div[contains(@class,'priceView_real-price-view')]",
                        )

                        # 真实价格：<span class="priceView_real-price-text__*">¥190</span>
                        try:
                            real_price_el = price_box.find_element(
                                By.XPATH,
                                ".//span[contains(@class,'priceView_real-price-text')]",
                            )
                            raw = (real_price_el.text or "").strip()
                            ticket_price = normalize_ticket_price(raw)
                        except Exception:
                            ticket_price = ""

                        # 如果没拿到数值价格，再退回到描述（免费/免费预约）
                        if not ticket_price:
                            try:
                                desc_el = price_box.find_element(
                                    By.XPATH,
                                    ".//span[contains(@class,'priceView_price-desc-text')]",
                                )
                                ticket_price = normalize_ticket_price(desc_el.text or "")
                            except Exception:
                                ticket_price = ""
                    except Exception:
                        ticket_price = ""

                    # location：distanceView_box 下多个 distanceView_desc-text（把所有 span 全部拼起来）
                    location = ""
                    try:
                        box = container.find_element(By.XPATH, ".//div[contains(@class,'distanceView_box')]")
                        spans = box.find_elements(By.XPATH, ".//span[contains(@class,'distanceView_desc')]")
                        parts = [(s.text or "").strip() for s in spans if (s.text or "").strip()]
                        location = " ".join(parts).replace("  ", " ").strip()
                    except Exception:
                        location = ""

                    all_links.append({
                        "ctrip_id": ctrip_id,
                        "detail_url": href,
                        "ticket_price": ticket_price,
                        "location": location,
                    })
                    page_new += 1
                except Exception:
                    continue

            print(f"[LIST] 第 {page_idx} 页抓到 {len(card_titles)} 个标题块，本页新增 {page_new} 条，累计 {len(all_links)} 条详情链接")

            # 翻页：点击 next
            if page_idx < self.max_pages:
                nxt = self._goto_next_page()
                if nxt == "end":
                    print(f"[LIST] 下一页按钮已置灰（第 {page_idx} 页后无下一页），该城市列表爬取结束")
                    break
                if nxt != "next":
                    print("[LIST] 未找到下一页按钮或点击失败，停止翻页")
                    break

            self._sleep(self.delay)

        return all_links

    def _goto_next_page(self) -> str:
        """点击下一页按钮。

        返回：
        - "next" : 已成功翻到下一页
        - "end"  : 下一页按钮存在但已置灰（到最后一页，城市爬取结束）
        - "fail" : 未找到下一页按钮或点击失败
        """
        assert self.driver is not None

        # ant pagination next button
        # 你提供的元素：<a class="ant-pagination-item-link"><i ... data-icon="right" ...></a>
        # 这里用 svg 的 data-icon=right 做更稳定位
        candidates = self.driver.find_elements(
            By.XPATH,
            "//li[contains(@class,'ant-pagination-next')]//a[contains(@class,'ant-pagination-item-link')]"
            " | //a[contains(@class,'ant-pagination-item-link')][.//svg[@data-icon='right']]",
        )
        if not candidates:
            return "fail"

        btn = candidates[0]

        # 关键：判断 next 是否置灰（到最后一页）
        # 常见情况：li.ant-pagination-next.ant-pagination-disabled
        try:
            parent_li = btn.find_element(By.XPATH, "ancestor::li[contains(@class,'ant-pagination-next')][1]")
            parent_cls = (parent_li.get_attribute("class") or "")
            if "disabled" in parent_cls:
                return "end"
        except Exception:
            pass

        # 兼容 aria-disabled
        aria_disabled = (btn.get_attribute("aria-disabled") or "").strip().lower()
        if aria_disabled in {"true", "1"}:
            return "end"

        # 兼容 disabled 属性（少见，但做兜底）
        disabled_attr = (btn.get_attribute("disabled") or "").strip().lower()
        if disabled_attr in {"true", "disabled", "1"}:
            return "end"

        try:
            self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", btn)
            self._sleep(0.8)
            btn.click()
            # 等待页面变化（轻量：等待顶部元素刷新）
            self._sleep(1.2)
            return "next"
        except Exception:
            return "fail"

    # --------- 入库：MySQL（Async SQLAlchemy） ---------

    @staticmethod
    def _to_int(val: str) -> int:
        try:
            v = (val or "").strip()
            if not v:
                return 0
            return int(v)
        except Exception:
            return 0

    async def upsert_list_pages_to_mysql(
        self,
        rows: List[dict],
        batch_size: int = 500,
        dispose_engine: bool = True,
    ) -> int:
        """将列表页抓到的详情 URL 写入 sight_list_pages（复用后端 async DB）。

        规则：
        - 以 (city_id, ctrip_id) 去重（表上有 unique index）。
        - 不存在：插入一条任务记录，status/comment_status/nearby_status 使用默认 pending。
        - 已存在：若 url 变化则更新 url（updated_at 自动更新）。
        """
        if not rows:
            return 0

        from sqlalchemy import select

        processed = 0
        agen = get_session()
        session = await agen.__anext__()
        try:
            for start in range(0, len(rows), batch_size):
                batch = rows[start : start + batch_size]
                for r in batch:
                    city_id = (r.get("city_id") or "").strip() or self.city_code
                    ctrip_id_int = self._to_int(str(r.get("ctrip_id") or ""))
                    url = (r.get("detail_url") or r.get("url") or "").strip()
                    if not city_id or not ctrip_id_int or not url:
                        continue

                    existing = None
                    try:
                        res = await session.execute(
                            select(SightListPage).where(
                                (SightListPage.city_id == city_id)
                                & (SightListPage.ctrip_id == ctrip_id_int)
                            )
                        )
                        existing = res.scalar_one_or_none()
                    except Exception:
                        existing = None

                    if existing is None:
                        session.add(
                            SightListPage(
                                city_id=city_id,
                                ctrip_id=ctrip_id_int,
                                url=url,
                                ticket_price=(r.get("ticket_price") or "").strip(),
                                location=(r.get("location") or "").strip(),
                                status="pending",
                                comment_status="pending",
                                nearby_status="pending",
                            )
                        )
                    else:
                        if (existing.url or "") != url:
                            existing.url = url
                        new_price = (r.get("ticket_price") or "").strip()
                        if new_price and (getattr(existing, "ticket_price", "") or "") != new_price:
                            existing.ticket_price = new_price

                        new_loc = (r.get("location") or "").strip()
                        if new_loc and (getattr(existing, "location", "") or "") != new_loc:
                            existing.location = new_loc

                    processed += 1

                await session.commit()

        except Exception:
            with suppress(Exception):
                await session.rollback()
            raise
        finally:
            with suppress(Exception):
                await agen.aclose()
            if dispose_engine:
                with suppress(Exception):
                    await async_engine.dispose()

        return processed

    # --------- 运行入口 ---------

    def run(self, loop: asyncio.AbstractEventLoop) -> str:
        """整体流程：启动 -> 列表链接 -> MySQL upsert

        说明：
        - 仅抓取列表页详情链接并写入 sight_list_pages
        - 事件循环由 main 统一创建与关闭，避免 aiomysql 在 loop 关闭后析构报错
        """
        self.start()
        assert self.driver is not None
        try:
            print(f"[START] city={self.city} city_code={self.city_code}")
            print(f"[START] list_url={self.list_url}")
            rows = self.crawl_list_page_links()
            print(f"[START] 详情链接总数: {len(rows)}")

            # Build rows for upsert
            upsert_rows = []
            for r in rows:
                ctrip_id = r.get("ctrip_id")
                detail_url = r.get("detail_url") or r.get("url")
                if not ctrip_id or not detail_url:
                    continue
                upsert_rows.append(
                    {
                        "city_id": self.city_code,
                        "ctrip_id": ctrip_id,
                        "url": detail_url,
                        "ticket_price": (r.get("ticket_price") or "").strip(),
                        "location": (r.get("location") or "").strip(),
                    }
                )

            processed = loop.run_until_complete(
                self.upsert_list_pages_to_mysql(upsert_rows, batch_size=500, dispose_engine=False)
            )
            print(f"[DONE] sight_list_pages upserted: {processed}")
            return f"mysql:{processed}"
        finally:
            self.close()



# --------- fetch_city_ids_by_names helpers ---------
async def fetch_city_ids_by_names(city_names: List[str]) -> List[Tuple[str, str]]:
    """按 cities 表的 city_name（中文名）列表查询 city_id。

    返回: List[(city_name, city_id)]，保持输入顺序（能查到的才返回）。
    """
    from sqlalchemy import select

    names = [str(x).strip() for x in (city_names or []) if str(x).strip()]
    if not names:
        return []

    agen = get_session()
    session = await agen.__anext__()
    try:
        res = await session.execute(
            select(City.city_name, City.city_id).where(City.city_name.in_(names))
        )
        rows = res.all()
        mapping = {r[0]: r[1] for r in rows if r and r[0] and r[1]}
        out: List[Tuple[str, str]] = []
        for n in names:
            cid = mapping.get(n)
            if cid:
                out.append((n, cid))
        return out
    finally:
        with suppress(Exception):
            await agen.aclose()

# --------- parse_city_name_list helper ---------
def parse_city_name_list(raw: str) -> List[str]:
    """解析形如 "北京,上海,成都" 或 "[北京,上海,成都]" 的中文城市名列表。"""
    if not raw:
        return []
    s = str(raw).strip()
    s = s.strip("[](){}")
    # 允许用户用逗号/顿号/空格分隔
    parts = re.split(r"[，,\s]+", s)
    out: List[str] = []
    for p in parts:
        p = (p or "").strip().strip("\"'")
        if p:
            out.append(p)
    # 去重但保留顺序
    seen = set()
    uniq: List[str] = []
    for x in out:
        if x in seen:
            continue
        seen.add(x)
        uniq.append(x)
    return uniq


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Ctrip 城市景点爬虫（仅抓取列表页详情链接并写入 MySQL sight_list_pages）")
    p.add_argument("--city", required=False, help="单城市：中文城市名（如 成都/北京）")
    p.add_argument(
        "--cities",
        default=None,
        help="多城市：中文城市名列表，例如 --cities 北京,上海,成都 或 --cities [北京,上海,成都]。未传则默认使用脚本内 CITY_NAME_LIST",
    )
    p.add_argument("--pages", type=int, default=2, help="抓取页数（默认 2；每个城市最多 300）")

    headless_group = p.add_mutually_exclusive_group()
    headless_group.add_argument("--headless", dest="headless", action="store_true", help="启用无头模式")
    headless_group.add_argument("--no-headless", dest="headless", action="store_false", help="禁用无头模式（默认）")
    p.set_defaults(headless=False)

    assets_group = p.add_mutually_exclusive_group()
    assets_group.add_argument(
        "--disable-assets",
        dest="disable_assets",
        action="store_true",
        help="禁用图片/字体加载以提速（可能影响页面正常渲染/反爬页面）",
    )
    assets_group.add_argument(
        "--enable-assets",
        dest="disable_assets",
        action="store_false",
        help="启用图片/字体加载（默认，正常渲染）",
    )
    p.set_defaults(disable_assets=False)

    p.add_argument("--to-mysql", dest="to_mysql", action="store_true", default=True, help="将抓取结果写入 MySQL（默认开启）")
    return p


def main():
    args = build_arg_parser().parse_args()

    # 统一最大页数：每个城市最高 300 页
    pages = min(int(getattr(args, "pages", 2) or 2), 300)

    # 选择要跑的城市：优先使用 --cities，其次 --city，最后使用脚本内 CITY_NAME_LIST
    selected_city_names: List[str]
    if getattr(args, "cities", None):
        selected_city_names = parse_city_name_list(args.cities)
        if not selected_city_names:
            raise SystemExit("--cities 解析为空，请传入如 北京,上海,成都 或 [北京,上海,成都]")
    elif getattr(args, "city", None):
        selected_city_names = [str(args.city).strip()]
    else:
        selected_city_names = list(CITY_NAME_LIST)

    if not selected_city_names:
        raise SystemExit("未选择任何城市：请传 --city 或 --cities，或在脚本 CITY_NAME_LIST 中填写城市名")

    # 固定：非无头 + 正常渲染（不禁用图片/字体），以降低异常页/反爬页误判
    headless = False
    disable_assets = False

    # name -> city_id（携程城市标识）
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    pairs = loop.run_until_complete(fetch_city_ids_by_names(selected_city_names))
    if not pairs:
        raise RuntimeError("未从 cities 表中按 city_name 查到任何 city_id，请确认 cities.city_name 是否已入库且拼写一致。")

    missing = [n for n in selected_city_names if n not in {p[0] for p in pairs}]
    if missing:
        print(f"[WARN] 以下城市名在 cities 表未找到，将跳过：{missing}")

    print(f"[RUN] 选择城市 {len(pairs)} 个，将逐城抓取列表页（每城最多 {pages} 页）")

    ok = 0
    failed = 0
    for idx, (city_name, city_id) in enumerate(pairs, 1):
        print(f"\n[RUN] ({idx}/{len(pairs)}) 开始城市: {city_name} -> {city_id}")
        try:
            spider = CtripSightSpider(
                city=city_id,
                delay=1.2,
                max_pages=pages,
                headless=headless,
                headers_file="headers.txt",
                driver_name="chromedriver",
                output_dir="data",
                disable_assets=disable_assets,
            )
            spider.run(loop)
            ok += 1
        except Exception as e:
            failed += 1
            print(f"[RUN] 城市 {city_name}({city_id}) 失败：{e}")
            continue

    # 统一释放 async engine 连接池，避免 aiomysql 在事件循环关闭后析构报错
    with suppress(Exception):
        loop.run_until_complete(async_engine.dispose())
    with suppress(Exception):
        loop.close()

    print(f"\n[RUN] 完成：成功 {ok} 个城市，失败 {failed} 个城市")
    return


if __name__ == "__main__":
    main()
