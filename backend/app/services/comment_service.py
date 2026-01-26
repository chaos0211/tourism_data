from __future__ import annotations

import json
import re
from collections import Counter
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import joblib
import jieba

from fastapi import HTTPException
from sqlalchemy import func, select, desc, asc
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.sight import City, Comment, Sight, CtripSight


# NOTE:
# 后端“评论分析”改为：加载离线训练得到的 joblib 模型进行预测，再做词云/统计。
# - 模型输入与 offline_ml/01_clean_text.py 一致：jieba 分词 + 停用词过滤后，用空格拼接。
# - 这里不再使用“正则粗分词”做核心分析，只作为兜底。

_CJK_RE = re.compile(r"[\u4e00-\u9fff]{2,}")  # 连续中文（>=2）
_ALNUM_RE = re.compile(r"[A-Za-z0-9]{2,}")    # 连续字母数字（>=2）

_DEFAULT_STOPWORDS = {
    "的", "了", "和", "与", "及", "或", "而", "但", "也", "都", "就", "很", "非常", "一个", "一些",
    "我们", "你", "我", "他", "她", "它", "他们", "她们", "它们", "这", "那", "这里", "那里",
    "可以", "觉得", "感觉", "还是", "不是", "没有", "因为", "所以", "如果", "比较", "但是",
}

# 简易缓存：避免每次点击都重复 load joblib
_MODEL_CACHE: Dict[str, object] = {}


def _parse_img_urls(v) -> List[str]:
    """Parse image urls from various formats.

    Supported:
    - python list
    - JSON list string
    - comma/space separated string
    - pipe separated string ("url1|url2|...")  <-- Ctrip cover_image_urls
    """
    if v is None:
        return []
    if isinstance(v, list):
        return [str(x).strip() for x in v if str(x).strip()]
    if isinstance(v, (bytes, bytearray)):
        try:
            v = v.decode("utf-8", errors="ignore")
        except Exception:
            return []
    s = str(v).strip()
    if not s:
        return []

    # JSON array string
    if (s.startswith("[") and s.endswith("]")):
        try:
            obj = json.loads(s)
            if isinstance(obj, list):
                return [str(x).strip() for x in obj if str(x).strip()]
        except Exception:
            pass

    # Pipe separated (ctrip)
    if "|" in s and "http" in s:
        parts = [p.strip() for p in s.split("|") if p.strip()]
        return parts

    # Comma/space separated
    parts = re.split(r"[,\s]+", s)
    return [p.strip() for p in parts if p.strip()]


def _infer_sentiment(label: Optional[str], user_score: Optional[float]) -> str:
    # 如果库里已有标签，优先用库里标签
    if label and str(label).strip():
        return str(label).strip()
    # 否则用简单规则兜底（不等于训练模型；用于当前闭环）
    if user_score is None:
        return "Neutral"
    try:
        us = float(user_score)
    except Exception:
        return "Neutral"
    if us >= 4:
        return "Positive"
    if us <= 2:
        return "Negative"
    return "Neutral"


def _tokenize(text: str) -> List[str]:
    """Tokenize for ML + wordcloud.

    规则：
    - 以 jieba 分词为主（与离线清洗一致）
    - 过滤停用词、空白、过短 token
    - 英文/数字片段作为补充
    """
    if not text:
        return []

    s = str(text).strip()
    if not s:
        return []

    # jieba 分词（中文为主）
    tokens: List[str] = []
    try:
        for w in jieba.lcut(s, cut_all=False):
            w = (w or "").strip()
            if not w:
                continue
            if w in _DEFAULT_STOPWORDS:
                continue
            # 过滤纯标点/过短
            if len(w) < 2:
                continue
            tokens.append(w)
    except Exception:
        tokens = []

    # 补充：英文/数字词
    try:
        tokens += _ALNUM_RE.findall(s)
    except Exception:
        pass

    # 兜底：如果 jieba 得到空，至少给正则中文片段
    if not tokens:
        try:
            tokens = _CJK_RE.findall(s) + _ALNUM_RE.findall(s)
        except Exception:
            tokens = []

    return tokens
# -----------------------------
# analyze comments (sentiment + wordcloud + high value)
# -----------------------------

