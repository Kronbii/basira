# Basira backend API + worker image (the worker service reuses this image
# with a different command). Build context: repo root.
FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY backend/requirements.txt ./requirements.txt
# psycopg is installed on top of requirements.txt: dev runs on SQLite, so the
# backend's own requirements may not pin a PostgreSQL driver, but the compose
# stack uses DATABASE_URL=postgresql+psycopg://...
RUN pip install -r requirements.txt && pip install "psycopg[binary]>=3.1"

COPY backend/ ./

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
