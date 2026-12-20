"""Score every Rome review with the HotelYsis NLP method and store results in MySQL.

Run:  python score_sentiment.py
Reads the full Inside Airbnb reviews file (reviews.csv.gz) with review text.
Creates and fills:
  - review_sentiment      one row per review with lexical, VADER and hybrid scores
  - listing_sentiment     average score per listing + rank by average hybrid score
  - sentiment_monthly     monthly average scores (for the dashboard trend chart)
"""
import csv
import gzip
import os
import sys
import tempfile
import time
from multiprocessing import Pool

import pandas as pd
import pymysql

from config import FULL_REVIEWS_GZ, MYSQL_DB, MYSQL_HOST, MYSQL_PASSWORD, MYSQL_PORT, MYSQL_USER
from language_detect import is_italian_text
from sentiment_engine import score_full

CHUNK_ROWS = 50000
WORKERS = max(1, min(7, (os.cpu_count() or 2) - 1))


def esc_text(value):
    """Escape a text value for a tab-separated MySQL LOAD DATA file."""
    value = "" if value is None else str(value)
    return (
        value.replace("\\", "\\\\")
        .replace("\t", "\\t")
        .replace("\n", "\\n")
        .replace("\r", "")
    )


def process_chunk(rows):
    """Worker: score a list of (listing_id, review_id, date, comments) tuples.

    Italian reviews are skipped. Returns (lines, lang_stats) where lang_stats
    maps listing_id -> [total reviews, italian reviews].
    """
    out = []
    lang_stats = {}
    for lid, rid, rdate, comment in rows:
        lid = int(lid)
        st = lang_stats.get(lid)
        if st is None:
            st = lang_stats[lid] = [0, 0]
        st[0] += 1
        if is_italian_text(comment or ""):
            st[1] += 1
            continue
        s = score_full(comment or "")
        out.append(
            "\t".join([
                str(lid), str(int(rid)), esc_text(rdate), esc_text(comment),
                f"{s['pos_hits']:.3f}", f"{s['neg_hits']:.3f}", f"{s['neu_hits']:.3f}",
                f"{s['lexicon_hits_total']:.3f}", f"{s['lexical_score']:.4f}",
                f"{s['vader_neg']:.4f}", f"{s['vader_neu']:.4f}", f"{s['vader_pos']:.4f}",
                f"{s['vader_compound']:.4f}", f"{s['hybrid_score']:.4f}",
                s["sentiment"], s["vader_sentiment"],
            ])
        )
    return out, lang_stats