def _beijing_now_str() -> str:
    """Return current time string in Beijing time (Asia/Shanghai)."""
    try:
        return datetime.now(ZoneInfo("Asia/Shanghai")).strftime("%Y-%m-%d %H:%M")
    except Exception:
        # Fallback: naive local time
        return datetime.now().strftime("%Y-%m-%d %H:%M")


def _analysis_export_dir() -> Path:
    """Directory to store exported analysis json for frontend download button."""
    # backend/offline_ml/outputs
    backend_dir = Path(__file__).resolve().parents[2]
    out_dir = backend_dir / "offline_ml" / "outputs"
    out_dir.mkdir(parents=True, exist_ok=True)
    return out_dir


def _load_model_version(default: str = "V2.1.0") -> str:
    """Try to read model version from offline_ml/artifacts/metrics.json."""
    try:
        metrics_path = _artifacts_dir() / "metrics.json"
        if metrics_path.exists():
            obj = json.loads(metrics_path.read_text(encoding="utf-8"))
            v = obj.get("model_version") or obj.get("version")
            if v and str(v).strip():
                return str(v).strip()
    except Exception:
        pass
    return default


def _export_analysis_json(ctrip_id: int, payload: dict) -> str:
    """Write analysis json to disk and return filename (e.g. analysis_8979.json)."""
    filename = f"analysis_{int(ctrip_id)}.json"
    try:
        out_path = _analysis_export_dir() / filename
        out_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, default=str),
            encoding="utf-8",
        )
    except Exception:
        # Export failure should not break main analysis
        return filename
    return filename

def _artifacts_dir() -> Path:
    """Resolve offline_ml/artifacts path from backend runtime."""
    # comment_service.py -> app/services -> app -> backend
    backend_dir = Path(__file__).resolve().parents[2]
    return backend_dir / "offline_ml" / "artifacts"


def _load_sentiment_artifacts() -> Tuple[object, object]:
    """Load (vectorizer, model) from joblib with in-process cache."""
    if "vectorizer" in _MODEL_CACHE and "model" in _MODEL_CACHE:
        return _MODEL_CACHE["vectorizer"], _MODEL_CACHE["model"]

    ad = _artifacts_dir()
    vec_path = ad / "vectorizer.joblib"
    model_path = ad / "sentiment_model.joblib"

    if not vec_path.exists() or not model_path.exists():
        raise HTTPException(
            status_code=500,
            detail=(
                "Sentiment model artifacts not found. "
                "Please run offline_ml/02_train_sentiment.py first. "
                f"Expected: {vec_path} and {model_path}"
            ),
        )

    try:
        vectorizer = joblib.load(vec_path)
        model = joblib.load(model_path)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to load model artifacts: {e}")

    _MODEL_CACHE["vectorizer"] = vectorizer
    _MODEL_CACHE["model"] = model
    return vectorizer, model


def _to_model_text(tokens: List[str]) -> str:
    """Convert tokens -> model input string (space separated)."""
    return " ".join([t for t in tokens if t and isinstance(t, str)])


def _predict_sentiment(model, vectorizer, text: str) -> Tuple[str, float]:
    """Predict sentiment label and score.

    Returns:
    - label: Positive / Neutral / Negative
    - score: [-1, 1] (mapped from proba)

    Notes:
    - 02 训练通常是二分类（好评=1，差评/中评=0）。
    - 为了前端可解释，设置中性阈值带：0.4~0.6。
    """
    tokens = _tokenize(text)
    model_input = _to_model_text(tokens)
    if not model_input:
        return "Neutral", 0.0

    X = vectorizer.transform([model_input])

    # 尽量用 predict_proba，如果没有就用 decision_function
    p_pos: Optional[float] = None
    try:
        proba = model.predict_proba(X)
        # 二分类：取正类概率
        p_pos = float(proba[0][1])
    except Exception:
        p_pos = None

    if p_pos is None:
        try:
            # 线性模型可能有 decision_function
            score_raw = float(model.decision_function(X)[0])
            # 近似 sigmoid
            import math

            p_pos = 1.0 / (1.0 + math.exp(-score_raw))
        except Exception:
            # 最后兜底
            try:
                pred = int(model.predict(X)[0])
                p_pos = 1.0 if pred == 1 else 0.0
            except Exception:
                return "Neutral", 0.0

    # 阈值映射到三类
    if p_pos >= 0.6:
        label = "Positive"
    elif p_pos <= 0.4:
        label = "Negative"
    else:
        label = "Neutral"

    # score 映射到 [-1, 1]
    score = max(-1.0, min(1.0, 2.0 * float(p_pos) - 1.0))
    return label, score


