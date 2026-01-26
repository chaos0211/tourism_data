from sqlalchemy.orm import Session
from sqlalchemy import func, desc, case
from sqlalchemy.sql import expression
from typing import List, Optional
from datetime import datetime
from dateutil.relativedelta import relativedelta
from app.db.models.sight import CtripSight, Comment

import re
import statistics
from collections import Counter
from typing import Any, Dict, List, Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession



# -----------------------------
# Analytics Services (API 层只负责接参 + return)
# -----------------------------


class AnalysisService:

    @staticmethod
    def get_city_overview(db: Session) -> List[dict]:
        """
        获取各城市的旅游数据概览
        """
        # 联表查询并聚合
        results = db.query(
            CtripSight.city_name,
            func.count(CtripSight.id).label("sight_count"),
            func.avg(CtripSight.heat_score).label("avg_heat"),
            func.avg(CtripSight.score).label("avg_score"),
            func.sum(CtripSight.comment_count_all).label("total_comments")
        ).group_by(CtripSight.city_id, CtripSight.city_name) \
            .order_by(desc("total_comments")) \
            .all()

        return [
            {
                "city_name": r.city_name,
                "sight_count": r.sight_count,
                "avg_heat": round(r.avg_heat or 0, 2),
                "avg_score": round(r.avg_score or 0, 2),
                "total_comments": int(r.total_comments or 0)
            }
            for r in results
        ]


    # --- 新增：城市热度分析页（榜单/地图/趋势） ---

    @staticmethod
    def get_city_heat_summary(
        db: Session,
        limit: int = 20,
        sort: str = "hot_index",
        province: Optional[str] = None,
    ) -> List[dict]:
        """城市热度榜单（用于右侧榜单 + 作为地图/筛选的基础数据）。

        指标口径：
        - sight_count: 城市景点数量（sights 行数）
        - comment_sum: 城市总评论数（SUM(sights.comment_count_all)）
        - heat_sum: 城市总热度（SUM(sights.heat_score)）
        - heat_avg: 城市平均热度（AVG(sights.heat_score)）
        - score_avg: 城市平均评分（AVG(sights.score)）
        - hot_index: 归一化综合热度指数（默认排序字段）
        """
        q = db.query(
            CtripSight.city_id.label("city_id"),
            CtripSight.city_name.label("city_name"),
            CtripSight.province.label("province"),
            func.count(CtripSight.id).label("sight_count"),
            func.coalesce(func.sum(CtripSight.comment_count_all), 0).label("comment_sum"),
            func.coalesce(func.sum(CtripSight.heat_score), 0.0).label("heat_sum"),
            func.coalesce(func.avg(CtripSight.heat_score), 0.0).label("heat_avg"),
            func.coalesce(func.avg(CtripSight.score), 0.0).label("score_avg"),
        )

        if province:
            q = q.filter(CtripSight.province == province)

        q = q.group_by(CtripSight.city_id, CtripSight.city_name, CtripSight.province)
        rows = q.all()
        if not rows:
            return []

        def _minmax(vals: List[float]) -> List[float]:
            mn = min(vals)
            mx = max(vals)
            if mx == mn:
                return [0.0 for _ in vals]
            return [(v - mn) / (mx - mn) for v in vals]

        heat_sums = [float(r.heat_sum or 0.0) for r in rows]
        comment_sums = [float(r.comment_sum or 0) for r in rows]
        sight_counts = [float(r.sight_count or 0) for r in rows]

        heat_n = _minmax(heat_sums)
        comment_n = _minmax(comment_sums)
        sight_n = _minmax(sight_counts)

        hot_index_list = [0.5 * heat_n[i] + 0.3 * comment_n[i] + 0.2 * sight_n[i] for i in range(len(rows))]

        items: List[dict] = []
        for i, r in enumerate(rows):
            hi = float(hot_index_list[i])
            items.append({
                "city_id": r.city_id,
                "city_name": r.city_name,
                "province": r.province,
                "sight_count": int(r.sight_count or 0),
                "comment_sum": int(r.comment_sum or 0),
                "heat_sum": float(r.heat_sum or 0.0),
                "heat_avg": float(r.heat_avg or 0.0),
                "score_avg": float(r.score_avg or 0.0),
                "hot_index": hi,
                "hot_index_100": round(hi * 100.0, 2),
            })

        sort_key = sort if sort in {"hot_index", "hot_index_100", "heat_sum", "comment_sum", "sight_count"} else "hot_index"
        items.sort(key=lambda x: x.get(sort_key, 0), reverse=True)
        return items[:limit]


    @staticmethod
    def get_province_heat_map(db: Session, metric: str = "hot_index") -> List[dict]:
        """省份热力图数据（适配 ECharts china.json 省级地图）。

        目标：让地图“合理点亮”并与 geojson 的省级名称对齐。

        - 有数据的省份：按城市聚合得到 value（默认 hot_index -> 0~100）。
        - 无数据但在 cities 表中出现的省份：用 20~50 的确定性伪随机补齐。

        返回格式：[{'name': '湖北省', 'value': 37.21}, ...]
        """
        m = metric if metric in {"hot_index", "heat_sum", "comment_sum", "sight_count", "hot_index_100"} else "hot_index"

        # 1) 真实城市热度（仅 sights 有数据的城市）
        cities = AnalysisService.get_city_heat_summary(db=db, limit=100000, sort="hot_index", province=None)

        # 2) 省份全集（来自 cities 表，确保地图全亮）
        all_city_rows = db.query(CtripSight.city_name, CtripSight.province).distinct().all()

        def _norm_province_name(province: Optional[str], city_name: Optional[str]) -> str:
            """把 DB 的 province 值转成 china.json 使用的标准省级名称。"""
            prov = (province or "未知").strip()
            cname = (city_name or "").strip()

            # 直辖市：用城市名 + 市（北京市/上海市/天津市/重庆市）
            if prov in {"直辖市", "市", "直轄市"}:
                if cname:
                    return f"{cname}市" if not cname.endswith("市") else cname
                return "北京市"

            # 已经是标准后缀
            if prov.endswith(("省", "市", "自治区", "特别行政区")):
                return prov

            # 五大自治区
            if prov == "广西":
                return "广西壮族自治区"
            if prov == "内蒙古":
                return "内蒙古自治区"
            if prov == "宁夏":
                return "宁夏回族自治区"
            if prov == "新疆":
                return "新疆维吾尔自治区"
            if prov == "西藏":
                return "西藏自治区"

            # 港澳台兜底
            if prov in {"香港", "澳门"}:
                return f"{prov}特别行政区"
            if prov == "台湾":
                return "台湾省"

            # 普通省：加“省”
            return f"{prov}省"

        # 3) 基础补齐：对每个出现过的省份给一个 20~50 的值（确定性伪随机）
        import hashlib

        baseline: dict[str, float] = {}
        for cname, prov in all_city_rows:
            p = _norm_province_name(prov, cname)
            if p == "未知":
                continue
            if p not in baseline:
                h = hashlib.md5(p.encode("utf-8")).hexdigest()
                # 20~50
                baseline[p] = 20.0 + (int(h[:8], 16) % 3000) / 100.0  # 20.00 ~ 49.99

        # 4) 真实聚合：有数据的省份，用聚合值覆盖 baseline
        agg: dict[str, float] = {}
        if cities:
            for c in cities:
                p = _norm_province_name(c.get("province"), c.get("city_name"))
                agg.setdefault(p, 0.0)

                # hot_index 默认输出 0~100（更适配前端 0~100 进度条）
                if m in {"hot_index", "hot_index_100"}:
                    agg[p] += float(c.get("hot_index_100", 0.0) or 0.0)
                else:
                    agg[p] += float(c.get(m, 0.0) or 0.0)

        # 5) 如果 metric 不是 hot_index（而是 heat_sum/comment_sum/sight_count），做一次 0~100 min-max 归一化
        def _minmax_to_100(values: List[float]) -> List[float]:
            if not values:
                return []
            mn, mx = min(values), max(values)
            if mx == mn:
                return [50.0 for _ in values]
            return [round((v - mn) / (mx - mn) * 100.0, 2) for v in values]

        # 6) 合并：真实 agg 优先，否则 baseline
        final_keys = set(baseline.keys()) | set(agg.keys())
        items: List[dict] = []
        for k in final_keys:
            v = agg.get(k)
            if v is None:
                v = baseline.get(k, 25.0)
            items.append({"name": k, "value": float(v)})

        # 7) 对非 hot_index 指标做归一化到 0~100，避免地图一片黄
        if m not in {"hot_index", "hot_index_100"} and items:
            vals = [it["value"] for it in items]
            scaled = _minmax_to_100(vals)
            for i in range(len(items)):
                items[i]["value"] = float(scaled[i])
        else:
            # hot_index 可能因为是“省份 hot_index_100 求和”会超过 100，做压缩显示
            for it in items:
                it["value"] = round(min(float(it["value"]), 100.0), 2)

        items.sort(key=lambda x: x["value"], reverse=True)
        return items


    @staticmethod
    def get_city_comment_trend(
        db: Session,
        city_id: str,
        granularity: str = "month",
        months: int = 12,
    ) -> dict:
        """城市评论趋势（按月/周/日聚合）。数据来源 comments.comment_date。"""
        end_dt = datetime.now()
        start_dt = end_dt - relativedelta(months=months)

        g = granularity if granularity in {"month", "week", "day"} else "month"

        if g == "month":
            bucket = func.date_format(Comment.comment_date, "%Y-%m").label("bucket")
        elif g == "day":
            bucket = func.date(Comment.comment_date).label("bucket")
        else:
            # MySQL YEARWEEK: 返回如 202507（ISO week）
            bucket = func.yearweek(Comment.comment_date, 3).label("bucket")

        q = db.query(
            bucket,
            func.count(Comment.id).label("comment_count"),
        ).filter(
            Comment.city_id == city_id,
            Comment.comment_date.isnot(None),
            Comment.comment_date >= start_dt,
            Comment.comment_date <= end_dt,
        ).group_by(bucket).order_by(bucket)

        rows = q.all()

        items: List[dict] = []
        for r in rows:
            b = r.bucket
            if b is None:
                continue

            if g == "week":
                s = str(int(b))
                # 202507 -> 2025-W07
                if len(s) >= 6:
                    items.append({"date": f"{s[:4]}-W{s[4:]}", "comment_count": int(r.comment_count or 0)})
                else:
                    items.append({"date": s, "comment_count": int(r.comment_count or 0)})
            else:
                items.append({"date": str(b), "comment_count": int(r.comment_count or 0)})

        return {
            "city_id": city_id,
            "granularity": g,
            "months": months,
            "items": items,
        }

    @staticmethod
    def get_sight_rankings(
            db: Session,
            sort_by: str = "heat",
            limit: int = 20
    ) -> List[dict]:
        """
        获取景点排行榜
        sort_by: 'heat' (热度), 'score' (评分), 'hidden_gem' (宝藏: 高分低热)
        """
        query = db.query(CtripSight, CtripSight.city_name)

        if sort_by == "heat":
            query = query.order_by(desc(CtripSight.heat_score))
        elif sort_by == "score":
            query = query.order_by(desc(CtripSight.score), desc(CtripSight.comment_count_all))
        elif sort_by == "hidden_gem":
            # 逻辑：评分高(>4.5)，但热度相对低(<6.0)，且有一定评论量防刷
            query = query.filter(
                CtripSight.score >= 4.5,
                CtripSight.heat_score <= 6.0,
                CtripSight.comment_count_all > 50
            ).order_by(desc(CtripSight.score))

        results = query.limit(limit).all()

        output = []
        for sight, city_name in results:
            tags = []
            if sight.score >= 4.8: tags.append("口碑极佳")
            if sight.heat_score >= 8.0: tags.append("人气爆棚")

            output.append({
                "id": sight.id,
                "name": sight.name,
                "city_name": city_name,
                "heat_score": sight.heat_score,
                "score": sight.score,
                "price_text": sight.price,
                "comment_count": sight.comment_count_all,
                "tags": tags
            })
        return output

    @staticmethod
    def get_seasonality_analysis(db: Session, sight_id: int) -> dict:
        """
        分析特定景点的淡旺季（基于评论日期）
        """
        sight = db.query(CtripSight).filter(CtripSight.id == sight_id).first()
        if not sight:
            return None

        # MySQL 使用 date_format 按月分组 '%Y-%m'
        # 注意：这里假设 comment_date 不为空
        trends = db.query(
            func.date_format(Comment.comment_date, '%Y-%m').label('month'),
            func.count(Comment.id).label('cnt')
        ).filter(
            Comment.sight_id == sight.ctrip_id,  # 注意关联使用的是 ctrip_id
            Comment.city_id == sight.city_id,
            Comment.comment_date.isnot(None)
        ).group_by('month') \
            .order_by('month') \
            .all()

        return {
            "sight_id": sight.id,
            "sight_name": sight.name,
            "trends": [{"date_group": t.month, "count": t.cnt} for t in trends]
        }

    @staticmethod
    def get_sentiment_and_origin(db: Session, sight_id: int) -> dict:
        """
        获取情感分布和游客来源地
        """
        sight = db.query(CtripSight).filter(CtripSight.id == sight_id).first()
        if not sight:
            return None

        # 1. 情感分布 (假设 sentiment_label 已由 ETL 填入，或使用 user_score 动态计算)
        # 这里演示动态计算：user_score >= 4 为正面，<=2 为负面，其他中性
        sentiment_query = db.query(
            case(
                (Comment.user_score >= 4, 'Positive'),
                (Comment.user_score <= 2, 'Negative'),
                else_='Neutral'
            ).label('sentiment'),
            func.count(Comment.id)
        ).filter(
            Comment.sight_id == sight.ctrip_id,
            Comment.city_id == sight.city_id
        ).group_by('sentiment').all()

        total_comments = sum([x[1] for x in sentiment_query])
        sentiment_stats = []
        for label, count in sentiment_query:
            sentiment_stats.append({
                "label": label,
                "count": count,
                "ratio": round(count / total_comments, 3) if total_comments > 0 else 0
            })

        # 2. 游客来源地 (IP 属地)
        origin_query = db.query(
            Comment.address_ip,
            func.count(Comment.id).label('cnt')
        ).filter(
            Comment.sight_id == sight.ctrip_id,
            Comment.city_id == sight.city_id,
            Comment.address_ip.isnot(None)
        ).group_by(Comment.address_ip) \
            .order_by(desc('cnt')) \
            .limit(10).all()

        visitor_origins = [{"province": r.address_ip, "count": r.cnt} for r in origin_query]

        return {
            "sight_name": sight.name,
            "sentiment_stats": sentiment_stats,
            "visitor_origins": visitor_origins
        }



