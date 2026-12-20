# RomeLytics

FastAPI + MySQL app for Airbnb listing analytics and sentiment.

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

Run the full stack (MySQL 8.1 + app, seeds from `db/init/`):

```bash
docker compose up -d
```

App: http://localhost:8000
MySQL (host): localhost:3307

## Environment variables

See `backend/.env.example`.
```

Note: I included the default password "YourNewPassword" in README. That's the existing default. Fine.<|end|><|start|> assistant to=bash<|channel|>analysis <|constrain|>xml<|message|><rfl:parameter name="command">
cd "/c/Users/Eklavya/Downloads/romelytics" && git status 2>/dev/null | head; ls