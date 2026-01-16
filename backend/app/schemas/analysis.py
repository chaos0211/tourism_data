from pydantic import BaseModel
from typing import List, Optional
from datetime import date

# --- 通用基础 ---
class AnalysisBase(BaseModel):
    pass

# --- 1. 城市概览 ---
class CityStatsOut(AnalysisBase):
    city_id: str
    city_name: str
    province: Optional[str] = None

    sight_count: int
    comment_sum: int
    heat_sum: float
    heat_avg: float
    score_avg: float
    hot_index: float

    class Config:
        from_attributes = True

# --- 2. 景点排行/筛选 ---
class SightRankOut(AnalysisBase):
    id: int
    name: str
    city_name: str
    heat_score: float
    score: float
    price_text: Optional[str]
    comment_count: int
    # 计算属性：性价比标签等可在 Service 层处理
    tags: List[str] = []

    class Config:
        from_attributes = True

# --- 3. 季节性趋势 ---
class TrendPoint(AnalysisBase):
    date_group: str  # 例如 "2023-10"
    count: int

class SeasonalityOut(AnalysisBase):
    sight_id: int
    sight_name: str
    trends: List[TrendPoint]

# --- 4. 情感与客源 ---
class SentimentStat(AnalysisBase):
    label: str  # 正面/负面
    count: int
    ratio: float

class OriginStat(AnalysisBase):
    province: str
    count: int

class SightDeepDiveOut(AnalysisBase):
    sight_name: str
    sentiment_stats: List[SentimentStat]
    visitor_origins: List[OriginStat]

# --- 5. 地图与趋势 ---
class NameValueOut(AnalysisBase):
    name: str
    value: float


class TrendPointOut(AnalysisBase):
    date: str
    comment_count: int