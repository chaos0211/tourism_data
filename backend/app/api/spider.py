from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from app.db.base import get_session
from app.schemas.spider import SpiderRunRequest, SpiderRunResponse, CtripSightPage, CtripSightDTO
from app.services import spider_service
from typing import Optional

router = APIRouter(prefix="/spider", tags=["spider"])

@router.post("/run")
async def run_spider(req: SpiderRunRequest):
    pid = await spider_service.run_spider_task(req)
    return SpiderRunResponse(
        status="started",
        message=f"Spider started for city {req.city} (pid={pid})",
        pid=pid
    )

@router.get("/sights", response_model=CtripSightPage)
async def list_sights(
    page: int = 1,
    size: int = 20,
    province: Optional[str] = None,
    city_name: Optional[str] = None,
    db: AsyncSession = Depends(get_session)
):
    items, total = await spider_service.get_sights_list(db, page, size, province, city_name)
    return CtripSightPage(
        total=total,
        items=items,
        page=page,
        size=size
    )
