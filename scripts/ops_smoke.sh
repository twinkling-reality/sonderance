#!/usr/bin/env bash
# Repeatable Local Production Operations Smoke Drill for Project Sonderance
# Verifies:
#   1. Alembic full upgrade -> downgrade -> upgrade round-trip (SQLite + optional PostgreSQL 16/17)
#   2. Full-catalog seed (11 bundled YAML manifests + 4 Parquet sidecars + 90 case profiles + 17 R3 cases)
#   3. DurableJob background worker execution (`sonderance-worker --once`)
#   4. Live `/api/v1/ready` and ADMIN-gated `/api/v1/metrics` + `/api/v1/cases/stratification`
#   5. Verified `sonderance-backup` create -> verify -> restore round-trip (SQLite + PostgreSQL)
#   6. 30-year offline Pet-Rock `sonderance-export` generation & verification

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

TMP_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/sonderance-ops-smoke.XXXXXX")"
API_PID=""

cleanup() {
  if [[ -n "$API_PID" ]] && kill -0 "$API_PID" 2>/dev/null; then
    kill "$API_PID" 2>/dev/null || true
    wait "$API_PID" 2>/dev/null || true
  fi
  rm -rf "$TMP_ROOT"
}
trap cleanup EXIT

ADMIN_TOKEN="sond_ops_smoke_admin_token_2026_verify"
SIGNING_SECRET="sonderance-ops-smoke-signing-secret-2026-0123456789abcdef"
SMOKE_PORT="${SONDERANCE_OPS_SMOKE_PORT:-8197}"

echo "=== [1/6] SQLite WAL Ops Drill: Alembic Upgrade/Downgrade/Upgrade ==="
SQLITE_DB="$TMP_ROOT/ops_smoke.sqlite"
SQLITE_URL="sqlite:///$SQLITE_DB"
SQLITE_CAS="$TMP_ROOT/cas_sqlite"
mkdir -p "$SQLITE_CAS"

export SONDERANCE_ENV="testing"
export SONDERANCE_DATABASE_URL="$SQLITE_URL"
export SONDERANCE_CAS_DIR="$SQLITE_CAS"
export SONDERANCE_LLM_PROVIDER="none"
export SONDERANCE_ALLOW_SYNTHETIC_RECORDS="false"

uv run alembic upgrade head
uv run alembic downgrade base
uv run alembic upgrade head
echo "  [OK] SQLite Alembic upgrade -> downgrade -> upgrade verified."

echo "=== [2/6] Full-Catalog Seed & sonderance-worker DurableJob Execution ==="
uv run python - <<'PY'
from sonderance.config import get_settings
from sonderance.ingestion.full_catalog import seed_full_catalog
from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.db import build_engine, build_session_factory, init_fts5_if_sqlite
from sonderance.kernel.jobs import enqueue_job

get_settings.cache_clear()
settings = get_settings()
engine = build_engine(settings.database_url)
init_fts5_if_sqlite(engine)
sf = build_session_factory(engine)
cas = ContentAddressedStore(settings.cas_dir)
with sf() as session:
    report = seed_full_catalog(session, cas, settings=settings, include_curated=True, mint_snapshot=True)
    assert report.manifests_executed_count == 11, report
    assert report.table_counts["case_profiles"] >= 80, report.table_counts
    assert report.table_counts["r3_cases"] >= 17, report.table_counts
    job = enqueue_job(session, job_type="prioritize_research_tasks", payload={"persist": True})
    print(f"  [OK] Seeded full catalog ({report.table_counts}); queued job {job.id}")
    session.commit()
engine.dispose()
PY

uv run sonderance-worker --once --job-types prioritize_research_tasks --worker-id ops-smoke-worker

uv run python - <<'PY'
from sqlalchemy import select
from sonderance.config import get_settings
from sonderance.kernel.db import build_engine, build_session_factory
from sonderance.kernel.models import DurableJob

get_settings.cache_clear()
engine = build_engine(get_settings().database_url)
sf = build_session_factory(engine)
with sf() as session:
    jobs = list(session.scalars(select(DurableJob)).all())
    assert len(jobs) == 1 and jobs[0].status == "COMPLETED" and jobs[0].progress_pct == 100.0, jobs
    print(f"  [OK] sonderance-worker completed DurableJob {jobs[0].id} ({jobs[0].status}, {jobs[0].progress_pct}%)")
