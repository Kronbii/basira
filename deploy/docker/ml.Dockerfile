# Basira ML inference service. Build context: repo root.
# Runs in stub mode out of the box (no GPU, no weights); mount real weights
# into /app/weights to enable the real model adapters.
FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

# Runtime libs OpenCV needs on a slim image.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY ml/requirements.txt ./requirements.txt
RUN pip install -r requirements.txt

COPY ml/ ./

EXPOSE 8001

CMD ["uvicorn", "service.main:app", "--host", "0.0.0.0", "--port", "8001"]
