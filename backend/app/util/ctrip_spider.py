import argparse
import csv
import json
import random
import re
import time
from dataclasses import asdict, dataclass
from typing import Dict, List, Optional, Tuple

import requests
from lxml import etree

from sqlalchemy import MetaData, Table, create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.db.base import DATABASE_URL as PROJECT_DATABASE_URL
from app.db.models.sight import CtripSight

# --- Added for robust retry ---
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from requests.exceptions import ReadTimeout, ConnectionError as ReqConnectionError


@dataclass
class SightItem:
    # 城市维度（来自 cities 表）
    city_id: str
    city_name: str
    province: str

    # 业务主键
    ctrip_id: str

    # 景点基础信息
    name: str
    url: str

    # 列表页字段（字段名需与 ctrip_sights 表对齐）
    score: str
    heat_score: str
    price: str
    ranking_text: str
    location: str

    # 详情页字段
    address: str = ""
    description: str = ""
    comment_count_all: int = 0
    comment_count_good: int = 0
    comment_count_after_buy: int = 0
    comment_count_bad: int = 0
    cover_image_urls: List[str] = None


# name=name,
# score=score,
# heat=heat,
# comments=comments,
# price=price,
# ranking_text=ranking_text,
# location=location,
# url=url,

class CtripSightSpider:
    """携程攻略社区 - 城市景点列表爬虫

    目标页面示例：
      - https://you.ctrip.com/sight/shaoxing18.html
      - https://you.ctrip.com/sight/shaoxing18/s0-p2.html

    翻页规则（实测）：
      page=1  -> /sight/<city>.html  或 /sight/<city>/s0-p1.html
      page>=2 -> /sight/<city>/s0-p{page}.html

    说明：
      1) 携程的反爬较强，headers/cookie 需要尽量模拟浏览器。
      2) 如果返回验证码页/风控页，需要更新 cookie 或降低频率。
    """

    BASE = "https://you.ctrip.com"

    def __init__(
        self,
        city_id: str,
        city_name: str,
        province: str,
        max_pages: int = 5,
        start_page: Optional[int] = None,
        timeout: int = 15,
        min_delay: float = 0.1,
        max_delay: float = 0.3,
    ):
        self.city_id = city_id
        self.city_name = city_name
        self.province = province
        self.max_pages = max_pages
        self.start_page = start_page
        self.timeout = timeout
        self.min_delay = min_delay
        self.max_delay = max_delay
        self.session = requests.Session()
        self._mount_retry_adapter()
        self.headers = self._build_headers()
        self._warmup_session()

    # =========================
    # 1) Request / URL 组装
    # =========================
    def _build_headers(self) -> Dict[str, str]:
        return {
            "authority": "you.ctrip.com",
            "accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
            "accept-language": "zh-CN,zh;q=0.9",
            "cache-control": "no-cache",
            "pragma": "no-cache",
            "upgrade-insecure-requests": "1",
            "user-agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "referer": f"{self.BASE}/sight/{self.city_id}.html",
        }

    def _mount_retry_adapter(self) -> None:
        """为 Session 挂载带重试策略的 Adapter。

        说明：这里解决的是网络抖动/偶发超时，不等价于“被反爬”。
        """
        retry = Retry(
            total=3,
            connect=3,
            read=3,
            backoff_factor=0.8,
            status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods=("HEAD", "GET", "OPTIONS"),
            raise_on_status=False,
        )
        adapter = HTTPAdapter(max_retries=retry, pool_connections=20, pool_maxsize=20)
        self.session.mount("https://", adapter)
        self.session.mount("http://", adapter)

    def _warmup_session(self) -> None:
        url = f"{self.BASE}/sight/{self.city_id}.html"
        try:
            self.session.get(url, headers=self.headers, timeout=self.timeout)
        except Exception:
            pass

    def build_page_url(self, page: int) -> str:
        if page <= 1:
            return f"{self.BASE}/sight/{self.city_id}.html"
        return f"{self.BASE}/sight/{self.city_id}/s0-p{page}.html"
    @staticmethod
    def _extract_ctrip_id(url: str) -> str:
        if not url:
            return ""
        m = re.search(r"/(\d+)\.html", url)
        return m.group(1) if m else ""

    def _sleep(self) -> None:
        time.sleep(random.uniform(self.min_delay, self.max_delay))

    def fetch_html(self, url: str) -> str:
        """请求页面 HTML，并做基础风控识别。

        注意：requests 的 ReadTimeout 多数是网络抖动或服务端慢，不一定是反爬。
        """
        last_err: Optional[Exception] = None

        # 这里额外做一层“软重试”，即使 urllib3 Retry 已经生效，也能更稳定
        for attempt in range(1, 4):
            try:
                # timeout 支持 (connect, read)
                resp = self.session.get(
                    url,
                    headers=self.headers,
                    timeout=(5, self.timeout),
                )

                # 429/5xx 不直接 raise，交给我们统一处理
                if resp.status_code in (429, 500, 502, 503, 504):
                    raise RuntimeError(f"HTTP {resp.status_code}")

                resp.raise_for_status()
                html = resp.text

                # 风控/验证码识别（命中就抛错，方便你定位）
                risk_keywords = ["验证码", "安全验证", "访问受限", "系统检测到"]
                if any(k in html for k in risk_keywords):
                    raise RuntimeError(
                        "疑似触发携程风控/验证码页面。建议：降低请求频率、延长 sleep、或改用抓接口。"
                    )

                return html

            except (ReadTimeout, ReqConnectionError) as e:
                last_err = e
                print(f"[WARN] 网络超时/连接异常 attempt={attempt}/3: {url} -> {e}")
                # 轻微退避
                time.sleep(0.6 * attempt)
                continue

            except Exception as e:
                last_err = e
                # 其他异常（如 429/5xx/风控识别）也做一次退避重试
                print(f"[WARN] 请求失败 attempt={attempt}/3: {url} -> {e}")
                time.sleep(0.8 * attempt)
                continue

        raise RuntimeError(f"请求失败（已重试3次）：{url} -> {last_err}")

    @staticmethod
    def _to_int(text: str, default: int = 0) -> int:
        """把 '(7729)' / '7729' / '全部( 7729 )' 等文本中的数字提取出来"""
        if not text:
            return default
        digits = "".join([c for c in text if c.isdigit()])
        return int(digits) if digits else default

    @staticmethod
    def _extract_urls_from_style(style_list: List[str]) -> List[str]:
        """从 style='background-image:url(XXX)' 中提取图片链接（去重）"""
        urls: List[str] = []
        for s in style_list:
            if not s:
                continue
            m = re.search(r"url\((.*?)\)", s, flags=re.IGNORECASE)
            if not m:
                continue
            u = m.group(1).strip().strip('"').strip("'")
            if u and u not in urls:
                urls.append(u)
        return urls

    @staticmethod
    def _clean_text(text: str) -> str:
        """清理多余空白/换行"""
        return re.sub(r"\s+", " ", text or "").strip()

    def fetch_detail_html(self, url: str) -> str:
        """请求详情页 HTML"""
        return self.fetch_html(url)

    # =========================
    # 2) Parse 解析模块
    # =========================
    @staticmethod
    def _safe_first(node_list: List[str], default: str = "无") -> str:
        return node_list[0].strip() if node_list else default

    def parse_list_page(self, html: str) -> List[SightItem]:
        tree = etree.HTML(html)

        card_items = tree.xpath('//div[contains(@class, "baseInfoModule_box")]')
        if not card_items:
            card_items = tree.xpath('//div[contains(@class, "sight" ) and contains(@class, "card")]')

        sight_list: List[SightItem] = []

        for item in card_items:
            name = self._safe_first(item.xpath('.//div[contains(@class, "titleModule_name")]//a/text()'))
            url_list = item.xpath('.//div[contains(@class, "titleModule_name")]//a/@href')
            if url_list:
                href = url_list[0]
                url = href if href.startswith("http") else f"{self.BASE}{href}"
            else:
                url = "无"
            ranking_text = self._safe_first(
                item.xpath('.//span[contains(@class, "rankInfoModule_rank_desc_text")]/text()')
            )
            heat_score = self._safe_first(item.xpath('.//span[contains(@class, "commentInfoModule_heat-score_value")]/text()'))
            score = self._safe_first(item.xpath('.//span[contains(@class, "commentInfoModule_comment-score_value")]/text()'))
            location_parts = item.xpath('.//div[contains(@class, "distanceView_box")]//text()')
            location = "".join([p.strip() for p in location_parts if p and p.strip()]) or "无"
            price_parts = item.xpath('.//div[contains(@class, "priceView_real-price-view")]//text()')
            price = "".join([p.strip() for p in price_parts if p and p.strip()]) or "无"

            ctrip_id = self._extract_ctrip_id(url)

            sight_list.append(
                SightItem(
                    city_id=self.city_id,
                    city_name=self.city_name,
                    province=self.province,
                    ctrip_id=ctrip_id,
                    name=name,
                    score=score,
                    heat_score=heat_score,
                    price=price,
                    ranking_text=ranking_text,
                    location=location,
                    url=url,
                )
            )

        return sight_list

    def parse_detail_page(self, html: str) -> Dict[str, object]:
        """解析景点详情页：地址、介绍、评论数量、封面图列表等"""
        tree = etree.HTML(html)

        # 1) address 地址：<div class="baseInfoContent"> 下的 <p class="baseInfoText">...
        address = self._safe_first(
            tree.xpath('//div[contains(@class,"baseInfoContent")]//p[contains(@class,"baseInfoText")]/text()'),
            default="",
        )

        # 2) description 介绍：把 p 内部所有文本（含 span）拼成一整段
        desc_ps = tree.xpath(
            '//div[contains(@class,"moduleContent")]'
            '//div[contains(@class,"LimitHeightText")]'
            '//p'
        )
        if desc_ps:
            raw_desc = "".join(desc_ps[0].xpath('.//text()'))
            description = self._clean_text(raw_desc)
        else:
            description = ""

        # 3) 评论数量：全部/好评/消费后评价/差评
        # 注意：lxml 不能用 /string(.)，需要先取到 span 再拼 text
        tag_spans = tree.xpath('//div[contains(@class,"hotTags")]//span[contains(@class,"hotTag")]')
        tag_texts: List[str] = []
        for sp in tag_spans:
            tag_texts.append("".join(sp.xpath('.//text()')))

        counts = {
            "all": 0,
            "good": 0,
            "after_buy": 0,
            "bad": 0,
        }
        for t in tag_texts:
            t_clean = "".join(t.split())  # 去除空白
            if not t_clean:
                continue
            if "全部" in t_clean:
                counts["all"] = self._to_int(t_clean)
            elif "好评" in t_clean:
                counts["good"] = self._to_int(t_clean)
            elif "消费后评价" in t_clean:
                counts["after_buy"] = self._to_int(t_clean)
            elif "差评" in t_clean:
                counts["bad"] = self._to_int(t_clean)

        # 4) cover_image_urls：拿到所有封面图链接（优先缩略图 swiperThumbnailItem 的 background-image）
        thumb_styles = tree.xpath(
            '//div[contains(@class,"baseInfoModule")]//div[contains(@class,"swiperThumbnail")]'
            '//div[contains(@class,"swiperThumbnailItem")]/@style'
        )
        main_styles = tree.xpath(
            '//div[contains(@class,"baseInfoModule")]//div[contains(@class,"swiperMain")]'
            '//div[contains(@class,"swiperItem")]/@style'
        )

        cover_image_urls = self._extract_urls_from_style(thumb_styles)
        if not cover_image_urls:
            cover_image_urls = self._extract_urls_from_style(main_styles)

        return {
            "address": address,
            "description": description,
            "comment_count_all": counts["all"],
            "comment_count_good": counts["good"],
            "comment_count_after_buy": counts["after_buy"],
            "comment_count_bad": counts["bad"],
            "cover_image_urls": cover_image_urls,
        }

    def enrich_with_detail(self, item: SightItem) -> SightItem:
        """把详情页字段补充到 SightItem"""
        if not item.url or item.url == "无":
            return item

        html = self.fetch_detail_html(item.url)
        detail = self.parse_detail_page(html)

        item.address = detail.get("address", "")
        item.description = detail.get("description", "")
        item.comment_count_all = int(detail.get("comment_count_all", 0) or 0)
        item.comment_count_good = int(detail.get("comment_count_good", 0) or 0)
        item.comment_count_after_buy = int(detail.get("comment_count_after_buy", 0) or 0)
        item.comment_count_bad = int(detail.get("comment_count_bad", 0) or 0)
        item.cover_image_urls = detail.get("cover_image_urls", [])

        return item

    # =========================
    # 3) Pagination 翻页模块
    # =========================
    def crawl(self) -> List[SightItem]:
        """抓取所有页面并返回全部结果（如果你不想占用内存，可在 main 里按页入库）。"""
        all_items: List[SightItem] = []

        start = int(self.start_page) if self.start_page else 1
        for page in range(start, self.max_pages + 1):
            page_url = self.build_page_url(page)
            print(f"[INFO] Fetch list page={page}: {page_url}")

            try:
                html = self.fetch_html(page_url)
            except Exception as e:
                print(f"[WARN] 列表页请求失败，跳过该页：page={page} url={page_url} -> {e}")
                self._sleep()
                continue

            page_items = self.parse_list_page(html)

            if not page_items:
                print(f"[WARN] page={page} 未解析到列表数据，停止翻页。")
                break

            print(f"[INFO] page={page} 列表解析成功：{len(page_items)} 条，开始抓取详情页...")

            enriched: List[SightItem] = []
            for it in page_items:
                try:
                    enriched.append(self.enrich_with_detail(it))
                except Exception as e:
                    print(f"[WARN] 详情页解析失败: {it.url} -> {e}")
                    enriched.append(it)

                self._sleep()

            all_items.extend(enriched)
            print(f"[INFO] page={page} 完成：本页={len(enriched)}，累计={len(all_items)}")
            self._sleep()

        return all_items

    def crawl_and_upsert(self, engine) -> int:
        """按页抓取（每页约 10 条），每页详情解析完成后立刻入库，避免一次性积累到内存里。"""
        total_written = 0

        start = int(self.start_page) if self.start_page else 1
        for page in range(start, self.max_pages + 1):
            page_url = self.build_page_url(page)
            print(f"[INFO] Fetch list page={page}: {page_url}")

            try:
                html = self.fetch_html(page_url)
            except Exception as e:
                print(f"[WARN] 列表页请求失败，跳过该页：page={page} url={page_url} -> {e}")
                self._sleep()
                continue

            page_items = self.parse_list_page(html)

            if not page_items:
                print(f"[WARN] page={page} 未解析到列表数据，停止翻页。")
                break

            print(f"[INFO] page={page} 列表解析成功：{len(page_items)} 条，开始抓取详情页...")

            enriched: List[SightItem] = []
            for it in page_items:
                try:
                    enriched.append(self.enrich_with_detail(it))
                except Exception as e:
                    print(f"[WARN] 详情页解析失败: {it.url} -> {e}")
                    enriched.append(it)

                self._sleep()

            written = upsert_ctrip_sights(engine, enriched)
            total_written += written

            print(
                f"[OK] page={page} 入库完成：本页写入={written}，累计写入={total_written}"
            )
            self._sleep()

        return total_written

