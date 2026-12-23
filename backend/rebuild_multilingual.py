"""Build the multilingual scoring database (tables: listings, reviews, review_sentiment,
listing_sentiment, sentiment_monthly) in a new MySQL schema. The old schema is not touched.

Reads : raw Inside Airbnb files (config.FULL_REVIEWS_GZ, config.FULL_LISTINGS_GZ)
Writes: schema ML_DB_NAME (default "romelytics_ml") on the server in config.py

Method:
  language -> detect_language(): en / es / de / it / fr / pt / other
  English     : hybrid = 0.35*lexical + 0.65*VADER           (no model)
  es/de/it/fr/pt: hybrid = 0.35*lexical + 0.65*model_polarity
  other       : hybrid = model_polarity
  label       : hybrid >= 0.05 positive, <= -0.05 negative, else neutral

Steps:
  1. listings + reviews: copy the rows of the old schema, then add the hotels and
     reviews that the old scorer deleted (they exist in the raw files).
  2. review_sentiment: score every raw review of every listing.
  3. listing_sentiment + sentiment_monthly: aggregates.

The job is long (millions of model calls on CPU). It saves progress after every
chunk. Run the same command again to continue after a stop.
"""
import json
import os
import tempfile
import time
from multiprocessing import Pool
from pathlib import Path

import pandas as pd
import pymysql

from config import (
    FULL_LISTINGS_GZ,
    FULL_REVIEWS_GZ,
    MYSQL_DB,
    MYSQL_HOST,
    MYSQL_PASSWORD,
    MYSQL_PORT,
    MYSQL_SSL,
    MYSQL_SSL_CA,
    MYSQL_USER,
)
from enrich_details import NEW_COLUMNS, clean_text, to_bool, to_date
from language_detect import detect_language
from model_sentiment import get_model
from sentiment_engine import HYBRID_LEXICAL_WEIGHT, HYBRID_VADER_WEIGHT, label_for
from sentiment_engine_v2 import LEXICON_LANGS, score_review_v2

TARGET_DB = os.environ.get("ML_DB_NAME", "romelytics_ml")
CHUNK_ROWS = int(os.environ.get("ML_CHUNK_ROWS", "20000"))
MAX_CHUNKS = int(os.environ.get("ML_MAX_CHUNKS", "0"))  # 0 = all
WORKERS = max(1, min(6, (os.cpu_count() or 2) - 1))
WORK_DIR = Path(os.environ.get(
    "ML_WORK_DIR", str(Path(tempfile.gettempdir()) / "romelytics_ml_work")
))

BASE_LISTING_COLS = [
    "id", "name", "host_id", "host_name", "host_is_superhost", "neighbourhood_cleansed",
    "latitude", "longitude", "property_type", "room_type", "accommodates", "bedrooms",
    "beds", "price", "minimum_nights", "availability_365", "number_of_reviews",
    "number_of_reviews_ltm", "first_review", "last_review", "review_scores_rating",
    "review_scores_location", "review_scores_value", "calculated_host_listings_count",
    "reviews_per_month", "price_outlier",
]
DETAIL_COLS = list(NEW_COLUMNS.keys())
ALL_LISTING_COLS = BASE_LISTING_COLS + DETAIL_COLS

RAW_LISTING_COLS = [
    "id", "name", "host_id", "host_name", "host_is_superhost", "neighbourhood_cleansed",
    "latitude", "longitude", "property_type", "room_type", "accommodates", "bedrooms",
    "beds", "price", "minimum_nights", "availability_365", "number_of_reviews",
    "number_of_reviews_ltm", "first_review", "last_review", "review_scores_rating",
    "review_scores_location", "review_scores_value", "calculated_host_listings_count",
    "reviews_per_month",
    "listing_url", "picture_url", "description", "host_url", "host_picture_url",
    "license", "bathrooms_text", "host_since", "host_response_rate",
    "host_acceptance_rate", "instant_bookable", "amenities", "host_about",
    "neighborhood_overview",
]

RS_COLS = [
    "review_id", "listing_id", "review_date", "comments",
    "pos_hits", "neg_hits", "neu_hits", "lexicon_hits_total", "lexical_score",
    "vader_neg", "vader_neu", "vader_pos", "vader_compound",
    "model_polarity", "model_label", "language",
    "hybrid_score", "sentiment", "vader_sentiment",
]

