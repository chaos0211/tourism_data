from __future__ import annotations

from typing import AsyncGenerator, List

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_session
# NOTE: API 层不直接操作 ORM（SQL 下沉到 services）
from app.schemas.analysis import (
    CityCommentTrendOut,
    CityHeatDetailOut,
    CityStatsOut,
    ProvinceHeatItemOut,
    ProvinceTopCitiesOut,
    SeasonalityOut,
    SightDeepDiveOut,
    SightRankOut,
    SightHeatDistributionOut,
    SightDescriptionWordcloudOut,
    CityFilterItemOut,
    SightFilterItemOut,
)

from app.services.analysis_service import (
    svc_city_heat_summary,
    svc_list_provinces,
    svc_list_cities,
    svc_list_sights,
    svc_province_top_cities,
    svc_sight_description_wordcloud,
    svc_sight_heat_distribution,
    svc_province_heat_map,
    svc_city_comment_trend,
)


router = APIRouter(prefix="/api/analytics", tags=["analytics"])


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async for session in get_session():
        yield session


# -----------------------------
# 城市热度分析页（榜单 / 地图 / 趋势）
# -----------------------------

@router.get("/cities/heat-summary", response_model=List[CityStatsOut])
async def read_city_heat_summary(
    limit: int = Query(20, ge=1, le=200, description="返回城市数量"),
    sort: str = Query(
        "hot_index",
        enum=["hot_index", "hot_index_100", "heat_sum", "comment_sum", "sight_count"],
        description="排序字段",
    ),
    province: str | None = Query(None, description="按省份过滤（可选）"),
    db: AsyncSession = Depends(get_db),
):
    return await svc_city_heat_summary(db, limit=limit, sort=sort, province=province)


@router.get("/cities/heat-ranking", response_model=List[CityStatsOut])
async def read_city_heat_ranking(
    db: AsyncSession = Depends(get_db),
):
    """城市热度榜单（Top10）。

    说明：用于与“省级热力图”旁的榜单/条形高度对齐，固定返回 10 条。
    排序口径与 heat-summary 保持一致（按 hot_index_100 降序）。
    """
    return await svc_city_heat_summary(db, limit=10, sort="hot_index_100", province=None)

# -----------------------------
# 景点热度分布分析（6 个页面的后端数据接口）
# -----------------------------

@router.get("/filters/provinces", response_model=List[str])
async def list_provinces(db: AsyncSession = Depends(get_db)):
    """下拉框：省份列表（去重）。

    说明：cities.province 原始值可能是“直辖市/自治区/省份简称”。
    前端展示时可以直接用返回值，或者做一次 UI 友好化映射。
    """
    return await svc_list_provinces(db)


@router.get("/filters/cities", response_model=List[CityFilterItemOut])
async def list_cities(
    province: str | None = Query(None, description="省份过滤（可选，传 cities.province 原始值即可）"),
    db: AsyncSession = Depends(get_db),
):
    """下拉框：城市列表（可按省份过滤）。"""
    return await svc_list_cities(db, province=province)


@router.get("/filters/cities/search", response_model=List[CityFilterItemOut])
async def search_cities(
    q: str = Query(..., min_length=1, description="关键词（必填，模糊匹配城市名）"),
    limit: int = Query(20, ge=1, le=50, description="返回条数"),
    db: AsyncSession = Depends(get_db),
):
    """搜索：城市联想（输入框）。

    说明：用于前端城市多选的搜索框。
    返回结构与 /filters/cities 保持一致。
    """
    return await svc_list_cities(db, province=None, q=q, limit=limit)


@router.get("/filters/sights", response_model=List[SightFilterItemOut])
async def list_sights(
    city_id: str = Query(..., description="城市ID（例如 hangzhou14）"),
    q: str | None = Query(None, description="关键词（可选，模糊匹配景点名）"),
    limit: int = Query(50, ge=1, le=200, description="返回条数"),
    db: AsyncSession = Depends(get_db),
):
    """下拉框：景点列表（支持关键词联想）。

    注意：这里返回的是 `sights.id` 作为 sight_id（系统内部主键）。
    如果你后续要改成 `ctrip_id` 也很简单，等你确认模型字段名即可。
    """
    return await svc_list_sights(db, city_id=city_id, q=q, limit=limit)