def _normalize_province_for_filter(p: Optional[str]) -> Optional[str]:
    if not p:
        return None
    return p.strip()


# -----------------------------
# provinces / cities
# -----------------------------

async def list_provinces(db: AsyncSession) -> List[str]:
    stmt = select(func.distinct(City.province)).where(City.province.is_not(None))
    res = await db.execute(stmt)
    vals = [str(x[0]).strip() for x in res.all() if x and x[0] is not None and str(x[0]).strip()]
    vals.sort()
    return vals


async def list_cities(db: AsyncSession, province: Optional[str] = None) -> List[dict]:
    stmt = select(City.city_id, City.city_name, City.province)
    p = _normalize_province_for_filter(province)
    if p:
        # 允许用户传“湖北省/湖北”，这里做宽松匹配：包含即可
        stmt = stmt.where(City.province == p)

    stmt = stmt.order_by(City.city_name.asc())
    res = await db.execute(stmt)
    rows = res.all()

    out = []
    for r in rows:
        out.append(
            {
                "city_id": str(r.city_id),
                "city_name": str(r.city_name),
                "province": (str(r.province) if r.province is not None else None),
            }
        )
    return out


# -----------------------------
# sights list / detail
# -----------------------------

# Internal helper: resolve (db_id, ctrip_id) from either DB id or ctrip_id
async def _resolve_sight_ids(db: AsyncSession, any_id: int) -> Tuple[int, int]:
    """Resolve (db_id, ctrip_id) from either DB id or ctrip_id.

    - If `any_id` matches CtripSight.id -> use it.
    - Else if matches CtripSight.ctrip_id -> resolve the corresponding CtripSight.id.
    """
    # Try DB id
    res1 = await db.execute(select(CtripSight.id, CtripSight.ctrip_id).where(CtripSight.id == any_id))
    row1 = res1.first()
    if row1:
        db_id = int(row1[0])
        ctrip_id = int(row1[1]) if row1[1] is not None else int(any_id)
        return db_id, ctrip_id

    # Try ctrip id
    res2 = await db.execute(select(CtripSight.id, CtripSight.ctrip_id).where(CtripSight.ctrip_id == any_id))
    row2 = res2.first()
    if row2:
        db_id = int(row2[0])
        ctrip_id = int(row2[1]) if row2[1] is not None else int(any_id)
        return db_id, ctrip_id

    raise HTTPException(status_code=404, detail="Sight not found")