def _minmax(vals: List[float]) -> List[float]:
    if not vals:
        return []
    mn, mx = min(vals), max(vals)
    if mx == mn:
        return [0.0 for _ in vals]
    return [(v - mn) / (mx - mn) for v in vals]

def _bucket_label_edges(edges: List[float], idx: int) -> str:
    if idx <= 0:
        return f"≤{edges[0]}"
    if idx >= len(edges):
        return f">{edges[-1]}"
    return f"{edges[idx - 1]}~{edges[idx]}"

def _find_bucket(edges: List[float], x: float) -> int:
    for i, e in enumerate(edges):
        if x <= e:
            return i
    return len(edges)

def _parse_distance_km(location: Optional[str]) -> Optional[float]:
    if not location:
        return None
    s = str(location)
    m = re.search(r"距市中心\s*([0-9]+(?:\.[0-9]+)?)\s*km", s)
    if not m:
        return None
    try:
        return float(m.group(1))
    except Exception:
        return None


def _parse_price_yuan(price: Optional[str]) -> Optional[float]:
    """解析 sights.price 文本为数值（元）。

    兼容示例：
    - "¥55" / "55" / "55元" -> 55
    - "免费" -> 0
    - "暂无" / None -> None
    """
    if price is None:
        return None
    s = str(price).strip()
    if not s:
        return None
    if "免费" in s:
        return 0.0

    # 抽取第一个数字（含小数）
    m = re.search(r"([0-9]+(?:\.[0-9]+)?)", s)
    if not m:
        return None
    try:
        return float(m.group(1))
    except Exception:
        return None

