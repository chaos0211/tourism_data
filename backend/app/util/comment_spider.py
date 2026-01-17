#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Ctrip 单景点评论爬虫（写库版）

用途
- 仅用于“爬取某个景点的全部评论并写入 MySQL comments 表”。
- 通过 (city_id, sight_id=ctrip_id) 精确锁定景点。
- 需要配合你项目的 async SQLAlchemy：app.db.base.get_session。

关键约束
- 不支持代理切换 / proxy_pool。
- 不支持按城市批量任务。
- 去重策略：同一个 (city_id, sight_id) 下，(user_name + comment_date + content) 作为唯一签名。
  - 数据库不改结构，因此在代码层做去重。

返回值
- crawl_and_store_comments(...) 返回插入数 / 跳过数 / 已有数。
"""


from __future__ import annotations

# --- sys.path bootstrap for running directly ---
import os
import sys

# Allow running this file directly: `python app/util/comment_spider.py ...`
# Ensure project root (backend/) is on sys.path so `import app.*` works.
_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = os.path.abspath(os.path.join(_THIS_DIR, "..", ".."))
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

import asyncio
import hashlib
import re
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Dict, List, Optional, Set, Tuple

from selenium import webdriver
from selenium.common.exceptions import TimeoutException
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_session
from app.db.models.sight import Comment


# -----------------------------
# Selenium crawler
# -----------------------------

@dataclass
class CommentRow:
    city_id: str
    sight_id: int  # ctrip_id
    user_name: Optional[str]
    content: str
    img_urls: Optional[str]
    user_score: Optional[float]
    comment_date: Optional[str]
    address_ip: Optional[str]
    sentiment_label: Optional[str]  # 正面/负面


class CtripCommentSpider:
    def __init__(self, driver: webdriver.Chrome, delay: float = 1.2, max_pages: int = 100):
        self.driver = driver
        self.delay = delay
        self.max_pages = max_pages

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

    def _parse_user_score(self, item) -> Optional[float]:
        """Extract numeric score from averageScore wrapper."""
        try:
            score_wrap = item.find_element(By.XPATH, ".//span[contains(@class,'averageScore')]")
        except Exception:
            return None

        text0 = (score_wrap.text or "").strip()
        m = re.search(r"(\d+)\s*分", text0)
        if m:
            try:
                return float(m.group(1))
            except Exception:
                return None

        # fallback by image name: score-5.png
        try:
            img = score_wrap.find_element(By.XPATH, ".//img[contains(@class,'scoreIcon')]")
            src = (img.get_attribute("src") or "").strip()
            m2 = re.search(r"score-(\d+)\.png", src)
            if m2:
                return float(m2.group(1))
        except Exception:
            pass

        m3 = re.search(r"\b(\d+)\b", text0)
        if m3:
            try:
                return float(m3.group(1))
            except Exception:
                return None
        return None

    def _parse_ip_location(self, item) -> str:
        """IP属地：黑龙江 -> 黑龙江"""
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
        """Try to extract YYYY-MM-DD."""
        try:
            ct = item.find_element(By.XPATH, ".//div[contains(@class,'commentTime')]")
            # use innerText
            t = (ct.get_attribute("innerText") or "").strip()
            m = re.search(r"(\d{4}-\d{2}-\d{2})", t)
            return m.group(1) if m else ""
        except Exception:
            return ""

    def _parse_comment_images(self, item) -> str:
        """contentInfo -> commentImgList -> a@href, join by |"""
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
            return "|".join(urls)
        except Exception:
            return ""

    def _click_next(self) -> bool:
        """Click pagination next."""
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
            self._sleep(0.4)
            btn.click()
            return True
        except Exception:
            return False

    def _get_module_title_text(self) -> str:
        """Read comment module title text, e.g. '暂无点评' or '用户点评(57827)'"""
        try:
            el = self.driver.find_element(By.XPATH, "//*[@id='commentModule']//div[contains(@class,'moduleTitle')]")
            t = (el.get_attribute("innerText") or el.text or "").strip()
            return t
        except Exception:
            return ""

    def _extract_count(self, text: str) -> int:
        """Extract number inside parentheses: (12345) -> 12345"""
        m = re.search(r"\((\d+)\)", text or "")
        return int(m.group(1)) if m else 0

    def _get_current_hot_tag_text(self) -> str:
        """Return the currently selected hotTag text, e.g. '好评(35382)'"""
        try:
            el = self.driver.find_element(
                By.XPATH,
                "//*[@id='commentModule']//div[contains(@class,'hotTags')]//span[contains(@class,'hotTag') and contains(@class,'current')]",
            )
            return ((el.get_attribute("innerText") or el.text) or "").strip()
        except Exception:
            return ""

    def _click_hot_tag(self, keyword: str) -> int:
        """Click hotTags span by keyword, return parsed count.

        keyword: '好评' / '差评' / '全部'
        """
        try:
            tags = self.driver.find_elements(
                By.XPATH,
                "//*[@id='commentModule']//div[contains(@class,'hotTags')]//span[contains(@class,'hotTag')]",
            )
        except Exception:
            tags = []

        target = None
        for t in tags:
            txt = (t.get_attribute("innerText") or t.text or "").strip()

            # 只爬取好评/差评：忽略 全部(...)、消费后评价(...) 等其他标签
            if not txt.startswith(keyword):
                continue

            print("[Spider] 命中标签：", txt)
            target = t
            break

        if target is None:
            return 0

        txt0 = (target.get_attribute("innerText") or target.text or "").strip()
        cnt = self._extract_count(txt0)

        # click target
        try:
            self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", target)
            self._sleep(0.3)
            self.driver.execute_script("arguments[0].click();", target)
        except Exception:
            try:
                target.click()
            except Exception:
                pass

        self._sleep(self.delay)
        return int(cnt)

    def crawl_all(self, city_id: str, ctrip_id: int, max_pages: Optional[int] = None) -> List[CommentRow]:
        """Crawl all comment pages for a single sight."""
        pages_limit = max_pages if max_pages is not None else self.max_pages

        url = f"https://you.ctrip.com/sight/{city_id}/{ctrip_id}.html"
        self.driver.get(url)
        self._sleep(self.delay)

        try:
            self._wait(By.ID, "commentModule", timeout=25)
        except TimeoutException:
            return []

        out: List[CommentRow] = []
        page = 1
        while True:
            if pages_limit and page > pages_limit:
                break

            try:
                self._wait(By.XPATH, "//*[@id='commentModule']//div[@class='commentList']", timeout=25)
            except TimeoutException:
                break

            items = self.driver.find_elements(
                By.XPATH,
                "//*[@id='commentModule']//div[@class='commentList']/div[@class='commentItem']",
            )

            for it in items:
                user_name = self._safe_text(it, By.XPATH, ".//div[@class='userInfo']/div[@class='userName']") or None
                content = self._safe_text(it, By.XPATH, ".//div[contains(@class,'commentDetail')]").strip()
                if not content:
                    # 空评论不写库（避免污染 + 去重困难）
                    continue

                user_score = self._parse_user_score(it)
                comment_date = self._parse_comment_date(it) or None
                address_ip = self._parse_ip_location(it) or None
                img_urls = self._parse_comment_images(it) or None

                out.append(
                    CommentRow(
                        city_id=str(city_id),
                        sight_id=int(ctrip_id),
                        user_name=user_name,
                        content=content,
                        img_urls=img_urls,
                        user_score=user_score,
                        comment_date=comment_date,
                        address_ip=address_ip,
                    )
                )

            if not self._click_next():
                break

            self._sleep(self.delay)
            page += 1

        return out

    def crawl_iter(
        self,
        city_id: str,
        ctrip_id: int,
        max_pages: Optional[int] = None,
        sentiment_label: Optional[str] = None,
        skip_open: bool = False,
        expected_total: Optional[int] = None,
    ):
        """Iterate comment pages for a single sight.

        Yields:
            (page_index, page_rows)
        """
        pages_limit = max_pages if max_pages is not None else self.max_pages

        if not skip_open:
            url = f"https://you.ctrip.com/sight/{city_id}/{ctrip_id}.html"
            self.driver.get(url)
            self._sleep(self.delay)

            try:
                self._wait(By.ID, "commentModule", timeout=25)
            except TimeoutException:
                return
        else:
            # caller already opened the sight page and ensured commentModule is present
            pass

        title_text = self._get_module_title_text()
        if "暂无点评" in title_text:
            print("[Spider] 暂无点评：该景点没有用户评论，结束爬取")
            return

        # moduleTitle 通常是“总评论数”，不等同于当前标签（好评/差评）数量
        total_cnt = self._extract_count(title_text)
        current_tag = self._get_current_hot_tag_text()

        if expected_total is not None and expected_total > 0:
            # 优先展示当前标签数量，避免误解
            print(f"[Spider] 当前标签={current_tag or sentiment_label or ''}，数量≈{expected_total}，开始获取评论内容")
        elif total_cnt > 0:
            print(f"[Spider] 用户评论总数={total_cnt}，开始获取评论内容")

        page = 1
        while True:
            if pages_limit and page > pages_limit:
                break

            try:
                self._wait(By.XPATH, "//*[@id='commentModule']//div[@class='commentList']", timeout=25)
            except TimeoutException:
                break

            items = self.driver.find_elements(
                By.XPATH,
                "//*[@id='commentModule']//div[@class='commentList']/div[@class='commentItem']",
            )

            page_rows: List[CommentRow] = []
            for it in items:
                user_name = self._safe_text(it, By.XPATH, ".//div[@class='userInfo']/div[@class='userName']") or None
                content = self._safe_text(it, By.XPATH, ".//div[contains(@class,'commentDetail')]"
                                          ).strip()
                if not content:
                    continue

                user_score = self._parse_user_score(it)
                comment_date = self._parse_comment_date(it) or None
                address_ip = self._parse_ip_location(it) or None
                img_urls = self._parse_comment_images(it) or None

                page_rows.append(
                    CommentRow(
                        city_id=str(city_id),
                        sight_id=int(ctrip_id),
                        user_name=user_name,
                        content=content,
                        img_urls=img_urls,
                        user_score=user_score,
                        comment_date=comment_date,
                        address_ip=address_ip,
                        sentiment_label=sentiment_label,
                    )
                )

            yield page, page_rows

            if not self._click_next():
                break

            self._sleep(self.delay)
            page += 1


# -----------------------------
# DB helpers (async)
# -----------------------------

def _sig(user_name: Optional[str], comment_date: Optional[str], content: str) -> str:
    """Dedup signature for same sight."""
    base = f"{user_name or ''}|{comment_date or ''}|{content.strip()}"
    return hashlib.sha1(base.encode("utf-8", errors="ignore")).hexdigest()


async def _load_existing_sigs(session: AsyncSession, city_id: str, sight_id: int) -> Set[str]:
    """Load existing signatures for this (city_id, sight_id).

    NOTE: We only select the minimal columns used in signature.
    """
    res = await session.execute(
        select(Comment.user_name, Comment.comment_date, Comment.content)
        .where(Comment.city_id == str(city_id), Comment.sight_id == int(sight_id))
    )
    rows = res.all() or []

    sigs: Set[str] = set()
    for (u, d, c) in rows:
        if not c:
            continue
        sigs.add(_sig(u, d, c))
    return sigs


async def _insert_new_comments(
    session: AsyncSession,
    rows: List[CommentRow],
    existing: Set[str],
) -> Tuple[int, int]:
    """Insert rows that are not in `existing`.

    Returns:
        (inserted, skipped)
    """
    inserted = 0
    skipped = 0

    to_add: List[Comment] = []

    for r in rows:
        s = _sig(r.user_name, r.comment_date, r.content)
        if s in existing:
            skipped += 1
            continue

        existing.add(s)
        to_add.append(
            Comment(
                city_id=r.city_id,
                sight_id=r.sight_id,
                user_name=r.user_name,
                content=r.content,
                img_urls=r.img_urls,
                user_score=r.user_score,
                comment_date=r.comment_date,
                address_ip=r.address_ip,
                sentiment_label=r.sentiment_label,
            )
        )

    if to_add:
        session.add_all(to_add)
        await session.commit()
        inserted = len(to_add)

    return inserted, skipped


# -----------------------------
# Public API: crawl and store
# -----------------------------

async def crawl_and_store_comments(
    city_id: str,
    sight_id: int,
    max_pages: int = 300,
    headless: bool = True,
    delay: float = 1.2,
) -> Dict[str, int]:
    """Crawl comments for one sight and store into DB with dedup.

    Args:
        city_id: comments.city_id (e.g. wuhan145)
        sight_id: Ctrip id (sights.ctrip_id), also comments.sight_id
        max_pages: max pagination pages
        headless: chrome headless
        delay: sleep seconds

    Returns:
        {
          "existing": <already in db>,
          "crawled": <fetched from web>,
          "inserted": <inserted into db>,
          "skipped": <dedup skipped>
        }
    """

    # 1) start selenium
    options = Options()
    options.add_experimental_option("excludeSwitches", ["enable-automation"])
    options.add_experimental_option("useAutomationExtension", False)
    if headless:
        options.add_argument("--headless=new")

    # Use local chromedriver placed in the same directory as this file
    driver_path = os.path.join(_THIS_DIR, "chromedriver")
    if not os.path.exists(driver_path):
        # fallback to PATH
        driver = webdriver.Chrome(options=options)
    else:
        # Ensure executable permission on macOS/Linux
        try:
            os.chmod(driver_path, 0o755)
        except Exception:
            pass
        service = Service(executable_path=driver_path)
        driver = webdriver.Chrome(service=service, options=options)

    try:
        spider = CtripCommentSpider(driver, delay=delay, max_pages=max_pages)

        # 2) write DB with dedup (incremental)
        agen = get_session()
        session: AsyncSession = await agen.__anext__()
        try:
            existing_sigs = await _load_existing_sigs(session, city_id=str(city_id), sight_id=int(sight_id))
            existing_cnt = len(existing_sigs)

            total_crawled = 0
            total_inserted = 0
            total_skipped = 0

            print(f"[Spider] Start: city_id={city_id}, sight_id(ctrip)={sight_id}, existing={existing_cnt}")

            # 先爬好评，再爬差评（默认排序可能导致样本几乎全是好评）
            plan = [
                ("好评", "正面"),
                ("差评", "负面"),
            ]

            url = f"https://you.ctrip.com/sight/{city_id}/{int(sight_id)}.html"

            for tag_name, label in plan:
                # 先打开景点页，再点击标签，否则在 about:blank 上找不到 hotTags
                driver.get(url)
                spider._sleep(spider.delay)

                try:
                    spider._wait(By.ID, "commentModule", timeout=25)
                except TimeoutException:
                    print("[Spider] commentModule加载失败，无法获取评论")
                    continue

                tag_cnt = spider._click_hot_tag(tag_name)
                if tag_cnt > 0:
                    print(f"[Spider] {tag_name}{tag_cnt}条数据，开始获取评论内容")
                else:
                    print(f"[Spider] 未找到标签或数量为0：{tag_name}")

                for page_idx, page_rows in spider.crawl_iter(
                    city_id=city_id,
                    ctrip_id=int(sight_id),
                    max_pages=int(max_pages),
                    sentiment_label=label,
                    skip_open=True,
                    expected_total=tag_cnt,
                ):
                    if not page_rows:
                        print(f"[Spider] {tag_name} Page {page_idx}: 0 items")
                        continue

                    total_crawled += len(page_rows)
                    inserted, skipped = await _insert_new_comments(session, page_rows, existing_sigs)
                    total_inserted += inserted
                    total_skipped += skipped

                    print(
                        f"[Spider] {tag_name} Page {page_idx}: crawled={len(page_rows)}, inserted={inserted}, skipped={skipped} | "
                        f"total_crawled={total_crawled}, total_inserted={total_inserted}, total_skipped={total_skipped}"
                    )

            print(
                f"[Spider] Done: existing={existing_cnt}, crawled={total_crawled}, inserted={total_inserted}, skipped={total_skipped}"
            )

            return {
                "existing": int(existing_cnt),
                "crawled": int(total_crawled),
                "inserted": int(total_inserted),
                "skipped": int(total_skipped),
            }
        finally:
            try:
                await session.close()
            except Exception:
                pass
            try:
                await agen.aclose()
            except Exception:
                pass

    finally:
        try:
            driver.quit()
        except Exception:
            pass


# -----------------------------
# CLI debug
# -----------------------------

if __name__ == "__main__":
    # Example:
    #   python -m app.util.comment_spider wuhan145 8979
    import sys

    if len(sys.argv) < 3:
        print("Usage: python -m app.util.comment_spider <city_id> <sight_id(ctrip_id)> [max_pages]")
        raise SystemExit(1)

    _city = sys.argv[1]
    _sid = int(sys.argv[2])
    _pages = 300
    # __headless = True

    r = asyncio.run(crawl_and_store_comments(city_id=_city, sight_id=_sid, max_pages=_pages, headless=False))
    print(r)