# ==== DB helpers ====

def _normalize_database_url(url: str) -> str:
    if url.startswith("mysql+aiomysql://"):
        return url.replace("mysql+aiomysql://", "mysql+pymysql://", 1)
    return url


def load_city_by_name(engine, city_name: str) -> Tuple[str, str, str]:
    md = MetaData()
    cities = Table("cities", md, autoload_with=engine)

    stmt = (
        select(cities.c.city_id, cities.c.city_name, cities.c.province)
        .where(cities.c.city_name == city_name)
        .limit(1)
    )

    with engine.connect() as conn:
        row = conn.execute(stmt).first()

    if not row:
        raise ValueError(f"未找到城市：{city_name}")

    return str(row[0]), str(row[1]), str(row[2])


def upsert_ctrip_sights(engine, items: List[SightItem]) -> int:
    """ORM Upsert：按 (city_id, ctrip_id) 唯一键更新或插入。"""
    if not items:
        return 0

    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    written = 0

    def _to_float(v, default=0.0):
        try:
            if v is None:
                return default
            s = str(v).strip()
            if s in ("", "无"):
                return default
            return float(s)
        except Exception:
            return default

    with SessionLocal() as db:  # type: Session
        for it in items:
            d = asdict(it)

            # ==== 类型与字段对齐 ====
            try:
                ctrip_id = int(d.get("ctrip_id") or 0)
            except Exception:
                ctrip_id = 0

            score = _to_float(d.get("score"), 0.0)
            heat_score = _to_float(d.get("heat_score"), 0.0)

            # cover_image_urls -> JSON string
            cover = d.get("cover_image_urls")
            if cover is None:
                cover_json = json.dumps([], ensure_ascii=False)
            elif isinstance(cover, list):
                cover_json = json.dumps(cover, ensure_ascii=False)
            else:
                cover_json = str(cover)

            # 统一清理 "无"
            def _none_if_wu(x):
                return None if x in ("无", "") else x

            payload = {
                "city_id": d.get("city_id"),
                "city_name": d.get("city_name"),
                "province": d.get("province"),
                "url": _none_if_wu(d.get("url")),
                "ctrip_id": ctrip_id,
                "name": d.get("name"),
                "address": _none_if_wu(d.get("address")),
                "score": score,
                "ranking_text": _none_if_wu(d.get("ranking_text")),
                "price": _none_if_wu(d.get("price")),
                "location": _none_if_wu(d.get("location")),
                "description": d.get("description") or None,
                "cover_image_urls": cover_json,
                "comment_count_all": int(d.get("comment_count_all") or 0),
                "comment_count_good": int(d.get("comment_count_good") or 0),
                "comment_count_after_buy": int(d.get("comment_count_after_buy") or 0),
                "comment_count_bad": int(d.get("comment_count_bad") or 0),
                "heat_score": heat_score,
            }

            # ==== Upsert by (city_id, ctrip_id) ====
            existing = (
                db.query(CtripSight)
                .filter(CtripSight.city_id == payload["city_id"], CtripSight.ctrip_id == payload["ctrip_id"])
                .first()
            )

            if existing:
                for k, v in payload.items():
                    setattr(existing, k, v)
            else:
                db.add(CtripSight(**payload))

            written += 1

        db.commit()

    return written

