from __future__ import annotations

import asyncio
import os
import sys
import uuid
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from typing import Any, AsyncGenerator, Dict, List, Optional

from pathlib import Path

from fastapi import APIRouter, Depends, Query, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from pydantic import BaseModel

from app.db.base import get_session
from app.db.models.sight import Sight, CtripSight
from app.schemas.comment import (
    AnalyzeIn,
    AnalyzeOut,
    CityOut,
    CommentPageOut,
    FetchCommentsIn,
    FetchCommentsOut,
    ProvinceOut,
    SightDetailOut,
    SightListItemOut,
)
from app.services.comment_service import (
    analyze_comments,
    fetch_comments_if_needed,
    get_sight_detail,
    list_cities,
    list_provinces,
    list_sights,
    page_comments,
)


router = APIRouter(prefix="/api/comments", tags=["comments"])

# ------------------------------
# In-memory crawl job registry
# ------------------------------
# No persistence required (per project requirement). This is ONLY for UI progress display.
# NOTE: if you run uvicorn with multiple workers, each worker keeps its own job state.

_TZ_BJ = timezone(timedelta(hours=8))

@dataclass
class CrawlJob:
    job_id: str
    sight_id: int
    city_id: str
    status: str  # running | success | failed
    latest_line: str
    started_at: str
    finished_at: Optional[str] = None
    return_code: Optional[int] = None
    error: Optional[str] = None


# job_id -> CrawlJob
_CRAWL_JOBS: Dict[str, CrawlJob] = {}
_CRAWL_LOCK = asyncio.Lock()


class CrawlStartOut(BaseModel):
    job_id: str
    status: str


class CrawlStatusOut(BaseModel):
    job_id: str
    status: str
    sight_id: int
    city_id: str
    latest_line: str
    started_at: str
    finished_at: Optional[str] = None
    return_code: Optional[int] = None
    error: Optional[str] = None


def _analysis_export_path(sight_id: int) -> Path:
    """Return path to exported analysis json file, e.g. backend/offline_ml/outputs/analysis_8979.json"""
    backend_dir = Path(__file__).resolve().parents[2]  # .../backend
    out_dir = backend_dir / "offline_ml" / "outputs"
    return out_dir / f"analysis_{int(sight_id)}.json"


# ------------------------------
# Internal helpers for spider jobs
# ------------------------------

def _now_bj_str() -> str:
    return datetime.now(_TZ_BJ).strftime("%Y-%m-%d %H:%M:%S")


def _backend_root_dir() -> Path:
    # .../backend/app/api/comment.py -> parents[2] = .../backend
    return Path(__file__).resolve().parents[2]


def _build_spider_cmd(city_name: str, ctrip_id: int) -> List[str]:
    """Build spider command for the new requests-based comment spider.

    New spider entry:
      python -m app.util.comment_spider --city <城市名> --ctrip_id <携程景点ID>

    NOTE: We intentionally DO NOT pass legacy selenium args (headless/latest) to avoid
    incompatibility when the script arguments change.
    """
    return [
        sys.executable,
        "-u",  # unbuffered stdout for real-time progress
        "-m",
        "app.util.comment_spider",
        "--city",
        str(city_name),
        "--ctrip_id",
        str(int(ctrip_id)),
    ]


def _run_spider_job_sync(job_id: str) -> None:
    """Sync wrapper to execute the async job runner inside a thread."""
    asyncio.run(_run_spider_job(job_id))


async def _run_spider_job(job_id: str) -> None:
    """Run the spider as a subprocess and keep updating job.latest_line."""
    async with _CRAWL_LOCK:
        job = _CRAWL_JOBS.get(job_id)

    if not job:
        return

    backend_dir = _backend_root_dir()
    # New spider expects city name + ctrip_id
    cmd = _build_spider_cmd(job.city_id, job.sight_id)

    # Use line-buffered text output
    try:
        proc = subprocess.Popen(
            cmd,
            cwd=str(backend_dir),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            universal_newlines=True,
            env={**os.environ, "PYTHONUNBUFFERED": "1"},
        )
    except Exception as e:
        async with _CRAWL_LOCK:
            job.status = "failed"
            job.error = f"Failed to start spider: {e}"
            job.finished_at = _now_bj_str()
        return

    def _update_line(line: str) -> None:
        # called from a worker thread
        line = (line or "").rstrip("\n")
        if not line:
            return
        # Keep only the latest meaningful line for UI
        if line.startswith("[Spider]"):
            job.latest_line = line

    try:
        # Blocking read in a worker thread
        if proc.stdout:
            for line in proc.stdout:
                _update_line(line)

        rc = proc.wait()
        async with _CRAWL_LOCK:
            job.return_code = rc
            job.finished_at = _now_bj_str()
            job.status = "success" if rc == 0 else "failed"
            if job.status == "failed" and not job.error:
                job.error = f"Spider exited with code {rc}"

    except Exception as e:
        async with _CRAWL_LOCK:
            job.status = "failed"
            job.error = f"Spider runtime error: {e}"
            job.finished_at = _now_bj_str()


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async for session in get_session():
        yield session


@router.get("/provinces", response_model=List[ProvinceOut])
async def api_list_provinces(db: AsyncSession = Depends(get_db)):
    items = await list_provinces(db)
    return [{"name": x} for x in items]


@router.get("/cities", response_model=List[CityOut])
async def api_list_cities(
    province: Optional[str] = Query(None, description="省份（可选），如 湖北 或 湖北省 或 北京市"),
    db: AsyncSession = Depends(get_db),
):
    return await list_cities(db, province=province)


