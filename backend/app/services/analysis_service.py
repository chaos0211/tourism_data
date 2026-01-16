from sqlalchemy.orm import Session
from sqlalchemy import func, desc, case
from sqlalchemy.sql import expression
from typing import List, Optional
from datetime import datetime
from dateutil.relativedelta import relativedelta
from app.db.models.sight import City, Sight, Comment


class AnalysisService:

    @staticmethod
    def get_city_overview(db: Session) -> List[dict]:
        """
        获取各城市的旅游数据概览
        """
        # 联表查询并聚合
        results = db.query(
            City.city_name,
            func.count(Sight.id).label("sight_count"),
            func.avg(Sight.heat_score).label("avg_heat"),
            func.avg(Sight.score).label("avg_score"),
            func.sum(Sight.comment_count_all).label("total_comments")
        ).join(Sight, City.city_id == Sight.city_fk) \
            .group_by(City.id, City.city_name) \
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
            City.city_id.label("city_id"),
            City.city_name.label("city_name"),
            City.province.label("province"),
            func.count(Sight.id).label("sight_count"),
            func.coalesce(func.sum(Sight.comment_count_all), 0).label("comment_sum"),
            func.coalesce(func.sum(Sight.heat_score), 0.0).label("heat_sum"),
            func.coalesce(func.avg(Sight.heat_score), 0.0).label("heat_avg"),
            func.coalesce(func.avg(Sight.score), 0.0).label("score_avg"),
        ).join(Sight, City.city_id == Sight.city_fk)

        if province:
            q = q.filter(City.province == province)

        q = q.group_by(City.city_id, City.city_name, City.province)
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
            items.append({
                "city_id": r.city_id,
                "city_name": r.city_name,
                "province": r.province,
                "sight_count": int(r.sight_count or 0),
                "comment_sum": int(r.comment_sum or 0),
                "heat_sum": float(r.heat_sum or 0.0),
                "heat_avg": float(r.heat_avg or 0.0),
                "score_avg": float(r.score_avg or 0.0),
                "hot_index": float(hot_index_list[i]),
            })

        sort_key = sort if sort in {"hot_index", "heat_sum", "comment_sum", "sight_count"} else "hot_index"
        items.sort(key=lambda x: x.get(sort_key, 0), reverse=True)
        return items[:limit]


    @staticmethod
    def get_province_heat_map(db: Session, metric: str = "hot_index") -> List[dict]:
        """省份热力图数据（适配 ECharts china.json 省级地图）。

        返回格式：[{"name": "四川", "value": 0.82}, ...]
        """
        m = metric if metric in {"hot_index", "heat_sum", "comment_sum", "sight_count"} else "hot_index"

        cities = AnalysisService.get_city_heat_summary(db=db, limit=100000, sort="hot_index", province=None)
        if not cities:
            return []

        agg: dict[str, float] = {}
        for c in cities:
            prov = c.get("province") or "未知"
            agg.setdefault(prov, 0.0)
            agg[prov] += float(c.get(m, 0.0) or 0.0)

        items = [{"name": k, "value": float(v)} for k, v in agg.items()]

        # 为了地图观感：hot_index 再做一次归一化
        if m == "hot_index" and items:
            vals = [it["value"] for it in items]
            mn, mx = min(vals), max(vals)
            if mx != mn:
                for it in items:
                    it["value"] = (it["value"] - mn) / (mx - mn)
            else:
                for it in items:
                    it["value"] = 0.0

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
        query = db.query(Sight, City.city_name).join(City, Sight.city_fk == City.city_id)

        if sort_by == "heat":
            query = query.order_by(desc(Sight.heat_score))
        elif sort_by == "score":
            query = query.order_by(desc(Sight.score), desc(Sight.comment_count_all))
        elif sort_by == "hidden_gem":
            # 逻辑：评分高(>4.5)，但热度相对低(<6.0)，且有一定评论量防刷
            query = query.filter(
                Sight.score >= 4.5,
                Sight.heat_score <= 6.0,
                Sight.comment_count_all > 50
            ).order_by(desc(Sight.score))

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
        sight = db.query(Sight).filter(Sight.id == sight_id).first()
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
        sight = db.query(Sight).filter(Sight.id == sight_id).first()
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