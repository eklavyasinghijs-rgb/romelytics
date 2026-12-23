"""RomeLytics API - NLP hotel review sentiment over Rome Airbnb data in MySQL."""
import hashlib
import io
import math
import urllib.request
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

from cache import MemoryCache
from config import (
    CACHE_TTL_SECONDS, FRONTEND_DIR, MYSQL_DB, MYSQL_HOST, MYSQL_PASSWORD,
    MYSQL_PORT, MYSQL_SSL, MYSQL_SSL_CA, MYSQL_USER, PHOTO_CACHE_DIR,
)
from sentiment_engine_v2 import explain_review_v2

app = FastAPI(title="RomeLytics API", version="2.0.0")
app.add_middleware(
    CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"],
)

_connect_args = {}
if MYSQL_SSL:
    _ssl = {"check_hostname": True}
    if MYSQL_SSL_CA:
        _ssl["ca"] = MYSQL_SSL_CA
    _connect_args["ssl"] = _ssl

engine = create_engine(
    URL.create(
        "mysql+pymysql", username=MYSQL_USER, password=MYSQL_PASSWORD,
        host=MYSQL_HOST, port=MYSQL_PORT, database=MYSQL_DB,
        query={"charset": "utf8mb4"},
    ),
    connect_args=_connect_args,
    pool_pre_ping=True, pool_recycle=1800,
)
cache = MemoryCache(ttl_seconds=CACHE_TTL_SECONDS)

HOTEL_COLUMNS = """
    l.id, l.name, l.neighbourhood_cleansed AS nb, l.room_type AS rt,
    l.review_scores_rating AS rating, l.host_name, l.property_type,
    l.picture_url, l.listing_url,
    s.review_count, s.avg_hybrid, s.avg_lexical, s.avg_vader,
    s.positive, s.neutral, s.negative, s.pos_share, s.neg_share, s.rank_hybrid
"""

# Ranked score (Bayesian average): a hotel with few reviews is pulled toward the
# global average, so 1 lucky review cannot make a hotel the "best".
RANK_PRIOR_REVIEWS = 10


def adj_score_sql(alias="s", g=":prior_g", m=":prior_m"):
    n = f"COALESCE({alias}.review_count, 0)"
    return (
        f"(CASE WHEN {alias}.avg_hybrid IS NULL THEN NULL ELSE "
        f"({n} * {alias}.avg_hybrid + {m} * {g}) / ({n} + {m}) END)"
    )


HOTEL_SORTS = {
    "score_desc": "(s.avg_hybrid IS NULL), {adj} DESC, s.review_count DESC, l.id",
    "score_asc": "(s.avg_hybrid IS NULL), {adj} ASC, s.review_count DESC, l.id",
    "reviews_desc": "(s.review_count IS NULL), s.review_count DESC, l.id",
    "name_asc": "l.name ASC, l.id",
}

REVIEW_SORTS = {
    "recent": "review_date DESC, review_id DESC",
    "best": "hybrid_score DESC, review_id DESC",
    "worst": "hybrid_score ASC, review_id DESC",
}


def clean_number(value, digits=2):
    if value is None:
        return None
    value = float(value)
    if math.isnan(value) or math.isinf(value):
        return None
    return round(value, digits)


def hotel_prior(conn):
    """Global review-weighted average hybrid score and prior weight for ranking."""
    cached = cache.get("hotel_prior")
    if cached:
        return cached
    g = conn.execute(text("""
        SELECT COALESCE(SUM(avg_hybrid * review_count) / NULLIF(SUM(review_count), 0), 0)
        FROM listing_sentiment
    """)).scalar()
    data = (float(g or 0), float(RANK_PRIOR_REVIEWS))
    cache.set("hotel_prior", data)
    return data


def build_hotel_filters(q, neighbourhood, room_type, superhost, min_reviews=0):
    where = ["1=1"]
    params: dict = {}
    if min_reviews:
        where.append("COALESCE(s.review_count, 0) >= :minr")
        params["minr"] = int(min_reviews)
    if neighbourhood:
        where.append("l.neighbourhood_cleansed = :nb")
        params["nb"] = neighbourhood
    if room_type:
        where.append("l.room_type = :rt")
        params["rt"] = room_type
    if superhost == "yes":
        where.append("l.host_is_superhost = 1")
    elif superhost == "no":
        where.append("l.host_is_superhost = 0")
    if q:
        escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        where.append("l.name LIKE :q")
        params["q"] = "%" + escaped + "%"
    return " AND ".join(where), params