async def list_sights(
    db: AsyncSession,
    province: Optional[str] = None,
    city_id: Optional[str] = None,
    keyword: Optional[str] = None,
    sort: str = "heat_desc",
    limit: int = 10,
) -> List[dict]:
    p = _normalize_province_for_filter(province)
    kw = (keyword or "").strip()
    sort = sort or "heat_desc"

    # 排序列（以 ctrip_sights 为准）
    if sort == "score_desc":
        order_col = desc(CtripSight.score)
    elif sort == "comment_desc":
        order_col = desc(CtripSight.comment_count_all)
    else:
        order_col = desc(CtripSight.heat_score)

    # ✅ 对外 sight_id 统一返回 ctrip_id
    base = (
        select(
            CtripSight.ctrip_id.label("sight_id"),   # external sight_id = ctrip_id
            CtripSight.ctrip_id.label("ctrip_id"),
            CtripSight.name.label("name"),
            CtripSight.heat_score.label("heat_score"),
            CtripSight.score.label("score"),
            CtripSight.comment_count_all.label("comment_count_all"),
            CtripSight.city_id.label("city_id"),
            CtripSight.city_name.label("city_name"),
            CtripSight.province.label("province"),
            CtripSight.cover_image_urls.label("cover_image_urls"),
        )
        .join(City, City.city_id == CtripSight.city_id)
    )

    if p:
        base = base.where(City.province == p)
    if city_id:
        base = base.where(City.city_id == city_id)

    async def _rows_to_items(rows) -> List[dict]:
        items = []
        for r in rows:
            imgs = _parse_img_urls(getattr(r, "cover_image_urls", None))
            cover = imgs[0] if imgs else None
            items.append(
                {
                    "sight_id": int(r.sight_id),  # ✅ ctrip_id
                    "ctrip_id": int(r.ctrip_id) if r.ctrip_id is not None else None,
                    "name": str(r.name),
                    "city_id": str(r.city_id) if r.city_id is not None else None,
                    "city_name": str(r.city_name) if r.city_name is not None else None,
                    "province": str(r.province) if r.province is not None else None,
                    "heat_score": float(r.heat_score or 0.0),
                    "score": float(r.score or 0.0),
                    "comment_count_all": int(r.comment_count_all or 0),
                    "cover_img": cover,
                    "images": imgs,
                }
            )
        return items

    # keyword 优先，再补齐 top
    picked_ctrip_ids = set()
    out: List[dict] = []

    if kw:
        stmt_kw = base.where(CtripSight.name.like(f"%{kw}%")).order_by(order_col).limit(limit)
        res_kw = await db.execute(stmt_kw)
        rows_kw = res_kw.all()
        items_kw = await _rows_to_items(rows_kw)
        for it in items_kw:
            picked_ctrip_ids.add(it["sight_id"])  # ✅ ctrip_id
        out.extend(items_kw)

    if len(out) < limit:
        stmt_top = base
        if picked_ctrip_ids:
            stmt_top = stmt_top.where(CtripSight.ctrip_id.notin_(list(picked_ctrip_ids)))
        stmt_top = stmt_top.order_by(order_col).limit(limit - len(out))
        res_top = await db.execute(stmt_top)
        rows_top = res_top.all()
        out.extend(await _rows_to_items(rows_top))

    return out[:limit]


async def get_sight_detail(db: AsyncSession, sight_id: int) -> dict:
    # 对外 sight_id 统一约定为 ctrip_id
    ctrip_id = int(sight_id)

    stmt = (
        select(
            CtripSight.ctrip_id.label("ctrip_id"),
            CtripSight.name.label("name"),
            CtripSight.heat_score.label("heat_score"),
            CtripSight.score.label("score"),
            CtripSight.comment_count_all.label("comment_count_all"),
            CtripSight.city_id.label("city_id"),
            CtripSight.city_name.label("city_name"),
            CtripSight.province.label("province"),
            CtripSight.cover_image_urls.label("cover_image_urls"),
            CtripSight.address.label("address"),
            CtripSight.description.label("description"),
        )
        .where(CtripSight.ctrip_id == ctrip_id)
    )

    res = await db.execute(stmt)
    r = res.first()
    if not r:
        raise HTTPException(status_code=404, detail="Sight not found")

    images = _parse_img_urls(getattr(r, "cover_image_urls", None))

    # 如果景点本身没图，可以从评论里补一些（最多取 12 张）
    if not images:
        stmt_img = (
            select(Comment.img_urls)
            .where(Comment.sight_id == ctrip_id, Comment.img_urls.is_not(None))
            .limit(300)
        )
        res_img = await db.execute(stmt_img)
        imgs = []
        for row in res_img.all():
            imgs.extend(_parse_img_urls(row[0]))
            if len(imgs) >= 12:
                break
        images = imgs[:12]

    intro = None
    try:
        intro_val = getattr(r, "description", None)
        intro = (str(intro_val).strip() or None) if intro_val is not None else None
    except Exception:
        intro = None

    return {
        # IMPORTANT: 对外 sight_id 直接返回 ctrip_id
        "sight_id": int(ctrip_id),
        "ctrip_id": int(getattr(r, "ctrip_id", ctrip_id)),
        "name": str(r.name),
        "city_id": str(r.city_id) if r.city_id is not None else None,
        "city_name": str(r.city_name) if r.city_name is not None else None,
        "province": str(r.province) if r.province is not None else None,
        "heat_score": float(r.heat_score or 0.0),
        "score": float(r.score or 0.0),
        "comment_count_all": int(r.comment_count_all or 0),
        "address": (str(getattr(r, "address", "")) or None) if hasattr(r, "address") else None,
        "intro": intro,
        "images": images,
    }