def create_tables(cur):
    cur.execute("DROP TABLE IF EXISTS review_sentiment")
    cur.execute("""
        CREATE TABLE review_sentiment (
            review_id BIGINT NOT NULL PRIMARY KEY,
            listing_id BIGINT NOT NULL,
            review_date DATE NULL,
            comments MEDIUMTEXT,
            pos_hits FLOAT, neg_hits FLOAT, neu_hits FLOAT,
            lexicon_hits_total FLOAT, lexical_score FLOAT,
            vader_neg FLOAT, vader_neu FLOAT, vader_pos FLOAT, vader_compound FLOAT,
            hybrid_score FLOAT,
            sentiment VARCHAR(10),
            vader_sentiment VARCHAR(10)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)
    cur.execute("DROP TABLE IF EXISTS listing_sentiment")
    cur.execute("""
        CREATE TABLE listing_sentiment (
            listing_id BIGINT NOT NULL PRIMARY KEY,
            review_count INT NOT NULL,
            avg_lexical DOUBLE, avg_vader DOUBLE, avg_hybrid DOUBLE,
            positive INT, neutral INT, negative INT,
            pos_share DOUBLE, neg_share DOUBLE,
            rank_hybrid INT,
            KEY idx_ls_rank (rank_hybrid),
            KEY idx_ls_avg (avg_hybrid)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)
    cur.execute("DROP TABLE IF EXISTS sentiment_monthly")
    cur.execute("""
        CREATE TABLE sentiment_monthly (
            ym CHAR(7) NOT NULL PRIMARY KEY,
            review_count INT NOT NULL,
            avg_lexical DOUBLE, avg_vader DOUBLE, avg_hybrid DOUBLE,
            positive INT, neutral INT, negative INT
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)


def load_rows(conn, cur, path):
    sql = """
        LOAD DATA LOCAL INFILE %s IGNORE INTO TABLE review_sentiment
        CHARACTER SET utf8mb4
        FIELDS TERMINATED BY '\\t' ESCAPED BY '\\\\'
        LINES TERMINATED BY '\\n'
        (@lid, @rid, @rdate, @comments, @pos, @neg, @neu, @hits, @lex,
         @vn, @vneu, @vp, @vc, @hy, @sent, @vsent)
        SET listing_id = @lid, review_id = @rid,
            review_date = NULLIF(@rdate, ''), comments = @comments,
            pos_hits = @pos, neg_hits = @neg, neu_hits = @neu,
            lexicon_hits_total = @hits, lexical_score = @lex,
            vader_neg = @vn, vader_neu = @vneu, vader_pos = @vp, vader_compound = @vc,
            hybrid_score = @hy, sentiment = @sent, vader_sentiment = @vsent
    """
    cur.execute(sql, (path,))
    conn.commit()


def build_aggregates(cur):
    print("Building listing averages and ranks...", flush=True)
    cur.execute("""
        INSERT INTO listing_sentiment
            (listing_id, review_count, avg_lexical, avg_vader, avg_hybrid,
             positive, neutral, negative, pos_share, neg_share, rank_hybrid)
        SELECT listing_id, COUNT(*),
               ROUND(AVG(lexical_score), 4), ROUND(AVG(vader_compound), 4),
               ROUND(AVG(hybrid_score), 4),
               SUM(sentiment = 'positive'), SUM(sentiment = 'neutral'), SUM(sentiment = 'negative'),
               ROUND(SUM(sentiment = 'positive') / COUNT(*), 4),
               ROUND(SUM(sentiment = 'negative') / COUNT(*), 4),
               NULL
        FROM review_sentiment GROUP BY listing_id
    """)
    cur.execute("""
        UPDATE listing_sentiment s
        JOIN (
            SELECT listing_id, RANK() OVER (ORDER BY avg_hybrid DESC, listing_id) AS rk
            FROM listing_sentiment
        ) r ON s.listing_id = r.listing_id
        SET s.rank_hybrid = r.rk
    """)
    print("Building monthly sentiment trend...", flush=True)
    cur.execute("""
        INSERT INTO sentiment_monthly
            (ym, review_count, avg_lexical, avg_vader, avg_hybrid, positive, neutral, negative)
        SELECT DATE_FORMAT(review_date, '%Y-%m') AS ym, COUNT(*),
               ROUND(AVG(lexical_score), 4), ROUND(AVG(vader_compound), 4),
               ROUND(AVG(hybrid_score), 4),
               SUM(sentiment = 'positive'), SUM(sentiment = 'neutral'), SUM(sentiment = 'negative')
        FROM review_sentiment
        WHERE review_date IS NOT NULL
        GROUP BY ym ORDER BY ym
    """)


def main():
    if not FULL_REVIEWS_GZ.exists():
        print(f"Missing reviews file: {FULL_REVIEWS_GZ}")
        sys.exit(1)

    conn = pymysql.connect(
        host=MYSQL_HOST, port=MYSQL_PORT, user=MYSQL_USER, password=MYSQL_PASSWORD,
        database=MYSQL_DB, charset="utf8mb4", local_infile=True, autocommit=False,
    )
    cur = conn.cursor()
    create_tables(cur)
    conn.commit()

    tmp_fd, tmp_path = tempfile.mkstemp(prefix="romelytics_sentiment_", suffix=".tsv")
    os.close(tmp_fd)
    print(f"Scoring {FULL_REVIEWS_GZ.name} with {WORKERS} workers...", flush=True)

    start = time.time()
    total = 0

    def chunks():
        reader = pd.read_csv(
            FULL_REVIEWS_GZ, usecols=["listing_id", "id", "date", "comments"],
            dtype={"listing_id": "int64", "id": "int64", "date": "string", "comments": "string"},
            chunksize=CHUNK_ROWS, keep_default_na=False, na_values=[],
            quotechar='"', engine="c",
        )
        for df in reader:
            rows = list(zip(
                df["listing_id"].tolist(), df["id"].tolist(),
                df["date"].tolist(), df["comments"].tolist(),
            ))
            yield rows

    all_stats = {}
    with Pool(WORKERS) as pool, open(tmp_path, "w", encoding="utf-8", newline="") as out:
        done = 0
        italian = 0
        for lines, lang_stats in pool.imap(process_chunk, chunks()):
            out.write("\n".join(lines))
            out.write("\n")
            done += len(lines)
            for lid, (tot, it) in lang_stats.items():
                st = all_stats.get(lid)
                if st is None:
                    all_stats[lid] = [tot, it]
                else:
                    st[0] += tot
                    st[1] += it
                italian += it
            if done % 200000 < CHUNK_ROWS:
                rate = done / max(time.time() - start, 0.001)
                print(f"  scored {done:,} reviews, skipped {italian:,} Italian ({rate:,.0f}/s)", flush=True)
        total = done

    print(f"Scored {total:,} reviews ({italian:,} Italian skipped) in {time.time() - start:.1f}s. Loading into MySQL...", flush=True)
    t0 = time.time()
    load_rows(conn, cur, tmp_path)
    print(f"Loaded in {time.time() - t0:.1f}s", flush=True)
    try:
        os.remove(tmp_path)
    except OSError:
        pass

    majority = [lid for lid, (tot, it) in all_stats.items() if it * 2 > tot]
    print(f"Removing {len(majority):,} hotels whose reviews are majority Italian...", flush=True)
    for i in range(0, len(majority), 1000):
        ids = majority[i:i + 1000]
        marks = ",".join(["%s"] * len(ids))
        cur.execute(f"DELETE FROM review_sentiment WHERE listing_id IN ({marks})", ids)
        cur.execute(f"DELETE FROM listings WHERE id IN ({marks})", ids)
        cur.execute(f"DELETE FROM reviews WHERE listing_id IN ({marks})", ids)
    conn.commit()

    cur.execute("SELECT COUNT(*) FROM review_sentiment")
    print("review_sentiment rows:", cur.fetchone()[0], flush=True)

    t0 = time.time()
    print("Adding indexes...", flush=True)
    cur.execute("ALTER TABLE review_sentiment ADD INDEX idx_rs_listing_date (listing_id, review_date)")
    cur.execute("ALTER TABLE review_sentiment ADD INDEX idx_rs_listing_score (listing_id, hybrid_score)")
    conn.commit()
    print(f"Indexes in {time.time() - t0:.1f}s", flush=True)

    t0 = time.time()
    build_aggregates(cur)
    conn.commit()
    print(f"Aggregates in {time.time() - t0:.1f}s", flush=True)

    cur.execute("SELECT COUNT(*) FROM listing_sentiment")
    print("listing_sentiment rows:", cur.fetchone()[0], flush=True)
    cur.execute("SELECT COUNT(*) FROM sentiment_monthly")
    print("sentiment_monthly rows:", cur.fetchone()[0], flush=True)
    conn.close()
    print("Done.", flush=True)


if __name__ == "__main__":
    main()
