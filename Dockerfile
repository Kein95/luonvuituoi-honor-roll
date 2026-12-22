# syntax=docker/dockerfile:1
FROM python:3.11-slim@sha256:d53230baf257e695b3d3096b8bfe47bb24ebde171eb74b9d3c5164cf017849cf AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /build

# Compilers/wheel builders stay in this stage; the runtime image gets only wheels.
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY packages/core /build/packages/core
COPY packages/cli /build/packages/cli

# Pin gunicorn and pre-build every dependency wheel so the runtime stage installs
# without network access or build tools.
RUN python -m pip wheel --wheel-dir /build/wheels \
        /build/packages/core /build/packages/cli gunicorn==23.0.0

FROM python:3.11-slim@sha256:d53230baf257e695b3d3096b8bfe47bb24ebde171eb74b9d3c5164cf017849cf AS runtime

# The honor roll is single-process by design (SQLite store, no KV backend),
# so WEB_CONCURRENCY stays at 1 unless you move the store to a shared host.
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PROJECT_ROOT=/app/project \
    WEB_CONCURRENCY=1

WORKDIR /app

# curl is only needed by HEALTHCHECK / the compose probe; no build tools here.
RUN apt-get update && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

COPY --from=builder /build/wheels /tmp/wheels
RUN python -m pip install --no-index --find-links /tmp/wheels \
        luonvuitoi-honor luonvuitoi-honor-cli gunicorn \
    && rm -rf /tmp/wheels

# Placeholder so cold-starts don't crash before a volume is mounted.
RUN mkdir -p /app/project/data

# Real WSGI entrypoint committed to the repo.
COPY wsgi.py /app/wsgi.py

# Run as a non-root user.
RUN groupadd --system app && useradd --system --gid app --home /app --no-create-home app \
    && chown -R app:app /app
USER app

EXPOSE 8000
# /health is a cheap, dependency-free probe — no DB write, no rate-limit impact.
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD curl -fsS http://127.0.0.1:8000/health || exit 1

CMD ["sh", "-c", "gunicorn --bind 0.0.0.0:8000 --workers ${WEB_CONCURRENCY:-1} --timeout 60 --access-logfile - wsgi:app"]
