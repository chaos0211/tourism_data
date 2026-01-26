from __future__ import annotations

from datetime import datetime
from typing import List, Optional, TypedDict

from pydantic import BaseModel, Field


class ProvinceOut(BaseModel):
    name: str


class CityOut(BaseModel):
    city_id: str
    city_name: str
    province: Optional[str] = None


class SightListItemOut(BaseModel):
    sight_id: int
    ctrip_id: Optional[int] = None
    name: str
    city_id: Optional[str] = None
    city_name: Optional[str] = None
    province: Optional[str] = None

    heat_score: float = 0.0
    score: float = 0.0
    comment_count_all: int = 0

    cover_img: Optional[str] = None
    images: List[str] = Field(default_factory=list)


class SightDetailOut(BaseModel):
    sight_id: int
    ctrip_id: Optional[int] = None
    name: str
    city_id: Optional[str] = None
    city_name: Optional[str] = None
    province: Optional[str] = None

    heat_score: float = 0.0
    score: float = 0.0
    comment_count_all: int = 0

    # 可用于“相关介绍”的字段（没有就为空）
    address: Optional[str] = None
    intro: Optional[str] = None

    images: List[str] = Field(default_factory=list)


class CommentItemOut(BaseModel):
    id: int
    city_id: Optional[str] = None
    # NOTE: comments.sight_id in DB stores Ctrip ctrip_id
    sight_id: Optional[int] = None

    user_name: Optional[str] = None
    user_avatar_url: Optional[str] = None
    user_score: Optional[float] = None

    content: str = ""
    comment_date: Optional[datetime] = None
    address_ip: Optional[str] = None

    img_urls: List[str] = Field(default_factory=list)
    # sentiment_label removed from DB, only available in analysis
    # sentiment_label: Optional[str] = None


class CommentPageOut(BaseModel):
    total: int
    page: int
    page_size: int
    items: List[CommentItemOut]


class FetchCommentsIn(BaseModel):
    max_comments: int = Field(3000, ge=200, le=3000, description="本次最多抓取评论数（上限 3000）")
    min_trigger: int = Field(200, ge=0, le=5000, description="低于该数量则触发抓取")
    near_ratio: float = Field(0.8, ge=0.1, le=1.0, description="已入库/目标数量 >= near_ratio 则跳过抓取")


class FetchCommentsOut(BaseModel):
    action: str = Field(..., description="skipped 或 started")
    reason: str
    stored_count: int
    target_count: int
    total_comments: int


class WordCloudItem(BaseModel):
    word: str
    weight: int


class EmotionDist(BaseModel):
    positive: int
    neutral: int
    negative: int
    total: int


class HighValueComment(BaseModel):
    id: int
    user_score: Optional[float] = None
    sentiment_label: Optional[str] = None
    comment_date: Optional[datetime] = None
    content: str


class AnalyzeIn(BaseModel):
    max_samples: int = Field(3000, ge=50, le=3000, description="最多抽样评论数")
    min_samples: int = Field(50, ge=0, le=1000, description="低于该数量提示样本不足")


class AnalyzeOut(BaseModel):
    sight_id: int
    sample_count: int
    insufficient: bool = False

    emotion_dist: EmotionDist
    wordcloud_positive: List[WordCloudItem] = Field(default_factory=list)
    wordcloud_negative: List[WordCloudItem] = Field(default_factory=list)

    high_value_comments: List[HighValueComment] = Field(default_factory=list)