# -----------------------------
# Options（前端兼容路由：/options/*）
# -----------------------------

@router.get("/options/cities/search", response_model=List[CityFilterItemOut])
async def options_search_cities(
    q: str = Query(..., min_length=1, description="关键词（必填，模糊匹配城市名）"),
    limit: int = Query(20, ge=1, le=50, description="返回条数"),
    db: AsyncSession = Depends(get_db),
):
    """前端兼容：城市联想搜索。"""
    return await svc_list_cities(db, province=None, q=q, limit=limit)

@router.get("/options/provinces", response_model=List[str])
async def options_provinces(db: AsyncSession = Depends(get_db)):
    """前端兼容：省份下拉选项。

    说明：前端旧代码请求的是 /api/analytics/options/provinces。
    本接口与 /filters/provinces 等价。
    """
    return await svc_list_provinces(db)


@router.get("/options/cities", response_model=List[CityFilterItemOut])
async def options_cities(
    province: str | None = Query(None, description="省份过滤（可选，传 cities.province 原始值即可）"),
    db: AsyncSession = Depends(get_db),
):
    """前端兼容：城市下拉选项。"""
    return await svc_list_cities(db, province=province)


@router.get("/options/sights", response_model=List[SightFilterItemOut])
async def options_sights(
    city_id: str = Query(..., description="城市ID（例如 hangzhou14）"),
    q: str | None = Query(None, description="关键词（可选，模糊匹配景点名）"),
    limit: int = Query(50, ge=1, le=200, description="返回条数"),
    db: AsyncSession = Depends(get_db),
):
    """前端兼容：景点下拉选项（关键词联想）。"""
    return await svc_list_sights(db, city_id=city_id, q=q, limit=limit)


@router.get("/sights/heat-distribution", response_model=SightHeatDistributionOut)
async def read_sight_heat_distribution(
    dim: str | None = Query(
        None,
        description="X 维度：comment_count/score/good_rate/bad_rate/distance_km/price",
    ),
    x: str | None = Query(
        None,
        include_in_schema=False,
        description="兼容旧参数名（内部不展示）",
    ),
    province: str | None = Query(None, description="可选：按省份过滤（cities.province 原始值）"),
    city_id: str | None = Query(None, description="可选：按城市过滤（单选，兼容旧参数）"),
    city_ids: List[str] | None = Query(None, description="可选：按多个城市过滤（多选）"),
    sight_id: int | None = Query(None, description="可选：按景点过滤（单景点时将返回单点分布）"),
    heat_min: float = Query(0.0, ge=0.0, le=10.0, description="热度下限（0~10）"),
    heat_max: float = Query(10.0, ge=0.0, le=10.0, description="热度上限（0~10）"),
    ignore_zero_comments: bool = Query(True, description="是否忽略评论数为0的景点"),
    min_comments: int = Query(1, ge=0, le=100000, description="最小评论数门槛（用于好评率/差评率等）"),
    db: AsyncSession = Depends(get_db),
):
    real_x = dim or x
    if not real_x:
        raise HTTPException(status_code=422, detail="dim is required")

    # normalize multi-city filter
    normalized_city_ids: List[str] | None = None
    if city_ids:
        normalized_city_ids = [c for c in city_ids if c]
    elif city_id:
        normalized_city_ids = [city_id]

    try:
        out = await svc_sight_heat_distribution(
            db,
            x=real_x,
            province=province,
            city_id=city_id,
            city_ids=normalized_city_ids,
            sight_id=sight_id,
            heat_min=heat_min,
            heat_max=heat_max,
            ignore_zero_comments=ignore_zero_comments,
            min_comments=min_comments,
        )

        # ---- Response model normalization (avoid ResponseValidationError) ----
        # Some service versions may return meta with `dim` instead of `x`,
        # and may return `city_ids=None`. Normalize here to match schemas.
        if getattr(out, "meta", None) is not None:
            meta = out.meta

            # ensure meta.x exists
            if getattr(meta, "x", None) in (None, ""):
                # fallback to meta.dim if present, otherwise real_x
                fallback_x = getattr(meta, "dim", None) or real_x
                try:
                    meta.x = fallback_x
                except Exception:
                    pass

            # ensure meta.city_ids is a list (not None)
            if getattr(meta, "city_ids", None) is None:
                try:
                    meta.city_ids = normalized_city_ids or []
                except Exception:
                    pass

        return out
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


