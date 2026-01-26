"""comment_spider.py

携程景点评论爬虫（移动端接口）

目标：抓取携程景点评论并写入 MySQL comments 表（SQLAlchemy ORM）

target_url 口径：
  https://you.ctrip.com/sight/{city_id}/{ctrip_id}.html?scene=online

用法：
  python -m app.util.comment_spider --city 绍兴 --ctrip_id 2189 --pages 10
  # 或手动指定：--tags good bad / --tag all

tag 说明：
  all=全部(0) good=好评(-11) bad=差评(-12) consumed=消费后评价(-22)

小样本（差评/消费后评价）常见问题：
  - 翻页超出末页后会返回“重复页数据”
  - 本脚本会在检测到“重复页”或“末页（items < page_size）”后自动停止翻页
"""

from __future__ import annotations

import argparse
import hashlib
import os
import random
import re
import time
from datetime import datetime, date
from typing import Dict, List, Optional, Tuple

import requests
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.db.base import DATABASE_URL
from app.db.models.sight import Comment, CtripSight


def _make_sync_mysql_url(url: str) -> str:
    """将项目里的异步 MySQL URL 转为同步 pymysql URL，避免 MissingGreenlet。"""
    u = (url or "").strip()
    if not u:
        return ""

    # 常见异步驱动：aiomysql / asyncmy
    u = u.replace("mysql+aiomysql://", "mysql+pymysql://")
    u = u.replace("mysql+asyncmy://", "mysql+pymysql://")

    # 如果没写 driver（mysql://），补上 pymysql
    if u.startswith("mysql://"):
        u = u.replace("mysql://", "mysql+pymysql://", 1)

    return u


def build_sync_session_local() -> sessionmaker:
    """构建同步 SQLAlchemy SessionLocal。

    说明：本脚本是同步 requests + 同步 ORM。
    项目主服务使用 mysql+aiomysql（异步驱动），直接复用会触发 MissingGreenlet。
    """
    raw_url = (DATABASE_URL or "").strip()
    if not raw_url:
        raise RuntimeError("DATABASE_URL 未配置（请检查 app/db/base.py 或环境变量）")

    sync_url = _make_sync_mysql_url(raw_url)
    if not sync_url:
        raise RuntimeError("DATABASE_URL 无法转换为同步 pymysql URL")

    engine = create_engine(
        sync_url,
        pool_pre_ping=True,
        pool_recycle=3600,
        future=True,
    )

    return sessionmaker(bind=engine, autocommit=False, autoflush=False, future=True)


