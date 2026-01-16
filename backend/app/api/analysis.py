from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from typing import List

from app.api import deps  # 假设你有一个获取 db session 的依赖
from app.schemas.analysis import CityStatsOut, SightRankOut, SeasonalityOut, SightDeepDiveOut
from app.services.analysis_service import AnalysisService

router = APIRouter(prefix="/api/analytics", tags=["analytics"])

@router.get("/cities/heat-summary", response_model=List[CityStatsOut])
def read_city_heat_summary(
    limit: int = Query(20, ge=1, le=200, description="返回城市数量"),
    sort: str = Query("hot_index", enum=["hot_index", "heat_sum", "comment_sum", "sight_count"], description="排序字段"),
    province: str | None = Query(None, description="按省份过滤（可选）"),
    db: Session = Depends(deps.get_db),
):
    """城市热度榜单：景点数、总评论数、热度聚合及综合热度指数。"""
    return AnalysisService.get_city_heat_summary(db=db, limit=limit, sort=sort, province=province)


@router.get("/map/province-heat")
def read_province_heat_map(
    metric: str = Query("hot_index", enum=["hot_index", "heat_sum", "comment_sum", "sight_count"], description="地图指标"),
    db: Session = Depends(deps.get_db),
):
    """省份热力图数据（适配 ECharts china.json 省级地图）。返回 {name,value} 列表。"""
    return AnalysisService.get_province_heat_map(db=db, metric=metric)


@router.get("/cities/{city_id}/comment-trend")
def read_city_comment_trend(
    city_id: str,
    granularity: str = Query("month", enum=["month", "week", "day"], description="聚合粒度"),
    months: int = Query(12, ge=1, le=60, description="回溯月数（用于 month/week/day 统一窗口）"),
    db: Session = Depends(deps.get_db),
):
    """城市评论趋势（按月/周/日聚合）。"""
    return AnalysisService.get_city_comment_trend(db=db, city_id=city_id, granularity=granularity, months=months)

@router.get("/sights/ranking", response_model=List[SightRankOut])
def read_sight_rankings(
    sort_by: str = Query("heat", enum=["heat", "score", "hidden_gem"], description="排序依据"),
    limit: int = 20,
    db: Session = Depends(deps.get_db)
):
    """
    获取景点排行榜：热度榜、好评榜、宝藏榜
    """
    return AnalysisService.get_sight_rankings(db, sort_by, limit)

@router.get("/sights/{sight_id}/seasonality", response_model=SeasonalityOut)
def read_sight_seasonality(
    sight_id: int,
    db: Session = Depends(deps.get_db)
):
    """
    获取指定景点的季节性评论趋势
    """
    result = AnalysisService.get_seasonality_analysis(db, sight_id)
    if not result:
        raise HTTPException(status_code=404, detail="Sight not found")
    return result

@router.get("/sights/{sight_id}/deep-dive", response_model=SightDeepDiveOut)
def read_sight_deep_dive(
    sight_id: int,
    db: Session = Depends(deps.get_db)
):
    """
    获取指定景点的深度分析：情感分布 + 游客来源
    """
    result = AnalysisService.get_sentiment_and_origin(db, sight_id)
    if not result:
        raise HTTPException(status_code=404, detail="Sight not found")
    return result