# -----------------------------
# 景点简介：特征词频（词云）
# -----------------------------

@router.get("/sights/{sight_id}/description-wordcloud", response_model=SightDescriptionWordcloudOut)
async def read_sight_description_wordcloud(
    sight_id: int,
    top_k: int = Query(80, ge=10, le=200, description="返回词频 TopK"),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await svc_sight_description_wordcloud(db, sight_id=sight_id, top_k=top_k)
    except KeyError:
        raise HTTPException(status_code=404, detail="Sight not found")
    except RuntimeError as e:
        raise HTTPException(status_code=500, detail=str(e))



@router.get("/map/province-heat", response_model=List[ProvinceHeatItemOut])
async def read_province_heat_map(
    metric: str = Query(
        "hot_index",
        enum=["hot_index", "hot_index_100", "heat_sum", "comment_sum", "sight_count"],
        description="地图指标",
    ),
    db: AsyncSession = Depends(get_db),
):
    return await svc_province_heat_map(db, metric=metric)


@router.get("/cities/{city_id}/comment-trend", response_model=CityCommentTrendOut)
async def read_city_comment_trend(
    city_id: str,
    granularity: str = Query("month", enum=["month", "week", "day"], description="聚合粒度"),
    months: int = Query(12, ge=1, le=60, description="回溯月数（用于 month/week/day 统一窗口）"),
    db: AsyncSession = Depends(get_db),
):
    return await svc_city_comment_trend(db, city_id=city_id, granularity=granularity, months=months)


@router.get("/provinces/{province}/top-cities", response_model=ProvinceTopCitiesOut)
async def read_province_top_cities(
    province: str,
    limit: int = Query(5, ge=1, le=50, description="返回城市数量"),
    db: AsyncSession = Depends(get_db),
):
    return await svc_province_top_cities(db, province=province, limit=limit)


# @router.get("/cities/{city_id}/heat-detail", response_model=CityHeatDetailOut)
# async def read_city_heat_detail(
#     city_id: str,
#     db: AsyncSession = Depends(get_db),
# ):
#     return await svc_city_heat_detail(db, city_id=city_id)
#
#
# # -----------------------------
# # 其他分析接口（同样改为 async，避免 MissingGreenlet）
# # -----------------------------
#
# @router.get("/sights/ranking", response_model=List[SightRankOut])
# async def read_sight_rankings(
#     sort_by: str = Query("heat", enum=["heat", "score", "hidden_gem"], description="排序依据"),
#     limit: int = 20,
#     db: AsyncSession = Depends(get_db),
# ):
#     return await svc_sight_rankings(db, sort_by=sort_by, limit=limit)
#
#
# @router.get("/sights/{sight_id}/seasonality", response_model=SeasonalityOut)
# async def read_sight_seasonality(
#     sight_id: int,
#     db: AsyncSession = Depends(get_db),
# ):
#     return await svc_sight_seasonality(db, sight_id=sight_id)
#
#
# @router.get("/sights/{sight_id}/deep-dive", response_model=SightDeepDiveOut)
# async def read_sight_deep_dive(
#     sight_id: int,
#     db: AsyncSession = Depends(get_db),
# ):
#     return await svc_sight_deep_dive(db, sight_id=sight_id)