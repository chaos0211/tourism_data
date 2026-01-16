# -*- coding: utf-8 -*-
"""
爬取携程 you.ctrip.com 首页「国内」城市列表，支持 Selenium 兜底
读取 headers.txt 获取 Cookie/UA，Selenium 默认非无头模式运行
输出 CSV：
province, city_name, url, city_id
"""

import csv
import re
import time
import argparse
import asyncio
from typing import List, Optional

import os
import sys
from pathlib import Path
from datetime import datetime

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy import select

from lxml import etree

# Selenium：页面需要点击“国内”后才渲染完整城市列表
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service


HOME_URL = "https://you.ctrip.com/"

# ---- Backend DB reuse (no standalone engine/models in ETL) ----
# Make sure `backend/` is on sys.path so `from app...` imports work when running:
#   python etl/city_spider.py
BACKEND_ROOT = Path(__file__).resolve().parents[1]  # .../backend
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.db.base import get_session, engine as async_engine
from app.db.models.sight import City


def _script_dir() -> Path:
    return Path(__file__).resolve().parent


def _find_chromedriver(script_dir: Path) -> str:
    driver_name = "chromedriver.exe" if os.name == "nt" else "chromedriver"
    p = script_dir / driver_name
    if not p.is_file():
        raise FileNotFoundError(f"Chromedriver not found in script directory: {p}")
    return str(p)


def _load_headers(script_dir: Path) -> dict:
    """从脚本同级 headers.txt 读取请求头（可选），用于拿 UA / Cookie。"""
    headers = {}
    hp = script_dir / "headers.txt"
    if not hp.is_file():
        return headers
    with open(hp, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or ":" not in line:
                continue
            k, v = line.split(":", 1)
            headers[k.strip()] = v.strip()
    return headers


def _apply_headers_and_cookies(driver, base_url: str, headers: dict) -> None:
    """尽力设置 UA + cookie（可选），失败不抛异常。"""
    try:
        ua = None
        for k in headers:
            if k.lower() == "user-agent":
                ua = headers[k]
                break
        if ua:
            driver.execute_cdp_cmd("Network.setUserAgentOverride", {"userAgent": ua})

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
                        {
                            "name": name.strip(),
                            "value": value.strip(),
                            "domain": ".ctrip.com",
                            "path": "/",
                        }
                    )
                except Exception:
                    pass
            driver.refresh()
            time.sleep(1.0)
    except Exception:
        pass



from builtins import anext  # py3.11 可用

async def upsert_cities_to_mysql(rows: list[dict]) -> int:
    if not rows:
        return 0

    agen = get_session()          # async generator
    session = await anext(agen)   # 只取一次 session

    try:
        affected = 0
        for r in rows:
            city_id = (r.get("city_id") or "").strip()
            city_name = (r.get("city_name") or "").strip()
            province = (r.get("province") or "").strip() or None
            city_url = (r.get("url") or "").strip() or None
            if not city_id or not city_name:
                continue

            res = await session.execute(select(City).where(City.city_id == city_id))
            obj = res.scalar_one_or_none()
            if obj:
                obj.city_name = city_name
                obj.province = province
                obj.city_url = city_url
            else:
                session.add(City(city_id=city_id, city_name=city_name, province=province, city_url=city_url))

            affected += 1

        await session.commit()
        return affected

    except SQLAlchemyError as e:
        await session.rollback()
        raise RuntimeError(f"MySQL 写入失败: {e}") from e


    finally:
        # 先关闭 session 生成器（触发 session close）
        try:
            await agen.aclose()
        finally:
            # 再释放连接池，避免 asyncio.run 关 loop 后才析构连接
            try:
                await async_engine.dispose()
            except Exception:
                pass

CITY_ID_PATTERN = re.compile(r"/place/([^/]+)\.html")