def _safe_float(v) -> Optional[float]:
    if v is None:
        return None
    try:
        return float(v)
    except Exception:
        return None

async def svc_city_heat_summary(
        db: AsyncSession,
        *,
        limit: int = 20,
        sort: str = "hot_index",
        province: Optional[str] = None,
) -> List[Dict[str, Any]]:
    stmt = (
        select(
            CtripSight.city_id.label("city_id"),
            CtripSight.city_name.label("city_name"),
            CtripSight.province.label("province"),
            func.count(CtripSight.id).label("sight_count"),
            func.coalesce(func.sum(CtripSight.comment_count_all), 0).label("comment_sum"),
            func.coalesce(func.sum(CtripSight.heat_score), 0.0).label("heat_sum"),
            func.coalesce(func.avg(CtripSight.heat_score), 0.0).label("heat_avg"),
            func.coalesce(func.avg(CtripSight.score), 0.0).label("score_avg"),
        )
        .group_by(CtripSight.city_id, CtripSight.city_name, CtripSight.province)
    )

    if province:
        stmt = stmt.where(CtripSight.province == province)

    res = await db.execute(stmt)
    rows = res.all()
    if not rows:
        return []

    heat_sums = [float(r.heat_sum or 0.0) for r in rows]
    comment_sums = [float(r.comment_sum or 0.0) for r in rows]
    sight_counts = [float(r.sight_count or 0.0) for r in rows]

    heat_n = _minmax(heat_sums)
    comment_n = _minmax(comment_sums)
    sight_n = _minmax(sight_counts)

    hot_index_list = [0.5 * heat_n[i] + 0.3 * comment_n[i] + 0.2 * sight_n[i] for i in range(len(rows))]
    hot_index_100_list = [v * 100.0 for v in hot_index_list]

    items: List[Dict[str, Any]] = []
    for i, r in enumerate(rows):
        items.append(
            {
                "city_id": r.city_id,
                "city_name": r.city_name,
                "province": r.province,
                "sight_count": int(r.sight_count or 0),
                "comment_sum": int(r.comment_sum or 0),
                "heat_sum": float(r.heat_sum or 0.0),
                "heat_avg": float(r.heat_avg or 0.0),
                "score_avg": float(r.score_avg or 0.0),
                "hot_index": float(hot_index_list[i]),
                "hot_index_100": float(hot_index_100_list[i]),
            }
        )

    sort_key = sort if sort in {"hot_index", "hot_index_100", "heat_sum", "comment_sum",
                                "sight_count"} else "hot_index"
    items.sort(key=lambda x: x.get(sort_key, 0), reverse=True)
    return items[:limit]

