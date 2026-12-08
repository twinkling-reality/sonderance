#!/usr/bin/env bash
# Zero-daemon local full-stack development runner for Project Sonderance (SQLite WAL + Vite).
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
API_HOST="${SONDERANCE_DEV_API_HOST:-127.0.0.1}"
API_PORT="${SONDERANCE_DEV_API_PORT:-8000}"
WEB_HOST="${SONDERANCE_DEV_WEB_HOST:-127.0.0.1}"
WEB_PORT="${SONDERANCE_DEV_WEB_PORT:-5173}"

export SONDERANCE_LLM_PROVIDER="${SONDERANCE_LLM_PROVIDER:-none}"
export SONDERANCE_API_ORIGIN="http://${API_HOST}:${API_PORT}"

cleanup() {
  if [[ -n "${API_PID:-}" ]] && kill -0 "${API_PID}" 2>/dev/null; then
    kill "${API_PID}" 2>/dev/null || true
  fi
  if [[ -n "${WEB_PID:-}" ]] && kill -0 "${WEB_PID}" 2>/dev/null; then
    kill "${WEB_PID}" 2>/dev/null || true
  fi
}
trap cleanup EXIT INT TERM

echo "[sonderance] Running Alembic migrations (zero-daemon SQLite WAL)..."
(cd "${REPO_ROOT}" && uv run alembic upgrade head)

echo "[sonderance] Starting seeded FastAPI v1 backend on http://${API_HOST}:${API_PORT} ..."
(cd "${REPO_ROOT}" && uv run sonderance-api --seed-curated --seed-bundled-manifests --host "${API_HOST}" --port "${API_PORT}") &
API_PID=$!

for _ in $(seq 1 40); do
  if curl -fsS "http://${API_HOST}:${API_PORT}/api/v1/health" >/dev/null 2>&1; then
    break
  fi
  sleep 0.25
done

echo "[sonderance] Starting interactive archival reader & workbench on http://${WEB_HOST}:${WEB_PORT} ..."
(cd "${REPO_ROOT}/web" && npm run dev -- --host "${WEB_HOST}" --port "${WEB_PORT}") &
WEB_PID=$!

wait -n "${API_PID}" "${WEB_PID}"