class CitySpider:
    def __init__(self, use_selenium: str = "yes", headless: bool = False):
        # 你们今天的其他爬虫都是 Selenium，这里默认强制 Selenium
        self.use_selenium = use_selenium  # yes / no
        self.headless = headless

        self.script_dir = _script_dir()
        self.headers = _load_headers(self.script_dir)

    def fetch_homepage_selenium(self) -> str:
        """用 Selenium 打开首页并点击“国内”，获取渲染后的 HTML（默认非无头）。"""
        options = Options()
        if self.headless:
            options.add_argument("--headless=new")
        options.add_argument("--no-sandbox")
        options.add_argument("--disable-dev-shm-usage")
        options.add_argument("--disable-gpu")
        options.add_argument("--window-size=1280,900")
        options.add_argument("--lang=zh-CN")

        # 如果 headers.txt 里有 UA，用它
        ua = None
        for k in self.headers:
            if k.lower() == "user-agent":
                ua = self.headers[k]
                break
        if ua:
            options.add_argument(f"--user-agent={ua}")

        # 轻量反检测（不保证 100%）
        options.add_experimental_option("excludeSwitches", ["enable-automation"])
        options.add_experimental_option("useAutomationExtension", False)

        driver_path = _find_chromedriver(self.script_dir)
        service = Service(driver_path)
        driver = webdriver.Chrome(service=service, options=options)
        try:
            driver.execute_cdp_cmd(
                "Page.addScriptToEvaluateOnNewDocument",
                {"source": "Object.defineProperty(navigator, 'webdriver', {get: () => undefined});"},
            )

            # 先应用 headers/cookie（同你们今天写的 nearby_spider 的做法）
            _apply_headers_and_cookies(driver, HOME_URL, self.headers)

            driver.get(HOME_URL)
            wait = WebDriverWait(driver, 25)

            # 你反馈的结构：先看到「国内（含港澳台）」卡片，右侧有箭头 i.iconfont.city-selector-tab-item-arrow
            # 需要点击箭头后才会渲染/展开省份-城市列表（city-selector-tab-main）
            # 这里用更精确的 XPath：定位包含“国内”的 tab-item，再点其箭头
            expand_xpath_candidates = [
                # 点击“国内（含港澳台）”这一项的箭头
                "//div[contains(@class,'city-selector-tab-item')][.//div[contains(@class,'city-selector-tab-item-title') and contains(normalize-space(.),'国内')]]//i[contains(@class,'city-selector-tab-item-arrow')]",
                # 有时箭头不是 i，而是其它标签（做兜底）
                "//div[contains(@class,'city-selector-tab-item')][.//div[contains(@class,'city-selector-tab-item-title') and contains(normalize-space(.),'国内')]]//*[contains(@class,'city-selector-tab-item-arrow')]",
                # 兜底：直接点包含“国内”的 tab-item 本身
                "//div[contains(@class,'city-selector-tab-item')][.//div[contains(@class,'city-selector-tab-item-title') and contains(normalize-space(.),'国内')]]",
            ]

            clicked = False
            last_err = None
            for xp in expand_xpath_candidates:
                try:
                    el = wait.until(EC.presence_of_element_located((By.XPATH, xp)))
                    driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", el)
                    time.sleep(0.2)
                    # 用 JS click 更稳（避免被覆盖/拦截）
                    driver.execute_script("arguments[0].click();", el)
                    clicked = True
                    break
                except Exception as e:
                    last_err = e
                    continue

            if not clicked:
                print("⚠️ 未能点击到‘国内（含港澳台）’展开箭头，将继续等待城市列表渲染…")
                if last_err:
                    try:
                        print(f"   最后一次点击异常：{last_err}")
                    except Exception:
                        pass

            # 等待展开后的主容器出现（省份/城市列表）
            wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, "div.city-selector-tab-main")))

            # 关键：携程这里经常“先出现容器，但内容还没填充”，导致 province 都是“未知”。
            # 用更强的等待：
            # 1) 至少出现 1 个 city-title 且有非空文本
            # 2) 或城市链接数量达到一定阈值（国内城市很多，低于阈值通常是没完全渲染/被简化）
            def _loaded(drv) -> bool:
                try:
                    titles = drv.find_elements(By.CSS_SELECTOR, ".city-selector-tab-main-city-title")
                    for t in titles:
                        if (t.text or "").strip():
                            return True
                    links = drv.find_elements(By.CSS_SELECTOR, ".city-selector-tab-main-city-list a")
                    return len(links) >= 80
                except Exception:
                    return False

            try:
                WebDriverWait(driver, 25).until(lambda d: _loaded(d))
            except Exception:
                # 兜底：即使超时也返回 page_source，后续 parse 会选择“内容最多”的容器
                pass

            time.sleep(0.5)
            return driver.page_source
        finally:
            try:
                driver.quit()
            except Exception:
                pass

    def parse_city_blocks(self, html: str) -> List[dict]:
        """用 XPath 解析城市列表。"""
        root = etree.HTML(html)
        if root is None:
            print("⚠️ HTML 解析失败")
            return []

        # 主容器：div.city-selector-tab-main
        # 说明：页面上可能同时存在多个同名容器（隐藏的/预渲染的/未展开的），
        # 直接取第 1 个很容易拿到“空壳”，进而 province 都变成“未知”。
        container_nodes = root.xpath("//div[contains(concat(' ', normalize-space(@class), ' '), ' city-selector-tab-main ')]")
        if not container_nodes:
            print("⚠️ 未找到 city-selector-tab-main，可能是页面结构变化或需要 Selenium")
            return []

        def _score_container(node) -> int:
            # 以城市链接数量作为“渲染完整度”评分
            try:
                return int(len(node.xpath(".//div[contains(concat(' ', normalize-space(@class), ' '), ' city-selector-tab-main-city-list ')]//a")))
            except Exception:
                return 0

        container = max(container_nodes, key=_score_container)
        results: List[dict] = []

        # 每个省份/分组块：div.city-selector-tab-main-city
        blocks = container.xpath(".//div[contains(concat(' ', normalize-space(@class), ' '), ' city-selector-tab-main-city ')]")
        for block in blocks:
            province = "未知"
            title_nodes = block.xpath(
                ".//div[contains(concat(' ', normalize-space(@class), ' '), ' city-selector-tab-main-city-title ')]"
            )
            if title_nodes:
                # 优先用元素 text（Selenium 渲染后一般更干净）
                for n in title_nodes:
                    t = "".join(n.xpath(".//text()") or [])
                    t = (t or "").strip()
                    if t:
                        province = t
                        break

            # 城市列表：div.city-selector-tab-main-city-list a
            a_nodes = block.xpath(
                ".//div[contains(concat(' ', normalize-space(@class), ' '), ' city-selector-tab-main-city-list ')]//a"
            )

            for a in a_nodes:
                city_name = "".join(a.xpath(".//text()") or []).strip()
                url = (a.get("href") or "").strip()

                if not city_name or not url:
                    continue

                m = CITY_ID_PATTERN.search(url)
                if not m:
                    continue

                city_id = m.group(1)

                results.append({
                    "province": province,
                    "city_name": city_name,
                    "url": url,
                    "city_id": city_id,
                })

        # 去重（防止极少数重复）
        uniq = {}
        for r in results:
            key = (r["province"], r["city_id"])
            if key not in uniq:
                uniq[key] = r

        return list(uniq.values())

    def run(self, output_path: str):
        rows: List[dict] = []

        if self.use_selenium == "no":
            print("❌ 当前版本已默认使用 Selenium（ctrip 首页需要点击‘国内’才能渲染完整列表）。请使用 --use_selenium yes")
            return

        try:
            html = self.fetch_homepage_selenium()
            rows = self.parse_city_blocks(html)
        except Exception as e:
            print(f"❌ Selenium 抓取失败：{e}")
            rows = []

        if not rows:
            print("❌ 没有解析到任何城市（可能需要更新选择器或手动处理反爬）。建议把浏览器里复制的 headers 保存为 headers.txt（含 Cookie）")
            return

        rows.sort(key=lambda x: (x["province"], x["city_name"]))
        self.save_to_csv(rows, output_path)

        # 写入 MySQL（复用后端 SessionLocal + City 模型）
        try:
            affected = asyncio.run(upsert_cities_to_mysql(rows))
            print(f"✅ MySQL 写入完成（处理行数）：{affected}")
        except Exception as e:
            print(f"⚠️ MySQL 写入失败：{e}")
        # 若在已存在事件循环环境中运行（极少见），可把 asyncio.run 改为: loop = asyncio.get_event_loop(); affected = loop.run_until_complete(...)

        unknown = sum(1 for r in rows if r.get("province") == "未知")
        if unknown:
            print(
                f"⚠️ province 仍有 {unknown}/{len(rows)} 条为‘未知’。"
                "通常是：1) 展开后 DOM 还没填充完整；2) 页面存在多个同名容器取错了；3) cookie/风控导致返回简化结构。"
            )

        print(f"✅ 抓取完成，共 {len(rows)} 条城市，已保存到 {output_path}")

    def save_to_csv(self, rows: List[dict], output_path: str):
        with open(output_path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.writer(f)
            writer.writerow(["province", "city_name", "url", "city_id"])
            for r in rows:
                writer.writerow([
                    r["province"],
                    r["city_name"],
                    r["url"],
                    r["city_id"]
                ])


def main():
    parser = argparse.ArgumentParser(description="携程城市 city_id 爬虫")
    parser.add_argument(
        "--out",
        default="ctrip_cities.csv",
        help="输出 CSV 文件路径，默认 ctrip_cities.csv"
    )
    parser.add_argument(
        "--use_selenium",
        default="yes",
        choices=["yes", "no"],
        help="是否使用 Selenium：yes 强制 / no 禁用（默认 yes）",
    )
    parser.add_argument(
        "--headless",
        action="store_true",
        default=False,
        help="Selenium 是否无头模式（默认关闭无头模式）",
    )
    parser.add_argument(
        "--no-headless",
        action="store_false",
        dest="headless",
        help="关闭无头模式（会弹出浏览器窗口）",
    )
    args = parser.parse_args()

    spider = CitySpider(use_selenium=args.use_selenium, headless=args.headless)
    spider.run(args.out)


if __name__ == "__main__":
    main()