def hotel_item(r):
    return {
        "id": str(int(r[0])), "name": r[1], "neighbourhood": r[2], "room_type": r[3],
        "rating": clean_number(r[4], 2), "host": r[5], "property_type": r[6],
        "picture_url": r[7], "listing_url": r[8],
        "review_count": int(r[9] or 0),
        "avg_hybrid": clean_number(r[10], 4), "avg_lexical": clean_number(r[11], 4),
        "avg_vader": clean_number(r[12], 4),
        "positive": int(r[13] or 0), "neutral": int(r[14] or 0), "negative": int(r[15] or 0),
        "pos_share": clean_number(r[16], 4), "neg_share": clean_number(r[17], 4),
        "rank": int(r[18]) if r[18] is not None else None,
        "ranked_score": clean_number(r[19], 4),
    }


@app.get("/api/health")
def health():
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    return {"status": "ok", "database": MYSQL_DB}


@app.get("/api/photo/{listing_id}")
def photo(listing_id: int):
    """Serve a small cached copy of a listing photo (downloaded from Airbnb once)."""
    with engine.connect() as conn:
        row = conn.execute(text(
            "SELECT picture_url FROM listings WHERE id = :id"
        ), {"id": listing_id}).first()
    if not row or not row[0]:
        raise HTTPException(status_code=404, detail="No photo for this listing")
    url = str(row[0])
    PHOTO_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = PHOTO_CACHE_DIR / (hashlib.sha1(url.encode("utf-8")).hexdigest() + ".jpg")
    if not path.exists():
        try:
            req = urllib.request.Request(
                url, headers={
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                                  "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
                    "Accept": "image/avif,image/webp,image/*,*/*;q=0.8",
                    "Referer": "https://www.airbnb.com/",
                }
            )
            with urllib.request.urlopen(req, timeout=25) as resp:
                raw = resp.read()
            img = Image.open(io.BytesIO(raw)).convert("RGB")
            img.thumbnail((960, 960))
            img.save(path, "JPEG", quality=82, optimize=True)
        except Exception as exc:
            print(f"photo download failed for listing {listing_id}: "
                  f"{type(exc).__name__}: {exc}", flush=True)
            # Fall back to the original image URL so the browser can load it.
            return RedirectResponse(url=url, status_code=302)
    return FileResponse(
        path, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=86400"}
    )


@app.get("/api/meta")
def meta():
    cached = cache.get("meta")
    if cached:
        return cached
    with engine.connect() as conn:
        neighbourhoods = conn.execute(text("""
            SELECT l.neighbourhood_cleansed AS nb, COUNT(*) AS hotels,
                   COUNT(s.listing_id) AS scored
            FROM listings l LEFT JOIN listing_sentiment s ON s.listing_id = l.id
            GROUP BY l.neighbourhood_cleansed ORDER BY hotels DESC
        """)).fetchall()
        room_types = [r[0] for r in conn.execute(text(
            "SELECT room_type, COUNT(*) c FROM listings GROUP BY room_type ORDER BY c DESC"
        ))]
        totals = conn.execute(text("""
            SELECT COUNT(*), COUNT(s.listing_id), COALESCE(SUM(s.review_count), 0),
                   SUM(s.avg_hybrid * s.review_count) / NULLIF(SUM(s.review_count), 0),
                   SUM(s.avg_lexical * s.review_count) / NULLIF(SUM(s.review_count), 0),
                   SUM(s.avg_vader * s.review_count) / NULLIF(SUM(s.review_count), 0),
                   COALESCE(SUM(s.positive), 0), COALESCE(SUM(s.neutral), 0), COALESCE(SUM(s.negative), 0)
            FROM listings l LEFT JOIN listing_sentiment s ON s.listing_id = l.id
        """)).one()
    data = {
        "neighbourhoods": [
            {"name": r[0], "hotels": int(r[1]), "scored": int(r[2])} for r in neighbourhoods
        ],
        "room_types": room_types,
        "totals": {
            "hotels": int(totals[0]),
            "hotels_scored": int(totals[1]),
            "reviews_scored": int(totals[2] or 0),
            "avg_hybrid": clean_number(totals[3], 4),
            "avg_lexical": clean_number(totals[4], 4),
            "avg_vader": clean_number(totals[5], 4),
            "positive": int(totals[6] or 0),
            "neutral": int(totals[7] or 0),
            "negative": int(totals[8] or 0),
        },
    }
    cache.set("meta", data)
    return data


