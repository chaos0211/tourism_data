from typing import List, Optional, Any
from pydantic import BaseModel, ConfigDict
from datetime import datetime

class SpiderRunRequest(BaseModel):
    city: str
    pages: int = 300
    start_page: int = 1

class SpiderRunResponse(BaseModel):
    status: str
    message: str
    pid: Optional[int] = None

class CtripSightDTO(BaseModel):
    id: int
    city_id: str
    city_name: str
    province: Optional[str] = None
    url: Optional[str] = None
    ctrip_id: int
    name: str
    address: Optional[str] = None
    score: float
    ranking_text: Optional[str] = None
    price: Optional[str] = None
    location: Optional[str] = None
    description: Optional[str] = None
    cover_image_urls: Optional[str] = None
    comment_count_all: int
    comment_count_good: int
    comment_count_after_buy: int
    comment_count_bad: int
    heat_score: float
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)

class CtripSightPage(BaseModel):
    total: int
    items: List[CtripSightDTO]
    page: int
    size: int
