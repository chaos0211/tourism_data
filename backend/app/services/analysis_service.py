from sqlalchemy.orm import Session
from sqlalchemy import func, desc, case
from typing import List, Optional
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