@app.get("/api/hotels")
def hotels(
    q: Optional[str] = Query(None, max_length=120),
    neighbourhood: Optional[str] = Query(None),
    room_type: Optional[str] = Query(None),
    superhost: Optional[str] = Query(None),
    sort: str = Query("score_desc"),
    min_reviews: int = Query(0, ge=0, le=10000),
    page: int = Query(1, ge=1),
    page_size: int = Query(24, ge=1, le=60),
):
    where, params = build_hotel_filters(
        (q or "").strip(), neighbourhood, room_type, superhost, min_reviews
    )
    with engine.connect() as conn:
        prior_g, prior_m = hotel_prior(conn)
        adj = adj_score_sql()
        order = HOTEL_SORTS.get(sort, HOTEL_SORTS["score_desc"]).format(adj=adj)
        total = conn.execute(text(
            "SELECT COUNT(*) FROM listings l "
            "LEFT JOIN listing_sentiment s ON s.listing_id = l.id WHERE " + where
        ), params).scalar()
        rows = conn.execute(text(f"""
            SELECT {HOTEL_COLUMNS}, {adj} AS ranked_score
            FROM listings l LEFT JOIN listing_sentiment s ON s.listing_id = l.id
            WHERE {where}
            ORDER BY {order}
            LIMIT :limit OFFSET :offset
        """), dict(params, prior_g=prior_g, prior_m=prior_m,
                    limit=page_size, offset=(page - 1) * page_size)).fetchall()
    pages = max(1, math.ceil((total or 0) / page_size))
    return {
        "total": int(total or 0),
        "page": page,
        "page_size": page_size,
        "pages": pages,
        "sort": sort if sort in HOTEL_SORTS else "score_desc",
        "hotels": [hotel_item(r) for r in rows],
    }


