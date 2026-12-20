# syntax=docker/dockerfile:1
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# System libs for Pillow
RUN apt-get update && apt-get install -y --no-install-recommends \
    libjpeg62-turbo libpng16-16 \
 && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
RUN python -m nltk.downloader vader_lexicon

COPY backend/ ./backend/
COPY frontend/ ./frontend/

# Cache dir for photos
RUN mkdir -p /app/cache/photos

# Database settings come from the host environment:
# Railway MYSQL_URL / MYSQL* variables, or ROMELYTICS_DB_* variables.
# Defaults are in backend/config.py.

EXPOSE 8000

CMD ["sh", "-c", "python -m uvicorn app:app --app-dir backend --host 0.0.0.0 --port ${PORT:-8000}"]
