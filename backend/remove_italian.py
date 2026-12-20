"""Remove Italian reviews and hotels whose reviews are majority Italian.

Run:  python remove_italian.py            (dry run: only counts, no changes)
      python remove_italian.py --apply    (delete and rebuild aggregates)

What it does:
1. Classify every review in review_sentiment with language_detect.is_italian_text.
2. Find listings where Italian reviews * 2 > all scored reviews.
3. Delete all reviews of those listings from reviews and review_sentiment,
   delete those listings from listings, and delete the remaining Italian
   reviews (from hotels that are not majority Italian) from review_sentiment.
4. Rebuild listing_sentiment and sentiment_monthly.
"""
import argparse
import os
import sys
import tempfile
import time
from multiprocessing import Pool

import pymysql

from config import MYSQL_DB, MYSQL_HOST, MYSQL_PASSWORD, MYSQL_PORT, MYSQL_USER
from language_detect import is_italian_text
from score_sentiment import WORKERS, build_aggregates

FETCH_BATCH = 50000
TASK_ROWS = 2000


def classify_rows(rows):
    """Worker: return review_ids of Italian reviews in a list of (id, text)."""
    return [rid for rid, text in rows if is_italian_text(text or "")]


def fetch_batches(conn):
    """Yield (review_id, comments) lists by keyset pagination."""
    cur = conn.cursor()
    last = -1
    while True:
        cur.execute(
            "SELECT review_id, comments FROM review_sentiment "
            "WHERE review_id > %s ORDER BY review_id LIMIT %s",
            (last, FETCH_BATCH),
        )
        rows = cur.fetchall()
        if not rows:
            break
        last = rows[-1][0]
        for i in range(0, len(rows), TASK_ROWS):
            yield rows[i:i + TASK_ROWS]
    cur.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="delete rows and rebuild aggregates")
    args = ap.parse_args()

    conn = pymysql.connect(
        host=MYSQL_HOST, port=MYSQL_PORT, user=MYSQL_USER, password=MYSQL_PASSWORD,
        database=MYSQL_DB, charset="utf8mb4", local_infile=True, autocommit=False,
    )
    cur = conn.cursor()

    cur.execute("SELECT COUNT(*) FROM review_sentiment")
    total_reviews = cur.fetchone()[0]
    print(f"Classifying {total_reviews:,} reviews with {WORKERS} workers...", flush=True)

    fd, tmp_path = tempfile.mkstemp(prefix="romelytics_italian_", suffix=".txt")
    os.close(fd)
    start = time.time()
    it_count = 0
    with Pool(WORKERS) as pool, open(tmp_path, "w", encoding="utf-8", newline="\n") as out:
        for ids in pool.imap(classify_rows, fetch_batches(conn)):
            if ids:
                out.write("\n".join(str(i) for i in ids))
                out.write("\n")
                it_count += len(ids)
            if it_count and it_count % 50000 < TASK_ROWS:
                print(f"  italian so far: {it_count:,} ({time.time() - start:.0f}s)", flush=True)
    print(f"Found {it_count:,} Italian reviews in {time.time() - start:.1f}s", flush=True)

    cur.execute("DROP TEMPORARY TABLE IF EXISTS tmp_it_reviews")
    cur.execute("CREATE TEMPORARY TABLE tmp_it_reviews (review_id BIGINT NOT NULL PRIMARY KEY) ENGINE=InnoDB")
    if it_count:
        cur.execute("""
            LOAD DATA LOCAL INFILE %s INTO TABLE tmp_it_reviews
            FIELDS TERMINATED BY '\\n' LINES TERMINATED BY '\\n' (review_id)
        """, (tmp_path,))
        conn.commit()
    try:
        os.remove(tmp_path)
    except OSError:
        pass

    cur.execute("DROP TEMPORARY TABLE IF EXISTS tmp_it_listings")
    cur.execute("""
        CREATE TEMPORARY TABLE tmp_it_listings (listing_id BIGINT NOT NULL PRIMARY KEY) ENGINE=InnoDB
        SELECT s.listing_id
        FROM review_sentiment s
        LEFT JOIN tmp_it_reviews t ON t.review_id = s.review_id
        GROUP BY s.listing_id
        HAVING SUM(t.review_id IS NOT NULL) * 2 > COUNT(*)
    """)
    conn.commit()

    cur.execute("SELECT COUNT(*) FROM tmp_it_listings")
    maj_count = cur.fetchone()[0]
    cur.execute("""
        SELECT COUNT(*) FROM review_sentiment s
        JOIN tmp_it_listings l ON l.listing_id = s.listing_id
    """)
    maj_reviews = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM listings l JOIN tmp_it_listings m ON m.listing_id = l.id")
    maj_in_listings = cur.fetchone()[0]
    cur.execute("""
        SELECT COUNT(*) FROM review_sentiment s
        JOIN tmp_it_reviews t ON t.review_id = s.review_id
        LEFT JOIN tmp_it_listings l ON l.listing_id = s.listing_id
        WHERE l.listing_id IS NULL
    """)
    it_other = cur.fetchone()[0]
    print(f"Majority-Italian hotels: {maj_count:,} ({maj_in_listings:,} in listings table)")
    print(f"Reviews in those hotels: {maj_reviews:,}")
    print(f"Italian reviews in other hotels: {it_other:,}")

    if not args.apply:
        print("Dry run only. Run again with --apply to delete.")
        conn.close()
        return

    t0 = time.time()
    print("Deleting...", flush=True)
    cur.execute("DELETE r FROM reviews r JOIN tmp_it_listings l ON l.listing_id = r.listing_id")
    print(f"  reviews deleted: {cur.rowcount:,}", flush=True)
    cur.execute("DELETE s FROM review_sentiment s JOIN tmp_it_listings l ON l.listing_id = s.listing_id")
    print(f"  review_sentiment deleted (hotels): {cur.rowcount:,}", flush=True)
    cur.execute("DELETE s FROM listing_sentiment s JOIN tmp_it_listings l ON l.listing_id = s.listing_id")
    print(f"  listing_sentiment deleted (hotels): {cur.rowcount:,}", flush=True)
    cur.execute("DELETE l FROM listings l JOIN tmp_it_listings m ON m.listing_id = l.id")
    print(f"  listings deleted: {cur.rowcount:,}", flush=True)
    cur.execute("""
        DELETE s FROM review_sentiment s
        JOIN tmp_it_reviews t ON t.review_id = s.review_id
        LEFT JOIN tmp_it_listings l ON l.listing_id = s.listing_id
        WHERE l.listing_id IS NULL
    """)
    print(f"  review_sentiment deleted (Italian reviews): {cur.rowcount:,}", flush=True)
    conn.commit()
    print(f"Deletes done in {time.time() - t0:.1f}s", flush=True)

    t0 = time.time()
    cur.execute("TRUNCATE TABLE listing_sentiment")
    cur.execute("TRUNCATE TABLE sentiment_monthly")
    conn.commit()
    build_aggregates(cur)
    conn.commit()
    print(f"Aggregates rebuilt in {time.time() - t0:.1f}s", flush=True)

    cur.execute("DROP TEMPORARY TABLE IF EXISTS tmp_it_reviews")
    cur.execute("DROP TEMPORARY TABLE IF EXISTS tmp_it_listings")
    conn.commit()

    for table in ("listings", "reviews", "review_sentiment", "listing_sentiment", "sentiment_monthly"):
        cur.execute(f"SELECT COUNT(*) FROM `{table}`")
        print(f"  {table}: {cur.fetchone()[0]:,}")
    conn.close()
    print("Done.", flush=True)


if __name__ == "__main__":
    main()