async def svc_list_provinces(db: AsyncSession) -> List[str]:
    res = await db.execute(select(func.distinct(CtripSight.province)).where(CtripSight.province.is_not(None)))
    provinces = [str(x[0]).strip() for x in res.all() if x and x[0] is not None]
    return sorted({p for p in provinces if p})

async def svc_list_cities(
    db: AsyncSession, 
    *, 
    province: Optional[str] = None,
    q: Optional[str] = None,
    limit: int = 100
) -> List[Dict[str, Any]]:
    stmt = select(CtripSight.city_id, CtripSight.city_name, CtripSight.province).distinct()
    if province:
        stmt = stmt.where(CtripSight.province == province)
    if q:
        stmt = stmt.where(CtripSight.city_name.ilike(f"%{q.strip()}%"))
    
    if limit:
         stmt = stmt.limit(limit)

    res = await db.execute(stmt)
    rows = res.all()
    return [
        {"city_id": str(r[0]), "city_name": str(r[1]), "province": str(r[2]) if r[2] is not None else None}
        for r in rows
    ]

async def svc_list_sights(
        db: AsyncSession,
        *,
        city_id: str,
        q: Optional[str] = None,
        limit: int = 50,
) -> List[Dict[str, Any]]:
    stmt = select(CtripSight.id, CtripSight.name).where(CtripSight.city_id == city_id)
    if q:
        stmt = stmt.where(CtripSight.name.ilike(f"%{q.strip()}%"))
    stmt = stmt.order_by(CtripSight.heat_score.desc().nullslast(), CtripSight.comment_count_all.desc().nullslast()).limit(
        limit)
    res = await db.execute(stmt)
    rows = res.all()
    return [{"sight_id": int(r[0]), "sight_name": str(r[1])} for r in rows]