@router.get("/sights", response_model=List[SightListItemOut])
async def api_list_sights(
    province: Optional[str] = Query(None, description="省份（可选）"),
    city_id: Optional[str] = Query(None, description="城市ID（可选，建议优先用 city_id）"),
    keyword: Optional[str] = Query(None, description="景点名称关键词（可选，命中优先展示）"),
    sort: str = Query("heat_desc", enum=["heat_desc", "score_desc", "comment_desc"], description="排序方式"),
    limit: int = Query(10, ge=1, le=50, description="返回数量（建议前端固定 10）"),
    db: AsyncSession = Depends(get_db),
):
    return await list_sights(
        db,
        province=province,
        city_id=city_id,
        keyword=keyword,
        sort=sort,
        limit=limit,
    )


@router.get("/sights/{sight_id}", response_model=SightDetailOut)
async def api_get_sight_detail(
    sight_id: int,
    db: AsyncSession = Depends(get_db),
):
    return await get_sight_detail(db, sight_id=sight_id)


@router.get("/sights/{sight_id}/comments", response_model=CommentPageOut)
async def api_page_comments(
    sight_id: int,
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=50),
    sort: str = Query("date_desc", enum=["date_desc", "date_asc", "score_desc", "score_asc"]),
    db: AsyncSession = Depends(get_db),
):
    total, items = await page_comments(
        db,
        sight_id=sight_id,
        page=page,
        page_size=page_size,
        sort=sort,
    )
    return {"total": total, "page": page, "page_size": page_size, "items": items}


@router.post("/sights/{sight_id}/fetch-comments", response_model=FetchCommentsOut)
async def api_fetch_comments(
    sight_id: int,
    payload: FetchCommentsIn = FetchCommentsIn(),
    db: AsyncSession = Depends(get_db),
):
    return await fetch_comments_if_needed(
        db,
        sight_id=sight_id,
        max_comments=payload.max_comments,
        min_trigger=payload.min_trigger,
        near_ratio=payload.near_ratio,
    )


# ------------------------------
# API: Start/Query Crawl Job
# ------------------------------

@router.post("/sights/{sight_id}/crawl", response_model=CrawlStartOut)
async def api_start_crawl_job(
    sight_id: int,
    db: AsyncSession = Depends(get_db),
):
    """Start selenium spider as a background subprocess.

    - sight_id: MUST be ctrip_id (comments.sight_id)
    - city_id will be resolved from DB
    """
    # Resolve city_id from DB
    # NOTE: Frontend passes `sight_id` as comments.sight_id, which is `sights.ctrip_id`.
    # For compatibility, we resolve by ctrip_id first, then fallback to internal PK id.

    city_id: Optional[str] = None
    city_name: Optional[str] = None

    # 1) Resolve by ctrip_id
    stmt = (
        select(CtripSight.city_id, CtripSight.city_name)
        .where(CtripSight.ctrip_id == int(sight_id))
        .limit(1)
    )
    row = (await db.execute(stmt)).first()
    if row:
        city_id, city_name = row[0], row[1]

    # 2) Fallback: resolve by internal id
    if not city_id or not city_name:
        stmt2 = (
            select(CtripSight.city_id, CtripSight.city_name)
            .where(CtripSight.id == int(sight_id))
            .limit(1)
        )
        row2 = (await db.execute(stmt2)).first()
        if row2:
            city_id, city_name = row2[0], row2[1]

    if not city_id or not city_name:
        raise HTTPException(
            status_code=400,
            detail="Cannot resolve city_id/city_name for this sight",
        )

    job_id = uuid.uuid4().hex
    job = CrawlJob(
        job_id=job_id,
        sight_id=int(sight_id),
        # NOTE: for the new spider, we pass city_name via this field (keeps struct unchanged)
        city_id=str(city_name),
        status="running",
        latest_line="[Spider] starting...",
        started_at=_now_bj_str(),
    )

    async with _CRAWL_LOCK:
        _CRAWL_JOBS[job_id] = job

    # Run subprocess logic in a dedicated thread to avoid blocking the event loop
    asyncio.create_task(asyncio.to_thread(_run_spider_job_sync, job_id))

    return {"job_id": job_id, "status": "running"}


@router.get("/crawl-jobs/{job_id}", response_model=CrawlStatusOut)
async def api_get_crawl_job(job_id: str):
    async with _CRAWL_LOCK:
        job = _CRAWL_JOBS.get(job_id)

    if not job:
        raise HTTPException(status_code=404, detail="job not found")

    return {
        "job_id": job.job_id,
        "status": job.status,
        "sight_id": job.sight_id,
        "city_id": job.city_id,
        "latest_line": job.latest_line,
        "started_at": job.started_at,
        "finished_at": job.finished_at,
        "return_code": job.return_code,
        "error": job.error,
    }


@router.post("/sights/{sight_id}/analyze", response_model=AnalyzeOut)
async def api_analyze_comments(
    sight_id: int,
    payload: AnalyzeIn = AnalyzeIn(),
    db: AsyncSession = Depends(get_db),
):
    return await analyze_comments(
        db,
        sight_id=sight_id,
        max_samples=payload.max_samples,
        min_samples=payload.min_samples,
    )


@router.get("/sights/{sight_id}/analysis/export")
async def api_export_analysis_json(sight_id: int):
    """Download analysis result json generated by /analyze."""
    path = _analysis_export_path(sight_id)
    if not path.exists():
        raise HTTPException(
            status_code=404,
            detail={
                "message": "analysis json not found, please run analyze first",
                "expected_file": path.name,
            },
        )

    return FileResponse(
        path=str(path),
        media_type="application/json",
        filename=path.name,
    )