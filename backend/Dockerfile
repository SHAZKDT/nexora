# Shared image for the API (uvicorn) and background workers (celery).
# Crawler/Playwright dependencies are added in the crawling phase.
FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

RUN groupadd --system app && useradd --system --gid app --home /app app

COPY requirements.txt .
RUN pip install -r requirements.txt

# ---- development: adds test/lint tools; source is bind-mounted by docker-compose.override.yml
FROM base AS dev
COPY requirements-dev.txt .
RUN pip install -r requirements-dev.txt
COPY . .
# Mount points for the uploads/research volumes; a new named volume inherits this ownership.
RUN mkdir -p /app/storage/uploads /app/storage/research && chown -R app:app /app
USER app
EXPOSE 8000
CMD ["sh", "scripts/start-api.sh"]

# ---- production
FROM base AS prod
COPY . .
# Mount points for the uploads/research volumes; a new named volume inherits this ownership.
RUN mkdir -p /app/storage/uploads /app/storage/research && chown -R app:app /app
USER app
EXPOSE 8000
CMD ["sh", "scripts/start-api.sh"]