RS_DDL = """
CREATE TABLE IF NOT EXISTS {db}.review_sentiment (
    review_id BIGINT NOT NULL PRIMARY KEY,
    listing_id BIGINT NOT NULL,
    review_date DATE NULL,
    comments MEDIUMTEXT,
    pos_hits FLOAT, neg_hits FLOAT, neu_hits FLOAT,
    lexicon_hits_total FLOAT, lexical_score FLOAT,
    vader_neg FLOAT, vader_neu FLOAT, vader_pos FLOAT, vader_compound FLOAT,
    model_polarity FLOAT NULL, model_label VARCHAR(10) NULL,
    language VARCHAR(5) NOT NULL,
    hybrid_score FLOAT,
    sentiment VARCHAR(10),
    vader_sentiment VARCHAR(10) NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
"""

LISTING_SENTIMENT_DDL = """
    listing_id BIGINT NOT NULL PRIMARY KEY,
    review_count INT NOT NULL,
    avg_lexical DOUBLE NULL, avg_vader DOUBLE NULL, avg_hybrid DOUBLE NULL,
    positive INT NULL, neutral INT NULL, negative INT NULL,
    pos_share DOUBLE NULL, neg_share DOUBLE NULL, rank_hybrid INT NULL,
    KEY idx_ls_rank (rank_hybrid), KEY idx_ls_avg (avg_hybrid)
"""

MONTHLY_DDL = """
    ym CHAR(7) NOT NULL PRIMARY KEY,
    review_count INT NOT NULL,
    avg_lexical DOUBLE NULL, avg_vader DOUBLE NULL, avg_hybrid DOUBLE NULL,
    positive INT NULL, neutral INT NULL, negative INT NULL
"""

RS_LOAD_SQL = """
LOAD DATA LOCAL INFILE %s INTO TABLE {db}.review_sentiment
CHARACTER SET utf8mb4
FIELDS TERMINATED BY '\\t' ESCAPED BY '\\\\'
LINES TERMINATED BY '\\n'
(review_id, listing_id, @rdate, comments, pos_hits, neg_hits, neu_hits,
 lexicon_hits_total, lexical_score, vader_neg, vader_neu, vader_pos, vader_compound,
 @model_pol, @model_label, language, hybrid_score, sentiment, @vsent)
SET review_date = NULLIF(@rdate, ''),
    model_polarity = NULLIF(@model_pol, ''),
    model_label = NULLIF(@model_label, ''),
    vader_sentiment = NULLIF(@vsent, '')
"""


def db_conn(database=None):
    kwargs = {}
    if MYSQL_SSL:
        kwargs["ssl"] = {"check_hostname": True}
        if MYSQL_SSL_CA:
            kwargs["ssl"]["ca"] = MYSQL_SSL_CA
    return pymysql.connect(
        host=MYSQL_HOST, port=MYSQL_PORT, user=MYSQL_USER, password=MYSQL_PASSWORD,
        database=database, charset="utf8mb4", local_infile=True, autocommit=True,
        **kwargs,
    )


def esc_text(value):
    value = "" if value is None else str(value)
    return (
        value.replace("\\", "\\\\")
        .replace("\t", "\\t")
        .replace("\n", "\\n")
        .replace("\r", "")
    )


def fmt(value):
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:.4f}"
    return str(value)


# ----------------------------------------------------------------------------- workers
def preprocess_chunk(rows):
    """Worker: language + lexical (+ VADER for English) for a list of raw review rows.

    rows: list of (listing_id, review_id, date, comment)
    Returns (out, need_model):
      out[i] = [review_id, listing_id, date, comment, language, pos, neg, neu, hits, lex,
                vneg, vneu, vpos, vcomp]
      need_model = [(index_in_out, comment), ...] for every non-English review
    """
    out = []
    need_model = []
    for lid, rid, rdate, comment in rows:
        comment = comment or ""
        lang = detect_language(comment)
        s = score_review_v2(comment, lang)
        idx = len(out)
        out.append([
            int(rid), int(lid), rdate, comment, lang,
            s["pos_hits"], s["neg_hits"], s["neu_hits"], s["lexicon_hits_total"],
            s["lexical_score"],
            s["vader_neg"], s["vader_neu"], s["vader_pos"], s["vader_compound"],
        ])
        if lang != "en":
            need_model.append((idx, comment))
    return out, need_model