class CtripCommentSpider:
    BASE = "https://you.ctrip.com"
    MOBILE_BASE = "https://m.ctrip.com"
    MOBILE_API_PATH = "/restapi/soa2/13444/json/getCommentCollapseList"

    def __init__(
        self,
        timeout: int = 15,
        # min_delay: float = 0.2,
        # max_delay: float = 0.4,
        cookie: Optional[str] = None,
    ):
        self.timeout = timeout
        # self.min_delay = min_delay
        # self.max_delay = max_delay

        self.session = requests.Session()
        self.headers = self._build_headers(cookie=cookie)

    def _build_headers(self, cookie: Optional[str] = None) -> Dict[str, str]:
        headers = {
            "authority": "you.ctrip.com",
            "accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
            "accept-language": "zh-CN,zh;q=0.9",
            "cache-control": "no-cache",
            "pragma": "no-cache",
            "upgrade-insecure-requests": "1",
            "user-agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "referer": f"{self.BASE}/sight/shaoxing18.html",
        }

        env_cookie = os.environ.get("CTRIP_COOKIE")
        if cookie:
            headers["cookie"] = cookie
        elif env_cookie:
            headers["cookie"] = env_cookie
        else:
            # 允许空 cookie：多数情况下移动端接口仍可用
            headers["cookie"] = ""

        return headers

    @staticmethod
    def build_target_url(city_id: str, ctrip_id: int) -> str:
        return f"https://you.ctrip.com/sight/{city_id}/{ctrip_id}.html?scene=online"

    @staticmethod
    def _dedup_key(city_id: str, sight_id: int, user_name: str, publish_date: str, content: str) -> str:
        raw = f"{city_id}|{sight_id}|{user_name}|{publish_date}|{content}".encode("utf-8", errors="ignore")
        return hashlib.md5(raw).hexdigest()

    @staticmethod
    def _gen_cid(length: int = 20) -> str:
        return "".join(str(random.randint(0, 9)) for _ in range(length))

    @staticmethod
    def _gen_trace_id(cid: str) -> str:
        ts = int(time.time() * 1000)
        suffix = random.randint(100000, 999999)
        return f"{cid}-{ts}-{suffix}"

    def _build_mobile_headers(self, cid: str, trace_id: str) -> Dict[str, str]:
        headers = {
            "accept": "application/json, text/plain, */*",
            "accept-language": "zh-CN,zh;q=0.9",
            "content-type": "application/json;charset=UTF-8",
            "origin": self.MOBILE_BASE,
            "referer": f"{self.MOBILE_BASE}/webapp/you/",
            "user-agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 16_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.6 Mobile/15E148 Safari/604.1",
            "x-traceid": trace_id,
        }

        if self.headers.get("cookie"):
            headers["cookie"] = self.headers["cookie"]

        return headers

    # def _sleep(self) -> None:
    #     time.sleep(random.uniform(self.min_delay, self.max_delay))

    def fetch_mobile_comment_json(
        self,
        poi_id: int,
        page_index: int = 1,
        page_size: int = 10,
        sort_type: int = 3,
        channel_type: int = 2,
        source_type: int = 1,
        collapse_type: int = 0,
        comment_tag_id: int = 0,
        star_type: int = 0,
    ) -> Dict:
        """请求携程移动端评论接口并返回 JSON（dict）。"""

        cid = self._gen_cid()
        trace_id = self._gen_trace_id(cid)

        url = f"{self.MOBILE_BASE}{self.MOBILE_API_PATH}"
        params = {"_fxpcqlniredt": cid, "x-traceID": trace_id}

        payload = {
            "arg": {
                "channelType": channel_type,
                "collapseType": collapse_type,
                "commentTagId": comment_tag_id,
                "pageIndex": page_index,
                "pageSize": page_size,
                "poiId": poi_id,
                "sourceType": source_type,
                "sortType": sort_type,
                "starType": star_type,
            },
            "head": {
                "cid": cid,
                "ctok": "",
                "cver": "1.0",
                "lang": "01",
                "sid": "8888",
                "syscode": "09",
                "auth": "",
                "xsid": "",
                "extension": [],
            },
        }

        headers = self._build_mobile_headers(cid=cid, trace_id=trace_id)

        resp = self.session.post(url, params=params, headers=headers, json=payload, timeout=self.timeout)
        resp.raise_for_status()

        try:
            data = resp.json()
        except Exception as e:
            raise RuntimeError(f"移动端接口返回非 JSON，可能触发风控：{e}\ntext={resp.text[:300]}")

        if not isinstance(data, dict) or data.get("code") != 200:
            raise RuntimeError(
                f"移动端接口返回异常：code={data.get('code')} msg={data.get('msg')}\nraw={str(data)[:300]}"
            )

        return data

    def crawl_mobile_one_page(
        self,
        poi_id: int,
        page_index: int = 1,
        page_size: int = 10,
        sort_type: int = 3,
        comment_tag_id: int = 0,
    ) -> List[Dict]:
        data = self.fetch_mobile_comment_json(
            poi_id=poi_id,
            page_index=page_index,
            page_size=page_size,
            sort_type=sort_type,
            comment_tag_id=comment_tag_id,
        )
        # self._sleep()
        return (data.get("result") or {}).get("items") or []

    @staticmethod
    def _extract_date_from_publish_tag(publish_type_tag: str) -> str:
        if not publish_type_tag:
            return ""
        m = re.search(r"\d{4}-\d{2}-\d{2}", publish_type_tag)
        return m.group(0) if m else ""

    @staticmethod
    def _unique_list(items: List[str]) -> List[str]:
        out: List[str] = []
        for x in items or []:
            if x and x not in out:
                out.append(x)
        return out

    def mobile_item_to_row(self, item: Dict) -> Dict:
        user_info = item.get("userInfo") or {}
        images = item.get("images") or []
        # print(item)

        publish_type_tag = item.get("publishTypeTag") or ""
        publish_date = self._extract_date_from_publish_tag(publish_type_tag)

        ip_located = item.get("ipLocatedName") or ""

        img_urls: List[str] = []
        for img in images:
            if not isinstance(img, dict):
                continue
            src = (img.get("imageSrcUrl") or "").strip()
            thumb = (img.get("imageThumbUrl") or "").strip()
            if src:
                img_urls.append(src)
            elif thumb:
                img_urls.append(thumb)

        img_urls = self._unique_list(img_urls)

        avatar = (user_info.get("userImage") or "").strip()

        return {
            "comment_id": item.get("commentId") or "",
            "user_avatar_url": avatar,
            "user_name": user_info.get("userNick") or "",
            "user_score": float(item.get("score") or 0),
            "comment_date": publish_date,
            "address_ip": ip_located,
            "content": (item.get("content") or "").replace("\n", " ").strip(),
            "img_urls": ",".join(img_urls),
        }


    def crawl_mobile_pages_stream(
        self,
        poi_id: int,
        max_pages: int = 300,
        page_size: int = 10,
        sort_type: int = 3,
        comment_tag_id: int = 0,
    ):
        """逐页抓取（stream），并做“末页/重复页”自动停止。

        返回：生成器，每次 yield (page_index, rows_in_page)
        """

        seen_comment_ids: set[str] = set()

        for page_index in range(1, max_pages + 1):
            items = self.crawl_mobile_one_page(
                poi_id=poi_id,
                page_index=page_index,
                page_size=page_size,
                sort_type=sort_type,
                comment_tag_id=comment_tag_id,
            )

            if not items:
                print(f"[INFO] page {page_index}: 0 items，停止翻页")
                break

            page_comment_ids: List[str] = []
            for it in items:
                cid = str((it.get("commentId") or "")).strip()
                if cid:
                    page_comment_ids.append(cid)

            # 小样本经常出现：后续页重复返回同一批 commentId
            if page_comment_ids and all(cid in seen_comment_ids for cid in page_comment_ids):
                print(f"[INFO] page {page_index}: 检测到重复页（commentId 全部已出现），停止翻页")
                break

            for cid in page_comment_ids:
                seen_comment_ids.add(cid)

            rows_in_page: List[Dict] = []
            for it in items:
                try:
                    rows_in_page.append(self.mobile_item_to_row(it))
                except Exception as e:
                    print(f"[WARN] 解析 item 失败：{e}")

            # print(f"[INFO] page {page_index}: {len(items)} items")
            yield page_index, rows_in_page

            if len(items) < page_size:
                print(f"[INFO] page {page_index}: items<{page_size}，疑似末页，停止翻页")
                break