async def svc_sight_heat_distribution(
        db: AsyncSession,
        *,
        x: str,
        province: Optional[str] = None,
        city_id: Optional[str] = None,
        city_ids: Optional[List[str]] = None,
        sight_id: Optional[int] = None,
        ignore_zero_comments: bool = True,
        min_comments: int = 1,
        heat_min: Optional[float] = None,
        heat_max: Optional[float] = None,
) -> Dict[str, Any]:
    """景点热度分布统计（核心报表接口）。

    返回结构严格对齐 SightHeatDistributionOut:
    {
      "meta": {...},
      "series": [
        {"city_id": "xian7", "city_name": "西安", "buckets": [...]},
        {"city_id": "hangzhou14", "city_name": "杭州", "buckets": [...]}
      ]
    }

    - 当传入 city_ids / city_id 时：多城市 series（每个城市一套 buckets）
    - 当不传城市时：全国汇总（单一 series）
    """

    x_key = (x or "").strip().lower()
    allowed = {"comment_count", "score", "good_rate", "bad_rate", "distance_km", "price"}
    if x_key not in allowed:
        raise ValueError("Invalid x dimension")

    # 解析城市列表（多选优先）
    _city_ids: List[str] = []
    if city_ids:
        _city_ids = [str(c).strip() for c in city_ids if c is not None and str(c).strip()]
    if city_id and not _city_ids:
        _city_ids = [str(city_id).strip()]

    multi_city_mode = len(_city_ids) > 0

    stmt = (
        select(
            CtripSight.city_id.label("city_id"),
            CtripSight.city_name.label("city_name"),
            CtripSight.province.label("province"),
            CtripSight.heat_score.label("heat_score"),
            CtripSight.score.label("score"),
            CtripSight.comment_count_all.label("comment_all"),
            CtripSight.comment_count_good.label("comment_good"),
            CtripSight.comment_count_bad.label("comment_bad"),
            CtripSight.location.label("location"),
            CtripSight.price.label("price"),
        )
    )

    if province:
        stmt = stmt.where(CtripSight.province == province)

    if _city_ids:
        stmt = stmt.where(CtripSight.city_id.in_(_city_ids))

    if sight_id is not None:
        stmt = stmt.where(CtripSight.id == sight_id)

    # 热度范围过滤
    if heat_min is not None:
        try:
            hmin = float(heat_min)
        except Exception:
            hmin = None
        if hmin is not None:
            stmt = stmt.where(CtripSight.heat_score.is_not(None))
            stmt = stmt.where(CtripSight.heat_score >= hmin)

    if heat_max is not None:
        try:
            hmax = float(heat_max)
        except Exception:
            hmax = None
        if hmax is not None:
            stmt = stmt.where(CtripSight.heat_score.is_not(None))
            stmt = stmt.where(CtripSight.heat_score <= hmax)

    if ignore_zero_comments:
        stmt = stmt.where(func.coalesce(CtripSight.comment_count_all, 0) > 0)

    res = await db.execute(stmt)
    rows = res.all()

    meta: Dict[str, Any] = {
        "x": x_key,
        "province": province,
        "city_ids": _city_ids,
        "sight_id": sight_id,
        "ignore_zero_comments": bool(ignore_zero_comments),
        "min_comments": int(min_comments or 1),
        "heat_min": float(heat_min) if heat_min is not None else None,
        "heat_max": float(heat_max) if heat_max is not None else None,
    }

    if not rows:
        return {"meta": meta, "series": []}

    # 分桶边界与单位
    if x_key == "comment_count":
        edges, unit = [10, 50, 100, 300, 500, 1000, 3000, 5000, 10000], "条"
    elif x_key == "score":
        edges, unit = [1, 2, 3, 4, 5], "分"
    elif x_key in {"good_rate", "bad_rate"}:
        edges, unit = [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0], "%"
    elif x_key == "distance_km":
        edges, unit = [1, 3, 5, 10, 20], "km"
    else:
        edges, unit = [0, 20, 50, 100, 200, 300, 500, 1000], "元"

    def _label_for_bucket(idx: int) -> str:
        if x_key in {"good_rate", "bad_rate"}:
            if idx <= 0:
                return f"≤{int(edges[0] * 100)}%"
            if idx >= len(edges):
                return f">{int(edges[-1] * 100)}%"
            return f"{int(edges[idx - 1] * 100)}%~{int(edges[idx] * 100)}%"
        return _bucket_label_edges(edges, idx)

    grouped: Dict[str, Dict[int, Dict[str, Any]]] = {}
    city_name_map: Dict[str, str] = {}

    used_cnt = 0
    dropped_cnt = 0

    for r in rows:
        cid = str(r.city_id) if r.city_id is not None else ""
        cname = str(r.city_name or cid)

        heat = _safe_float(r.heat_score)
        if heat is None:
            dropped_cnt += 1
            continue

        comment_all = int(r.comment_all or 0)
        comment_good = int(r.comment_good or 0)
        comment_bad = int(r.comment_bad or 0)

        x_value: Optional[float]
        if x_key == "comment_count":
            x_value = float(comment_all)
        elif x_key == "score":
            x_value = _safe_float(r.score)
        elif x_key == "good_rate":
            if comment_all < max(int(min_comments), 1):
                dropped_cnt += 1
                continue
            x_value = float(comment_good) / float(comment_all)
        elif x_key == "bad_rate":
            if comment_all < max(int(min_comments), 1):
                dropped_cnt += 1
                continue
            x_value = float(comment_bad) / float(comment_all)
        elif x_key == "distance_km":
            x_value = _parse_distance_km(r.location)
        else:
            x_value = _parse_price_yuan(r.price)

        if x_value is None:
            dropped_cnt += 1
            continue

        key_city = cid if multi_city_mode else "__ALL__"

        if key_city not in grouped:
            grouped[key_city] = {}
        if multi_city_mode:
            city_name_map[key_city] = cname

        bidx = _find_bucket(edges, float(x_value))
        if bidx not in grouped[key_city]:
            grouped[key_city][bidx] = {
                "bucket_index": int(bidx),
                "label": _label_for_bucket(int(bidx)),
                "unit": unit,
                "sight_count": 0,
                "comment_sum": 0,
                "heat_values": [],
            }

        grouped[key_city][bidx]["sight_count"] += 1
        grouped[key_city][bidx]["comment_sum"] += comment_all
        grouped[key_city][bidx]["heat_values"].append(float(heat))
        used_cnt += 1

    meta["used"] = int(used_cnt)
    meta["dropped"] = int(dropped_cnt)

    out_series: List[Dict[str, Any]] = []

    if multi_city_mode:
        ordered_city_keys = [str(c).strip() for c in _city_ids if str(c).strip()]
    else:
        ordered_city_keys = ["__ALL__"]

    for ckey in ordered_city_keys:
        bmap = grouped.get(ckey, {})

        out_buckets: List[Dict[str, Any]] = []
        for bidx in sorted(bmap.keys()):
            hv = bmap[bidx].get("heat_values") or []
            if not hv:
                continue
            out_buckets.append(
                {
                    "bucket_index": int(bidx),
                    "label": str(bmap[bidx]["label"]),
                    "unit": str(bmap[bidx]["unit"]),
                    "sight_count": int(bmap[bidx]["sight_count"]),
                    "comment_sum": int(bmap[bidx]["comment_sum"]),
                    "heat_avg": float(sum(hv) / len(hv)),
                    "heat_median": float(statistics.median(hv)),
                }
            )

        if multi_city_mode:
            out_series.append(
                {
                    "city_id": ckey,
                    "city_name": city_name_map.get(ckey, ckey),
                    "buckets": out_buckets,
                }
            )
        else:
            out_series.append(
                {
                    "city_id": None,
                    "city_name": "全国",
                    "buckets": out_buckets,
                }
            )

    return {"meta": meta, "series": out_series}