# ----------------------------------------------------------------------------- step 1
def prepare_listings_and_reviews():
    """Copy old listings/reviews and add the raw hotels + reviews missing in the old schema.

    Returns the set of all target listing ids.
    """
    print("Step 1: listings + reviews", flush=True)
    conn = db_conn()
    cur = conn.cursor()
    cur.execute(
        f"CREATE DATABASE IF NOT EXISTS `{TARGET_DB}` "
        "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
    )
    cur.execute("SET SESSION sql_mode = ''")
    cur.execute(f"SELECT id FROM `{MYSQL_DB}`.listings")
    old_ids = {int(r[0]) for r in cur.fetchall()}

    raw = pd.read_csv(
        FULL_LISTINGS_GZ, usecols=RAW_LISTING_COLS, dtype=str, keep_default_na=False,
        na_values=[""], low_memory=False,
    )
    raw["id"] = pd.to_numeric(raw["id"], errors="coerce")
    raw = raw[raw["id"].notna()].copy()
    raw["id"] = raw["id"].astype("int64")
    raw_ids = set(raw["id"].tolist())
    orphan_ids = raw_ids - old_ids
    print(f"  old listings: {len(old_ids):,}; raw listings: {len(raw_ids):,}; "
          f"to add from raw: {len(orphan_ids):,}", flush=True)

    # listings: copy old rows, then insert the raw-only hotels
    cur.execute(f"DROP TABLE IF EXISTS `{TARGET_DB}`.listings")
    cur.execute(f"CREATE TABLE `{TARGET_DB}`.listings LIKE `{MYSQL_DB}`.listings")
    cur.execute(f"INSERT INTO `{TARGET_DB}`.listings SELECT * FROM `{MYSQL_DB}`.listings")

    def num(value, kind=float):
        value = pd.to_numeric(value, errors="coerce")
        if pd.isna(value):
            return None
        return int(value) if kind is int else float(value)

    def text_lim(value, limit):
        return clean_text(value, limit)

    orphans = raw[raw["id"].isin(orphan_ids)]
    rows = []
    for r in orphans.to_dict("records"):
        row = {
            "id": int(r["id"]),
            "name": r["name"],
            "host_id": num(r["host_id"], int),
            "host_name": r["host_name"],
            "host_is_superhost": to_bool(r["host_is_superhost"]),
            "neighbourhood_cleansed": text_lim(r["neighbourhood_cleansed"], 120),
            "latitude": num(r["latitude"]),
            "longitude": num(r["longitude"]),
            "property_type": text_lim(r["property_type"], 120),
            "room_type": text_lim(r["room_type"], 60),
            "accommodates": num(r["accommodates"], int),
            "bedrooms": num(r["bedrooms"]),
            "beds": num(r["beds"]),
            "price": num(str(r["price"]).replace("$", "").replace(",", "")),
            "minimum_nights": num(r["minimum_nights"]),
            "availability_365": num(r["availability_365"], int),
            "number_of_reviews": num(r["number_of_reviews"], int),
            "number_of_reviews_ltm": num(r["number_of_reviews_ltm"], int),
            "first_review": to_date(r["first_review"]),
            "last_review": to_date(r["last_review"]),
            "review_scores_rating": num(r["review_scores_rating"]),
            "review_scores_location": num(r["review_scores_location"]),
            "review_scores_value": num(r["review_scores_value"]),
            "calculated_host_listings_count": num(r["calculated_host_listings_count"], int),
            "reviews_per_month": num(r["reviews_per_month"]),
            "price_outlier": 0,
        }
        limits = {
            "listing_url": 255, "picture_url": 600, "description": 700, "host_url": 255,
            "host_picture_url": 600, "license": 255, "bathrooms_text": 120,
            "host_response_rate": 20, "host_acceptance_rate": 20, "amenities": 1200,
            "host_about": 600, "neighborhood_overview": 700,
        }
        for col, limit in limits.items():
            row[col] = text_lim(r.get(col), limit)
        row["host_since"] = to_date(r.get("host_since"))
        row["instant_bookable"] = to_bool(r.get("instant_bookable"))
        rows.append(tuple(row[c] for c in ALL_LISTING_COLS))

    if rows:
        cols_sql = ", ".join(f"`{c}`" for c in ALL_LISTING_COLS)
        marks = ", ".join(["%s"] * len(ALL_LISTING_COLS))
        for i in range(0, len(rows), 500):
            cur.executemany(
                f"INSERT INTO `{TARGET_DB}`.listings ({cols_sql}) VALUES ({marks})",
                rows[i:i + 500],
            )
    cur.execute(f"SELECT COUNT(*) FROM `{TARGET_DB}`.listings")
    print(f"  listings in target: {cur.fetchone()[0]:,}", flush=True)

    # reviews: copy old rows, then add raw reviews of the orphan hotels
    cur.execute(f"DROP TABLE IF EXISTS `{TARGET_DB}`.reviews")
    cur.execute(f"CREATE TABLE `{TARGET_DB}`.reviews LIKE `{MYSQL_DB}`.reviews")
    cur.execute(f"INSERT INTO `{TARGET_DB}`.reviews SELECT * FROM `{MYSQL_DB}`.reviews")
    added = 0
    reader = pd.read_csv(
        FULL_REVIEWS_GZ, usecols=["listing_id", "id", "date"], dtype={"date": "string"},
        chunksize=200000, keep_default_na=False, na_values=[], quotechar='"', engine="c",
    )
    for df in reader:
        sub = df[df["listing_id"].isin(orphan_ids)]
        if sub.empty:
            continue
        rrows = []
        for lid, rdate in zip(sub["listing_id"].tolist(), sub["date"].tolist()):
            stamp = pd.to_datetime(rdate, errors="coerce")
            if pd.isna(stamp):
                continue
            rrows.append((int(lid), stamp.date().isoformat(), int(stamp.year),
                          int(stamp.month), stamp.strftime("%Y-%m")))
        for i in range(0, len(rrows), 5000):
            cur.executemany(
                f"INSERT INTO `{TARGET_DB}`.reviews "
                "(listing_id, review_date, review_year, review_month, ym) "
                "VALUES (%s, %s, %s, %s, %s)",
                rrows[i:i + 5000],
            )
        added += len(rrows)
    cur.execute(f"SELECT COUNT(*) FROM `{TARGET_DB}`.reviews")
    print(f"  reviews added from raw: {added:,}; reviews in target: {cur.fetchone()[0]:,}",
          flush=True)
    conn.close()
    return old_ids | raw_ids