def get_city_and_sight_from_ctrip_sights(db: Session, city_name: str, ctrip_id: int) -> Tuple[str, str, Optional[str]]:
    """通过 ctrip_sights 表查询城市信息（不依赖 cities 表）。"""

    stmt = (
        select(CtripSight)
        .where(CtripSight.city_name == city_name)
        .where(CtripSight.ctrip_id == ctrip_id)
        .limit(1)
    )
    row = db.execute(stmt).scalars().first()
    if not row:
        raise RuntimeError(f"ctrip_sights 表中找不到 city_name={city_name}, ctrip_id={ctrip_id} 的记录，请先爬取景点表")

    return row.city_id, row.city_name, row.province


def parse_date_safe(s: str) -> Optional[date]:
    s = (s or "").strip()
    if not s:
        return None
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except Exception:
        return None


# =================== 新增 poiId 解析辅助函数 ===================

def _extract_poi_id_from_html(html: str) -> Optional[int]:
    """从携程景点详情页 HTML 中提取移动端接口所需的 poiId。

    注意：移动端评论接口 `poiId` 不一定等于 URL 中的 ctrip_id。
    """
    if not html:
        return None

    patterns = [
        r'"poiId"\s*:\s*(\d+)',
        r'poiId\s*[:=]\s*(\d+)',
        r'"poiID"\s*:\s*(\d+)',
        r'poiID\s*[:=]\s*(\d+)',
        r'\bpoiId\b.*?(\d{4,})',
    ]

    for pat in patterns:
        m = re.search(pat, html)
        if m:
            try:
                return int(m.group(1))
            except Exception:
                continue

    return None


def resolve_poi_id(spider: CtripCommentSpider, city_id: str, ctrip_id: int) -> int:
    """优先从详情页解析 poiId，解析失败则退回使用 ctrip_id。"""
    try:
        url = CtripCommentSpider.build_target_url(city_id=city_id, ctrip_id=ctrip_id)
        resp = spider.session.get(url, headers=spider.headers, timeout=spider.timeout)
        resp.raise_for_status()
        poi_id = _extract_poi_id_from_html(resp.text)
        if poi_id:
            return poi_id
    except Exception as e:
        print(f"[WARN] 解析 poiId 失败，将退回使用 ctrip_id。err={e}")

    return int(ctrip_id)


def upsert_comments(db: Session, city_id: str, sight_id: int, rows: List[Dict]) -> int:
    """按近似唯一键查重插入（避免重复页/重复抓取导致数据膨胀）。"""

    inserted = 0
    seen_keys: set[str] = set()

    for r in rows:
        user_name = (r.get("user_name") or "").strip()
        content = (r.get("content") or "").strip()
        publish_date = (r.get("comment_date") or "").strip()

        if not content:
            continue

        k = CtripCommentSpider._dedup_key(city_id, sight_id, user_name, publish_date, content)
        if k in seen_keys:
            continue
        seen_keys.add(k)

        dt = parse_date_safe(publish_date)

        # 查重：同景点 + 同用户 + 同日期 + 同内容（近似唯一）
        stmt = (
            select(Comment.id)
            .where(Comment.city_id == city_id)
            .where(Comment.sight_id == sight_id)
            .where(Comment.user_name == (user_name or None))
            .where(Comment.comment_date == dt)
            .where(Comment.content == content)
            .limit(1)
        )
        exists_id = db.execute(stmt).scalar_one_or_none()
        if exists_id is not None:
            continue

        obj = Comment(
            city_id=city_id,
            sight_id=sight_id,
            user_avatar_url=(r.get("user_avatar_url") or "").strip() or None,
            user_name=user_name or None,
            content=content,
            img_urls=(r.get("img_urls") or "").strip() or None,
            user_score=float(r.get("user_score") or 0) if r.get("user_score") is not None else None,
            comment_date=dt,
            address_ip=(r.get("address_ip") or "").strip() or None,
        )
        db.add(obj)
        inserted += 1

    if inserted:
        db.commit()

    return inserted