# =========================
# 4) Export 导出模块
# =========================

def append_to_csv(items: List[SightItem], path: str) -> None:
    """把一批（通常是一页）数据追加写入 CSV。首次写入会自动写表头。

    cover_image_urls 以 JSON 字符串写入，避免在 CSV 中被拆列。
    """
    if not items:
        return

    # 统一字段顺序（表头）
    fieldnames = list(asdict(items[0]).keys())

    # 文件是否存在/是否为空：决定是否写表头
    try:
        with open(path, "r", encoding="utf-8-sig") as _:
            file_exists = True
    except FileNotFoundError:
        file_exists = False

    with open(path, "a", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        if not file_exists:
            writer.writeheader()

        for it in items:
            row = asdict(it)
            # cover_image_urls 转成 JSON 字符串
            if row.get("cover_image_urls") is None:
                row["cover_image_urls"] = "[]"
            elif isinstance(row.get("cover_image_urls"), list):
                row["cover_image_urls"] = json.dumps(row["cover_image_urls"], ensure_ascii=False)

            writer.writerow(row)




if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="携程城市景点爬虫（写入 ctrip_sights 表）")
    parser.add_argument("--city", required=True, help="城市名称（cities.city_name），例如：绍兴")
    parser.add_argument("--pages", type=int, default=300, help="最大翻页数（默认300）")
    parser.add_argument(
        "--start-page",
        type=int,
        default=None,
        help="起始页（默认不指定=从第1页开始；例如 10 表示从第10页开始爬取）",
    )
    args = parser.parse_args()

    if args.start_page is not None and args.start_page < 1:
        raise SystemExit("--start-page 必须 >= 1")
    if args.pages < 1:
        raise SystemExit("--pages 必须 >= 1")
    if args.start_page is not None and args.start_page > args.pages:
        raise SystemExit("--start-page 不能大于 --pages")

    db_url = _normalize_database_url(PROJECT_DATABASE_URL)
    engine = create_engine(db_url, pool_pre_ping=True)

    city_id, city_name, province = load_city_by_name(engine, args.city)
    print(f"[INFO] 城市解析：{city_name} -> {city_id}（{province}）")

    spider = CtripSightSpider(
        city_id=city_id,
        city_name=city_name,
        province=province,
        max_pages=args.pages,
        start_page=args.start_page,
        timeout=25,
        min_delay=0.1,
        max_delay=0.3,
    )

    n = spider.crawl_and_upsert(engine)
    if n <= 0:
        print("[FAIL] 没有写入任何数据")
        raise SystemExit(2)

    print(f"[OK] 写入完成：rows={n}")