# -----------------------------
# comments paging
# -----------------------------

async def page_comments(
    db: AsyncSession,
    sight_id: int,
    page: int = 1,
    page_size: int = 10,
    sort: str = "date_desc",
) -> Tuple[int, List[dict]]:
    if page < 1:
        page = 1
    if page_size < 1:
        page_size = 10

    # NOTE: comments.sight_id stores Ctrip ctrip_id, not Sight.id
    ctrip_id = sight_id

    # total
    stmt_total = select(func.count(Comment.id)).where(Comment.sight_id == ctrip_id)
    res_total = await db.execute(stmt_total)
    total = int(res_total.scalar_one() or 0)

    # order
    if sort == "date_asc":
        order_col = asc(Comment.comment_date)
    elif sort == "score_desc":
        order_col = desc(Comment.user_score)
    elif sort == "score_asc":
        order_col = asc(Comment.user_score)
    else:
        order_col = desc(Comment.comment_date)

    stmt = (
        select(
            Comment.id,
            Comment.city_id,
            Comment.sight_id,
            Comment.user_name,
            Comment.user_avatar_url,
            Comment.user_score,
            Comment.content,
            Comment.comment_date,
            Comment.address_ip,
            Comment.img_urls,
        )
        .where(Comment.sight_id == ctrip_id)
        .order_by(order_col)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )

    res = await db.execute(stmt)
    rows = res.all()

    items: List[dict] = []
    for r in rows:
        items.append(
            {
                "id": int(r.id),
                "city_id": str(r.city_id) if r.city_id is not None else None,
                "sight_id": int(r.sight_id) if r.sight_id is not None else None,
                "user_name": str(r.user_name) if r.user_name is not None else None,
                "user_avatar_url": str(r.user_avatar_url) if r.user_avatar_url is not None else None,
                "user_score": float(r.user_score) if r.user_score is not None else None,
                "content": str(r.content or ""),
                "comment_date": r.comment_date,
                "address_ip": str(r.address_ip) if r.address_ip is not None else None,
                "img_urls": _parse_img_urls(r.img_urls),
            }
        )

    return total, items


# -----------------------------
# fetch comments (crawler hook)
# -----------------------------

async def fetch_comments_if_needed(
    db: AsyncSession,
    sight_id: int,
    max_comments: int = 3000,
    min_trigger: int = 200,
    near_ratio: float = 0.8,
) -> dict:
    # Resolve ids
    db_id, ctrip_id = await _resolve_sight_ids(db, sight_id)
    # 读取景点总评论数
    res_total = await db.execute(select(CtripSight.comment_count_all).where(CtripSight.id == db_id))
    total_comments = int(res_total.scalar_one_or_none() or 0)

    target = min(int(max_comments), max(int(total_comments), 0)) if total_comments > 0 else int(max_comments)

    # 已入库评论数
    res_cnt = await db.execute(select(func.count(Comment.id)).where(Comment.sight_id == ctrip_id))
    stored = int(res_cnt.scalar_one() or 0)

    # 规则：已有且接近目标 → 跳过
    if target > 0 and stored >= int(target * float(near_ratio)):
        return {
            "action": "skipped",
            "reason": "已有评论数量已接近目标，无需抓取",
            "stored_count": stored,
            "target_count": target,
            "total_comments": total_comments,
        }

    # 规则：没有评论或少于 min_trigger → 启动抓取
    if stored == 0 or stored < int(min_trigger):
        # 这里预留“真正爬虫”的接入点：你后续把 etl/crawler 的调用封装成一个函数即可
        # 当前先返回 started，让前端进入“抓取中”状态；前端可轮询 /comments 看数量是否增长
        return {
            "action": "started",
            "reason": "评论不足，已触发抓取（爬虫接入点已预留）",
            "stored_count": stored,
            "target_count": target,
            "total_comments": total_comments,
        }

    # 否则：不强制抓取
    return {
        "action": "skipped",
        "reason": "评论数量不低于触发阈值，默认不抓取",
        "stored_count": stored,
        "target_count": target,
        "total_comments": total_comments,
    }


