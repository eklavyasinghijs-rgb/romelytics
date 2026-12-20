"""Add listing details to the `listings` table from the full Inside Airbnb file.

The cleaned CSV has no photos or descriptions. The full file (listings.csv.gz from
Inside Airbnb) has picture_url, listing_url, description, licence and host info.
Run once:  python enrich_details.py
Safe to run again: it only adds missing columns and updates the detail columns.
"""
import html
import re
import sys

import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

from config import (
    FULL_LISTINGS_GZ, MYSQL_DB, MYSQL_HOST, MYSQL_PASSWORD, MYSQL_PORT,
    MYSQL_USER,
)

# column name -> MySQL type
NEW_COLUMNS = {
    "listing_url": "VARCHAR(255)",
    "picture_url": "VARCHAR(600)",
    "description": "TEXT",
    "host_url": "VARCHAR(255)",
    "host_picture_url": "VARCHAR(600)",
    "license": "VARCHAR(255)",
    "bathrooms_text": "VARCHAR(120)",
    "host_since": "DATE NULL",
    "host_response_rate": "VARCHAR(20)",
    "host_acceptance_rate": "VARCHAR(20)",
    "instant_bookable": "TINYINT(1)",
    "amenities": "TEXT",
    "host_about": "TEXT",
    "neighborhood_overview": "TEXT",
}

USE_COLS = [
    "id", "listing_url", "picture_url", "description", "host_url",
    "host_picture_url", "license", "bathrooms_text", "host_since",
    "host_response_rate", "host_acceptance_rate", "instant_bookable",
    "amenities", "host_about", "neighborhood_overview",
]


def make_engine():
    return create_engine(
        URL.create(
            "mysql+pymysql", username=MYSQL_USER, password=MYSQL_PASSWORD,
            host=MYSQL_HOST, port=MYSQL_PORT, database=MYSQL_DB,
            query={"charset": "utf8mb4"},
        ),
        pool_pre_ping=True,
    )


def clean_text(value, limit):
    """Remove HTML tags and extra spaces, then cut to `limit` characters."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    text_value = str(value)
    text_value = re.sub(r"<br\s*/?>", " ", text_value, flags=re.I)
    text_value = re.sub(r"<[^>]+>", " ", text_value)
    text_value = html.unescape(text_value)
    text_value = re.sub(r"\s+", " ", text_value).strip()
    if not text_value:
        return None
    if len(text_value) > limit:
        text_value = text_value[: limit - 1].rstrip() + "…"
    return text_value


def to_bool(value):
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    return 1 if str(value).strip().lower() == "t" else 0


def to_date(value):
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    stamp = pd.to_datetime(value, errors="coerce")
    return None if pd.isna(stamp) else stamp.date().isoformat()


def add_missing_columns(conn):
    existing = {
        r[0] for r in conn.execute(text(
            "SELECT COLUMN_NAME FROM information_schema.COLUMNS "
            "WHERE TABLE_SCHEMA = :db AND TABLE_NAME = 'listings'"
        ), {"db": MYSQL_DB})
    }
    added = []
    for name, sql_type in NEW_COLUMNS.items():
        if name not in existing:
            conn.execute(text(f"ALTER TABLE listings ADD COLUMN `{name}` {sql_type}"))
            added.append(name)
    return added


def enrich(engine=None):
    """Add the columns (if needed) and fill them from the full listings file."""
    if not FULL_LISTINGS_GZ.exists():
        print("Full listings file not found:", FULL_LISTINGS_GZ)
        return False
    engine = engine or make_engine()
    print("Reading", FULL_LISTINGS_GZ)
    raw = pd.read_csv(
        FULL_LISTINGS_GZ, usecols=USE_COLS, dtype=str, keep_default_na=False,
        na_values=[""],
    )
    frame = pd.DataFrame({
        "id": pd.to_numeric(raw["id"], errors="coerce").astype("Int64"),
        "listing_url": raw["listing_url"].map(lambda v: clean_text(v, 255)),
        "picture_url": raw["picture_url"].map(lambda v: clean_text(v, 600)),
        "description": raw["description"].map(lambda v: clean_text(v, 700)),
        "host_url": raw["host_url"].map(lambda v: clean_text(v, 255)),
        "host_picture_url": raw["host_picture_url"].map(lambda v: clean_text(v, 600)),
        "license": raw["license"].map(lambda v: clean_text(v, 255)),
        "bathrooms_text": raw["bathrooms_text"].map(lambda v: clean_text(v, 120)),
        "host_since": raw["host_since"].map(to_date),
        "host_response_rate": raw["host_response_rate"].map(lambda v: clean_text(v, 20)),
        "host_acceptance_rate": raw["host_acceptance_rate"].map(lambda v: clean_text(v, 20)),
        "instant_bookable": raw["instant_bookable"].map(to_bool),
        "amenities": raw["amenities"].map(lambda v: clean_text(v, 1200)),
        "host_about": raw["host_about"].map(lambda v: clean_text(v, 600)),
        "neighborhood_overview": raw["neighborhood_overview"].map(lambda v: clean_text(v, 700)),
    })
    frame = frame[frame["id"].notna()].copy()
    frame["id"] = frame["id"].astype("int64")

    with engine.begin() as conn:
        added = add_missing_columns(conn)
        if added:
            print("  added columns:", ", ".join(added))
        conn.execute(text("DROP TEMPORARY TABLE IF EXISTS listing_details"))
        conn.execute(text(
            "CREATE TEMPORARY TABLE listing_details ("
            "  id BIGINT NOT NULL PRIMARY KEY,"
            "  listing_url VARCHAR(255), picture_url VARCHAR(600), description TEXT,"
            "  host_url VARCHAR(255), host_picture_url VARCHAR(600), license VARCHAR(255),"
            "  bathrooms_text VARCHAR(120), host_since DATE NULL,"
            "  host_response_rate VARCHAR(20), host_acceptance_rate VARCHAR(20),"
            "  instant_bookable TINYINT(1), amenities TEXT, host_about TEXT,"
            "  neighborhood_overview TEXT"
            ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4"
        ))
        cols = ["id"] + [c for c in NEW_COLUMNS if c != "id"]
        insert_sql = (
            "INSERT INTO listing_details (" + ", ".join(f"`{c}`" for c in cols) + ") "
            "VALUES (" + ", ".join(f":{c}" for c in cols) + ")"
        )
        rows = [
            {c: (None if pd.isna(v) else (v.item() if hasattr(v, "item") else v))
             for c, v in zip(cols, rec)}
            for rec in frame[cols].itertuples(index=False, name=None)
        ]
        conn.execute(text(insert_sql), rows)
        result = conn.execute(text(
            "UPDATE listings l JOIN listing_details d ON l.id = d.id SET "
            + ", ".join(f"l.`{c}` = d.`{c}`" for c in NEW_COLUMNS)
        ))
        updated = result.rowcount
        conn.execute(text("DROP TEMPORARY TABLE IF EXISTS listing_details"))
        with_photo = conn.execute(text(
            "SELECT COUNT(*) FROM listings WHERE picture_url IS NOT NULL AND picture_url <> ''"
        )).scalar()
    print(f"Done. updated={updated} listings_with_photo={with_photo}")
    return True


if __name__ == "__main__":
    if not enrich():
        sys.exit(1)