async def svc_province_top_cities(
        db: AsyncSession,
        *,
        province: str,
        limit: int = 10,
        sort: str = "hot_index_100",
) -> Dict[str, Any]:
    """省内 Top 城市榜单。

    - 数据来源：与 svc_city_heat_summary 一致
    - 返回结构对齐 ProvinceTopCitiesOut：{province, limit, items}
    """
    prov = (province or "").strip()
    if not prov:
        return {"province": province, "limit": limit, "items": []}

    # 复用城市热度聚合逻辑，拉取省内全量再排序截断
    items = await svc_city_heat_summary(db, limit=100000, sort="hot_index", province=prov)

    sort_key = sort if sort in {"hot_index", "hot_index_100", "heat_sum", "comment_sum", "sight_count"} else "hot_index_100"
    items.sort(key=lambda x: x.get(sort_key, 0) or 0, reverse=True)

    return {
        "province": prov,
        "limit": int(limit),
        "items": items[: int(limit)],
    }

async def svc_sight_description_wordcloud(db: AsyncSession, *, sight_id: int, top_k: int = 80) -> Dict[str, Any]:
    try:
        import jieba
    except Exception as e:
        raise RuntimeError(f"jieba not available: {e}")

    res = await db.execute(select(CtripSight.name, CtripSight.description).where(CtripSight.id == sight_id))
    row = res.first()
    if not row:
        raise KeyError("Sight not found")

    sight_name = str(row[0] or "")
    desc = str(row[1] or "").strip()
    if not desc:
        return {"sight_id": sight_id, "sight_name": sight_name, "items": []}

    stopwords = {"的", "了", "和", "是", "在", "与", "及", "为", "于", "也", "这", "那", "一个",
                 "我们", "你", "我", "他们", "这里", "可以", "成为", "重要", "位于", "以及"}

    tokens = [t.strip() for t in jieba.lcut(desc) if t.strip()]
    tokens = [t for t in tokens if t not in stopwords and len(t) >= 2]

    counter = Counter(tokens)
    items = [{"word": w, "count": int(c)} for w, c in counter.most_common(top_k)]
    return {"sight_id": sight_id, "sight_name": sight_name, "items": items}