# -----------------------------
# analyze comments (sentiment + wordcloud + high value)
# -----------------------------

async def analyze_comments(
    db: AsyncSession,
    sight_id: int,
    max_samples: int = 0,
    min_samples: int = 50,
) -> dict:
    """Analyze comments via trained ML model (joblib).

    - sight_id 可以是 Sight.id 或 Sight.ctrip_id
    - comments 表的 sight_id 存的是 ctrip_id
    - max_samples=0 表示全量（推荐用于论文/答辩的可信结果）
    """
    # sight_id may be DB id or ctrip_id; comments store ctrip_id
    _, ctrip_id = await _resolve_sight_ids(db, sight_id)

    # Load artifacts once
    vectorizer, model = _load_sentiment_artifacts()

    stmt = (
        select(
            Comment.id,
            Comment.user_score,
            Comment.comment_date,
            Comment.content,
        )
        .where(Comment.sight_id == ctrip_id)
        .order_by(desc(Comment.comment_date))
    )

    # max_samples <= 0 => full scan
    if int(max_samples) > 0:
        stmt = stmt.limit(int(max_samples))

    res = await db.execute(stmt)
    rows = res.all()

    sample_count = len(rows)
    insufficient = sample_count < int(min_samples)

    # 情绪分布
    pos = neu = neg = 0
    pos_tokens: List[str] = []
    neg_tokens: List[str] = []

    hv: List[dict] = []

    for r in rows:
        content = str(r.content or "")

        # 用训练模型预测（不再使用 DB 里的 sentiment_label 注入值）
        label, score = _predict_sentiment(model, vectorizer, content)

        if label == "Positive":
            pos += 1
            pos_tokens.extend(_tokenize(content))
        elif label == "Negative":
            neg += 1
            neg_tokens.extend(_tokenize(content))
        else:
            neu += 1

        # 高价值评分（可解释）：模型置信度 + 评分 + 信息量
        length = len(content.strip())
        us = float(r.user_score) if r.user_score is not None else 0.0
        conf = abs(float(score))  # 0~1
        hv_score = conf * 20.0 + us * 10.0 + min(length, 240) / 12.0

        hv.append(
            {
                "id": int(r.id),
                "user_score": float(r.user_score) if r.user_score is not None else None,
                "sentiment_label": label,
                "comment_date": r.comment_date,
                "content": content,
                "_hv_score": hv_score,
            }
        )

    total = pos + neu + neg

    def _top_wordcloud(tokens: List[str], topn: int = 60) -> List[dict]:
        if not tokens:
            return []
        cnt = Counter(tokens)
        items = []
        for w, c in cnt.items():
            if not w:
                continue
            if w in _DEFAULT_STOPWORDS:
                continue
            if len(w) < 2:
                continue
            # 过滤纯数字
            if str(w).isdigit():
                continue
            if int(c) < 2:
                continue
            items.append((w, int(c)))

        items.sort(key=lambda x: x[1], reverse=True)
        return [{"word": w, "weight": int(c)} for w, c in items[:topn]]

    # 高价值评论：按 hv_score 排序，取 Top 20
    hv.sort(key=lambda x: x["_hv_score"], reverse=True)
    hv_out: List[dict] = []
    for x in hv[:20]:
        x.pop("_hv_score", None)
        hv_out.append(x)

    analysis_time = _beijing_now_str()
    model_version = _load_model_version("V2.1.0")

    result = {
        "sight_id": int(ctrip_id),
        "sample_count": int(sample_count),
        "insufficient": bool(insufficient),
        "analysis_time": analysis_time,  # Beijing time
        "model_version": model_version,
        "emotion_dist": {"positive": int(pos), "neutral": int(neu), "negative": int(neg), "total": int(total)},
        "wordcloud_positive": _top_wordcloud(pos_tokens),
        "wordcloud_negative": _top_wordcloud(neg_tokens),
        "high_value_comments": hv_out,
    }

    # Export for frontend "导出结果" button
    exported_filename = _export_analysis_json(int(ctrip_id), result)
    result["export_file"] = exported_filename

    return result