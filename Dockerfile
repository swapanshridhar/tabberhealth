# TabberHealth: one container with the web app, the worker, its own Postgres,
# OCR, and ffmpeg to turn a visit recording into what a speech-to-text server
# reads. Data lives in /data; encrypted backups go to /backups.

# ---- web UI
FROM node:22-bookworm-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

# ---- app
FROM python:3.12-slim-bookworm
ARG PG_MAJOR=17
ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    UV_PROJECT_ENVIRONMENT=/app/.venv UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_NO_CACHE=1 \
    PATH=/app/.venv/bin:/usr/lib/postgresql/17/bin:$PATH \
    TABBERHEALTH_DATA_DIR=/data TABBERHEALTH_BACKUP_DIR=/backups

RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl gnupg tini \
 && install -d /usr/share/postgresql-common/pgdg \
 && curl -fsSL https://www.postgresql.org/media/keys/ACCC4CF8.asc -o /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc \
 && echo "deb [signed-by=/usr/share/postgresql-common/pgdg/apt.postgresql.org.asc] https://apt.postgresql.org/pub/repos/apt bookworm-pgdg main" > /etc/apt/sources.list.d/pgdg.list \
 && apt-get update && apt-get install -y --no-install-recommends postgresql-${PG_MAJOR} tesseract-ocr tesseract-ocr-eng ffmpeg \
 && apt-get purge -y gnupg && apt-get autoremove -y && rm -rf /var/lib/apt/lists/* \
 && groupadd -g 1000 tabberhealth && useradd -u 1000 -g 1000 -d /app -s /usr/sbin/nologin tabberhealth

RUN pip install --no-cache-dir uv==0.9.26
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
# pydicom's wheel carries sample scans for its own tests. They're public, but a family's health record has no
# use for anyone else's scans, so they don't ship.
RUN uv sync --frozen --no-dev --no-install-project \
 && rm -rf /app/.venv/lib/python3.*/site-packages/pydicom/data/test_files
COPY backend/ ./
RUN uv sync --frozen --no-dev
COPY --from=web /web/dist /app/backend/tabberhealth/web
COPY docker/entrypoint.sh /usr/local/bin/tabberhealth-entrypoint
COPY docker/restore.sh /usr/local/bin/tabberhealth-restore
RUN chmod 0755 /usr/local/bin/tabberhealth-entrypoint /usr/local/bin/tabberhealth-restore \
 && mkdir -p /data /backups && chown tabberhealth:tabberhealth /data /backups
# The commit it was built from, for the source link in Settings -> About. Last, so a new commit rebuilds nothing else.
ARG TABBERHEALTH_COMMIT=""
ENV TABBERHEALTH_COMMIT=$TABBERHEALTH_COMMIT

EXPOSE 8080
VOLUME ["/data", "/backups"]
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s CMD curl -fsS http://127.0.0.1:8080/api/state || exit 1
ENTRYPOINT ["/usr/bin/tini", "-g", "--", "/usr/local/bin/tabberhealth-entrypoint"]
