from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from typing import List

from app.api import deps  # 假设你有一个获取 db session 的依赖
from app.schemas.analysis import CityStatsOut, SightRankOut, SeasonalityOut, SightDeepDiveOut
from app.services.analysis_service import AnalysisService

router = APIRouter()

@router.get("/cities/overview", response_model=List[CityStatsOut])
def read_city_overview(
    db: Session = Depends(deps.get_db)
):
    """
    获取所有城市的旅游热度概览
    """
    return AnalysisService.get_city_overview(db)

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