# ----------------------------------------------------------------------------- step 2
def load_progress():
    path = WORK_DIR / "progress.json"
    if path.exists():
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    return {"loaded_chunks": [], "rows_scored": 0, "raw_rows": 0}


def save_progress(state):
    tmp = WORK_DIR / "progress.tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(state, fh)
    os.replace(tmp, WORK_DIR / "progress.json")


def score_reviews(listing_ids):
    print("Step 2: score reviews", flush=True)
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    state = load_progress()
    loaded = set(int(x) for x in state["loaded_chunks"])

    conn = db_conn(TARGET_DB)
    cur = conn.cursor()
    cur.execute("SET SESSION sql_mode = ''")
    if not loaded:
        cur.execute(f"DROP TABLE IF EXISTS `{TARGET_DB}`.review_sentiment")
        state = {"loaded_chunks": [], "rows_scored": 0, "raw_rows": 0}
    cur.execute(RS_DDL.format(db=f"`{TARGET_DB}`"))
    print(f"  resume: {len(loaded)} chunks already loaded, "
          f"{state['rows_scored']:,} reviews scored", flush=True)

    print("  loading model...", flush=True)
    model = get_model()

    reader = pd.read_csv(
        FULL_REVIEWS_GZ, usecols=["listing_id", "id", "date", "comments"],
        dtype={"listing_id": "int64", "id": "int64", "date": "string", "comments": "string"},
        chunksize=CHUNK_ROWS, keep_default_na=False, na_values=[], quotechar='"', engine="c",
    )
    chunk_index = -1
    start_time = time.time()
    scored_this_run = 0
    pool = Pool(WORKERS)
    try:
        while True:
            try:
                df = next(reader)
            except StopIteration:
                break
            chunk_index += 1
            if MAX_CHUNKS and chunk_index >= MAX_CHUNKS:
                break
            if chunk_index in loaded:
                continue
            sub = df[df["listing_id"].isin(listing_ids)]
            rows = list(zip(
                sub["listing_id"].tolist(), sub["id"].tolist(),
                sub["date"].tolist(), sub["comments"].tolist(),
            ))
            if not rows:
                loaded.add(chunk_index)
                state["loaded_chunks"].append(chunk_index)
                save_progress(state)
                continue

            t0 = time.time()
            # split the chunk between the lexical workers
            n_parts = max(1, min(WORKERS, (len(rows) + 99) // 100))
            size = (len(rows) + n_parts - 1) // n_parts
            parts = [rows[i:i + size] for i in range(0, len(rows), size)]
            results = pool.map(preprocess_chunk, parts)

            merged = []
            need_idx = []
            need_text = []
            base = 0
            for out, need in results:
                for idx, comment in need:
                    need_idx.append(base + idx)
                    need_text.append(comment)
                merged.extend(out)
                base += len(out)

            # model polarity for every non-English review
            if need_idx:
                preds = model.score_batch(need_text)
                for idx, (label, pol) in zip(need_idx, preds):
                    merged[idx].append(pol)
                    merged[idx].append(label)
            model_pos = {idx: (m[14], m[15]) for idx, m in enumerate(merged) if len(m) > 14}

            # Final numbers: same formulas as sentiment_engine_v2.score_review_v2.
            lines = []
            for idx, m in enumerate(merged):
                rid, lid, rdate, comment, lang = m[0], m[1], m[2], m[3], m[4]
                pos, neg, neu, hits, lex = m[5], m[6], m[7], m[8], m[9]
                vneg, vneu, vpos, vcomp = m[10], m[11], m[12], m[13]
                pol, label = model_pos.get(idx, (None, None))
                if lang == "en":
                    hybrid = HYBRID_LEXICAL_WEIGHT * lex + HYBRID_VADER_WEIGHT * vcomp
                    vsent = label_for(vcomp)
                elif lang in LEXICON_LANGS:
                    hybrid = lex if pol is None else (
                        HYBRID_LEXICAL_WEIGHT * lex + HYBRID_VADER_WEIGHT * pol)
                    vsent = None
                else:
                    hybrid = 0.0 if pol is None else pol
                    vsent = None
                lines.append("\t".join([
                    str(rid), str(lid), esc_text(rdate), esc_text(comment),
                    fmt(pos), fmt(neg), fmt(neu), fmt(hits), fmt(lex),
                    fmt(vneg), fmt(vneu), fmt(vpos), fmt(vcomp),
                    fmt(pol), label or "", lang,
                    fmt(hybrid), label_for(hybrid), vsent or "",
                ]))
            part_path = WORK_DIR / f"part_{chunk_index:05d}.txt"
            with open(part_path, "w", encoding="utf-8", newline="") as fh:
                fh.write("\n".join(lines))
                fh.write("\n")
            cur.execute(RS_LOAD_SQL.format(db=f"`{TARGET_DB}`"), (str(part_path).replace("\\", "/"),))
            part_path.unlink(missing_ok=True)

            loaded.add(chunk_index)
            state["loaded_chunks"].append(chunk_index)
            state["rows_scored"] += len(lines)
            state["raw_rows"] += len(df)
            save_progress(state)
            scored_this_run += len(lines)
            dt = time.time() - t0
            rate = scored_this_run / max(time.time() - start_time, 0.001)
            non_en = sum(1 for m in merged if m[4] != "en")
            print(f"  chunk {chunk_index}: {len(lines):,} reviews "
                  f"({non_en:,} non-English, {len(lines) - non_en:,} English) in {dt:.0f}s; "
                  f"total scored {state['rows_scored']:,}; avg {rate:.1f}/s", flush=True)
    finally:
        pool.close()
        pool.join()
        conn.close()

    # indexes for the aggregate queries
    conn = db_conn(TARGET_DB)
    cur = conn.cursor()
    for idx_name, cols in (
        ("idx_rs_listing_date", "listing_id, review_date"),
        ("idx_rs_listing_score", "listing_id, hybrid_score"),
    ):
        cur.execute(
            f"SELECT COUNT(*) FROM information_schema.STATISTICS WHERE TABLE_SCHEMA = %s "
            "AND TABLE_NAME = 'review_sentiment' AND INDEX_NAME = %s",
            (TARGET_DB, idx_name),
        )
        if cur.fetchone()[0] == 0:
            t0 = time.time()
            print(f"  adding index {idx_name}...", flush=True)
            cur.execute(
                f"ALTER TABLE `{TARGET_DB}`.review_sentiment ADD INDEX {idx_name} ({cols})"
            )
            print(f"    done in {time.time() - t0:.0f}s", flush=True)
    conn.close()


# ----------------------------------------------------------------------------- step 3
def build_aggregates():
    print("Step 3: aggregates", flush=True)
    conn = db_conn(TARGET_DB)
    cur = conn.cursor()
    cur.execute("SET SESSION sql_mode = ''")
    cur.execute(f"DROP TABLE IF EXISTS `{TARGET_DB}`.listing_sentiment")
    cur.execute(f"CREATE TABLE `{TARGET_DB}`.listing_sentiment (" + LISTING_SENTIMENT_DDL + ")\n")
    t0 = time.time()
    cur.execute(f"""
        INSERT INTO `{TARGET_DB}`.listing_sentiment
            (listing_id, review_count, avg_lexical, avg_vader, avg_hybrid,
             positive, neutral, negative, pos_share, neg_share, rank_hybrid)
        SELECT listing_id, COUNT(*),
               ROUND(AVG(lexical_score), 4), ROUND(AVG(vader_compound), 4),
               ROUND(AVG(hybrid_score), 4),
               SUM(sentiment = 'positive'), SUM(sentiment = 'neutral'), SUM(sentiment = 'negative'),
               ROUND(SUM(sentiment = 'positive') / COUNT(*), 4),
               ROUND(SUM(sentiment = 'negative') / COUNT(*), 4),
               NULL
        FROM `{TARGET_DB}`.review_sentiment GROUP BY listing_id
    """)
    cur.execute(f"""
        UPDATE `{TARGET_DB}`.listing_sentiment s
        JOIN (
            SELECT listing_id, RANK() OVER (ORDER BY avg_hybrid DESC, listing_id) AS rk
            FROM `{TARGET_DB}`.listing_sentiment
        ) r ON s.listing_id = r.listing_id
        SET s.rank_hybrid = r.rk
    """)
    cur.execute(f"DROP TABLE IF EXISTS `{TARGET_DB}`.sentiment_monthly")
    cur.execute(f"CREATE TABLE `{TARGET_DB}`.sentiment_monthly (" + MONTHLY_DDL + ")\n")
    cur.execute(f"""
        INSERT INTO `{TARGET_DB}`.sentiment_monthly
            (ym, review_count, avg_lexical, avg_vader, avg_hybrid, positive, neutral, negative)
        SELECT DATE_FORMAT(review_date, '%Y-%m') AS ym, COUNT(*),
               ROUND(AVG(lexical_score), 4), ROUND(AVG(vader_compound), 4),
               ROUND(AVG(hybrid_score), 4),
               SUM(sentiment = 'positive'), SUM(sentiment = 'neutral'), SUM(sentiment = 'negative')
        FROM `{TARGET_DB}`.review_sentiment
        WHERE review_date IS NOT NULL
        GROUP BY ym ORDER BY ym
    """)
    print(f"  aggregates in {time.time() - t0:.0f}s", flush=True)
    cur.execute(f"SELECT COUNT(*) FROM `{TARGET_DB}`.listing_sentiment")
    print(f"  listing_sentiment rows: {cur.fetchone()[0]:,}", flush=True)
    cur.execute(f"SELECT COUNT(*) FROM `{TARGET_DB}`.sentiment_monthly")
    print(f"  sentiment_monthly rows: {cur.fetchone()[0]:,}", flush=True)
    conn.close()


def report():
    conn = db_conn(TARGET_DB)
    cur = conn.cursor()
    for table in ("listings", "reviews", "review_sentiment", "listing_sentiment",
                  "sentiment_monthly"):
        cur.execute(f"SELECT COUNT(*) FROM `{TARGET_DB}`.{table}")
        print(f"  {table:18s} {cur.fetchone()[0]:,}")
    print("  reviews by language:")
    cur.execute(f"SELECT language, COUNT(*) FROM `{TARGET_DB}`.review_sentiment "
                "GROUP BY language ORDER BY COUNT(*) DESC")
    for lang, n in cur.fetchall():
        print(f"    {lang:6s} {n:,}")
    print("  reviews by sentiment:")
    cur.execute(f"SELECT sentiment, COUNT(*) FROM `{TARGET_DB}`.review_sentiment "
                "GROUP BY sentiment ORDER BY COUNT(*) DESC")
    for sent, n in cur.fetchall():
        print(f"    {sent:8s} {n:,}")
    conn.close()


def load_listing_ids():
    conn = db_conn(TARGET_DB)
    cur = conn.cursor()
    cur.execute(f"SELECT id FROM `{TARGET_DB}`.listings")
    ids = {int(r[0]) for r in cur.fetchall()}
    conn.close()
    return ids


def main():
    t0 = time.time()
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    flag = WORK_DIR / "prepared.ok"
    if flag.exists():
        print("Step 1: listings + reviews already prepared (skip)", flush=True)
        listing_ids = load_listing_ids()
    else:
        listing_ids = prepare_listings_and_reviews()
        flag.write_text("ok")
    score_reviews(listing_ids)
    build_aggregates()
    report()
    print(f"Done in {(time.time() - t0) / 3600:.2f} h", flush=True)


if __name__ == "__main__":
    main()
