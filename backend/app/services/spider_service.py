import sys
import asyncio
from typing import Optional, List, Tuple
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, desc
from app.db.models.sight import CtripSight
from app.schemas.spider import SpiderRunRequest

async def run_spider_task(req: SpiderRunRequest) -> int:
    """
    Start the spider subprocess.
    Returns the PID of the subprocess.
    """
    cmd = [
        sys.executable,
        "-m",
        "app.util.ctrip_spider",
        "--city",
        req.city,
        "--pages",
        str(req.pages),
    ]
    
    if req.start_page and req.start_page > 1:
        cmd.extend(["--start-page", str(req.start_page)])
        
    # Using asyncio.create_subprocess_exec to run non-blocking
    process = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE
    )
    
    # We are not waiting for it to finish here, we just start it.
    # In a real production system, you'd want to track the task status in a DB/Redis.
    # For now, we just return the PID.
    return process.pid

async def get_sights_list(
    db: AsyncSession, 
    page: int = 1, 
    size: int = 20, 
    province: Optional[str] = None, 
    city_name: Optional[str] = None
) -> Tuple[List[CtripSight], int]:
    """
    Get paginated CtripSight list with filters.
    """
    stmt = select(CtripSight)
    
    if province:
        stmt = stmt.where(CtripSight.province.contains(province))
    if city_name:
        stmt = stmt.where(CtripSight.city_name.contains(city_name))
        
    # Count total
    count_stmt = select(func.count()).select_from(stmt.subquery())
    total = await db.scalar(count_stmt) or 0
    
    # Pagination
    stmt = stmt.order_by(desc(CtripSight.heat_score))
    stmt = stmt.offset((page - 1) * size).limit(size)
    
    result = await db.execute(stmt)
    items = result.scalars().all()
    
    return list(items), total