@app.get("/api/hotels/{listing_id}")
def hotel_detail(
    listing_id: int,
    sort: str = Query("recent"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
):
    order = REVIEW_SORTS.get(sort, REVIEW_SORTS["recent"])
    with engine.connect() as conn:
        row = conn.execute(text("""
            SELECT l.id, l.name, l.neighbourhood_cleansed AS nb, l.room_type AS rt,
                   l.review_scores_rating AS rating, l.host_name, l.property_type,
                   l.picture_url, l.listing_url, l.accommodates, l.bedrooms, l.beds,
                   l.bathrooms_text, l.host_is_superhost, l.description,
                   s.review_count, s.avg_hybrid, s.avg_lexical, s.avg_vader,
                   s.positive, s.neutral, s.negative, s.pos_share, s.neg_share, s.rank_hybrid
            FROM listings l LEFT JOIN listing_sentiment s ON s.listing_id = l.id
            WHERE l.id = :id
        """), {"id": listing_id}).first()
        if not row:
            raise HTTPException(status_code=404, detail="Hotel not found")
        total_reviews = conn.execute(text(
            "SELECT COUNT(*) FROM review_sentiment WHERE listing_id = :id"
        ), {"id": listing_id}).scalar()
        prior_params = {}
        prior_g, prior_m = hotel_prior(conn)
        prior_params = {"prior_g": prior_g, "prior_m": prior_m}
        adj = adj_score_sql()
        rank_total = conn.execute(text("SELECT COUNT(*) FROM listing_sentiment")).scalar()
        rank = None
        if row[16] is not None:
            better = conn.execute(text(f"""
                SELECT COUNT(*) FROM listing_sentiment s
                WHERE {adj} > (SELECT {adj_score_sql('s2')}
                               FROM listing_sentiment s2 WHERE s2.listing_id = :id)
            """), dict(prior_params, id=listing_id)).scalar()
            rank = int(better or 0) + 1
        n_rev = int(row[15] or 0)
        ranked_score = (
            None if row[16] is None
            else (n_rev * float(row[16]) + prior_m * prior_g) / (n_rev + prior_m)
        )
        reviews = conn.execute(text(f"""
            SELECT review_id, review_date, comments, lexical_score, vader_compound,
                   hybrid_score, sentiment, language, model_polarity, model_label
            FROM review_sentiment WHERE listing_id = :id
            ORDER BY {order} LIMIT :limit OFFSET :offset
        """), {"id": listing_id, "limit": page_size, "offset": (page - 1) * page_size}).fetchall()
    total_reviews = int(total_reviews or 0)
    return {
        "hotel": {
            "id": str(int(row[0])), "name": row[1], "neighbourhood": row[2],
            "room_type": row[3], "rating": clean_number(row[4], 2), "host": row[5],
            "property_type": row[6], "picture_url": row[7], "listing_url": row[8],
            "accommodates": row[9], "bedrooms": row[10], "beds": row[11],
            "bathrooms": row[12], "superhost": bool(row[13]), "description": row[14],
        },
        "sentiment": {
            "review_count": int(row[15] or 0),
            "avg_hybrid": clean_number(row[16], 4), "avg_lexical": clean_number(row[17], 4),
            "avg_vader": clean_number(row[18], 4),
            "positive": int(row[19] or 0), "neutral": int(row[20] or 0),
            "negative": int(row[21] or 0), "pos_share": clean_number(row[22], 4),
            "neg_share": clean_number(row[23], 4),
            "ranked_score": clean_number(ranked_score, 4),
            "rank": rank,
            "rank_total": int(rank_total or 0),
            "rank_prior_reviews": int(prior_m),
        },
        "reviews": {
            "total": total_reviews,
            "page": page,
            "page_size": page_size,
            "pages": max(1, math.ceil(total_reviews / page_size)),
            "items": [
                {"review_id": str(int(r[0])), "date": str(r[1]) if r[1] else None,
                 "comments": r[2] or "", "lexical_score": clean_number(r[3], 4),
                 "vader_compound": clean_number(r[4], 4),
                 "hybrid_score": clean_number(r[5], 4), "sentiment": r[6],
                 "language": r[7] or "en",
                 "model_polarity": clean_number(r[8], 4), "model_label": r[9]}
                for r in reviews
            ],
        },
        "sort": sort if sort in REVIEW_SORTS else "recent",
    }


@app.get("/api/review/{review_id}")
def review_explain(review_id: int):
    with engine.connect() as conn:
        row = conn.execute(text("""
            SELECT rs.review_id, rs.listing_id, rs.review_date, rs.comments,
                   rs.lexical_score, rs.vader_compound, rs.hybrid_score, rs.sentiment,
                   l.name, l.neighbourhood_cleansed, l.listing_url,
                   rs.language, rs.model_polarity, rs.model_label
            FROM review_sentiment rs LEFT JOIN listings l ON l.id = rs.listing_id
            WHERE rs.review_id = :id
        """), {"id": review_id}).first()
    if not row:
        raise HTTPException(status_code=404, detail="Review not found")
    language = row[11] or "en"
    explain = explain_review_v2(
        row[3] or "", language=language,
        model_polarity=clean_number(row[12], 4), model_label=row[13],
    )
    return {
        "review": {
            "review_id": str(int(row[0])), "listing_id": str(int(row[1])),
            "date": str(row[2]) if row[2] else None, "comments": row[3] or "",
            "lexical_score": clean_number(row[4], 4),
            "vader_compound": clean_number(row[5], 4),
            "hybrid_score": clean_number(row[6], 4), "sentiment": row[7],
            "language": language,
            "model_polarity": clean_number(row[12], 4), "model_label": row[13],
        },
        "hotel": {
            "id": str(int(row[1])), "name": row[8], "neighbourhood": row[9],
            "listing_url": row[10],
        },
        "explain": explain,
    }


if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


@app.get("/")
def index():
    return FileResponse(Path(FRONTEND_DIR) / "index.html")
