FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MEDIA_TEMP_DIR=/tmp/media-jobs

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml ./
COPY media_backend ./media_backend
RUN pip install --no-cache-dir .

RUN useradd --create-home --uid 10001 appuser \
    && mkdir -p /tmp/media-jobs \
    && chown -R appuser:appuser /tmp/media-jobs /app
USER appuser

EXPOSE 8000
CMD uvicorn media_backend.main:app --host 0.0.0.0 --port ${PORT:-8000}

