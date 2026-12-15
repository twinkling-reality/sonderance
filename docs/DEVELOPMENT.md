# Sonderance Developer & Operations Guide

This guide covers full-stack local environment setup (`make dev`), database migrations (`34` relational tables across `0001`..`0005` including `0005_hot_read_indexes`), modular backend packages (`src/sonderance/api/routers/` and `src/sonderance/understanding/compiler/`), `sonderance-harvest` live open-data harvesting (`--output-parquet` Zstd sidecars + SHA-256 receipts), `sonderance-ingest` 11-manifest batch corpus ingestion (with `yaml.CSafeLoader` and 4 content-hashed Parquet sidecars), idempotent real-world catalog econometric/spatial synthesis & cross-community hypothesis materialization, `sonderance-contracts` schema synchronization, `sonderance-worker` durable job processing, PostgreSQL 16/17 parity testing, repeatable local ops smoke drills (`make ops-smoke`), multi-container Docker Compose deployment, Vitest and Playwright E2E verification, `Sonderance-Eval` benchmarking, and exporting 30-year self-contained Archival Editions with a bundled zero-server offline `v19` HTML5 reader.

---

## 1. Prerequisites

- **Python:** `3.12+` (verified on `Python 3.12.16`)
- **Python Package & Environment Manager:** [`uv`](https://docs.astral.sh/uv/) (`0.5+`)
- **Node.js & npm:** `Node.js 22+` and `npm` (for the [`web/`](../web/) React 19 + TypeScript + Vite editorial reader and Playwright E2E suite)
- **Database:**
  - **Local Development, CI & Archival Editions:** Zero external daemons required — runs out of the box on bundled **SQLite 3.45+** (`WAL` mode, foreign keys enforced, `FTS5` lexical search, JSON support, `WITH RECURSIVE` subgraph CTEs).
  - **Multi-User Institutional Production:** **PostgreSQL 16/17** via SQLAlchemy 2.0 (`SONDERANCE_DATABASE_URL=postgresql+psycopg://...`, unlocking native `JSONB`, `pg_trgm` + `to_tsvector` GIN search indexes, and `FOR UPDATE SKIP LOCKED` concurrent worker pools).
- **LLM API Keys:** **None required.** All published knowledge reads, searches, multimodal layout extractions, statistical analyses, and deterministic `UnderstandingPlan` v1 compilations execute with `SONDERANCE_LLM_PROVIDER=none`.

---

## 2. Full-Stack Local Development (`make dev`) & Modular Codebase Layout

Sonderance ships a zero-daemon full-stack development runner ([`scripts/dev.sh`](../scripts/dev.sh)) that runs Alembic migrations over SQLite WAL, starts the seeded FastAPI v1 server on `127.0.0.1:8000`, waits for `/api/v1/health`, and launches the Vite React 19 archival monograph reader on `127.0.0.1:5173`:

```bash
# 1. Install all Python (uv.lock) and frontend (web/package-lock.json) dependencies
make install

# 2. (Optional) Copy .env.example for custom local settings
cp .env.example .env

# 3. Launch full-stack SQLite WAL + FastAPI v1 (:8000) + Vite Reader (:5173)
make dev
```

You can also run the backend and frontend processes separately:

```bash
# Run Alembic database schema migrations (0001_initial_kernel -> 0005_hot_read_indexes, 34 tables)
uv run alembic upgrade head

# Start the FastAPI v1 server seeded with the foundational Public Domain corpus + all 11 bundled YAML manifests
# (+ 4 Zstd Parquet sidecars), materialized catalog AnalyticalRuns, ForecastRegistrations, and cross-community hypotheses
# (137 primary sources, 122 entities, 129 published assertions, 90 stratified CaseClassificationProfiles,
#  17 R3 envelopes, 11 Parquet panels, 11 AnalyticalRuns, 4 ForecastRegistrations, 11 ConnectionHypothesisRecord dossiers, 3 SpatialCrosswalks)
uv run sonderance-api --seed-curated --seed-bundled-manifests --host 127.0.0.1 --port 8000

# In a second terminal, start the Vite archival monograph reader
cd web && npm run dev -- --host 127.0.0.1 --port 5173
```

### Modular Backend Package Boundaries
- **API Routers ([`src/sonderance/api/routers/`](../src/sonderance/api/routers/)):** [`app.py`](../src/sonderance/api/app.py) composes six focused routers: `health_auth.py` (`/health`, `/ready`, `/metrics`, `/auth/*`, `/edition/summary`), `sources_ingestion.py` (`/sources`, `/sources/{id}/extract-multimodal`, `/ingestion/*`, `/jobs`), `knowledge_graph.py` (`/entities`, `/assertions`, `/subgraphs`, `/search`, `/cases/profiles`, `/cases/stratification`, `/ark:/...`), `dynamics.py` (`/datasets`, `/analyses`, `/forecasts`, `/crosswalks`), `community.py` (`/community/contributions`, `/stewards`, `/stewardship-policies`, `/r3-cases`, `/snapshots`, `/audit-events`), and `understanding.py` (`/understand`, `/understand/{plan_id}`), sharing common serializers in `_shared.py`.
- **Understanding Compiler ([`src/sonderance/understanding/compiler/`](../src/sonderance/understanding/compiler/)):** Decomposed into `types.py`, `lexicons.py`, `guards.py`, `hashing.py`, `lineage.py`, `metrics.py`, `modalities.py`, `retrieval.py`, `resolver.py`, `enrichment.py`, `quantitative_narrative.py`, `planner.py`, and `verifier.py` (`KernelPlanVerifier`).

Once running, inspect:
- Interactive Archival Monograph Reader & Workbench (URL-deep-linked via `?view=...&inquiry=...&depth=...&entity=...&ark=...`): `http://127.0.0.1:5173`
- Readiness & epistemic configuration: `http://127.0.0.1:8000/api/v1/health` & `http://127.0.0.1:8000/api/v1/ready`
- Edition inventory summary: `http://127.0.0.1:8000/api/v1/edition/summary`
- Multi-factor case profiles & corpus stratification (+ live 2-/3-channel HRDAG MSE projection): `http://127.0.0.1:8000/api/v1/cases/stratification` & `http://127.0.0.1:8000/api/v1/cases/profiles`
- Idempotent catalog synthesis & cross-community hypothesis endpoints: `POST http://127.0.0.1:8000/api/v1/dynamics/materialize-catalog-analyses` & `POST http://127.0.0.1:8000/api/v1/connections/materialize-catalog-hypotheses`
- Content-negotiated persistent ARK folio & FAIR Signposting (18 tables incl. `cp`): `http://127.0.0.1:8000/ark:/99999/sond/...`
- Interactive OpenAPI 3.1 specification: `http://127.0.0.1:8000/docs`

---

## 3. Configuration Reference (`SONDERANCE_*`) & CLI Suite

### 3.1 Environment Variables ([`src/sonderance/config.py`](../src/sonderance/config.py))

| Environment Variable | Default | Purpose |
|---|---|---|
| `SONDERANCE_ENV` | `development` | Runtime profile (`development`, `testing`, `staging`, `production`). Setting `production` hard-bans `SONDERANCE_ALLOW_SYNTHETIC_RECORDS=true` and `SONDERANCE_AUTH_MODE=open_local`. |
| `SONDERANCE_AUTH_MODE` | `auto` | API access enforcement (`auto`, `open_local`, `read_only`, `enforced`). `auto` resolves to `open_local` in `development`/`testing` and fail-closed `enforced` in `staging`/`production`. |
| `SONDERANCE_ADMIN_API_TOKENS` / `SONDERANCE_STEWARD_API_TOKENS` | `[]` / `[]` | JSON arrays of constant-time verified Bearer API tokens mapping callers to `ADMIN` or `STEWARD` roles. |
| `SONDERANCE_SESSION_SIGNING_SECRET` / `SONDERANCE_SESSION_TTL_SECONDS` | `None` / `86400` | HMAC-SHA256 signing key ($\ge 32$ non-whitespace chars) and TTL ($\ge 60\text{s}$) for stateless `sonderance_session` cookies and ORCID OAuth CSRF `state` tokens. |
| `SONDERANCE_DATABASE_URL` | `sqlite:///./var/sonderance.sqlite` | SQLAlchemy 2.0 connection URL (SQLite 3.45+ or PostgreSQL 16/17). |
| `SONDERANCE_CAS_DIR` | `./var/cas` | Filesystem directory for Content-Addressed Store (`blobs/` and Zstd `parquet/`). |
| `SONDERANCE_ARK_NAAN` / `SONDERANCE_ARK_SHOULDER` | `99999` / `sond` | Name Assigning Authority Number and shoulder prefix (`ark:/<NAAN>/<SHOULDER>/<kind>/<id>`). |
| `SONDERANCE_PUBLIC_BASE_URL` | `https://sonderance.org` | Canonical base URL emitted in FAIR Signposting `Link` headers, RFC 9264 Linksets, Zotero `<meta name="citation_public_url">`, and CSL-JSON/BibTeX/RIS citations. |
| `SONDERANCE_EDITION_TAG` | `2026.12` | Active publication edition tag attached to snapshots and archival exports. |
| `SONDERANCE_ALLOW_SYNTHETIC_RECORDS` | `true` (dev) / `false` (prod) | Permits `SYNTHETIC://` engineering test fixtures in non-production environments; must be `false` in production. |
| `SONDERANCE_REQUIRE_STEWARD_ATTESTATION` | `false` | When `true`, enforces mandatory Ed25519 cryptographic `StewardAttestationEnvelope` signatures across all governance mutations (`submit_contribution`, `submit_contribution_review`, `adjudicate_and_incorporate_contribution`, `revise_assertion_version`). |
| `SONDERANCE_ORCID_CLIENT_ID` / `ORCID_CLIENT_SECRET` / `ORCID_REDIRECT_URI` / `ORCID_API_BASE_URL` | `None` / `None` / `None` / `https://pub.orcid.org/v3.0` | Optional ORCID OAuth 2.0 web login (`/api/v1/auth/orcid/login` & `/callback`) and Public API v3.0 verification settings for [`OrcidOAuthVerifier`](../src/sonderance/community/attestation.py). |
| `SONDERANCE_RATE_LIMIT_ENABLED` / `READ_RPM` / `WRITE_RPM` / `UNDERSTAND_RPM` | `true` / `300` / `60` / `60` | Per-IP 60-second sliding-window rate limiter buckets (exempting `/api/v1/health` and `/api/v1/ready`). |
| `SONDERANCE_TRUSTED_PROXY_HOPS` / `MAX_REQUEST_BODY_BYTES` | `0` / `5242880` | Number of trusted reverse-proxy hops for `X-Forwarded-For` IP extraction (`0` ignores `X-Forwarded-For`, preventing spoofing) and max request payload size (`413 PAYLOAD_TOO_LARGE`). |
| `SONDERANCE_ENABLE_HSTS` / `STRUCTURED_JSON_LOGS` / `METRICS_ENABLED` | `None` (auto) / `None` (auto) / `true` | Auto-enabled in `staging`/`production`: `Strict-Transport-Security`, secret-redacted JSON access logging (`sonderance.access`), and admin-gated Prometheus exposition (`/api/v1/metrics`). |
| `SONDERANCE_LLM_PROVIDER` | `none` | Model adapter selection: `none` (100% deterministic default), `openai_compatible`, or `anthropic` (verified strictly behind [`KernelPlanVerifier`](../src/sonderance/understanding/compiler.py) & `DRAFT_QUARANTINE`). |
| `SONDERANCE_LLM_API_BASE_URL` / `LLM_API_KEY` / `LLM_MODEL_NAME` / `LLM_FALLBACK_TO_DETERMINISTIC` | `https://api.openai.com/v1` / `None` / `gpt-4o-2024-11-20` / `true` | Optional OpenAI-compatible HTTP planner/VLM endpoint configuration and deterministic fallback policy. |
| `SONDERANCE_ANTHROPIC_API_BASE_URL` / `ANTHROPIC_API_KEY` / `ANTHROPIC_MODEL_NAME` | `https://api.anthropic.com/v1` / `None` / `claude-3-5-sonnet-20241022` | Optional Anthropic Messages API planner/VLM endpoint configuration. |
| `SONDERANCE_CORS_ORIGINS` | `["http://localhost:5173", ...]` | Allowed CORS origins for browser clients (`ETag`, `Link`, `Vary`, `X-Request-ID`, `X-RateLimit-*`, and `Retry-After` headers exposed). |
| `SONDERANCE_LOC_MAX_RPM` / `WIKIDATA_MAX_RPM` / `NARA_MAX_RPM` / `COURTLISTENER_MAX_RPM` / `CENSUS_MAX_RPM` / `FBI_CDE_MAX_RPM` | `15` / `30` / `10` / `4` / `20` / `15` | Per-host outbound sliding-window rate limits enforcing [`DATA_SOURCE_AUDIT.md`](./research/DATA_SOURCE_AUDIT.md) Tier-1/Tier-2 quotas. |

### 3.2 Stewardship & Access-Control Request Headers ([`src/sonderance/api/deps.py`](../src/sonderance/api/deps.py))

Endpoints serving historical sources, witness spans, entities, assertions, subgraphs, evidence dossiers, `/ark:/...` persistent citations, and `UnderstandingPlan`s evaluate the **Asymmetric Two-Lattice Polycentric Stewardship Engine** using optional caller headers:
- `X-Steward-Communities`: Comma-separated community slugs for authorized community stewards (e.g., `indigenous-sovereign-council,chinese-american-delta-history`).
- `X-Steward-Roles`: Comma-separated institutional roles (e.g., `STEWARD_ADMIN`, `ETHICS_REVIEWER`, `SCHOLAR_REVIEWER`).
- `X-Acknowledge-Trauma-Gate`: `true` or `false` indicating whether the reader has opted in to viewing distressing/graphic `R2`/`R3` primary testimony or archival imagery (unacknowledged requests to gated witnesses return structured `403 TRAUMA_CONTENT_GATE_REQUIRED`).

### 3.3 Declarative 11-Manifest Batch Corpus, Content-Hashed Parquet Sidecars, Catalog Synthesis & Spatial Crosswalks (`sonderance-ingest`)

Implemented in [`src/sonderance/ingestion/batch_manifests.py`](../src/sonderance/ingestion/batch_manifests.py) and [`src/sonderance/ingestion/spatial_crosswalks.py`](../src/sonderance/ingestion/spatial_crosswalks.py), `sonderance-ingest` validates and executes declarative YAML collection manifests via fast safe YAML parsing (`yaml.CSafeLoader`, falling back to `yaml.SafeLoader`) across SKOS-XL concepts, places, sources, IIIF spans, entities, 5D assertions, relationships, `SpatialCrosswalk`s, `CaseClassificationProfile`s (`case_profiles`), `R3ContemporaryCaseEnvelope`s (`r3_case_envelopes`), and Zstd Parquet `StatisticalDataset`s (`statistical_datasets`) with per-item `BatchIngestionCheckpoint` idempotency, Tier-3 & appellate-only CourtListener guards, juvenile `R3` anti-doxxing checks, and CaMeL prompt-injection quarantine.

For high-volume quantitative panels, `ManifestStatisticalDatasetSpec` supports **content-hashed Zstd Parquet sidecars** (`rows_parquet_file` + `rows_parquet_sha256`, mutually exclusive with inline `rows`) resolved by `resolve_manifest_dataset_rows()`. Every sidecar path is strictly confined inside [`src/sonderance/ingestion/manifests/`](../src/sonderance/ingestion/manifests/)—rejecting absolute paths, backslashes, `..` traversal segments, symlinks resolving outside the manifest root, and even 1-byte SHA-256 tampering before PyArrow loads the frame.

Sonderance ships **11 bundled Public Domain YAML manifests (`1854`–`2026`)** in [`src/sonderance/ingestion/manifests/`](../src/sonderance/ingestion/manifests/) alongside **4 content-hashed Zstd Parquet sidecars** in [`src/sonderance/ingestion/manifests/data/`](../src/sonderance/ingestion/manifests/data/):
1. `exclusion-and-red-summer-press-1871-1921` (`exclusion_and_red_summer_press_1871_1921.yaml`, `1871`–`1923` Exclusion expulsions, Ida B. Wells & Red Summer/Tulsa press)
2. `civil-rights-appellate-and-treaty-landmarks` (`civil_rights_appellate_and_treaty_landmarks.yaml`, `1867`–`1978` Supreme Court/appellate opinions & Indigenous treaty landmarks)
3. `historical-county-and-treaty-crosswalks-1870-2024` (`historical_county_and_treaty_crosswalks_1870_2024.yaml`, 2022 CT 8-county $\to$ 9-planning-region, Wyoming Territory & Fort Bridger treaty crosswalks)
4. `us-state-census-and-dual-modality-panels-2010-2024` (`us_state_census_and_dual_modality_panels_2010_2024.yaml`, `104` state-year Decennial Census PL 94-171 rows + `24` regional SRS-to-NIBRS vs. NCVS rows)
5. `loc-nara-harvested-archival-traces-1870-1965` (`loc_nara_harvested_archival_traces_1870_1965.yaml`, `10` live-harvested LoC IIIF & NARA RG `210`/`75`/`85`/`60` traces + `10` multilingual Wikidata QIDs)
6. `local-labor-municipal-and-archival-trace-cases-1870-1999` (`local_labor_municipal_and_archival_trace_cases_1870_1999.yaml`, `15` multi-scale `S0`–`S3` local, municipal, labor, school & safe-rediscovered archival trace cases)
7. `contemporary-multi-track-and-r3-cases-2001-2026` (`contemporary_multi_track_and_r3_cases_2001_2026.yaml`, `16` contemporary multi-track, diversion, split-jurisdiction & juvenile-redacted `R3` cases & quadripartite envelopes)
8. `us-county-census-and-ny-administrative-panels-2010-2026` (`us_county_census_and_ny_administrative_panels_2010_2026.yaml`, `3` content-hashed Zstd Parquet sidecars in `manifests/data/`: `6,442` county-year Decennial Census rows across all `3,221` U.S. counties for `2010` & `2020`; `957` NY State DCJS 62-county hate-crime rows `2010`–`2024`; `420` zero-PII NYC Open Data NYPD borough-by-bias aggregates `2019`–`2026` deduplicated from `4,575` raw CSV rows to `4,217` unique complaints with Q1–Q3 2026 right-truncation explicitly annotated)
9. `caselaw-appellate-civil-rights-opinions-1854-1996` (`caselaw_appellate_civil_rights_opinions_1854_1996.yaml`, `19` live-harvested verbatim Public Domain judicial opinions from Harvard Law School's Caselaw Access Project `static.case.law` spanning state supreme courts, federal district courts, federal circuits, and SCOTUS)
10. `federal-register-taxonomy-and-civil-rights-notices-1997-2026` (`federal_register_taxonomy_and_civil_rights_notices_1997_2026.yaml`, `10` live-harvested U.S. Federal Register notices `1997`–`2026`, including OMB 1997 & 2024 Directive No. 15 race/ethnicity + MENA revisions, 2016 ICWA rule, 2021/2026 FBI Hate Crime & NIBRS renewals, 2022 Census DHC DAS Tribal Consultation, 2023 NAGPRA Final Rule, and 2024 Proclamation 10870 Carlisle National Monument)
11. `us-multi-region-municipal-bias-panels-2016-2026` (`us_multi_region_municipal_bias_panels_2016_2026.yaml`, referencing `data/us_multi_region_municipal_bias_panels_2016_2026.parquet` [`10.8 KB` Zstd, `179` rows, `2,709` deduplicated zero-PII incidents joined to 2020 Census county denominators] across Montgomery County MD MCPD [`data.montgomerycountymd.gov`, `7bhj-887p`, FIPS `24031`, `MCPD_CRIMINAL_AND_NONCRIMINAL_BIAS_INCIDENTS`, `2016`–`2026`, `2,338` unique incidents], Austin TX APD [`datahub.austintexas.gov`, `t99n-5ib4`, Travis County FIPS `48453`, `APD_CRIMINAL_HATE_CRIMES_ONLY`, `2017`–`2026`, `325` unique incidents], and Bloomington IN BPD [`data.bloomington.in.gov`, `vzyb-ttns`, Monroe County FIPS `18105`, `BPD_CRIMINAL_HATE_CRIMES_ONLY`, `2016`–`2025`, `46` unique incidents], enforcing explicit `reporting_scope_regime` non-comparability and `is_partial_year_right_truncated` 2026 guards)

Seeding the foundational multi-community corpus together with all 11 bundled manifests via `sonderance-api --seed-curated --seed-bundled-manifests` automatically invokes [`materialize_catalog_analytical_runs()`](../src/sonderance/dynamics/catalog_analyses.py) (which also invokes [`materialize_catalog_forecasts()`](../src/sonderance/dynamics/catalog_analyses.py)) and [`materialize_cross_community_hypotheses()`](../src/sonderance/discovery/catalog_hypotheses.py), producing **`137` primary sources**, **`122` entities**, **`129` published 5D assertions**, **`90` stratified `CaseClassificationProfile` records** (balanced across 6 scale strata, lethal vs. non-lethal coverage, and missingness regimes with live 2-/3-channel HRDAG MSE capture-recapture projection), **`17` quadripartite `R3` envelopes**, **`11` versioned Parquet `StatisticalDataset` panels**, **`11` persisted `AnalyticalRun`s** (including national FBI/NCVS, NYC NYPD 5-borough, NYS DCJS 62-county, and Multi-Region Municipal Bias Panels), **`4` `ForecastRegistration`s** (2 foundational + 2 materialized real-world NYC NYPD & NY State DCJS Gate 1 abstentions), **`3` `SpatialCrosswalk`s**, **`2` Salted Merkle `PublicationSnapshot`s**, and **`11` published falsifiable `ConnectionHypothesisRecord` dossiers**. When running `sonderance-ingest --bundled all` standalone, operators can invoke the same idempotent synthesis pipelines via `POST /api/v1/dynamics/materialize-catalog-analyses` and `POST /api/v1/connections/materialize-catalog-hypotheses` (or through the role-gated Steward Operations panel in `StewardGovernancePanels.tsx`).

```bash
# 1. List all 11 bundled verifiable Public Domain YAML manifests and item counts
uv run sonderance-ingest --list-bundled

# 2. Dry-run pre-flight schema, Parquet sidecar SHA-256/path-confinement, offset, GeoJSON ring, partition-of-unity, R3 minor-privacy & CaMeL validation
uv run sonderance-ingest --bundled all --dry-run

# 3. Execute all 11 bundled manifests (or a specific slug / custom YAML manifest file) idempotently with checkpoint resume
uv run sonderance-ingest --bundled all
uv run sonderance-ingest --manifest-file ./path/to/collection_manifest.yaml
```

### 3.4 Live Tier-1 / Tier-2 Open-Data Harvester (`sonderance-harvest`)

Implemented in [`src/sonderance/ingestion/harvester.py`](../src/sonderance/ingestion/harvester.py), `sonderance-harvest` executes governed HTTP harvests across **8 CLI `--source` modes** (`census-state-denominators`, `census-county-denominators` with optional `--state-fips`, `ny-hate-crimes`, `caselaw-cap` with `--case-paths`, `federal-register` with `--document-numbers` or `--query`, `loc`, `nara`, and `wikidata`) plus library-level CourtListener published appellate opinions—enforcing Tier-3 domain blocks, RECAP trial-docket blocks, zero-PII NYPD complaint-ID stripping/deduplication, CaMeL prompt-injection quarantine, cryptographic `# HarvestReceipt[...]` SHA-256 provenance headers, and optional content-hashed Zstd Parquet sidecar generation (`--output-parquet <path>` via `write_parquet_sidecar()`):

```bash
# Inspect all sonderance-harvest CLI flags
uv run sonderance-harvest --help

# Harvest 2010 & 2020 Decennial Census county denominators (all 3,221 counties, or filtered via --state-fips) into a Zstd Parquet sidecar
uv run sonderance-harvest --source census-county-denominators --years 2010,2020 --state-fips 06,36 \
  --output-parquet ./var/ca_ny_county_denominators.parquet

# Harvest live NY State DCJS 62-county and zero-PII NYC NYPD 5-borough hate-crime panels
uv run sonderance-harvest --source ny-hate-crimes --output-json ./var/ny_hate_crimes_receipts.json

# Harvest verbatim Public Domain judicial opinions from Harvard Caselaw Access Project (static.case.law)
uv run sonderance-harvest --source caselaw-cap --case-paths cal/4/cases/0399-01.json,us/383/cases/0787-01.json

# Harvest U.S. Federal Register notices by explicit document numbers or full-text query
uv run sonderance-harvest --source federal-register --document-numbers 97-28653,2024-06469,2026-03091
uv run sonderance-harvest --source federal-register --query "Statistical Policy Directive No. 15" --max-items 5
```

### 3.5 Background `DurableJob` Worker & Recurring Maintenance Scheduler (`sonderance-worker`)

Implemented in [`src/sonderance/worker.py`](../src/sonderance/worker.py) and [`src/sonderance/kernel/jobs.py`](../src/sonderance/kernel/jobs.py), `sonderance-worker` executes asynchronous jobs across **9 built-in handlers** (`seed_curated_corpus`, `analytical_run`, `extract_source_candidates`, `prioritize_research_tasks`, `export_archival_edition`, `ingest_batch_manifest`, `harmonize_spatial_crosswalk`, `materialize_catalog_intelligence`, `run_verified_backup`) with atomic worker leases (`locked_by`, `lease_expires_at`, `max_attempts`), automatic stale-lease crash recovery, cooperative cancellation, and an idempotent multi-replica recurring scheduler (`--enable-scheduler`, backed by `DEFAULT_MAINTENANCE_SCHEDULES` and deterministic time-window `dedup_key` protection):

```bash
# 1. Claim and execute at most one eligible queued or stale-lease job and exit
uv run sonderance-worker --once

# 2. Drain all currently queued jobs (up to --max-jobs, default 100) and exit
uv run sonderance-worker --drain --max-jobs 100

# 3. Run continuously in production with daily maintenance scheduling (graceful SIGINT/SIGTERM shutdown)
uv run sonderance-worker --poll-interval 2.0 --lease-seconds 300 \
  --worker-id worker-prod-1 --enable-scheduler
```

### 3.6 Schema & TypeScript Contract Synchronization (`sonderance-contracts`)

Implemented in [`src/sonderance/api/contract_export.py`](../src/sonderance/api/contract_export.py), `sonderance-contracts` compiles FastAPI OpenAPI 3.1 and Pydantic v2 models into deterministic contract artifacts so Python schemas and [`web/src/generated/contracts.ts`](../web/src/generated/contracts.ts) never drift:

```bash
# Regenerate contracts/openapi.v1.json, contracts/understanding_plan.v1.schema.json,
# and web/src/generated/contracts.ts
uv run sonderance-contracts        # or: make contracts

# CI drift check (exits non-zero if any generated contract file is out of sync)
uv run sonderance-contracts --check # or: make contracts-check
```

---

## 4. Verification, PostgreSQL 16 Parity, Vitest & Playwright E2E

### 4.1 Backend Static Analysis, Unit/Slice Tests & `Sonderance-Eval`

```bash
# Static linting (Ruff) & strict static typing (Mypy)
uv run ruff check src tests migrations
uv run mypy src tests

# Full deterministic test suite (unit + 3 vertical slices + integration parity + adversarial security + eval)
uv run pytest -v

# Include live outbound verification probes against Tier-1 endpoints (LoC, Wikidata, BJS NCVS)
SONDERANCE_RUN_LIVE_ADAPTER_TESTS=1 uv run pytest --cov=sonderance -v

# Run standalone Sonderance-Eval benchmark harness (prints structured JSON metrics)
uv run sonderance-eval
```

### 4.2 PostgreSQL 16/17 Behavioral Parity Testing (`SONDERANCE_TEST_POSTGRES_URL`) & Repeatable Ops Smoke Drill (`make ops-smoke`)

[`tests/integration/test_postgres_sqlite_parity.py`](../tests/integration/test_postgres_sqlite_parity.py) provisions isolated ephemeral schemas (`test_sond_<hex>`) against a live PostgreSQL 16/17 instance to verify 100% behavioral parity with SQLite 3.45+ across:
1. Alembic `0001_initial_kernel` $\leftrightarrow$ `0005_hot_read_indexes` (`34` relational tables) upgrade/downgrade round-trips and the 8 `pg_trgm` + `to_tsvector('english', ...)` GIN indexes (`POSTGRES_SEARCH_INDEX_SPECS`),
2. Concurrent multi-worker `FOR UPDATE SKIP LOCKED` `DurableJob` claiming, lease renewal, `max_attempts` enforcement, and expired-lease crash recovery,
3. Cycle-safe SQL `WITH RECURSIVE` 1–4 hop subgraph traversal (`_query_reachable_subgraph_cte`) and Two-Lattice stewardship parity, and
4. Hybrid lexical + trigram + vector search (`hybrid_search`) with Quad-Temporal EDTF Allen filtering and tombstone exclusion.

```bash
export SONDERANCE_TEST_POSTGRES_URL="postgresql+psycopg://sonderance:sonderance@127.0.0.1:5432/sonderance_test"
uv run pytest tests/integration/test_postgres_sqlite_parity.py -v

# Repeatable end-to-end production operations drill (Alembic upgrade/downgrade/upgrade, full-catalog seed,
# sonderance-worker --once, live enforced /api/v1/ready + /api/v1/metrics + /api/v1/cases/stratification,
# sonderance-backup create/verify/restore, and sonderance-export Pet-Rock verification across SQLite + PostgreSQL 16/17)
SONDERANCE_OPS_POSTGRES_URL="$SONDERANCE_TEST_POSTGRES_URL" make ops-smoke
```

### 4.3 Frontend Unit/Visual-Invariant Tests (Vitest) & Full-Stack E2E (Playwright)

```bash
# Lint, typecheck, and build the React 19 + TypeScript archival reader
make web-lint
make web-typecheck
make web-build

# Run Vitest component & epistemic visual-invariant assertions (e.g., Manski zero-central-line DOM check)
make web-test

# Run full-stack Playwright E2E + @axe-core/playwright WCAG accessibility suite
make e2e

# Execute the complete repository-wide verification pipeline in a single command
make verify
```

---

## 5. Multi-Container & Production HTTPS TLS Deployment (`docker-compose.yml` & `docker-compose.prod.yml`)

[`Dockerfile`](../Dockerfile) defines three hardened targets (`backend` on `python:3.12-slim-bookworm` with `tests/` excluded via `.dockerignore` and `SONDERANCE_ENV=production` / `SONDERANCE_ALLOW_SYNTHETIC_RECORDS=false` / `SONDERANCE_LLM_PROVIDER=none`, `web-build` on `node:22-alpine`, and `web` on `nginx:1.27-alpine`). [`docker-compose.yml`](../docker-compose.yml) orchestrates four services with `/api/v1/ready` deep readiness probes and named persistent volumes (`sonderance_pgdata`, `sonderance_cas`):

- **`postgres` (`postgres:16-alpine`):** Relational ledger (`34` tables).
- **`api`:** Runs `alembic upgrade head && sonderance-api --seed-curated --seed-bundled-manifests` with `SONDERANCE_AUTH_MODE=enforced` (serving all public reads & `POST /api/v1/understand` openly while protecting steward/admin mutations and `/api/v1/metrics`).
- **`worker`:** Runs stateless `sonderance-worker` sharing `sonderance_cas` and PostgreSQL `SKIP LOCKED` job leases.
- **`web`:** Serves the compiled React archival reader and proxies `/api/v1/*`.

For public internet production with automatic Let's Encrypt HTTPS TLS, network isolation (`sonderance_edge` vs. `sonderance_internal`), mandatory secrets (`:?required`), `no-new-privileges:true`, RFC 1918 CIDR protection on `/api/v1/metrics`, immutable `/editions/*` static serving, and recurring daily maintenance scheduling (`--enable-scheduler`), layer [`docker-compose.prod.yml`](../docker-compose.prod.yml) and [`deploy/Caddyfile`](../deploy/Caddyfile) with [`.env.production.example`](../.env.production.example):

```bash
# Local single-host multi-container stack (:8080 web, :8000 api)
docker compose up --build -d

# Production HTTPS TLS stack with Caddy (:80/:443) + hardened RBAC + scheduler
cp .env.production.example .env
# Populate real secrets in .env (POSTGRES_PASSWORD, SONDERANCE_SESSION_SIGNING_SECRET, API tokens, SONDERANCE_DOMAIN)
docker compose -f docker-compose.yml -f docker-compose.prod.yml --env-file .env up --build -d
docker compose -f docker-compose.yml -f docker-compose.prod.yml ps
```

---

## 6. Exporting & Browsing 30-Year "Pet Rock" Archival Editions Offline

To produce a self-contained preservation bundle (`archive.sqlite` via `VACUUM INTO` + Zstd `datasets/*.parquet` + zero-server offline `v19` HTML5 reader `index.html` & `viewer/*` + LOUD `knowledge_graph.jsonld` + `ro-crate-metadata.json` + cryptographic `MANIFEST.sha256`) that excludes all `SYNTHETIC://`, `DRAFT_QUARANTINE`, tombstoned, living-private-person, and sacred/embargoed records:

```bash
uv run sonderance-export --output-dir ./artifacts_out/edition-2026-12 --edition-tag 2026.12
# or: make export
```

- **Cryptographic Self-Verification:** `sonderance-export` automatically runs `verify_archival_edition` ([`src/sonderance/understanding/archival_export.py`](../src/sonderance/understanding/archival_export.py)), checking every SHA-256 digest in `MANIFEST.sha256` and `ro-crate-metadata.json`, SQLite `PRAGMA integrity_check` & `foreign_key_check`, Parquet row/hash parity, zero external CDN URLs, `forbid_central_point_line = true` on all Manski/forecast specs, and zero synthetic/tombstone leakage across exported assertions and `CaseClassificationProfile` rows.
- **Zero-Server Offline `v19` Browsing:** Open `./artifacts_out/edition-2026-12/index.html` directly in any standard browser (`file:///.../artifacts_out/edition-2026-12/index.html`) or host the directory on any static file mirror (USB drive, library kiosk, institutional archive) to search assertions, inspect IIIF `xywh` primary witnesses and Provenance Lineage DAGs, verify SHA-256 citation receipts via WebCrypto `SubtleCrypto`, toggle Daylight Porcelain (`#F3F1EC`) / Deep Obsidian (`#0A0E12`), and explore honest offline `v19` renderers (`r3-quadripartite-firewall`, `manski-bounds`, `honest-did`, `dual-modality-gap`, `albers-spatial-map`, `mse-capture-recapture`, and the **Corpus Stratification & Selection-Bias Audit** `corpus-stratification`) with zero running backend daemons.

---

## 7. Cryptographically Verified Backup, Restore & Production Troubleshooting

> [!IMPORTANT]
> Ensure `SONDERANCE_ENV=production`, `SONDERANCE_AUTH_MODE=enforced`, `SONDERANCE_REQUIRE_STEWARD_ATTESTATION=true`, institutional ARK NAAN registration, and TLS domain routing are configured prior to public deployment.

1. **Production Environment Guards:**
   - `Settings.enforce_production_safety_invariants()` hard-blocks `SONDERANCE_ENV=production` when `SONDERANCE_ALLOW_SYNTHETIC_RECORDS=true` or `SONDERANCE_AUTH_MODE=open_local`, and requires `SONDERANCE_SESSION_SIGNING_SECRET` $\ge 32$ non-whitespace characters whenever set.
   - Monitor `/api/v1/ready` (verifies DB `SELECT 1` + `alembic_version` + atomic CAS write probe) and scrape `/api/v1/metrics` internally with an `ADMIN` Bearer token from RFC 1918 monitoring networks only.
2. **Cryptographically Verified Backup & Restore (`sonderance-backup` / [`src/sonderance/ops/backup.py`](../src/sonderance/ops/backup.py)):**
   - Creates crash-consistent SQLite online WAL backups (`sqlite3.Connection.backup`) or PostgreSQL `pg_dump --format=custom` (with portable gzipped JSONL fallback) paired with deterministic `cas_blobs.tar.gz` and an RFC 8785 self-verifying `backup_manifest.json` (`sonderance.backup.v1`), rejecting tar-slip traversal, symlinks, and single-byte bit-rot prior to atomic restore. On mixed client/server hosts (such as PostgreSQL 17 client binaries restoring onto PostgreSQL 16 servers), `src/sonderance/ops/backup.py` prefers server-major-matched binaries under `/usr/lib/postgresql/<major>/bin/` and automatically falls back to filtered SQL replay stripping PG17-only `SET transaction_timeout` directives:
   ```bash
   # Create and immediately verify a crash-consistent database + CAS backup bundle
   uv run sonderance-backup create --output-dir ./artifacts_out/backup-2026-12 --edition-tag 2026.12

   # Independently audit a backup bundle (exits non-zero on any digest, manifest, or tar-safety violation)
   uv run sonderance-backup verify --backup-dir ./artifacts_out/backup-2026-12

   # Verify-first atomic restore to target SQLite + CAS paths (for PostgreSQL pg_dump bundles, use restore_verified_postgresql_backup or pg_restore)
   uv run sonderance-backup restore --backup-dir ./artifacts_out/backup-2026-12 \
     --target-sqlite ./var/restored.sqlite --target-cas ./var/restored_cas
   ```
   - Periodically publish verified `sonderance-export` Archival Editions to independent institutional repositories (e.g., Zenodo, Internet Archive) in accordance with **POSI v2.0 Insurance** principles.
3. **Structured Error Reference:**
   - **`401 AUTHENTICATION_REQUIRED` / `403 INSUFFICIENT_ROLE` / `403 READ_ONLY_MODE`:** Enforced by [`ProductionSecurityMiddleware`](../src/sonderance/api/security.py) when calling `STEWARD`/`ADMIN` routes or `/api/v1/metrics` without valid credentials, with insufficient role, or while `SONDERANCE_AUTH_MODE=read_only`.
   - **`413 PAYLOAD_TOO_LARGE` / `429 RATE_LIMIT_EXCEEDED`:** Request body exceeded `SONDERANCE_MAX_REQUEST_BODY_BYTES` or client IP exceeded its sliding-window RPM bucket (`Retry-After` and `X-RateLimit-*` emitted).
   - **`403 TRAUMA_CONTENT_GATE_REQUIRED`:** Caller requested an `R2`/`R3` distressing witness dossier or span with `X-Acknowledge-Trauma-Gate: false`. Present an explicit opt-in content gate before re-requesting with `X-Acknowledge-Trauma-Gate: true`.
   - **`403 SYNTHETIC_ISOLATION_VIOLATION`:** Attempted to ingest or serialize a `SYNTHETIC://` URI or synthetic UUIDv8 (`00000000-5359-8...`) while `SONDERANCE_ALLOW_SYNTHETIC_RECORDS=false`.
   - **`403 RESTRICTED_TIER3_SOURCE_DENIED`:** Attempted automated ingestion from a privacy- or copyright-restricted Tier-3 community domain (`stopaapihate.org`, `eji.org`, `ddr.densho.org`, `mappingviolence.com`, `monroeworktoday.org`, `crrjarchive.org`) or a non-precedential CourtListener RECAP trial-docket filing containing unredacted living-witness PII.
   - **`422 R3_CONTEMPORARY_CASE_FIREWALL_VIOLATION`:** Rejected an `R3` contemporary case envelope with `private_living_persons_redacted=false`, a charging entry asserting `adjudicated_guilt` / `bias_motive_established_in_law`, or a minor-respondent (`is_minor_respondent` / `juvenile_proceeding`) track containing `full_legal_name` or `suspect_name`.
   - **`422 DENOMINATOR_MISMATCH_VIOLATION`:** `audit_denominator_consistency` rejected a longitudinal/spatial panel mixing unbridged Connecticut 2022 county vs. planning-region FIPS (`09001`–`09015` vs. `09110`–`09190`), mutually exclusive county renames, or unharmonized Census racial-taxonomy denominators under `strict_denominator_guard=True`.
   - **`422 PROHIBITED_ESTIMAND` / `ECOLOGICAL_FALLACY_VIOLATION`:** The static AST analyzer rejected an analytical specification targeting individual dangerousness, predictive policing, sub-municipal LISA neighborhood targeting, or individual motive attribution from aggregate spatial rates.
