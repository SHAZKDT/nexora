# Images built from this file:
#   dev / prod                 API (uvicorn) and the general Celery worker
#   crawler-dev / crawler      Crawl worker: adds Crawl4AI and headless Chromium (Playwright)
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

# ---- crawl worker: Crawl4AI + Chromium (installed as root, run as app)
FROM base AS crawler-base
# HOME points outside /app so Chromium's profile, caches and crash reports never land in the
# (bind-mounted, in development) source tree.
ENV PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    HOME=/tmp/crawler-home \
    CRAWL4_AI_BASE_DIRECTORY=/tmp/crawl4ai \
    LITELLM_LOCAL_MODEL_COST_MAP=True
COPY requirements-crawler.txt .
# libatomic1: needed by Playwright's bundled Node driver on slim Debian images.
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1 \
    && pip install -r requirements-crawler.txt \
    && python -m playwright install --with-deps chromium \
    && rm -rf /var/lib/apt/lists/*

FROM crawler-base AS crawler-dev
COPY requirements-dev.txt .
RUN pip install -r requirements-dev.txt
COPY . .
RUN mkdir -p /app/storage/uploads /app/storage/research && chown -R app:app /app
USER app
CMD ["celery", "-A", "app.workers.celery_app", "worker", "-Q", "crawl", "--loglevel=INFO"]

FROM crawler-base AS crawler
COPY . .
RUN mkdir -p /app/storage/uploads /app/storage/research && chown -R app:app /app
USER app
CMD ["celery", "-A", "app.workers.celery_app", "worker", "-Q", "crawl", "--loglevel=INFO"]
