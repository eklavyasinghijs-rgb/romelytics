# RomeLytics

FastAPI + MySQL app for Airbnb listing analytics and sentiment.
Live at https://romelytics.onrender.com

## Folder layout

Everything that belongs to this project is inside this folder.

| Path | What it is | Keep? |
|---|---|---|
| `backend/` | API, NLP engines, language detector, data scripts | Yes |
| `frontend/` | HTML, CSS, JavaScript single-page app | Yes |
| `scripts/` | TiDB copy script, Render setup script | Yes |
| `docs/` | Project report | Yes |
| `data/rome_clean/` | Cleaned listings and reviews CSV files | Yes |
| `db/raw/` | Raw Inside Airbnb files (`listings.csv.gz`, `reviews.csv.gz`) | Yes, to rebuild the data |
| `.env.render`, `.env.tidb`, `.tidb-api`, `.github-token`, `.railway-token` | Private keys. Never commit or share | Yes, keep private |

## Run locally

```bash
pip install -r requirements.txt
python -m nltk.downloader vader_lexicon
cd backend
uvicorn app:app --reload
```

Set DB env vars as needed (see `backend/.env.example`).

## Run with Docker

Build and run the app only (uses host MySQL):

```bash
docker build -t romelytics:local .
docker run --rm -p 8000:8000 \
  -e ROMELYTICS_DB_HOST=host.docker.internal \
  -e ROMELYTICS_DB_PASSWORD=YourNewPassword \
  romelytics:local
```

Run the full stack (MySQL 8.1 + app):

```bash
docker compose up -d
```

App: http://localhost:8000
MySQL (host): localhost:3307

## Environment variables

See `backend/.env.example`.
