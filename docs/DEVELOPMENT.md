# Sonderance Developer & Operations Guide

This guide covers local environment setup, database migrations, running the FastAPI v1 server, executing unit/vertical-slice/live-adapter tests, running the `Sonderance-Eval` benchmark suite, and exporting 30-year self-contained Archival Editions.

---

## 1. Prerequisites

- **Python:** `3.12+` (verified on `Python 3.12.16`)
- **Package & Environment Manager:** [`uv`](https://docs.astral.sh/uv/) (`0.5+`, verified on `uv 0.13.9`)
- **Database:**
  - **Local Development, CI & Archival Editions:** Zero external daemons required — runs out of the box on bundled **SQLite 3.45+** (`WAL` mode, foreign keys enforced, `FTS5` lexical search, JSON support).
  - **Multi-User Production:** **PostgreSQL 16/17** via SQLAlchemy 2.0 (`SONDERANCE_DATABASE_URL=postgresql+psycopg://...`).
- **LLM API Keys:** **None required.** All published knowledge reads, searches, statistical analyses, and deterministic `UnderstandingPlan` compilations execute with `SONDERANCE_LLM_PROVIDER=none`.

---

## 2. Quickstart (Zero-Daemon Local Setup)

```bash
# 1. Install all runtime and development dependencies from uv.lock
uv sync --dev

# 2. (Optional) Copy .env.example for custom local settings
cp .env.example .env

# 3. Run Alembic database schema migrations
uv run alembic upgrade head

# 4. Start the FastAPI v1 server with the verified Public Domain historical corpus seeded
uv run sonderance-api --seed-curated --host 127.0.0.1 --port 8000
```

Once running, inspect:
- Readiness & epistemic configuration: `http://127.0.0.1:8000/api/v1/health`
- Interactive OpenAPI 3.1 specification: `http://127.0.0.1:8000/docs`

---

## 3. Configuration Reference (`SONDERANCE_*`)

| Environment Variable | Default | Purpose |
|---|---|---|
| `SONDERANCE_ENV` | `development` | Runtime profile (`development`, `testing`, `staging`, `production`). Setting `production` hard-bans `SONDERANCE_ALLOW_SYNTHETIC_RECORDS=true`. |
| `SONDERANCE_DATABASE_URL` | `sqlite:///./var/sonderance.sqlite` | SQLAlchemy 2.0 connection URL (SQLite or PostgreSQL). |
| `SONDERANCE_CAS_DIR` | `./var/cas` | Filesystem directory for Content-Addressed Store (`blobs/` and Zstd `parquet/`). |
| `SONDERANCE_ARK_NAAN` | `99999` | Name Assigning Authority Number (`99999` for test/sandbox; replace with registered institution NAAN upon formal registration). |
| `SONDERANCE_ARK_SHOULDER` | `sond` | ARK shoulder prefix (`ark:/<NAAN>/<SHOULDER>/<kind>/<id>`). |
| `SONDERANCE_EDITION_TAG` | `2026.12` | Active publication edition tag attached to snapshots and archival exports. |
| `SONDERANCE_ALLOW_SYNTHETIC_RECORDS` | `true` (dev) / `false` (prod) | Permits `SYNTHETIC://` engineering test fixtures in non-production environments; must be `false` in production. |
| `SONDERANCE_LLM_PROVIDER` | `none` | Model adapter selection (`none` enforces 100% deterministic template & rule execution). |

### Stewardship & Access-Control Request Headers

Endpoints serving historical sources, entities, assertions, subgraphs, and `UnderstandingPlan`s evaluate the **Asymmetric Two-Lattice Polycentric Stewardship Engine** using optional caller headers:
- `X-Steward-Communities`: Comma-separated community slugs for authorized community stewards (e.g., `indigenous-sovereign-council,mississippi-delta-chinese-black-solidarity`).
- `X-Steward-Roles`: Comma-separated institutional roles (`STEWARD_ADMIN`, `ETHICS_REVIEWER`).
- `X-Acknowledge-Trauma-Gate`: `true` or `false` indicating whether the user interface has acknowledged opt-in distressing/graphic historical content warnings for `R2`/`R3` materials.

---

## 4. Verification, Linting, Typechecking & Scientific Benchmarks

```bash
# Static linting (Ruff)
uv run ruff check src tests

# Static type verification across all 56 Python modules (Mypy)
uv run mypy src tests

# Full deterministic offline test suite (unit + 3 vertical slices + adversarial security + eval)
uv run pytest -v

# Include live outbound verification probes against Library of Congress, Wikidata & BJS NCVS
SONDERANCE_RUN_LIVE_ADAPTER_TESTS=1 uv run pytest --cov=sonderance -v

# Run standalone Sonderance-Eval benchmark harness (prints structured JSON metrics)
uv run sonderance-eval
```

All commands are also aliased in the root `Makefile` (`make install`, `make lint`, `make typecheck`, `make test`, `make eval`, `make migrate`, `make run`, `make clean`).

---

## 5. Exporting & Verifying 30-Year "Pet Rock" Archival Editions

To produce a self-contained preservation bundle (`archive.sqlite` via `VACUUM INTO` + Zstd `datasets/*.parquet` + LOUD `knowledge_graph.jsonld` + `ro-crate-metadata.json` + cryptographic `MANIFEST.sha256`) that excludes all `SYNTHETIC://`, `DRAFT_QUARANTINE`, tombstoned, living-private-person, and sacred/embargoed records:

```bash
uv run sonderance-export --output-dir ./artifacts_out/edition-2026-12 --edition-tag 2026.12
```

The CLI automatically runs `verify_archival_edition` after export, verifying every SHA-256 file digest, SQLite `PRAGMA integrity_check` & `foreign_key_check`, Parquet digest parity, and zero synthetic/tombstone leakage.

---

## 6. Backup, Recovery & Production Deployment Checklist

> [!IMPORTANT]
> Ensure production environment guards, institutional ARK NAAN registration, and persistent domain routing are configured prior to public deployment.

1. **Production Environment Guards:**
   - Set `SONDERANCE_ENV=production` and `SONDERANCE_ALLOW_SYNTHETIC_RECORDS=false` (verified by startup Pydantic validator).
   - Provision PostgreSQL 16/17 with automated point-in-time recovery (PITR) WAL archiving, and place `SONDERANCE_CAS_DIR` on durable replicated storage (or object-store mount).
2. **Consistent Backup Procedure:**
   - Because CAS blobs (`blobs/` and `parquet/`) are strictly content-addressed and immutable (save for lawful tombstone shredding), back up `SONDERANCE_CAS_DIR` incrementally via content-hash sync (`rclone`/`rsync --ignore-existing`), followed by an atomic database backup (`pg_dump --format=custom` on PostgreSQL or `sqlite3 sonderance.sqlite "VACUUM INTO 'backup.sqlite'"` on SQLite).
   - Periodically publish verified `sonderance-export` Archival Editions to independent institutional repositories (e.g., Zenodo, Internet Archive) in accordance with **POSI v2.0 Insurance** principles.
3. **Troubleshooting:**
   - **`403 SYNTHETIC_ISOLATION_VIOLATION`:** Attempted to ingest a `SYNTHETIC://` URI or synthetic UUIDv8 while `SONDERANCE_ALLOW_SYNTHETIC_RECORDS=false`.
   - **`403 RESTRICTED_TIER3_SOURCE_DENIED`:** Attempted to ingest microdata from a privacy- or copyright-restricted Tier-3 community domain (`stopaapihate.org`, `eji.org`, `densho.org`, `mappingviolence.com`, `monroeworktoday.org`, `crrjarchive.org`). Cite published findings via metadata or execute an institutional MOU instead.
   - **`422 PROHIBITED_ESTIMAND` / `ECOLOGICAL_FALLACY_VIOLATION`:** The static AST analyzer rejected an analytical specification targeting individual dangerousness, predictive policing, or individual motive attribution from aggregate spatial rates.
