import os
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent

MYSQL_HOST = os.environ.get("ROMELYTICS_DB_HOST", "127.0.0.1")
MYSQL_PORT = int(os.environ.get("ROMELYTICS_DB_PORT", "3306"))
MYSQL_USER = os.environ.get("ROMELYTICS_DB_USER", "root")
MYSQL_PASSWORD = os.environ.get("ROMELYTICS_DB_PASSWORD", "YourNewPassword")
MYSQL_DB = os.environ.get("ROMELYTICS_DB_NAME", "romelytics")

DATA_DIR = Path(os.environ.get("ROMELYTICS_DATA_DIR", r"C:\Users\Eklavya\Downloads\rome_clean"))
LISTINGS_CSV = DATA_DIR / "listings_clean.csv"
REVIEWS_CSV = DATA_DIR / "reviews_clean.csv"
# Full Inside Airbnb file with photos, descriptions and URLs (optional, for enrich_details.py)
FULL_LISTINGS_GZ = Path(os.environ.get(
    "ROMELYTICS_FULL_LISTINGS", str(DATA_DIR.parent / "listings.csv.gz")
))

# Full Inside Airbnb reviews file with review text (for score_sentiment.py)
FULL_REVIEWS_GZ = Path(os.environ.get(
    "ROMELYTICS_FULL_REVIEWS", str(DATA_DIR.parent / "reviews.csv.gz")
))

FRONTEND_DIR = PROJECT_DIR / "frontend"
PHOTO_CACHE_DIR = PROJECT_DIR / "cache" / "photos"
CACHE_TTL_SECONDS = 600
