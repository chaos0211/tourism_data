#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Ctrip 景点爬虫（列表 + 详情）

目标：
- 以城市为参数，访问城市景点列表页，例如：
  - 成都: https://you.ctrip.com/sight/chengdu104.html
  - 北京: https://you.ctrip.com/sight/beijing1.html
- 先爬列表页获取详情页 URL，再逐个进入详情页抽取字段
- 暂时只落地到 CSV（后续可扩展为入库 MySQL）

说明：
- 本脚本面向学习/毕设使用，请控制请求频率，避免对站点造成压力。
"""

from __future__ import annotations

import argparse
import csv
import os
import random
import re
import time
import concurrent.futures
import multiprocessing as mp
from dataclasses import dataclass
from datetime import datetime
from typing import Dict, List, Optional, Tuple

from selenium import webdriver
from selenium.common.exceptions import TimeoutException, WebDriverException
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

import requests
import asyncio
from contextlib import suppress

# --- SQLAlchemy DB helpers for DB-driven crawling ---
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

# 兼容：作为脚本从不同工作目录运行时，确保能 import backend/app
# 约定项目结构：backend/app/... 与 etl/ 或脚本目录同级/上级
try:
    from app.db.base import get_session, engine as async_engine  # type: ignore
    from app.db.models.sight import Sight  # type: ignore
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
    from app.db.models.sight import Sight  # type: ignore


# -----------------------------
# 配置与工具
# -----------------------------

CITY_CODE_MAP: Dict[str, str] = {
    # 你当前用到的
    "成都": "chengdu104",
    "北京": "beijing1",
    # 也可以自行扩展："上海": "shanghai2" ...
}

# 默认城市列表（用于 DB 拉取模式）
# DEFAULT_CITIES: List[str] = ["西安"]
DEFAULT_CITIES: List[str] = [
    # "北京",
    # "上海",
    # "广州",
    # "深圳",
    # "成都",
    # "重庆",
    # "天津",
    # "武汉",
    # "西安",
    # "南京",
    # "杭州",
    "苏州",
    "无锡",
    "宁波",
    "青岛",
    "厦门",
    # "福州",
    # "泉州",
    "长沙",
    # "郑州",
    # "合肥",
    # "昆明",
    # "丽江",
    # "贵阳",
    # "桂林",
    # "三亚",
    # "海口",
    # "哈尔滨",
    # "乌鲁木齐",
]


@dataclass
class SightDetail:
    """单个景点详情数据（用于 CSV 输出）"""

    id: str
    city_id: str
    city: str
    ctrip_id: str
    name: str
    address: str
    intro: str
    cover_image_urls: str
    score: str
    heat_score: str
    ranking_text: str
    ticket_price: str
    comment_all: str
    comment_good: str
    comment_after_buy: str
    comment_bad: str
    snapshot_at: str


# 多进程抓详情：子进程 worker（需顶层定义以兼容 macOS spawn）
def _fetch_detail_worker(payload: dict) -> SightDetail:
    """子进程：独立启动一个 ChromeDriver，抓取单个详情页并返回结构化数据。"""
    spider = CtripSightSpider(
        city=payload["city"],
        delay=float(payload.get("delay", 1.0)),
        max_pages=1,
        headless=bool(payload.get("headless", True)),
        headers_file=str(payload.get("headers_file", "headers.txt")),
        driver_name=str(payload.get("driver_name", "chromedriver")),
        output_dir=str(payload.get("output_dir", "data")),
        disable_assets=bool(payload.get("disable_assets", True)),
    )
    spider.start()
    try:
        return spider.crawl_detail(payload["detail_url"], ticket_price=payload.get("ticket_price", ""))
    finally:
        spider.close()


class CtripSightSpider:
    # --------- DB：拉取待抓取详情页（sight_list_pages） ---------

    async def get_city_id_by_name(self, session: AsyncSession, city_name: str) -> Optional[str]:
        """从 cities 表按中文名获取 city_id（字符串）。"""
        try:
            res = await session.execute(
                text("SELECT city_id FROM cities WHERE city_name = :city_name LIMIT 1"),
                {"city_name": city_name},
            )
            row = res.first()
            return str(row[0]) if row and row[0] is not None else None
        except Exception:
            return None

    async def get_pending_detail_pages(self, session: AsyncSession, city_id: str) -> List[dict]:
        """从 sight_list_pages 拉取待抓取详情页（只取 status='pending'）。"""
        rows: List[dict] = []
        try:
            res = await session.execute(
                text(
                    """
                    SELECT id, ctrip_id, url, status,
                           COALESCE(ticket_price, '') AS ticket_price
                    FROM sight_list_pages
                    WHERE city_id = :city_id
                      AND status = 'pending'
                    ORDER BY id ASC
                    """
                ),
                {"city_id": city_id},
            )
            for r in res.fetchall():
                rows.append(
                    {
                        "id": r[0],
                        "ctrip_id": r[1],
                        "url": r[2],
                        "status": r[3],
                        "ticket_price": r[4] or "",
                    }
                )
        except Exception:
            return []
        return rows

    async def mark_list_page_completed(self, session: AsyncSession, page_id: int) -> None:
        """将 sight_list_pages.status 置为 completed。"""
        await session.execute(
            text("UPDATE sight_list_pages SET status='completed' WHERE id = :id"),
            {"id": page_id},
        )

    async def mark_list_page_completed_by_city_url(self, session: AsyncSession, city_id: str, url: str) -> None:
        """按 city_id + url 将 sight_list_pages.status 置为 completed。"""
        await session.execute(
            text(
                "UPDATE sight_list_pages SET status='completed' WHERE city_id = :city_id AND url = :url"
            ),
            {"city_id": city_id, "url": url},
        )

    async def mark_list_page_completed_by_city_ctripid(self, session: AsyncSession, city_id: str, ctrip_id: int) -> None:
        """按 city_id + ctrip_id 将 sight_list_pages.status 置为 completed。"""
        await session.execute(
            text(
                "UPDATE sight_list_pages SET status='completed' WHERE city_id = :city_id AND ctrip_id = :ctrip_id"
            ),
            {"city_id": city_id, "ctrip_id": ctrip_id},
        )

    async def mark_list_page_failed_by_city_ctripid(self, session: AsyncSession, city_id: str, ctrip_id: int) -> None:
        """按 city_id + ctrip_id 将 sight_list_pages.status 置为 failed（用于多次重试仍失败的页面）。"""
        await session.execute(
            text(
                "UPDATE sight_list_pages SET status='failed' WHERE city_id = :city_id AND ctrip_id = :ctrip_id"
            ),
            {"city_id": city_id, "ctrip_id": ctrip_id},
        )

    """携程城市景点爬虫：列表页 -> 详情页 -> CSV"""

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
        auto: bool = False,
    ):
        self.city = city
        self.delay = delay
        self.max_pages = max_pages
        self.headless = headless
        self.headers_file = headers_file
        self.driver_name = driver_name
        self.output_dir = output_dir
        self.disable_assets = disable_assets
        # auto 模式：100% 代理池 + Cookie 自动生成（不读取 headers.txt）
        self.auto = bool(auto)
        self._warmed_up = False

        if self.auto:
            # auto：不使用外部 headers.txt，UA 可留空（或后续在 start() 内设置默认 UA）
            self.headers = {}
            self.user_agent = ""
            self.cookie = ""
        else:
            self.headers = self._load_headers(headers_file)
            self.user_agent = self.headers.get("User-Agent", "")
            self.cookie = self.headers.get("Cookie", "")

        # proxy-pool 配置：用于稳定抓取（不使用 fake_useragent）
        # 约定 proxy_pool WebAPI：
        #   GET  {base}/get/     -> 返回一个代理（文本或 JSON）
        #   GET  {base}/delete/?proxy=ip:port  -> 删除不可用代理（可选）
        self.proxy_pool_base = os.environ.get("PROXY_POOL_BASE", "http://127.0.0.1:5010")
        self.proxy_pool_get_url = os.environ.get("PROXY_POOL_GET_URL", f"{self.proxy_pool_base}/get/")
        self.proxy_pool_delete_url = os.environ.get("PROXY_POOL_DELETE_URL", f"{self.proxy_pool_base}/delete/")
        self.current_proxy: str = ""  # 形如 ip:port

        self.city_code = self._resolve_city_code(city)
        self.list_url = f"https://you.ctrip.com/sight/{self.city_code}.html"

        self.driver: Optional[webdriver.Chrome] = None

    # --------- 组件：参数/文件 ---------

    def _resolve_city_code(self, city: str) -> str:
        """把中文城市名映射为携程城市 code（如 chengdu104）。

        - 如果 city 已经是类似 chengdu104 / beijing1 的形式，则直接返回。
        - 否则使用 CITY_CODE_MAP 映射。
        """
        if re.fullmatch(r"[a-z]+\d+", city.strip(), flags=re.I):
            return city.strip()
        if city.strip() in CITY_CODE_MAP:
            return CITY_CODE_MAP[city.strip()]
        # 兜底：直接拼接可能不正确，因此显式报错更安全
        raise ValueError(
            f"未知城市参数: {city}。请传入已支持的中文城市名（如'成都'/'北京'），"
            f"或直接传入 city_code（如 'chengdu104'/'beijing1'）。"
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

    # --------- 组件：Proxy Pool ---------

    def _parse_proxy_from_response(self, resp_text: str) -> str:
        """兼容 proxy-pool 返回的多种格式，统一解析为 ip:port。"""
        t = (resp_text or "").strip()
        if not t:
            return ""
        # 可能直接返回 ip:port
        if re.fullmatch(r"\d+\.\d+\.\d+\.\d+:\d+", t):
            return t
        # 可能返回 JSON，如 {"proxy": "ip:port"}
        with suppress(Exception):
            import json

            obj = json.loads(t)
            if isinstance(obj, dict):
                p = str(obj.get("proxy", "") or "").strip()
                if re.fullmatch(r"\d+\.\d+\.\d+\.\d+:\d+", p):
                    return p
        # 可能返回类似：{"https":"ip:port"} 或其它
        m = re.search(r"(\d+\.\d+\.\d+\.\d+:\d+)", t)
        return m.group(1) if m else ""

    def _get_proxy_from_pool(self) -> str:
        """从 proxy_pool 获取一个新代理（ip:port）。失败返回空字符串。"""
        try:
            r = requests.get(self.proxy_pool_get_url, timeout=10)
            if r.status_code != 200:
                return ""
            return self._parse_proxy_from_response(r.text)
        except Exception:
            return ""

    def _get_proxy_from_pool_required(self, *, max_tries: int = 20, sleep_sec: float = 2.0) -> str:
        """auto 模式：必须从代理池拿到代理；拿不到就等待重试。"""
        for i in range(1, max_tries + 1):
            p = self._get_proxy_from_pool()
            if p:
                return p
            print(f"[PROXY] empty from pool (try={i}/{max_tries}) -> sleep {sleep_sec}s")
            time.sleep(sleep_sec)
        return ""

    def _ensure_proxy_for_auto(self) -> None:
        """auto 模式：保证 current_proxy 非空，否则阻塞等待并取一个。"""
        if not self.auto:
            return
        if getattr(self, "current_proxy", ""):
            return
        p = self._get_proxy_from_pool_required()
        if not p:
            raise RuntimeError("[PROXY] auto mode requires proxy, but pool is empty")
        self.current_proxy = p
        print(f"[PROXY] using -> {self.current_proxy}")

    def _delete_proxy_from_pool(self, proxy: str) -> None:
        """可选：将不可用代理从池中删除。"""
        p = (proxy or "").strip()
        if not p:
            return
        try:
            requests.get(self.proxy_pool_delete_url, params={"proxy": p}, timeout=10)
        except Exception:
            return

    def _apply_new_proxy(self) -> None:
        """获取新代理并重启 driver 以生效（Chrome 代理通常需在启动参数设置）。

        - auto 模式：必须拿到代理；拿不到就等待重试，禁止回退到 DIRECT。
        - 非 auto：拿不到则允许回退到直连。
        """
        if self.auto:
            new_proxy = self._get_proxy_from_pool_required()
            if not new_proxy:
                raise RuntimeError("[PROXY] auto mode requires proxy, but pool is empty")
        else:
            new_proxy = self._get_proxy_from_pool()
            if not new_proxy:
                # 没拿到代理就不切换，继续使用当前网络
                self.current_proxy = ""
                return

        # 切换代理需要重启浏览器
        self.current_proxy = new_proxy
        print(f"[PROXY] switch -> {self.current_proxy}")
        try:
            self.close()
        except Exception:
            pass
        self.start()

    # --------- 组件：Driver ---------

    def start(self) -> None:
        """启动浏览器驱动"""
        if self.driver:
            return
        current_dir = os.path.dirname(os.path.abspath(__file__))

        # auto 模式：必须先拿到代理，再启动浏览器（禁用 DIRECT）
        self._ensure_proxy_for_auto()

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
            options.add_argument(f"user-agent={self.user_agent}")

        # 代理：通过 proxy_pool 获取并动态切换（通过重启 driver 生效）
        if getattr(self, "current_proxy", ""):
            options.add_argument(f"--proxy-server=http://{self.current_proxy}")

        # 尽量保持可见浏览器（你要求项目完成前能正常弹出）
        self.driver = webdriver.Chrome(service=service, options=options)
        self.driver.set_page_load_timeout(45)

        # auto 模式：不手动注入 cookie，改为 warmup 访问一次主页让站点自动下发 cookie
        if self.auto and not self._warmed_up:
            try:
                self._warmed_up = True
                self.driver.set_page_load_timeout(30)
                self.driver.get("https://you.ctrip.com/")
                self._sleep(1.2)
            except Exception:
                # warmup 失败不直接中断，后续访问详情页时仍可能拿到 cookie
                pass

    def close(self) -> None:
        if self.driver:
            try:
                self.driver.quit()
            except Exception:
                pass
        self.driver = None

    def _restart_driver(self) -> None:
        """当 ChromeDriver/浏览器进程异常退出（Connection refused）时，重启 driver。"""
        try:
            self.close()
        except Exception:
            pass
        # 重启时沿用当前代理/UA/cookie 等配置
        self.start()

    # --------- 组件：页面基础操作 ---------

    def _open(self, url: str) -> None:
        assert self.driver is not None
        try:
            self.driver.get(url)
        except WebDriverException as e:
            # 常见可恢复错误：driver 断连、连接重置、代理隧道失败
            msg = str(e)
            recoverable = (
                "Connection refused" in msg
                or "Max retries exceeded" in msg
                or "ERR_CONNECTION_RESET" in msg
                or "ERR_TUNNEL_CONNECTION_FAILED" in msg
                or "ERR_PROXY_CONNECTION_FAILED" in msg
            )
            if recoverable:
                print(f"[DRIVER] net error, restarting driver... url={url} err={msg.splitlines()[0]}")
                # 代理相关错误：
                # - auto 模式：必须删掉当前代理，切换新代理并重启（禁止 DIRECT）
                # - 非 auto：删代理后允许回落直连
                if ("ERR_TUNNEL_CONNECTION_FAILED" in msg or "ERR_PROXY_CONNECTION_FAILED" in msg):
                    if getattr(self, "current_proxy", ""):
                        self._delete_proxy_from_pool(self.current_proxy)
                    if self.auto:
                        # 强制切换新代理并重启 driver
                        self.current_proxy = ""
                        self._apply_new_proxy()
                        # _apply_new_proxy 内已 start()
                        assert self.driver is not None
                        self.driver.get(url)
                        # auto 模式不做 cookie 注入
                        return
                    else:
                        self.current_proxy = ""

                self._restart_driver()
                assert self.driver is not None
                self.driver.get(url)
            else:
                raise

        # cookie 注入：仅非 auto 模式使用 headers.txt 的 Cookie
        if (not self.auto) and self.cookie:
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
        try:
            return WebDriverWait(self.driver, timeout).until(
                EC.presence_of_element_located((by, value))
            )
        except WebDriverException as e:
            msg = str(e)
            if "Connection refused" in msg or "Max retries exceeded" in msg:
                print("[DRIVER] connection lost during wait(), restarting driver...")
                self._restart_driver()
                assert self.driver is not None
                return WebDriverWait(self.driver, timeout).until(
                    EC.presence_of_element_located((by, value))
                )
            raise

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
                    try:
                        # 尽量拿到包含整条卡片内容的容器（优先 li，其次更上层 div）
                        try:
                            container = card.find_element(By.XPATH, "ancestor::li[1]")
                        except Exception:
                            container = card.find_element(By.XPATH, "ancestor::div[2]")

                        price_el = container.find_element(
                            By.XPATH,
                            ".//div[contains(@class,'priceView_real-price-view')]"
                            "//span[contains(@class,'priceView_real-price-text')]",
                        )
                        price_text = (price_el.text or "").strip()
                    except Exception:
                        # 兜底：在卡片容器内搜索包含 '¥' 或 '免费' 的文本
                        try:
                            price_any = container.find_element(
                                By.XPATH,
                                ".//*[contains(text(),'¥') or contains(text(),'免费')]",
                            )
                            price_text = (price_any.text or "").strip()
                        except Exception:
                            price_text = ""

                    all_links.append({"ctrip_id": ctrip_id, "detail_url": href, "ticket_price": price_text})
                    page_new += 1
                except Exception:
                    continue

            print(f"[LIST] 第 {page_idx} 页抓到 {len(card_titles)} 个标题块，本页新增 {page_new} 条，累计 {len(all_links)} 条详情链接")

            # 翻页：点击 next
            if page_idx < self.max_pages:
                if not self._goto_next_page():
                    print("[LIST] 未找到下一页按钮或不可点击，停止翻页")
                    break

            self._sleep(self.delay)

        return all_links

    def _goto_next_page(self) -> bool:
        """点击下一页按钮。成功返回 True，否则 False。"""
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
            return False

        btn = candidates[0]
        try:
            self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", btn)
            self._sleep(0.8)
            btn.click()
            # 等待页面变化（轻量：等待顶部元素刷新）
            self._sleep(1.2)
            return True
        except Exception:
            return False

    # --------- 详情页：抽取字段 ---------

    def crawl_detail(
        self,
        detail_url: str,
        ticket_price: str = "",
        *,
        city_name: Optional[str] = None,
        city_id: Optional[str] = None,
    ) -> SightDetail:
        """进入详情页抽取字段。"""
        assert self.driver is not None

        self._open(detail_url)
        self._sleep(self.delay)

        # 等待关键 DOM 出现（否则直接抓会得到空字符串）
        with suppress(Exception):
            self._wait(By.XPATH, "//div[contains(@class,'titleView')]//h1", timeout=15)

        # 轻微下滑，确保基础信息区域（地址等）被渲染
        with suppress(Exception):
            self.driver.execute_script("window.scrollTo(0, 600);")
            self._sleep(0.6)

        # ctrip_id：从 /xxxxx.html 中提取
        ctrip_id = ""
        m = re.search(r"/(\d+)\.html", detail_url)
        if m:
            ctrip_id = m.group(1)

        # 标题：按结构拿 titleView -> title -> h1（严格匹配 title，避免 contains 误命中其他模块）
        name = ""
        try:
            h1 = self.driver.find_element(
                By.XPATH,
                "//div[contains(@class,'titleView')]/div[normalize-space(@class)='title']/h1",
            )
            # 用 textContent 更稳（h1 内可能夹杂注释/渲染碎片）
            name = (h1.get_attribute("textContent") or "").strip()
        except Exception:
            # 兜底：只要在 titleView 下找到 h1 就行
            name = self._safe_text(By.XPATH, "//div[contains(@class,'titleView')]//h1")

        # 地址：按结构 baseInfoItem -> baseInfoTitle(地址) -> 相邻 baseInfoText
        address = ""
        try:
            addr_el = self.driver.find_element(
                By.XPATH,
                "//div[contains(@class,'baseInfoItem')][p[contains(@class,'baseInfoTitle') and normalize-space()='地址']]"
                "/p[contains(@class,'baseInfoText')][1]",
            )
            address = (addr_el.get_attribute('textContent') or addr_el.text or "").strip()
        except Exception:
            address = ""

        # 介绍：定位 moduleTitle=介绍，然后取同模块下 LimitHeightText 内正文 div 的所有文本（包含嵌套 span）
        intro = ""
        try:
            intro_el = self.driver.find_element(
                By.XPATH,
                "//div[contains(@class,'moduleTitle') and normalize-space()='介绍']"
                "/following-sibling::div[contains(@class,'moduleContent')][1]"
                "//div[contains(@class,'LimitHeightText')]/div[1]",
            )
            intro = (intro_el.text or "").strip()
        except Exception:
            intro = ""

        # 封面图：swiper-slide 的 style 里 background-image: url("...")，提取多张并用 '|' 拼接
        cover_image_urls = ""
        try:
            slides = self.driver.find_elements(By.XPATH, "//div[contains(@class,'swiper-slide') and contains(@class,'swiperItem')]")
            urls = []
            for s in slides:
                style = (s.get_attribute("style") or "").strip()
                if not style:
                    continue
                m = re.search(r'background-image\s*:\s*url\([\"\']?(.*?)[\"\']?\)', style)
                if m:
                    u = m.group(1).strip()
                    if u and u not in urls:
                        urls.append(u)
            cover_image_urls = "|".join(urls)
        except Exception:
            cover_image_urls = ""

        # 评分：你给的 averageScore
        score = self._safe_text(By.XPATH, "//*[@id='commentModule']//span[contains(@class,'averageScore')]")

        # 点评结构 hotTags（全部/好评/消费后评价/差评）拼成一个文本
        comment_count_text = self._safe_join_texts(
            By.XPATH,
            "//*[@id='commentModule']//div[contains(@class,'hotTags')]//span[contains(@class,'hotTag')]",
            sep=" ",
        )
        cc = self._parse_comment_counts(comment_count_text)

        # 热度：按结构 heatView -> heatScoreView -> heatScoreText
        heat_score = ""
        try:
            heat_el = self.driver.find_element(
                By.XPATH,
                "//div[contains(@class,'heatView')]/div[contains(@class,'heatScoreView')]/div[contains(@class,'heatScoreText')]",
            )
            heat_score = (heat_el.get_attribute("textContent") or heat_el.text or "").strip()
        except Exception:
            heat_score = ""

        # 榜单/排名：按结构 rankView -> rank -> rankText
        ranking_text = ""
        try:
            rank_el = self.driver.find_element(
                By.XPATH,
                "//div[contains(@class,'rankView')]/div[contains(@class,'rank')]/p[contains(@class,'rankText')]",
            )
            ranking_text = (rank_el.get_attribute("textContent") or rank_el.text or "").strip()
        except Exception:
            ranking_text = self._safe_text(By.XPATH, "//div[contains(@class,'rankView')]//p[contains(@class,'rankText')]")

        ticket_price = (ticket_price or "").strip().replace("起", "").strip()

        snapshot_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        record_id = ctrip_id
        # DB 模式下：以传入的 cities.city_id / cities.city_name 为准
        city_id_val = (city_id or "").strip() or self.city_code
        city_name_val = (city_name or "").strip() or self.city

        return SightDetail(
            id=record_id,
            city_id=city_id_val,
            city=city_name_val,
            ctrip_id=ctrip_id,
            name=name,
            address=address,
            intro=intro,
            cover_image_urls=cover_image_urls,
            score=score,
            heat_score=heat_score,
            ranking_text=ranking_text,
            ticket_price=ticket_price,
            comment_all=cc["comment_all"],
            comment_good=cc["comment_good"],
            comment_after_buy=cc["comment_after_buy"],
            comment_bad=cc["comment_bad"],
            snapshot_at=snapshot_at,
        )

    def _safe_text(self, by: By, value: str) -> str:
        assert self.driver is not None
        try:
            el = self.driver.find_element(by, value)
            txt = (el.text or "").strip()
            return txt
        except Exception:
            return ""

    def _safe_join_texts(self, by: By, value: str, sep: str = " ") -> str:
        assert self.driver is not None
        try:
            els = self.driver.find_elements(by, value)
            texts = []
            for el in els:
                t = (el.text or "").strip()
                if t:
                    texts.append(t)
            return sep.join(texts)
        except Exception:
            return ""

    def _parse_comment_counts(self, comment_count_text: str) -> dict:
        """把 '全部(6227) 好评(3554) 消费后评价(3616) 差评(72)' 解析为四个数字字符串。

        返回: {"comment_all": "6227", "comment_good": "3554", "comment_after_buy": "3616", "comment_bad": "72"}
        若解析失败或输入为空，则四项均返回空字符串。
        """
        res = {"comment_all": "", "comment_good": "", "comment_after_buy": "", "comment_bad": ""}
        if not comment_count_text:
            return res
        try:
            m_all = re.search(r"全部\((\d+)\)", comment_count_text)
            m_good = re.search(r"好评\((\d+)\)", comment_count_text)
            m_after = re.search(r"消费后评价\((\d+)\)", comment_count_text)
            m_bad = re.search(r"差评\((\d+)\)", comment_count_text)
            res["comment_all"] = m_all.group(1) if m_all else ""
            res["comment_good"] = m_good.group(1) if m_good else ""
            res["comment_after_buy"] = m_after.group(1) if m_after else ""
            res["comment_bad"] = m_bad.group(1) if m_bad else ""
        except Exception:
            return {"comment_all": "", "comment_good": "", "comment_after_buy": "", "comment_bad": ""}
        return res

    # --------- 入库：MySQL（Async SQLAlchemy） ---------

    @staticmethod
    def _to_float(val: str) -> float:
        try:
            v = (val or "").strip()
            if not v:
                return 0.0
            return float(v)
        except Exception:
            return 0.0

    @staticmethod
    def _to_int(val: str) -> int:
        try:
            v = (val or "").strip()
            if not v:
                return 0
            return int(v)
        except Exception:
            return 0


    async def upsert_sights_to_mysql(
        self,
        items: List[SightDetail],
        batch_size: int = 200,
        session: Optional[AsyncSession] = None,
        dispose_engine: bool = True,
    ) -> int:
        """将爬取到的景点数据写入 MySQL（复用后端 async DB）。

        规则：
        - 以 ctrip_id 为业务主键（模型中为 unique/index）。
        - 已存在则更新主要字段；不存在则插入。
        - city_fk 直接使用 city_id（你城市表的 city_id）。
        - 评论数相关字段同步为 comment_count_all、comment_count_good、comment_count_after_buy、comment_count_bad。
        - 封面图字段 cover_image_urls 存储所有图片的 '|' 连接字符串。
        - 价格映射自 ticket_price，description 映射自 intro。
        - snapshot_at 映射自 it.snapshot_at。
        """
        if not items:
            return 0

        # 延迟导入，避免未安装依赖时影响仅 CSV 模式
        from sqlalchemy import select

        processed = 0
        agen = None
        owns_session = session is None
        if owns_session:
            agen = get_session()
            session = await agen.__anext__()

        assert session is not None

        try:
            # 分批提交，避免一次性事务过大
            for start in range(0, len(items), batch_size):
                batch = items[start : start + batch_size]
                for it in batch:
                    ctrip_id_int = self._to_int(it.ctrip_id)
                    if not ctrip_id_int:
                        continue

                    score_f = self._to_float(it.score)
                    heat_f = self._to_float(it.heat_score)
                    cc_all = self._to_int(it.comment_all)
                    cc_good = self._to_int(it.comment_good)
                    cc_after = self._to_int(it.comment_after_buy)
                    cc_bad = self._to_int(it.comment_bad)

                    # 查询是否存在
                    existing = None
                    try:
                        res = await session.execute(select(Sight).where(Sight.ctrip_id == ctrip_id_int))
                        existing = res.scalar_one_or_none()
                    except Exception:
                        existing = None

                    if existing is None:
                        obj = Sight(
                            ctrip_id=ctrip_id_int,
                            name=(it.name or "").strip() or f"ctrip_{ctrip_id_int}",
                            address=(it.address or "").strip() or None,
                            city=(it.city or "").strip() or None,
                            city_id=(it.city_id or "").strip(),
                            city_fk=(it.city_id or "").strip(),
                            score=score_f,
                            comment_count_all=cc_all,
                            comment_count_good=cc_good,
                            comment_count_after_buy=cc_after,
                            comment_count_bad=cc_bad,
                            ranking_text=(it.ranking_text or "").strip() or None,
                            price=(it.ticket_price or "").strip() or None,
                            open_time=None,
                            description=(it.intro or "").strip() or None,
                            cover_image_urls=(it.cover_image_urls or "").strip() or None,
                            snapshot_at=datetime.strptime(it.snapshot_at, "%Y-%m-%d %H:%M:%S")
                            if (it.snapshot_at or "").strip()
                            else datetime.now(),
                        )
                        # 兼容：模型尚未添加 heat_score 字段时不报错
                        if hasattr(obj, "heat_score"):
                            setattr(obj, "heat_score", heat_f)
                        session.add(obj)
                    else:
                        # 更新（只更新你当前能稳定抓到的字段）
                        existing.name = (it.name or existing.name or "").strip() or existing.name
                        existing.address = (it.address or "").strip() or existing.address
                        existing.city = (it.city or "").strip() or existing.city
                        existing.city_id = (it.city_id or existing.city_id or "").strip() or existing.city_id
                        existing.city_fk = (it.city_id or existing.city_fk or "").strip() or existing.city_fk
                        existing.score = score_f
                        if hasattr(existing, "heat_score"):
                            setattr(existing, "heat_score", heat_f)
                        existing.comment_count_all = cc_all
                        existing.comment_count_good = cc_good
                        existing.comment_count_after_buy = cc_after
                        existing.comment_count_bad = cc_bad
                        existing.ranking_text = (it.ranking_text or "").strip() or existing.ranking_text
                        existing.price = (it.ticket_price or "").strip() or existing.price
                        existing.description = (it.intro or "").strip() or existing.description
                        existing.cover_image_urls = (it.cover_image_urls or "").strip() or existing.cover_image_urls
                        # snapshot_at 用本次采集时间覆盖
                        with suppress(Exception):
                            existing.snapshot_at = (
                                datetime.strptime(it.snapshot_at, "%Y-%m-%d %H:%M:%S")
                                if (it.snapshot_at or "").strip()
                                else datetime.now()
                            )

                    processed += 1

                await session.commit()

        except Exception:
            with suppress(Exception):
                await session.rollback()
            raise
        finally:
            if owns_session and agen is not None:
                with suppress(Exception):
                    await agen.aclose()
            if dispose_engine and owns_session:
                with suppress(Exception):
                    await async_engine.dispose()

        return processed


    async def run_from_db(self, city_names: List[str]) -> int:
        """从 DB 的 sight_list_pages 拉取待抓取详情页，抓完写入 sights，并将页面状态置 completed。"""
        if not city_names:
            return 0

        self.start()
        assert self.driver is not None

        agen = get_session()
        session = await agen.__anext__()

        processed_pages = 0
        to_mysql = bool(getattr(self, "_to_mysql", False))
        preview_items: List[SightDetail] = []
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        try:
            for city_name in city_names:
                city_id = await self.get_city_id_by_name(session, city_name)
                if not city_id:
                    print(f"[DB] 未在 cities 表找到 city_id: city={city_name}")
                    continue

                pages = await self.get_pending_detail_pages(session, city_id)
                print(f"[DB] city={city_name} city_id={city_id} pending_pages={len(pages)}")

                for p in pages:
                    page_id = int(p.get("id"))
                    url = (p.get("url") or "").strip()
                    ctrip_id_db = p.get("ctrip_id")
                    ticket_price_db = (p.get("ticket_price") or "").strip()
                    if not url:
                        continue

                    print(f"[DB][DETAIL] page_id={page_id} ctrip_id={ctrip_id_db} url={url}")
                    if self.auto:
                        # auto：保证从一开始就用代理（禁止 DIRECT）
                        self._ensure_proxy_for_auto()
                    try:
                        def _is_suspicious_name(n: str) -> bool:
                            nn = (n or "").strip()
                            return (not nn) or nn.startswith("ctrip_")

                        # 最多尝试 3 次：每次若疑似被反爬/页面异常（name 为空或 ctrip_ 前缀），就切换代理并重试
                        detail = None
                        for attempt in range(1, 4):
                            if attempt > 1:
                                # 切换新代理并稍作等待
                                self._apply_new_proxy()
                                self._sleep(2.0)
                            elif self.auto:
                                # 第一次也强制确保代理不为空
                                self._ensure_proxy_for_auto()

                            try:
                                d = self.crawl_detail(
                                    url,
                                    ticket_price=ticket_price_db,
                                    city_name=city_name,  # sights.city 用中文城市名
                                    city_id=city_id,      # sights.city_id / city_fk 用 cities.city_id
                                )
                            except WebDriverException as e:
                                msg = str(e)
                                if (
                                    "ERR_CONNECTION_RESET" in msg
                                    or "ERR_TUNNEL_CONNECTION_FAILED" in msg
                                    or "ERR_PROXY_CONNECTION_FAILED" in msg
                                    or "Connection refused" in msg
                                    or "Max retries exceeded" in msg
                                ):
                                    print(
                                        f"[DB][DETAIL][NETERR] attempt={attempt}/3 proxy={getattr(self, 'current_proxy', '') or 'DIRECT'} "
                                        f"err={msg.splitlines()[0]} -> rotate proxy and retry: {url}"
                                    )
                                    # 若当前代理导致隧道失败/代理连接失败，则删除它
                                    if ("ERR_TUNNEL_CONNECTION_FAILED" in msg or "ERR_PROXY_CONNECTION_FAILED" in msg) and getattr(self, "current_proxy", ""):
                                        self._delete_proxy_from_pool(self.current_proxy)
                                    # 下一次尝试会 _apply_new_proxy()，这里先小睡
                                    self._sleep(2.5)
                                    continue
                                raise

                            # 若 DB 提供了 ctrip_id，则以 DB 为准兜底
                            if ctrip_id_db is not None and str(ctrip_id_db).strip():
                                with suppress(Exception):
                                    d.ctrip_id = str(int(ctrip_id_db))

                            # 统一 name 的兜底格式（便于识别反爬）
                            if not (d.name or "").strip():
                                d.name = f"ctrip_{(d.ctrip_id or '').strip()}".strip()

                            if _is_suspicious_name(d.name):
                                print(
                                    f"[DB][DETAIL][SUSPECT] attempt={attempt}/3 proxy={getattr(self, 'current_proxy', '') or 'DIRECT'} "
                                    f"name='{d.name}' -> rotate proxy and retry: {url}"
                                )
                                # 若代理导致明显异常，可选择删除该代理
                                if getattr(self, "current_proxy", ""):
                                    self._delete_proxy_from_pool(self.current_proxy)
                                # 小睡一下再继续下一次
                                self._sleep(3.0)
                                continue

                            detail = d
                            break

                        # 3 次仍失败：标记 failed（不入库），并将该行状态置 failed
                        if detail is None:
                            if ctrip_id_db is not None:
                                print(f"[DB][DETAIL][FAILED] mark failed: page_id={page_id} city_id={city_id} ctrip_id={ctrip_id_db} url={url}")
                                await self.mark_list_page_failed_by_city_ctripid(session, city_id, int(ctrip_id_db))
                                await session.commit()
                            else:
                                print(f"[DB][DETAIL][FAILED] missing ctrip_id in DB, keep pending: page_id={page_id} city_id={city_id} url={url}")
                            continue

                        # unwrap
                        detail = detail

                        if to_mysql:
                            # upsert sight
                            await self.upsert_sights_to_mysql([detail], batch_size=1, session=session, dispose_engine=False)

                            # mark completed by (city_id, ctrip_id)
                            if ctrip_id_db is not None:
                                await self.mark_list_page_completed_by_city_ctripid(session, city_id, int(ctrip_id_db))
                            else:
                                # 兜底：仍可按 url 更新
                                await self.mark_list_page_completed_by_city_url(session, city_id, url)
                            await session.commit()
                        else:
                            # 预览模式：不入库、不更新状态，只记录并打印关键字段
                            preview_items.append(detail)
                            print(
                                f"[PREVIEW] city={detail.city} city_id={detail.city_id} "
                                f"ctrip_id={detail.ctrip_id} name={detail.name} "
                                f"score={detail.score} heat={detail.heat_score} "
                                f"addr={'Y' if detail.address else 'N'} intro={'Y' if detail.intro else 'N'}"
                            )

                        processed_pages += 1
                    except Exception as e:
                        with suppress(Exception):
                            await session.rollback()
                        print(f"[DB][DETAIL] 失败 page_id={page_id} err={e}")
                        continue

            if not to_mysql and preview_items:
                # 写一个预览 CSV，方便你核对字段
                out_name = f"db_preview_sights_{ts}.csv"
                out_path = self.save_csv(preview_items, out_name)
                print(f"[PREVIEW] CSV 已保存: {out_path}")

        finally:
            with suppress(Exception):
                await agen.aclose()
            with suppress(Exception):
                await async_engine.dispose()
            self.close()

        return processed_pages

    # --------- 输出：CSV ---------

    def save_csv(self, items: List[SightDetail], filename: str) -> str:
        os.makedirs(self.output_dir, exist_ok=True)
        path = os.path.join(self.output_dir, filename)
        fieldnames = [
            "id",
            "city_id",
            "city",
            "ctrip_id",
            "name",
            "address",
            "intro",
            "cover_image_urls",
            "score",
            "heat_score",
            "ranking_text",
            "ticket_price",
            "comment_all",
            "comment_good",
            "comment_after_buy",
            "comment_bad",
            "snapshot_at",
        ]
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            for it in items:
                writer.writerow(
                    {
                        "id": it.id,
                        "city_id": it.city_id,
                        "city": it.city,
                        "ctrip_id": it.ctrip_id,
                        "name": it.name,
                        "address": it.address,
                        "intro": it.intro,
                        "cover_image_urls": it.cover_image_urls,
                        "score": it.score,
                        "heat_score": it.heat_score,
                        "ranking_text": it.ranking_text,
                        "ticket_price": it.ticket_price,
                        "comment_all": it.comment_all,
                        "comment_good": it.comment_good,
                        "comment_after_buy": it.comment_after_buy,
                        "comment_bad": it.comment_bad,
                        "snapshot_at": it.snapshot_at,
                    }
                )
        return path

    # --------- 运行入口 ---------

    def run(self) -> str:
        """整体流程：启动 -> 列表 -> 详情 -> CSV

        说明：
        - 默认只落地 CSV。
        - 若在 main() 中开启 --to-mysql，则会在抓取过程中按批次（默认每 20 条）写入数据库，
          避免中途断开导致需要全部重爬。
        """
        self.start()
        assert self.driver is not None

        # main() 会在实例上动态挂载这两个属性（保持 run() 签名不变，避免改动太多调用方）
        to_mysql = bool(getattr(self, "_to_mysql", False))
        commit_every = int(getattr(self, "_commit_every", 20) or 20)
        commit_every = max(1, commit_every)
        workers = max(1, int(getattr(self, "_workers", 3) or 3))
        disable_assets = bool(getattr(self, "disable_assets", True))

        # CSV：改为流式写入，避免几十万数据占用过多内存
        os.makedirs(self.output_dir, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        out_name = f"{self.city_code}_sights_{ts}.csv"
        out_path = os.path.join(self.output_dir, out_name)
        fieldnames = [
            "id",
            "city_id",
            "city",
            "ctrip_id",
            "name",
            "address",
            "intro",
            "cover_image_urls",
            "score",
            "heat_score",
            "ranking_text",
            "ticket_price",
            "comment_all",
            "comment_good",
            "comment_after_buy",
            "comment_bad",
            "snapshot_at",
        ]

        # MySQL：为了避免每批次都创建/关闭 event loop（大量数据会很慢），这里手动创建一个 loop
        loop = None
        if to_mysql:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)

        buffer: List[SightDetail] = []
        processed_total = 0

        try:
            print(f"[START] city={self.city} city_code={self.city_code}")
            print(f"[START] list_url={self.list_url}")

            rows = self.crawl_list_page_links()
            print(f"[START] 详情链接总数: {len(rows)}")

            with open(out_path, "w", newline="", encoding="utf-8-sig") as f:
                writer = csv.DictWriter(f, fieldnames=fieldnames)
                writer.writeheader()

                # 多进程抓详情：每个子进程自建 driver，主进程负责写 CSV + 批量入库
                # 注意：结果返回顺序不保证与 rows 一致
                with concurrent.futures.ProcessPoolExecutor(max_workers=workers, mp_context=mp.get_context("spawn")) as ex:
                    future_map: Dict[concurrent.futures.Future, dict] = {}
                    for row in rows:
                        url = row.get("detail_url", "")
                        if not url:
                            continue
                        payload = {
                            "city": self.city,
                            "delay": self.delay,
                            "headless": True,
                            "headers_file": self.headers_file,
                            "driver_name": self.driver_name,
                            "output_dir": self.output_dir,
                            "disable_assets": disable_assets,
                            "detail_url": url,
                            "ticket_price": row.get("ticket_price", ""),
                        }
                        fut = ex.submit(_fetch_detail_worker, payload)
                        future_map[fut] = row

                    done_idx = 0
                    total = len(future_map)
                    for fut in concurrent.futures.as_completed(future_map):
                        done_idx += 1
                        row = future_map[fut]
                        url = row.get("detail_url", "")
                        print(f"[DETAIL] ({done_idx}/{total}) {url}")
                        try:
                            detail = fut.result()
                        except Exception as e:
                            print(f"[DETAIL] 失败: {url} err={e}")
                            continue

                        buffer.append(detail)
                        writer.writerow(
                            {
                                "id": detail.id,
                                "city_id": detail.city_id,
                                "city": detail.city,
                                "ctrip_id": detail.ctrip_id,
                                "name": detail.name,
                                "address": detail.address,
                                "intro": detail.intro,
                                "cover_image_urls": detail.cover_image_urls,
                                "score": detail.score,
                                "heat_score": detail.heat_score,
                                "ranking_text": detail.ranking_text,
                                "ticket_price": detail.ticket_price,
                                "comment_all": detail.comment_all,
                                "comment_good": detail.comment_good,
                                "comment_after_buy": detail.comment_after_buy,
                                "comment_bad": detail.comment_bad,
                                "snapshot_at": detail.snapshot_at,
                            }
                        )

                        print(
                            f"        id={detail.ctrip_id} score={detail.score} heat={detail.heat_score} "
                            f"price={detail.ticket_price} addr={'Y' if detail.address else 'N'} "
                            f"intro={'Y' if detail.intro else 'N'} cover={'Y' if detail.cover_image_urls else 'N'} "
                            f"comments_all={detail.comment_all}"
                        )

                        # 按批次写库：默认每 20 条提交一次
                        if to_mysql and loop is not None and len(buffer) >= commit_every:
                            try:
                                processed = loop.run_until_complete(
                                    self.upsert_sights_to_mysql(buffer, batch_size=commit_every, dispose_engine=False)
                                )
                                processed_total += processed
                                print(f"✅ MySQL 批次写入完成：本批 {processed} 条，累计 {processed_total} 条")
                            except Exception as e:
                                print(f"⚠️ MySQL 批次写入失败：{e}")
                            finally:
                                buffer.clear()

                # 收尾：把剩余未提交的写入数据库
                if to_mysql and loop is not None and buffer:
                    try:
                        processed = loop.run_until_complete(
                            self.upsert_sights_to_mysql(buffer, batch_size=len(buffer), dispose_engine=False)
                        )
                        processed_total += processed
                        print(f"✅ MySQL 最后一批写入完成：本批 {processed} 条，累计 {processed_total} 条")
                    except Exception as e:
                        print(f"⚠️ MySQL 最后一批写入失败：{e}")
                    finally:
                        buffer.clear()

            print(f"[DONE] CSV 已保存: {out_path}")
            return out_path

        finally:
            # 释放浏览器
            self.close()

            # 释放 DB 连接池并关闭 loop（避免 RuntimeError: Event loop is closed）
            if loop is not None:
                with suppress(Exception):
                    loop.run_until_complete(async_engine.dispose())
                with suppress(Exception):
                    loop.close()


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Ctrip 城市景点爬虫（列表+详情 -> CSV）")
    p.add_argument("--city", required=False, default="", help="城市中文名（如 成都/北京）或 city_code（如 chengdu104/beijing1）；DB 模式可不填")
    p.add_argument("--pages", type=int, default=2, help="抓取页数（默认 2）")
    p.add_argument("--delay", type=float, default=1.0, help="基础延迟秒数（默认 3.0）")
    p.add_argument("--headless", action="store_true", help="无头模式（默认开启多进程时建议开启）")
    p.add_argument("--workers", type=int, default=3, help="详情页抓取并发进程数（默认 3，macOS 建议 2~4）")
    p.add_argument("--disable-assets", action="store_true", help="禁用图片/字体加载以提速（默认开启建议开启）")
    p.add_argument("--headers", default="headers.txt", help="headers.txt 文件名（默认 headers.txt）")
    p.add_argument("--driver", default="chromedriver", help="chromedriver 文件名（默认 chromedriver）")
    p.add_argument("--out", default="data", help="输出目录（默认 data）")
    p.add_argument("--to-mysql", action="store_true", help="将抓取结果写入 MySQL（复用后端 async DB）")
    p.add_argument("--commit-every", type=int, default=20, help="每 N 条提交一次数据库事务（默认 20，建议用于大规模数据）")
    # 新增：DB 拉取模式
    p.add_argument("--from-db", action="store_true", help="从 DB 读取 sight_list_pages(url) 作为详情页链接进行抓取")
    p.add_argument("--cities", default="", help="城市列表（逗号分隔），例如 武汉,成都；为空则用脚本内默认列表")
    # 单 URL 预览
    p.add_argument("--url", default="", help="指定单个详情页 URL（用于快速预览抓取字段并输出 CSV）")
    p.add_argument("--city-name", default="", help="配合 --url：写入/预览用的城市中文名（可选）")
    p.add_argument("--city-id", default="", help="配合 --url：写入/预览用的 city_id（可选）")
    p.add_argument(
        "--auto",
        action="store_true",
        help="auto 模式：100% 使用代理池 + Cookie 自动生成（不读取 headers.txt；禁止 DIRECT 回退）",
    )
    return p


def main():
    args = build_arg_parser().parse_args()
    # DB 模式不依赖 list_url/city_code，但类初始化仍需要一个可解析的 city。
    # 这里用一个已在 CITY_CODE_MAP 中存在的默认值作为占位。
    init_city = (args.city or "").strip() or "成都"

    spider = CtripSightSpider(
        city=init_city,
        delay=args.delay,
        max_pages=args.pages,
        headless=True,
        headers_file=args.headers,
        driver_name=args.driver,
        output_dir=args.out,
        disable_assets=bool(getattr(args, "disable_assets", True)),
        auto=bool(getattr(args, "auto", False)),
    )
    spider._to_mysql = bool(getattr(args, "to_mysql", False))
    spider._commit_every = int(getattr(args, "commit_every", 20) or 20)
    spider._workers = max(1, int(getattr(args, "workers", 3) or 3))

    # 单 URL 预览：不依赖列表/DB，快速验证 XPath 是否正确
    if (getattr(args, "url", "") or "").strip():
        u = (args.url or "").strip()
        spider.start()
        try:
            d = spider.crawl_detail(
                u,
                ticket_price="",
                city_name=(args.city_name or "").strip() or None,
                city_id=(args.city_id or "").strip() or None,
            )
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            out_name = f"url_preview_{d.ctrip_id or 'unknown'}_{ts}.csv"
            out_path = spider.save_csv([d], out_name)
            print(
                f"[URL_PREVIEW] CSV={out_path}\n"
                f"  name={d.name}\n  heat={d.heat_score}\n  score={d.score}\n  address={d.address}\n  city={d.city} city_id={d.city_id}\n  url={u}"
            )
        finally:
            spider.close()
        return

    # DB 拉取模式：
    # - 显式 --from-db
    # - 或者用户未提供 --city（避免默认误跑列表页）
    if bool(getattr(args, "from_db", False)) or not (args.city or "").strip():
        if (args.cities or "").strip():
            city_list = [c.strip() for c in (args.cities or "").split(",") if c.strip()]
        else:
            city_list = DEFAULT_CITIES

        processed = asyncio.run(spider.run_from_db(city_list))
        print(f"[DONE][DB] completed_pages={processed}")
        return

    # 否则：列表页 -> 详情页（非 DB 模式）
    out_csv = spider.run()


if __name__ == "__main__":
    main()
