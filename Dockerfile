# syntax=docker/dockerfile:1
# ---------------------------------------------------------------------------
# University Cloud Portal — production-conscious image.
# Real improvements over Dockerfile.baseline:
#   1. Non-root runtime user: portal, uid 10001, instance directory owned by it.
#   2. Gunicorn instead of the Flask development server (2 workers).
# Plus a hardened .dockerignore that keeps state and secrets out of the build
# context (719.34 MB -> 16.05 kB, evidence/phase2_docker_e2e.txt).
# Measured honestly: the optimized image is 24 MB larger than the baseline
# (330 MB against 306 MB locally, evidence/docker_measured_comparison.txt).
# Both images use the same python:3.12-slim base and neither contains a compiler.
# ---------------------------------------------------------------------------

# ---------- Stage 1: build dependencies into an isolated venv ----------
FROM python:3.12-slim AS builder

ENV PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /build
COPY requirements.txt .
# psycopg2-binary ships manylinux wheels; slim + wheel is enough.
RUN python -m venv /opt/venv \
 && /opt/venv/bin/pip install --no-cache-dir --upgrade pip \
 && /opt/venv/bin/pip install --no-cache-dir -r requirements.txt

# ---------- Stage 2: minimal runtime ----------
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH"

# curl is needed for the container healthcheck.
RUN apt-get update \
 && apt-get install -y --no-install-recommends curl \
 && rm -rf /var/lib/apt/lists/*

RUN groupadd --gid 10001 portal \
 && useradd --uid 10001 --gid portal --create-home --shell /usr/sbin/nologin portal \
 && mkdir -p /app/instance/uploads \
 && chown -R portal:portal /app/instance

WORKDIR /app
COPY --from=builder /opt/venv /opt/venv
COPY --chown=portal:portal . .

USER portal
EXPOSE 80 8001

# Gunicorn serves the app; PORT is provided by compose (80).
CMD ["sh", "-c", "gunicorn --bind 0.0.0.0:${PORT:-80} --workers 2 --timeout 60 run:app"]
