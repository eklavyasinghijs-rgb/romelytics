"""Create the `romelytics` MySQL database and load the Rome CSV files into it.

Run once:  python setup_db.py
The script is safe to run again: it drops and rebuilds the two tables.
"""
import sys

import pandas as pd
import pymysql
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

from config import (
    FULL_LISTINGS_GZ, LISTINGS_CSV, MYSQL_DB, MYSQL_HOST, MYSQL_PASSWORD,
    MYSQL_PORT, MYSQL_USER, REVIEWS_CSV,
)

LISTINGS_DDL = """
CREATE TABLE listings (
    id BIGINT NOT NULL,
    name TEXT,
    host_id BIGINT,
    host_name TEXT,
    host_is_superhost TINYINT(1),
    neighbourhood_cleansed VARCHAR(120),
    latitude DOUBLE,
    longitude DOUBLE,
    property_type VARCHAR(120),
    room_type VARCHAR(60),
    accommodates INT,
    bedrooms DOUBLE,
    beds DOUBLE,
    price DOUBLE,
    minimum_nights DOUBLE,
    availability_365 INT,
    number_of_reviews INT,
    number_of_reviews_ltm INT,
    first_review DATE NULL,
    last_review DATE NULL,
    review_scores_rating DOUBLE NULL,
    review_scores_location DOUBLE NULL,
    review_scores_value DOUBLE NULL,
    calculated_host_listings_count INT,
    reviews_per_month DOUBLE NULL,
    price_outlier TINYINT(1),
    PRIMARY KEY (id),
    KEY idx_neighbourhood (neighbourhood_cleansed),
    KEY idx_room_type (room_type),
    KEY idx_host (host_id),
    KEY idx_price (price),
    KEY idx_rating (review_scores_rating)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
"""

REVIEWS_DDL = """
CREATE TABLE reviews (
    listing_id BIGINT NOT NULL,
    review_date DATE NOT NULL,
    review_year SMALLINT NOT NULL,
    review_month TINYINT NOT NULL,
    ym CHAR(7) NOT NULL,
    KEY idx_listing (listing_id),
    KEY idx_year_month (ym),
    KEY idx_date (review_date),
    KEY idx_listing_ym (listing_id, ym)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
"""


def server_conn():
    return pymysql.connect(
        host=MYSQL_HOST, port=MYSQL_PORT, user=MYSQL_USER, password=MYSQL_PASSWORD,
        charset="utf8mb4", autocommit=True, local_infile=True,
    )


def main() -> None:
    if not LISTINGS_CSV.exists() or not REVIEWS_CSV.exists():
        print("CSV files not found:", LISTINGS_CSV, REVIEWS_CSV)
        sys.exit(1)

    conn = server_conn()
    cur = conn.cursor()
    try:
        cur.execute("SET GLOBAL local_infile = 1")
    except Exception as exc:  # option may already be on, or user lacks rights
        print("Note: could not set global local_infile:", exc)
    cur.execute(
        f"CREATE DATABASE IF NOT EXISTS `{MYSQL_DB}` "
        "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
    )
    conn.close()

    url = URL.create(
        "mysql+pymysql", username=MYSQL_USER, password=MYSQL_PASSWORD,
        host=MYSQL_HOST, port=MYSQL_PORT, database=MYSQL_DB,
        query={"charset": "utf8mb4"},
    )
    engine = create_engine(url)

    # ---- listings ----
    print("Loading listings ...")
    listings = pd.read_csv(LISTINGS_CSV, dtype={"host_name": str, "name": str})
    listings["host_is_superhost"] = listings["host_is_superhost"].astype(int)
    listings["price_outlier"] = listings["price_outlier"].astype(int)
    listings["first_review"] = pd.to_datetime(listings["first_review"], errors="coerce").dt.date
    listings["last_review"] = pd.to_datetime(listings["last_review"], errors="coerce").dt.date
    listings = listings.astype(object).where(pd.notna(listings), None)
    with engine.begin() as c:
        c.execute(text("DROP TABLE IF EXISTS listings"))
        c.execute(text(LISTINGS_DDL))
    listings.to_sql("listings", engine, if_exists="append", index=False, chunksize=2000, method="multi")
    print("  listings loaded:", len(listings))

    # ---- reviews (LOAD DATA LOCAL INFILE is much faster for 2.5M rows) ----
    print("Loading reviews ...")
    with engine.begin() as c:
        c.execute(text("DROP TABLE IF EXISTS reviews"))
        c.execute(text(REVIEWS_DDL))
    path = str(REVIEWS_CSV).replace("\\", "/")
    conn = server_conn()
    cur = conn.cursor()
    cur.execute(f"USE `{MYSQL_DB}`")
    cur.execute("SET SESSION sql_mode = ''")
    sql = (
        "LOAD DATA LOCAL INFILE %s INTO TABLE reviews "
        "CHARACTER SET utf8mb4 "
        "FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '\"' "
        "LINES TERMINATED BY '\\r\\n' "
        "IGNORE 1 LINES (listing_id, review_date, review_year, review_month, ym)"
    )
    cur.execute(sql, (path,))
    conn.commit()
    conn.close()
    print("  reviews loaded")

    # ---- photos and details from the full Inside Airbnb file (optional) ----
    if FULL_LISTINGS_GZ.exists():
        print("Adding photos and listing details ...")
        from enrich_details import enrich
        enrich(engine)
    else:
        print("Full listings file not found, skipping photos:", FULL_LISTINGS_GZ)

    # ---- verify ----
    with engine.connect() as c:
        l_count = c.execute(text("SELECT COUNT(*) FROM listings")).scalar()
        r_count = c.execute(text("SELECT COUNT(*) FROM reviews")).scalar()
    print(f"Done. database={MYSQL_DB} listings={l_count} reviews={r_count}")


if __name__ == "__main__":
    main()
