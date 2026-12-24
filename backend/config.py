import os
from pathlib import Path
from urllib.parse import unquote, urlparse

PROJECT_DIR = Path(__file__).resolve().parent.parent


def _clean(value, default=""):
    """Trim spaces and quotes that come from copy/paste of env values."""
    if value is None:
        return default
    return value.strip().strip("'")


def _parse_mysql_url(url):
    parsed = urlparse(_clean(url))
    if parsed.scheme not in ("mysql", "mysql+pymysql"):
        raise ValueError("Database URL must start with mysql://")
    return {
        "host": parsed.hostname or "127.0.0.1",
        "port": parsed.port or 3306,
        "user": unquote(parsed.username or "root"),
        "password": unquote(parsed.password or ""),
        "name": (parsed.path or "/").lstrip("/") or "romelytics",
    }


def _db_settings():
    # 1) Full URL: ROMELYTICS_DB_URL, or MYSQL_URL (Railway MySQL service).
    url = _clean(os.environ.get("ROMELYTICS_DB_URL")) or _clean(os.environ.get("MYSQL_URL"))
    if url:
        return _parse_mysql_url(url)
    # 2) Single variables: ROMELYTICS_DB_*, or Railway MYSQL* names.
    def pick(primary, fallback, default):
        value = _clean(os.environ.get(primary))
        if not value and fallback:
            value = _clean(os.environ.get(fallback))
        return value or default

    return {
        "host": pick("ROMELYTICS_DB_HOST", "MYSQLHOST", "127.0.0.1"),
        "port": int(pick("ROMELYTICS_DB_PORT", "MYSQLPORT", "3306")),
        "user": pick("ROMELYTICS_DB_USER", "MYSQLUSER", "root"),
        "password": pick(
            "ROMELYTICS_DB_PASSWORD",
            "MYSQLPASSWORD",
            _clean(os.environ.get("MYSQL_ROOT_PASSWORD")) or "YourNewPassword",
        ),
        "name": pick("ROMELYTICS_DB_NAME", "MYSQLDATABASE", "romelytics"),
    }


_db = _db_settings()
MYSQL_HOST = _db["host"]
MYSQL_PORT = _db["port"]
MYSQL_USER = _db["user"]
MYSQL_PASSWORD = _db["password"]
MYSQL_DB = _db["name"]

def _flag(*names):
    for name in names:
        value = _clean(os.environ.get(name)).lower()
        if value:
            return value in ("1", "true", "yes", "on")
    return False

# TLS for the database connection. TiDB Cloud needs it. Auto-on for tidbcloud.com.
MYSQL_SSL = _flag("ROMELYTICS_DB_SSL", "MYSQL_SSL") or MYSQL_HOST.endswith("tidbcloud.com")
MYSQL_SSL_CA = _clean(os.environ.get("ROMELYTICS_DB_SSL_CA")) or _clean(os.environ.get("MYSQL_SSL_CA"))

DATA_DIR = Path(os.environ.get("ROMELYTICS_DATA_DIR", str(PROJECT_DIR / "data" / "rome_clean")))
LISTINGS_CSV = DATA_DIR / "listings_clean.csv"
REVIEWS_CSV = DATA_DIR / "reviews_clean.csv"
# Full Inside Airbnb file with photos, descriptions and URLs (optional, for enrich_details.py)
FULL_LISTINGS_GZ = Path(os.environ.get(
    "ROMELYTICS_FULL_LISTINGS", str(PROJECT_DIR / "db" / "raw" / "listings.csv.gz")
))

# Full Inside Airbnb reviews file with review text (for score_sentiment.py)
FULL_REVIEWS_GZ = Path(os.environ.get(
    "ROMELYTICS_FULL_REVIEWS", str(PROJECT_DIR / "db" / "raw" / "reviews.csv.gz")
))

FRONTEND_DIR = PROJECT_DIR / "frontend"
PHOTO_CACHE_DIR = PROJECT_DIR / "cache" / "photos"
CACHE_TTL_SECONDS = 600
