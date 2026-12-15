# Multi-target Dockerfile for Sonderance API, Background DurableJob Worker, and Web Platform
# Enforces DATA_SOURCE_AUDIT.md Invariant #5: `tests/` (synthetic fixtures) excluded via .dockerignore.

FROM python:3.12-slim-bookworm AS backend

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    SONDERANCE_ENV=production \
    SONDERANCE_ALLOW_SYNTHETIC_RECORDS=false \
    SONDERANCE_LLM_PROVIDER=none

WORKDIR /app

COPY --from=ghcr.io/astral-sh/uv:0.6.6 /uv /uvx /bin/

COPY pyproject.toml uv.lock README.md LICENSE alembic.ini ./
COPY migrations ./migrations
COPY src ./src

RUN apt-get update && \
    apt-get install -y --no-install-recommends postgresql-client && \
    rm -rf /var/lib/apt/lists/* && \
    uv sync --frozen --no-dev && \
    mkdir -p /var/lib/sonderance/cas && \
    useradd --create-home --shell /bin/bash sonderance && \
    chown -R sonderance:sonderance /app /var/lib/sonderance

USER sonderance
ENV PATH="/app/.venv/bin:$PATH" \
    SONDERANCE_CAS_DIR="/var/lib/sonderance/cas"

EXPOSE 8000
CMD ["sonderance-api", "--host", "0.0.0.0", "--port", "8000"]


FROM node:22-alpine AS web-build

WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web ./
RUN npm run build


FROM nginx:1.27-alpine AS web

COPY docker/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=web-build /web/dist /usr/share/nginx/html
EXPOSE 8080
CMD ["nginx", "-g", "daemon off;"]
