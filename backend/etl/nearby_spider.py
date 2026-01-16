#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
携程景点详情页：附近景点 / 附近美食 / 附近购物（三合一独立脚本）

运行：
python nearby_spider.py --city_id chengdu104 --ctrip_id 4226

输出（脚本同级 data/ 下）：
- nearby_sights_{city_id}_{ctrip_id}.csv
- nearby_foods_{city_id}_{ctrip_id}.csv
- nearby_shops_{city_id}_{ctrip_id}.csv

字段（按你的模型来）：
name, score, comment_count, distance_text, thumb_url
并额外带上 parent_city_id / parent_ctrip_id 方便后续入库关联
"""

from __future__ import annotations

import argparse
import csv
import os
import re
import time
from pathlib import Path
from typing import Dict, List, Tuple

from selenium import webdriver
from selenium.common.exceptions import TimeoutException
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC


def _find_chromedriver(script_dir: Path) -> str:
    driver_name = "chromedriver.exe" if os.name == "nt" else "chromedriver"
    p = script_dir / driver_name
    if not p.is_file():
        raise FileNotFoundError(f"Chromedriver not found in script directory: {p}")
    return str(p)


def _load_headers(script_dir: Path) -> dict:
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
                        {"name": name.strip(), "value": value.strip(), "domain": ".ctrip.com", "path": "/"}
                    )
                except Exception:
                    pass
            driver.refresh()
            time.sleep(1.0)
    except Exception:
        pass


def _to_float_score(text: str) -> float | None:
    # 形如 "4.7分" / "4.7"
    if not text:
        return None
    m = re.search(r"(\d+(?:\.\d+)?)", text)
    if not m:
        return None
    try:
        return float(m.group(1))
    except Exception:
        return None


def _to_int_comment_count(text: str) -> int:
    """
    形如：
    - "9.6万条点评"
    - "3.8万 条点评"
    - "380条点评"
    - "6537条点评"
    """
    if not text:
        return 0
    t = text.replace("条点评", "").replace("点评", "").replace(" ", "").strip()
    # 支持 9.6万
    m = re.search(r"(\d+(?:\.\d+)?)(万)?", t)
    if not m:
        return 0
    num = float(m.group(1))
    if m.group(2) == "万":
        num *= 10000
    return int(num)


def _clean_distance(text: str) -> str:
    # 形如 "直线距离13.4km" / "直线距离817m"
    if not text:
        return ""
    t = text.strip()
    t = t.replace("直线距离", "").strip()
    return t


class CtripNearbySpider:
    def __init__(self, driver, delay: float = 3.0):
        self.driver = driver
        self.delay = max(0.5, delay)

    def _sleep(self, sec: float) -> None:
        time.sleep(max(0.1, sec))

    def _wait(self, by: By, value: str, timeout: int = 25):
        return WebDriverWait(self.driver, timeout).until(
            EC.presence_of_element_located((by, value))
        )

    def _safe_text(self, el, xpath: str) -> str:
        try:
            return (el.find_element(By.XPATH, xpath).text or "").strip()
        except Exception:
            return ""

    def _safe_attr(self, el, xpath: str, attr: str) -> str:
        try:
            v = el.find_element(By.XPATH, xpath).get_attribute(attr)
            return (v or "").strip()
        except Exception:
            return ""

    def crawl_by_ids(self, city_id: str, ctrip_id: str, scene: str = "online") -> Tuple[List[Dict], List[Dict], List[Dict]]:
        url = f"https://you.ctrip.com/sight/{city_id}/{ctrip_id}.html?scene={scene}"
        self.driver.get(url)
        self._sleep(self.delay)

        # 等页面主要模块加载（subModule 出现即可）
        try:
            self._wait(By.XPATH, "//div[contains(@class,'subModule')]", timeout=30)
        except TimeoutException:
            return [], [], []

        sights = self._parse_nearby_block(tab_title="附近景点", parent_city_id=city_id, parent_ctrip_id=ctrip_id)
        foods  = self._parse_nearby_block(tab_title="附近美食", parent_city_id=city_id, parent_ctrip_id=ctrip_id)
        shops  = self._parse_nearby_shops(parent_city_id=city_id, parent_ctrip_id=ctrip_id)

        return sights, foods, shops

    def _parse_nearby_block(self, tab_title: str, parent_city_id: str, parent_ctrip_id: str) -> List[Dict]:
        """
        解析“附近景点/附近美食”这类结构：
        nearbyList -> tabList -> tabItemAc(=tab_title)
        同级第一个 display:block 的区域为“附近xxx”列表（不用点更多）
        """
        records: List[Dict] = []

        # 找到对应 nearbyList
        root_xpath = (
            f"//div[contains(@class,'subModule')]"
            f"//div[contains(@class,'nearbyList')][.//div[contains(@class,'tabItemAc') and normalize-space()='{tab_title}']]"
        )
        try:
            root = self.driver.find_element(By.XPATH, root_xpath)
        except Exception:
            return records

        # 只取“display:block”的那一段（附近xxx）
        # 注意：这个结构里有两个 div(style=display:block/none)，第一个是附近，第二个是推荐
        try:
            block = root.find_element(By.XPATH, ".//div[contains(@style,'display:block')]")
        except Exception:
            block = root

        items = block.find_elements(By.XPATH, ".//div[contains(@class,'moduleitem')]")
        if not items:
            return records

        for it in items:
            name = self._safe_text(it, ".//div[contains(@class,'contentTitle')]")
            score_text = self._safe_text(it, ".//span[contains(@class,'commentScore')]")
            # 分数更稳：取 b 内数字
            score_b = self._safe_text(it, ".//span[contains(@class,'commentScore')]//b")
            score = _to_float_score(score_b or score_text)

            cc_text = self._safe_text(it, ".//span[contains(@class,'commentCount')]")
            comment_count = _to_int_comment_count(cc_text)

            dist_text = self._safe_text(it, ".//div[contains(@class,'distanceDes')]")
            distance_text = _clean_distance(dist_text)

            thumb_url = self._safe_attr(it, ".//div[contains(@class,'imgBox')]//img", "src")

            if not name:
                continue

            records.append(
                {
                    "parent_city_id": parent_city_id,
                    "parent_ctrip_id": str(parent_ctrip_id),
                    "name": name,
                    "score": "" if score is None else score,
                    "comment_count": comment_count,
                    "distance_text": distance_text,
                    "thumb_url": thumb_url,
                }
            )

        return records

    def _parse_nearby_shops(self, parent_city_id: str, parent_ctrip_id: str) -> List[Dict]:
        """
        解析“附近购物”结构：
        nearbyList -> moduleTitle = 附近购物
        """
        records: List[Dict] = []
        root_xpath = (
            "//div[contains(@class,'subModule')]"
            "//div[contains(@class,'nearbyList')][.//div[contains(@class,'moduleTitle') and normalize-space()='附近购物']]"
        )
        try:
            root = self.driver.find_element(By.XPATH, root_xpath)
        except Exception:
            return records

        items = root.find_elements(By.XPATH, ".//div[contains(@class,'moduleitem')]")
        if not items:
            return records

        for it in items:
            name = self._safe_text(it, ".//div[contains(@class,'contentTitle')]")

            score_b = self._safe_text(it, ".//span[contains(@class,'commentScore')]//b")
            score_text = self._safe_text(it, ".//span[contains(@class,'commentScore')]")
            score = _to_float_score(score_b or score_text)

            cc_text = self._safe_text(it, ".//span[contains(@class,'commentCount')]")
            comment_count = _to_int_comment_count(cc_text)

            dist_text = self._safe_text(it, ".//div[contains(@class,'distanceDes')]")
            distance_text = _clean_distance(dist_text)

            thumb_url = self._safe_attr(it, ".//div[contains(@class,'imgBox')]//img", "src")

            if not name:
                continue

            records.append(
                {
                    "parent_city_id": parent_city_id,
                    "parent_ctrip_id": str(parent_ctrip_id),
                    "name": name,
                    "score": "" if score is None else score,
                    "comment_count": comment_count,
                    "distance_text": distance_text,
                    "thumb_url": thumb_url,
                }
            )

        return records

    def save_csv(self, records: List[Dict], path: str) -> str:
        fieldnames = [
            "parent_city_id",
            "parent_ctrip_id",
            "name",
            "score",
            "comment_count",
            "distance_text",
            "thumb_url",
        ]
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=fieldnames)
            w.writeheader()
            for r in records:
                w.writerow({k: r.get(k, "") for k in fieldnames})
        return path


def main() -> None:
    parser = argparse.ArgumentParser(description="Ctrip nearby module spider CLI")
    parser.add_argument("--city_id", required=True, help="City ID, e.g. chengdu104")
    parser.add_argument("--ctrip_id", required=True, help="Ctrip sight ID, e.g. 4226")
    args = parser.parse_args()

    script_dir = Path(__file__).parent.resolve()
    out_dir = script_dir / "data"
    out_dir.mkdir(parents=True, exist_ok=True)

    chromedriver_path = _find_chromedriver(script_dir)

    options = Options()
    options.add_experimental_option("excludeSwitches", ["enable-automation"])
    options.add_experimental_option("useAutomationExtension", False)
    # 保持可见浏览器（项目阶段便于观察）
    # options.add_argument("--headless=new")

    service = Service(chromedriver_path)
    driver = webdriver.Chrome(service=service, options=options)

    try:
        base_url = "https://you.ctrip.com/"
        headers = _load_headers(script_dir)
        driver.get(base_url)
        _apply_headers_and_cookies(driver, base_url, headers)

        spider = CtripNearbySpider(driver, delay=3.0)
        nearby_sights, nearby_foods, nearby_shops = spider.crawl_by_ids(args.city_id, args.ctrip_id, scene="online")

        p1 = out_dir / f"nearby_sights_{args.city_id}_{args.ctrip_id}.csv"
        p2 = out_dir / f"nearby_foods_{args.city_id}_{args.ctrip_id}.csv"
        p3 = out_dir / f"nearby_shops_{args.city_id}_{args.ctrip_id}.csv"

        spider.save_csv(nearby_sights, str(p1))
        spider.save_csv(nearby_foods, str(p2))
        spider.save_csv(nearby_shops, str(p3))

        print(f"[SUMMARY] nearby_sights: {len(nearby_sights)} -> {p1}")
        print(f"[SUMMARY] nearby_foods : {len(nearby_foods)} -> {p2}")
        print(f"[SUMMARY] nearby_shops : {len(nearby_shops)} -> {p3}")
    finally:
        driver.quit()


if __name__ == "__main__":
    main()