async def svc_province_heat_map(
        db: AsyncSession,
        *,
        metric: str = "hot_index",
) -> List[Dict[str, Any]]:
    """省级热力图数据（适配 ECharts china.json 省级地图）。

    返回格式：[{"name": "湖北省", "value": 37.21}, ...]

    说明：
    - 有 sights 数据的省份：按城市聚合得到真实值（默认 hot_index_100）。
    - 省份全集来自 cities 表，避免地图出现大量空白。
    - 对无真实值的省份，给一个 20~50 的确定性 baseline。
    """
    m = metric if metric in {"hot_index", "hot_index_100", "heat_sum", "comment_sum", "sight_count"} else "hot_index"

    def _norm_province_name(province: Optional[str], city_name: Optional[str]) -> str:
        prov = (province or "未知").strip()
        cname = (city_name or "").strip()

        # 直辖市
        if prov in {"直辖市", "市", "直轄市"}:
            if cname:
                return f"{cname}市" if not cname.endswith("市") else cname
            return "北京市"

        # 已经是标准后缀
        if prov.endswith(("省", "市", "自治区", "特别行政区")):
            return prov

        # 五大自治区
        if prov == "广西":
            return "广西壮族自治区"
        if prov == "内蒙古":
            return "内蒙古自治区"
        if prov == "宁夏":
            return "宁夏回族自治区"
        if prov == "新疆":
            return "新疆维吾尔自治区"
        if prov == "西藏":
            return "西藏自治区"

        # 港澳台
        if prov in {"香港", "澳门"}:
            return f"{prov}特别行政区"
        if prov == "台湾":
            return "台湾省"

        # 普通省
        return f"{prov}省"

    # 1) 真实城市热度（城市聚合）
    cities = await svc_city_heat_summary(db, limit=100000, sort="hot_index", province=None)

    # 2) 省份全集（来自 cities 表）
    res_all = await db.execute(select(CtripSight.city_name, CtripSight.province).distinct())
    all_city_rows = res_all.all()

    # 3) baseline（确定性 20~50）
    import hashlib

    baseline: Dict[str, float] = {}
    for cname, prov in all_city_rows:
        p = _norm_province_name(prov, cname)
        if p == "未知":
            continue
        if p not in baseline:
            h = hashlib.md5(p.encode("utf-8")).hexdigest()
            baseline[p] = 20.0 + (int(h[:8], 16) % 3000) / 100.0  # 20.00 ~ 49.99

    # 4) 真实聚合覆盖 baseline
    agg: Dict[str, float] = {}
    for c in cities:
        p = _norm_province_name(c.get("province"), c.get("city_name"))
        agg.setdefault(p, 0.0)
        if m in {"hot_index", "hot_index_100"}:
            agg[p] += float(c.get("hot_index_100", 0.0) or 0.0)
        else:
            agg[p] += float(c.get(m, 0.0) or 0.0)

    # 5) 合并
    final_keys = set(baseline.keys()) | set(agg.keys())
    items: List[Dict[str, Any]] = []
    for k in final_keys:
        v = agg.get(k)
        if v is None:
            v = baseline.get(k, 25.0)
        items.append({"name": k, "value": float(v)})

    # 6) 非 hot_index 指标缩放到 0~100
    if m not in {"hot_index", "hot_index_100"} and items:
        vals = [it["value"] for it in items]
        if vals:
            mn, mx = min(vals), max(vals)
            if mx == mn:
                for it in items:
                    it["value"] = 50.0
            else:
                for it in items:
                    it["value"] = round((it["value"] - mn) / (mx - mn) * 100.0, 2)
    else:
        # hot_index 汇总可能 >100，压缩到 0~100
        for it in items:
            it["value"] = round(min(float(it["value"]), 100.0), 2)

    items.sort(key=lambda x: x["value"], reverse=True)
    return items