engine.dispose()
PY

echo "=== [3/6] Live Enforced API Readiness (/api/v1/ready), Metrics (/api/v1/metrics) & Stratification ==="
SONDERANCE_ENV="production" \
SONDERANCE_AUTH_MODE="enforced" \
SONDERANCE_ALLOW_SYNTHETIC_RECORDS="false" \
SONDERANCE_ADMIN_API_TOKENS="[\"$ADMIN_TOKEN\"]" \
SONDERANCE_SESSION_SIGNING_SECRET="$SIGNING_SECRET" \
SONDERANCE_METRICS_ENABLED="true" \
SONDERANCE_RATE_LIMIT_ENABLED="false" \
  uv run sonderance-api --host 127.0.0.1 --port "$SMOKE_PORT" >"$TMP_ROOT/api.log" 2>&1 &
API_PID=$!

for _ in $(seq 1 40); do
  if curl -fsS "http://127.0.0.1:$SMOKE_PORT/api/v1/ready" >/dev/null 2>&1; then
    break
  fi
  sleep 0.25
done

READY_JSON="$(curl -fsS "http://127.0.0.1:$SMOKE_PORT/api/v1/ready")"
echo "$READY_JSON" | grep -q '"ready":true'
echo "  [OK] /api/v1/ready -> 200 ready=true"

ANON_METRICS_CODE="$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:$SMOKE_PORT/api/v1/metrics")"
if [[ "$ANON_METRICS_CODE" != "401" ]]; then
  echo "  [FAIL] Expected 401 on anonymous /api/v1/metrics, got $ANON_METRICS_CODE" >&2
  exit 1
fi
ADMIN_METRICS="$(curl -fsS -H "Authorization: Bearer $ADMIN_TOKEN" "http://127.0.0.1:$SMOKE_PORT/api/v1/metrics")"
echo "$ADMIN_METRICS" | grep -q 'sonderance_http_requests_total'
echo "  [OK] /api/v1/metrics -> 401 anonymous, 200 Prometheus exposition with ADMIN token"

STRAT_JSON="$(curl -fsS "http://127.0.0.1:$SMOKE_PORT/api/v1/cases/stratification")"
echo "$STRAT_JSON" | grep -q '"total_cases":90'
echo "  [OK] /api/v1/cases/stratification -> 200 total_cases=90"

kill "$API_PID" 2>/dev/null || true
wait "$API_PID" 2>/dev/null || true
API_PID=""

echo "=== [4/6] SQLite sonderance-backup Create -> Verify -> Restore ==="
BACKUP_DIR="$TMP_ROOT/sqlite_backup"
RESTORED_DB="$TMP_ROOT/restored.sqlite"
RESTORED_CAS="$TMP_ROOT/restored_cas"

uv run sonderance-backup create --output-dir "$BACKUP_DIR" --edition-tag 2026.12-smoke >/dev/null
uv run sonderance-backup verify --backup-dir "$BACKUP_DIR" >/dev/null
uv run sonderance-backup restore --backup-dir "$BACKUP_DIR" \
  --target-sqlite "$RESTORED_DB" --target-cas "$RESTORED_CAS" >/dev/null
echo "  [OK] SQLite backup create, verify, and atomic restore round-trip succeeded."

echo "=== [5/6] 30-Year Offline Pet-Rock Archival Edition Export & Verification ==="
EDITION_DIR="$TMP_ROOT/edition_2026_12_smoke"
EXPORT_JSON="$(uv run sonderance-export --output-dir "$EDITION_DIR" --edition-tag 2026.12-smoke)"
echo "$EXPORT_JSON" | grep -q '"verified": true'
grep -q 'corpus_stratification' "$EDITION_DIR/viewer/edition_data.js"
echo "  [OK] sonderance-export verified offline Pet-Rock bundle with corpus_stratification audit."

