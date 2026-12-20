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

ENV ROMELYTICS_DB_HOST=mysql \
    ROMELYTICS_DB_PORT=3306 \
    ROMELYTICS_DB_USER=root \
    ROMELYTICS_DB_PASSWORD=YourNewPassword \
    ROMELYTICS_DB_NAME=romelytics

EXPOSE 8000

CMD ["sh", "-c", "python -m uvicorn app:app --app-dir backend --host 0.0.0.0 --port ${PORT:-8000}"]