async def svc_city_comment_trend(
        db: AsyncSession,
        *,
        city_id: str,
        granularity: str = "month",
        months: int = 12,
) -> Dict[str, Any]:
    """城市评论趋势（按月/周/日聚合）。数据来源 comments.comment_date。"""
    end_dt = datetime.now()
    start_dt = end_dt - relativedelta(months=int(months or 12))

    g = granularity if granularity in {"month", "week", "day"} else "month"

    if g == "month":
        bucket = func.date_format(Comment.comment_date, "%Y-%m").label("bucket")
    elif g == "day":
        bucket = func.date(Comment.comment_date).label("bucket")
    else:
        bucket = func.yearweek(Comment.comment_date, 3).label("bucket")

    stmt = (
        select(
            bucket,
            func.count(Comment.id).label("comment_count"),
        )
        .where(
            Comment.city_id == city_id,
            Comment.comment_date.is_not(None),
            Comment.comment_date >= start_dt,
            Comment.comment_date <= end_dt,
        )
        .group_by(bucket)
        .order_by(bucket)
    )

    res = await db.execute(stmt)
    rows = res.all()

    items: List[Dict[str, Any]] = []
    for r in rows:
        b = r[0]
        cnt = r[1]
        if b is None:
            continue

        if g == "week":
            s = str(int(b))
            if len(s) >= 6:
                items.append({"date": f"{s[:4]}-W{s[4:]}", "comment_count": int(cnt or 0)})
            else:
                items.append({"date": s, "comment_count": int(cnt or 0)})
        else:
            items.append({"date": str(b), "comment_count": int(cnt or 0)})

    return {
        "city_id": city_id,
        "granularity": g,
        "months": int(months or 12),
        "items": items,
    }