echo "=== [6/6] PostgreSQL 16/17 Ops Parity Check ==="
PG_URL="${SONDERANCE_OPS_POSTGRES_URL:-${SONDERANCE_TEST_POSTGRES_URL:-}}"
if [[ -n "$PG_URL" ]]; then
  PG_CAS="$TMP_ROOT/cas_pg"
  PG_BACKUP="$TMP_ROOT/pg_backup"
  PG_RESTORED_CAS="$TMP_ROOT/pg_restored_cas"
  PG_EDITION="$TMP_ROOT/pg_edition"
  mkdir -p "$PG_CAS"

  SONDERANCE_DATABASE_URL="$PG_URL" SONDERANCE_CAS_DIR="$PG_CAS" uv run alembic upgrade head
  SONDERANCE_DATABASE_URL="$PG_URL" SONDERANCE_CAS_DIR="$PG_CAS" uv run alembic downgrade base
  SONDERANCE_DATABASE_URL="$PG_URL" SONDERANCE_CAS_DIR="$PG_CAS" uv run alembic upgrade head
  echo "  [OK] PostgreSQL Alembic upgrade -> downgrade -> upgrade verified."

  SONDERANCE_DATABASE_URL="$PG_URL" SONDERANCE_CAS_DIR="$PG_CAS" uv run python - <<'PY'
from sonderance.config import get_settings
from sonderance.ingestion import load_foundational_public_domain_corpus
from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.db import build_engine, build_session_factory, init_postgres_search_if_postgresql
from sonderance.kernel.jobs import enqueue_job

get_settings.cache_clear()
settings = get_settings()
engine = build_engine(settings.database_url)
init_postgres_search_if_postgresql(engine)
sf = build_session_factory(engine)
cas = ContentAddressedStore(settings.cas_dir)
with sf() as session:
    load_foundational_public_domain_corpus(session, cas)
    enqueue_job(session, job_type="prioritize_research_tasks", payload={"persist": True})
    session.commit()
engine.dispose()
PY

  SONDERANCE_DATABASE_URL="$PG_URL" SONDERANCE_CAS_DIR="$PG_CAS" \
    uv run sonderance-worker --once --job-types prioritize_research_tasks --worker-id ops-smoke-pg

  SONDERANCE_DATABASE_URL="$PG_URL" SONDERANCE_CAS_DIR="$PG_CAS" \
    uv run sonderance-backup create --output-dir "$PG_BACKUP" --edition-tag 2026.12-pg-smoke >/dev/null
  SONDERANCE_DATABASE_URL="$PG_URL" SONDERANCE_CAS_DIR="$PG_CAS" \
    uv run sonderance-backup verify --backup-dir "$PG_BACKUP" >/dev/null

  SONDERANCE_DATABASE_URL="$PG_URL" SONDERANCE_CAS_DIR="$PG_CAS" \
    PG_BACKUP="$PG_BACKUP" PG_RESTORED_CAS="$PG_RESTORED_CAS" \
    uv run python - <<'PY'
import os
from pathlib import Path
from sonderance.ops.backup import restore_verified_postgresql_backup

report = restore_verified_postgresql_backup(
    Path(os.environ["PG_BACKUP"]),
    target_database_url=os.environ["SONDERANCE_DATABASE_URL"],
    target_cas_dir=Path(os.environ["PG_RESTORED_CAS"]),
)
assert report.restored_cas_blobs >= 1, report
print(f"  [OK] PostgreSQL backup create, verify, and pg_restore round-trip succeeded ({report.restored_cas_blobs} CAS blobs).")
PY

  PG_EXPORT_JSON="$(SONDERANCE_DATABASE_URL="$PG_URL" SONDERANCE_CAS_DIR="$PG_CAS" uv run sonderance-export --output-dir "$PG_EDITION" --edition-tag 2026.12-pg-smoke)"
  echo "$PG_EXPORT_JSON" | grep -q '"verified": true'
  echo "  [OK] PostgreSQL sonderance-export verified offline Pet-Rock edition."
else
  echo "  [SKIP] Set SONDERANCE_OPS_POSTGRES_URL or SONDERANCE_TEST_POSTGRES_URL to include live PostgreSQL 16/17 drill."
fi

echo "=== ALL SONDERANCE OPS SMOKE CHECKS PASSED ==="