def main() -> None:
    parser = argparse.ArgumentParser(description="携程景点评论爬虫（移动端接口），入库到 comments 表")
    parser.add_argument("--city", required=True, help="城市名称（ctrip_sights.city_name），如 绍兴")
    parser.add_argument(
        "--ctrip_id",
        required=True,
        type=int,
        help="携程景点ID（ctrip_sights.ctrip_id / comments.sight_id）",
    )
    # 默认不抓 all（all 里几乎全是好评），默认抓 good + bad 更客观
    parser.add_argument(
        "--tags",
        nargs="+",
        default=["good", "bad"],
        choices=["all", "good", "bad", "consumed"],
        help="评论类别（可多选）。默认抓 good bad",
    )
    # 兼容旧参数：如果传了 --tag，则覆盖 --tags
    parser.add_argument(
        "--tag",
        default=None,
        choices=["all", "good", "bad", "consumed"],
        help="评论类别（单选，兼容旧用法；优先级高于 --tags）",
    )
    parser.add_argument("--pages", type=int, default=300, help="最大翻页数（会自动检测重复页/末页停止）")
    parser.add_argument("--page_size", type=int, default=10, help="每页条数")

    args = parser.parse_args()

    COMMENT_TAGS = {"all": 0, "good": -11, "bad": -12, "consumed": -22}

    # 统一成要抓取的 tag 列表：默认 good+bad；如果传了 --tag 则覆盖
    selected_tags = list(getattr(args, "tags", []) or [])
    if getattr(args, "tag", None):
        selected_tags = [args.tag]
    # 去重并保持顺序
    _seen = set()
    selected_tags = [t for t in selected_tags if not (t in _seen or _seen.add(t))]

    SessionLocalSync = build_sync_session_local()

    with SessionLocalSync() as db:
        city_id, city_name, province = get_city_and_sight_from_ctrip_sights(db, args.city, args.ctrip_id)
        target_url = CtripCommentSpider.build_target_url(city_id=city_id, ctrip_id=args.ctrip_id)

        print(f"[INFO] city={city_name}({city_id}) province={province} sight_id={args.ctrip_id}")
        print(f"[INFO] target_url={target_url}")

        spider = CtripCommentSpider(timeout=15, cookie=None)

        poi_id = resolve_poi_id(spider=spider, city_id=city_id, ctrip_id=args.ctrip_id)
        print(f"[INFO] resolved poi_id={poi_id} (ctrip_id={args.ctrip_id})")

        total_rows = 0
        total_inserted = 0
        buf: List[Dict] = []

        # 每 10 页入库一次
        flush_every_pages = 10

        for tag in selected_tags:
            print(f"[INFO] start crawl tag={tag} commentTagId={COMMENT_TAGS[tag]}")

            for page_index, rows_in_page in spider.crawl_mobile_pages_stream(
                poi_id=poi_id,
                max_pages=args.pages,
                page_size=args.page_size,
                sort_type=3,
                comment_tag_id=COMMENT_TAGS[tag],
            ):
                if rows_in_page:
                    buf.extend(rows_in_page)
                    total_rows += len(rows_in_page)

                if page_index % flush_every_pages == 0 and buf:
                    inserted = upsert_comments(db, city_id=city_id, sight_id=args.ctrip_id, rows=buf)
                    total_inserted += inserted
                    print(f"[INFO] flush@page={page_index}: buffer={len(buf)} inserted={inserted}")
                    buf = []

            # 每个 tag 结束后，把缓冲刷掉，避免不同 tag 之间混在同一个 buffer
            if buf:
                inserted = upsert_comments(db, city_id=city_id, sight_id=args.ctrip_id, rows=buf)
                total_inserted += inserted
                print(f"[INFO] flush@end(tag={tag}): buffer={len(buf)} inserted={inserted}")
                buf = []

        print(f"[OK] 本次抓取 {total_rows} 条，入库新增 {total_inserted} 条")


if __name__ == "__main__":
    main()