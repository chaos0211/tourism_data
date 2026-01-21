from pydantic import BaseModel, Field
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

    # 0~1 标准化热度指数（用于算法/对比）
    hot_index: float
    # 0~100 百分制热度指数（用于前端榜单/进度条/地图）
    hot_index_100: Optional[float] = None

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


# ==============================
# 新增：城市热度分析扩展输出结构
# ==============================

# 省级热力图输出（ECharts 地图 name/value）
class ProvinceHeatItemOut(AnalysisBase):
    name: str
    value: float


# 城市评论趋势输出
class CityCommentTrendItemOut(AnalysisBase):
    date: str
    comment_count: int


class CityCommentTrendOut(AnalysisBase):
    city_id: str
    granularity: str  # month / day
    months: int
    items: List[CityCommentTrendItemOut]


# 城市热度详情输出（用于解释“为什么热/不热”）
class CityHeatComponentsOut(AnalysisBase):
    heat_component: float
    comment_component: float
    sight_component: float


class CityHeatRawOut(AnalysisBase):
    sight_count: int
    comment_sum: int
    heat_sum: float
    heat_avg: float
    score_avg: float


class CityHeatDetailOut(AnalysisBase):
    city_id: str
    city_name: str
    province: Optional[str] = None

    hot_index: float
    hot_index_100: float

    components: CityHeatComponentsOut
    raw: CityHeatRawOut


# 省内 Top 城市榜单输出
class ProvinceTopCitiesOut(AnalysisBase):
    province: str
    limit: int
    items: List[CityStatsOut]




class CityFilterItemOut(BaseModel):
    city_id: str
    city_name: str
    province: Optional[str] = None

    class Config:
        from_attributes = True


class SightFilterItemOut(BaseModel):
    sight_id: int
    sight_name: str

    class Config:
        from_attributes = True


class SightHeatBucketOut(BaseModel):
    bucket_index: int
    label: str
    unit: str
    sight_count: int
    comment_sum: int
    heat_avg: float
    heat_median: float

    class Config:
        from_attributes = True


class SightHeatDistributionMetaOut(BaseModel):
    x: str
    province: Optional[str] = None

    # 单城市旧字段保留为 None（前端以 city_ids 为准）
    city_id: Optional[str] = None
    # 多城市对比（方案A）
    city_ids: List[str] = Field(default_factory=list)  # NOTE: kept for backward compatibility

    sight_id: Optional[int] = None

    ignore_zero_comments: bool = True
    min_comments: int = 1

    # 热度范围（双端滑条 0~10）
    heat_min: Optional[float] = None
    heat_max: Optional[float] = None

    class Config:
        from_attributes = True


class SightHeatDistributionSeriesOut(BaseModel):
    # 全国聚合时 city_id 为 None
    city_id: Optional[str] = None
    city_name: Optional[str] = None
    buckets: List[SightHeatBucketOut]

    class Config:
        from_attributes = True


class SightHeatDistributionOut(BaseModel):
    meta: SightHeatDistributionMetaOut
    series: List[SightHeatDistributionSeriesOut] = Field(default_factory=list)

    class Config:
        from_attributes = True


class WordCountItemOut(BaseModel):
    word: str
    count: int

    class Config:
        from_attributes = True


class SightDescriptionWordcloudOut(BaseModel):
    sight_id: int
    sight_name: str
    items: List[WordCountItemOut]

    class Config:
        from_attributes = True