# Sonderance

**Public-Interest Computational Historical Intelligence & Societal Dynamics Infrastructure**

> *Sonder* — the realization that every stranger has a life as complex and meaningful as one's own.  
> *Remembrance* — the responsibility to preserve those lives, experiences, histories, and consequences beyond the limits of public attention and individual lifetimes.

Sonderance is an open-source, multi-decade public knowledge institution, computational social science platform, and interactive archival monograph reader for preserving, reconstructing, connecting, quantifying, challenging, and transmitting historical and contemporary evidence on racial injustice, collective violence, institutional change, and human resilience.

Explore **[`docs/INDEX.md`](./docs/INDEX.md)** for the complete technical, methodological, and governance documentation map, or **[`docs/FOUNDATION.md`](./docs/FOUNDATION.md)** for the mission, ethical invariants, and POSI v2.0 institutional charter.

---

## Core Architectural Guarantees

1. **Zero-LLM Read-Path Permanence & Contract-Gated Ring 2 Providers:** Every published assertion, archival witness span, multi-factor case profile, statistical dataset, econometric run, pre-registered forecast, and `UnderstandingPlan` v1 view compiles, verifies, and resolves deterministically with `SONDERANCE_LLM_PROVIDER=none`—backed by 4-tier Unicode/multilingual `EntityAlias` + token-overlap anchor selection (`_select_anchor_entity`), estimator/geography `AnalyticalRun` routing (`_select_analytical_run`), query-aware `ForecastRegistration` routing (`_select_forecast_registration`), and automatic cross-modal case briefings uniting chronology, `R3ContemporaryCaseEnvelope` quadripartite legal firewalls, `CaseClassificationProfile` completeness, verified relational constellations & linked hypotheses, regional econometric bounds (e.g., NYC NYPD vs. NY DCJS Manski bounds), and regional `GATE_1` forecast abstentions (verified across all `89/89` profiles and `17/17` `R3` envelopes). When optional external OpenAI-compatible or Anthropic model providers are enabled, `VerifiedHttpUnderstandingPlanner` enforces CaMeL query scanning, zero-PII catalog grounding, and `KernelPlanVerifier` validation (failing closed or falling back deterministically), while multimodal VLM extractors remain locked inside `DRAFT_QUARANTINE` / `UNVERIFIED_MACHINE_CANDIDATE`.
2. **Six Orthogonal Primitives, 34-Table Relational Ledger & Universal Lineage DAG:** Separates `SourceArtifact`/`EvidenceSpan`, `Entity`/`PersonaCluster`/`Place`, versioned `Assertion`s & `CaseClassificationProfile`s (`cp` ARK shoulder across **18 ARK-bearing tables** and `0001`..`0004` Alembic migrations), `StatisticalDataset`s & mass-conserving `SpatialCrosswalk`s (Zstandard Apache Parquet), `AnalyticalRun`s, and `SynthesisArtifact`s, propagating `STALE_DEPENDENCY` and `INVALIDATED_RETRACTED` transactionally when upstream evidence is revised or tombstoned.
3. **5D Epistemic Vector, Multi-Factor Case Taxonomy, Heterogeneous Completeness Algebra & Live Harvester (`sonderance-harvest` / `sonderance-ingest`):** Replaces naive scalar confidence floats (`0.85`) with Polarity (anti-Seshat `NA != 0`), Evidentiary Status, Legal Determination Scope, Genealogical Source Independence (wire-reprint deduplication), and isolated Extraction Calibration across ISO 8601-2:2019 EDTF fuzzy bounds, Generalized Allen's Interval Algebra, IIIF 3.0 `xywh` ALTO-XML/hOCR alignment, and a **9-factor `CaseFeatureVector` + 12-slot Heterogeneous Completeness Algebra** (`observed_dimension_ratio` `0.458`–`1.000` & Shannon uncertainty $H_{\text{record}}$) that preserves sparse `S0`/`S1` archival traces alongside national landmarks without penalizing `REDACTED_BY_LAW_OR_ETHICS` juvenile/living-person redaction. Ships **11 bundled Public Domain YAML manifests (`1854`–`2026`)** parsed via `yaml.CSafeLoader` with **4 path-confined, content-hashed Zstd Parquet sidecar datasets** (`rows_parquet_file` + `rows_parquet_sha256`, adding the multi-region MD/TX/IN municipal bias panel with strict `reporting_scope_regime` and `is_partial_year_right_truncated` guards)—seeding `134` primary sources, `196` verbatim IIIF spans, `121` entities, `89` places, `126` published 5D assertions, `89` `CaseClassificationProfile` records, `17` quadripartite `R3` envelopes, **`9` versioned Parquet `StatisticalDataset` panels (`8,399` rows)**, **`9` persisted `AnalyticalRun`s** (including 5 materialized real-world catalog runs), **`4` `ForecastRegistration`s** (including 2 materialized real-world NYC NYPD & NY State DCJS Gate 1 abstentions with Manski fallback bounds), and **`10` published falsifiable `ConnectionHypothesisRecord` dossiers** (including 7 materialized cross-community structural hypotheses)—alongside an expanded open-data harvester (`sonderance-harvest`) emitting cryptographic `HarvestReceipt` SHA-256 provenance headers and `--output-parquet` sidecars.
4. **Abstention-First Societal Dynamics, Real-World Catalog Synthesis & Spatial Diagnostics Engine:** Implements `CorpusStratificationSummary` (Shannon evenness $J = H / \ln K$, $\text{HHI}$, `headline_bias_warning`; verified catalog $J_{\text{scale}} = 0.987$, $J_{\text{salience}} = 0.934$, `s3_landmark_share` $= 37.1\%$, `non_lethal_case_share` $= 68.5\%$) and 6-bit `capture_signature` projection (`extract_mse_capture_matrix`) into HRDAG Multiple Systems Estimation (MSE), Charles Manski Nonparametric Partial-Identification Bounds (`WC`, `MTR`, `MTS`, `MIV`), Clayton-Kaldor Empirical Bayes small-area shrinkage, Cliff-Ord Global Moran's $I$ and Benjamini-Hochberg FDR-controlled Anselin LISA spatial residual diagnostics (scoped strictly to county/state ecological aggregates), automatic Census boundary & racial-taxonomy Denominator-Mismatch Guards (`DenominatorMismatchError`) paired with 52-jurisdiction state (`104` rows) & all-`3,221`-county (`6,442` rows) Decennial Census denominators, NY State DCJS 62-county (`957` rows), zero-PII NYC NYPD 5-borough (`420` rows), & multi-region MD/TX/IN municipal/county (`179` rows / `2,709` deduplicated incidents with `reporting_scope_regime` guards) administrative panels, `SpatialCrosswalk` harmonization, exact Poisson-deviance PELT + 4-Gate Measurement Break Attribution (with 2018–2023 regional SRS-to-NIBRS vs. BJS NCVS dual-modality panels), Hawkes Ozaki $O(N)$ contagion, Callaway-Sant'Anna Doubly-Robust Staggered DiD, Synthetic DiD, Rambachan & Roth (2023) *HonestDiD* ($\Delta^{\text{RM}}(\bar{M})$ and $\Delta^{\text{SD}}(M)$ bounds with breakdown $\bar{M}^*$), Cinelli-Hazlett $\text{RV}_{q,\alpha}$ / $E$-values / Rosenbaum $\Gamma$, and a 5-Stage `ForecastEligibilityGate` where unidentifiable series deterministically abstain and return Manski bounds. Ships idempotent catalog synthesis (`POST /api/v1/dynamics/materialize-catalog-analyses` for **5 real-world econometric/spatial `AnalyticalRun`s** + **2 real-world NYC NYPD & NY State DCJS Gate 1 `ForecastRegistration` abstentions** over live Parquet data, plus `POST /api/v1/connections/materialize-catalog-hypotheses` for **7 multi-community falsifiable `ConnectionHypothesisRecord` dossiers** with $\ge 4$ divergences and live-DB negative-control audits—both auto-invoked by `sonderance-api --seed-bundled-manifests`).
5. **Polycentric Two-Lattice Stewardship, Juvenile Anti-Doxxing `R3` Firewall & 18-Table FAIR Signposting ARK Resolution:** Enforces CARE Principles, Local Contexts `TK`/`BC` cultural protocols, a `PUBLIC_HISTORICAL_ACCOUNTABILITY_FLOOR` for public statutes/treaties/judicial opinions, 4-compartment `R3ContemporaryCaseEnvelope` defamation & minor-respondent anti-doxxing firewalls (`ManifestR3CaseEnvelopeSpec`), opt-in `R2`/`R3` trauma content gates, ISO/IEC 7064 ORCID verification, Ed25519 cryptographic `StewardAttestationEnvelope`s over an immutable SHA-256 hash-chained `GovernanceAuditEvent` ledger, Salted Envelope RFC 6962 Merkle Snapshots, and content-negotiated `/ark:/...` persistent resolution across all 18 ARK-bearing tables (RFC 8574 / RFC 9264 FAIR Signposting, Zotero Highwire `<meta name="citation_*">` + NISO Z39.88 COinS folios, CSL-JSON, BibTeX, RIS, JSON-LD, and `410 Gone` COAR Tombstones).
6. **Contract-Synchronized Editorial Monograph Reader & Workbench (`web/`):** Pairs the dual-target relational backend (SQLite 3.45+ WAL & PostgreSQL 16/17 `to_tsvector` + `pg_trgm` + `WITH RECURSIVE` parity) and stateless `sonderance-worker` queue with a React 19 + TypeScript + Vite archival monograph interface synchronized via `sonderance-contracts` (`contracts/openapi.v1.json`, `contracts/understanding_plan.v1.schema.json`, `web/src/generated/contracts.ts`)—enforcing zero-central-line Manski bounds, Kay (2016) quantile dotplots, 4-tier progressive disclosure (`summary` $\to$ `raw_evidence`), split-screen IIIF witness inspection, and 19-type collective review quorums.
7. **30-Year "Pet Rock" Archival Portability with Zero-Server Static Reader:** Exports self-contained editions (`archive.sqlite` [34 tables] + Zstd `datasets/*.parquet` + zero-CDN offline HTML5 reader `index.html` & `viewer/*` + LOUD `knowledge_graph.jsonld` + `ro-crate-metadata.json` + cryptographic `MANIFEST.sha256`) readable and interactively browsable offline decades from now via `file://` with zero running cloud services.
8. **Production Hardening, Fail-Closed RBAC, Observability & Cryptographically Verified Backups:** Enforces fail-closed route RBAC (`PUBLIC_READER` < `STEWARD` < `ADMIN` across `enforced`, `read_only`, and dev-only `open_local` modes; `open_local` hard-banned when `SONDERANCE_ENV=production`), stateless HMAC-SHA256 sessions & ORCID Web OAuth (`/api/v1/auth/orcid/login`, `/api/v1/auth/orcid/callback`, `/api/v1/auth/me`, `/api/v1/auth/logout`), sliding-window per-IP rate limiting with `trusted_proxy_hops` anti-spoofing, request body caps (`413`), hardened security headers (`CSP`, `HSTS`, `X-Frame-Options`, `nosniff`), `X-Request-ID` secret-redacted JSON access logs, deep DB+CAS readiness (`/api/v1/ready`), admin-gated Prometheus exposition (`/api/v1/metrics`), automatic HTTPS TLS deployment ([`deploy/Caddyfile`](./deploy/Caddyfile) + [`docker-compose.prod.yml`](./docker-compose.prod.yml)), recurring multi-replica worker maintenance (`sonderance-worker --enable-scheduler`), and cryptographically self-verifying database + CAS backup/restore (`sonderance-backup`).

---

## Quickstart

Requires **Python 3.12+**, **[`uv`](https://docs.astral.sh/uv/)**, and **Node.js 22+** (zero external database or cache daemons needed for local full-stack development and testing).

### 1. Zero-Daemon Full-Stack Local Development (SQLite WAL + FastAPI + Vite Reader)

```bash
# Install Python & frontend dependencies
make install

# Run Alembic schema migrations, seed the multi-community Public Domain corpus,
# and launch FastAPI (:8000) + the React 19 archival monograph reader (:5173)
make dev
```

### 2. Verification, Contract Sync, Scientific Benchmarks & Playwright E2E

```bash
# Verify OpenAPI 3.1, UnderstandingPlan v1 JSON Schema & TypeScript SDK parity
uv run sonderance-contracts --check

# Execute Python lint, static typing, unit/integration/security tests & Sonderance-Eval
uv run ruff check src tests migrations
uv run mypy src tests
uv run pytest -v
uv run sonderance-eval

# Execute frontend lint, TypeScript build check, Vitest visual-invariant tests & Playwright E2E
cd web && npm run lint && npm run typecheck && npx vitest run && npx playwright test

# Or run the entire full-stack verification gate in one command:
make verify
```

### 3. Live Open-Data Harvesting, 11-Manifest Corpus Ingestion, Worker, Verified Backups, TLS Production & 30-Year Export

```bash
# Inspect and execute all 11 bundled Public Domain archival, judicial, Federal Register, 4 Parquet sidecar & R3 manifests (1854-2026)
uv run sonderance-ingest --list-bundled
uv run sonderance-ingest --bundled all

# Harvest live Public Domain open-data records with SHA-256 HarvestReceipt provenance and optional Zstd Parquet sidecars
uv run sonderance-harvest --help
uv run sonderance-harvest --source census-county-denominators --state-fips 36 --output-parquet ./var/ny_county_denominators.parquet
uv run sonderance-harvest --source caselaw-cap --case-paths us/383/cases/0787-01.json
uv run sonderance-harvest --source federal-register --document-numbers 2024-06469

# Launch FastAPI seeded with the foundational corpus, all 11 bundled YAML manifests (+ 4 Zstd Parquet sidecars),
# 5 materialized real-world econometric/spatial AnalyticalRuns, 2 real-world NYC/NY Gate 1 ForecastRegistrations,
# and 7 materialized cross-community hypotheses
# (134 sources, 196 IIIF spans, 121 entities, 89 places, 126 assertions, 89 case profiles, 17 R3 envelopes,
#  9 Parquet panels / 8,399 rows, 9 AnalyticalRuns, 4 ForecastRegistrations, 10 ConnectionHypothesisRecord dossiers)
uv run sonderance-api --seed-curated --seed-bundled-manifests --host 127.0.0.1 --port 8000

# Drain queued DurableJob tasks (or run continuously with --enable-scheduler for recurring daily catalog/backup jobs)
uv run sonderance-worker --drain
uv run sonderance-worker --poll-interval 2.0 --enable-scheduler

# Create, verify, or atomically restore a crash-consistent database + CAS backup bundle
uv run sonderance-backup create --output-dir ./artifacts_out/backup-latest
uv run sonderance-backup verify --backup-dir ./artifacts_out/backup-latest

# Launch local PostgreSQL 16 + FastAPI + worker + web (:8080), or production HTTPS TLS overlay with Caddy (:80/:443)
docker compose up --build
cp .env.production.example .env && docker compose -f docker-compose.yml -f docker-compose.prod.yml --env-file .env up --build -d

# Export & cryptographically verify a 30-Year "Pet Rock" Archival Edition
# (includes zero-server offline HTML5 reader at ./artifacts_out/edition-2026-12/index.html)
uv run sonderance-export --output-dir ./artifacts_out/edition-2026-12 --edition-tag 2026.12
```

---

## Documentation Map

- **[`docs/INDEX.md`](./docs/INDEX.md)** — Master documentation catalog and capability maturity matrix.
- **[`docs/FOUNDATION.md`](./docs/FOUNDATION.md)** — Mission, non-goals, 16 ethical/architectural invariants, and POSI v2.0 30-year institutional charter.
- **[`docs/research/RESEARCH_SYNTHESIS.md`](./docs/research/RESEARCH_SYNTHESIS.md)** — Historiography, 30-platform competitive matrix, tracker longevity forensics, and AI frontier evaluation.
- **[`docs/research/SCIENTIFIC_METHODS.md`](./docs/research/SCIENTIFIC_METHODS.md)** — Mathematical formulations, identification assumptions, *HonestDiD*, Moran's $I$ / LISA, denominator guards, and failure boundaries.
- **[`docs/research/DATA_SOURCE_AUDIT.md`](./docs/research/DATA_SOURCE_AUDIT.md)** — Live-verified 23-source data ecosystem, `sonderance-harvest` CLI & `HarvestReceipt` SHA-256 provenance, 11-manifest multi-scale corpus (`1854`–`2026`) with 4 content-hashed Zstd Parquet sidecars (incl. multi-region MD/TX/IN municipal panels & `reporting_scope_regime` guards), and `SYNTHETIC://` anti-contamination rules.
- **[`docs/architecture/`](./docs/architecture/)** — [`SYSTEM_ARCHITECTURE.md`](./docs/architecture/SYSTEM_ARCHITECTURE.md), [`KNOWLEDGE_MODEL.md`](./docs/architecture/KNOWLEDGE_MODEL.md), [`SOCIETAL_DYNAMICS.md`](./docs/architecture/SOCIETAL_DYNAMICS.md), [`COLLECTIVE_INTELLIGENCE.md`](./docs/architecture/COLLECTIVE_INTELLIGENCE.md), [`PUBLIC_INTERACTION_CONTRACTS.md`](./docs/architecture/PUBLIC_INTERACTION_CONTRACTS.md), and [`FRONTEND_INTEGRATION.md`](./docs/architecture/FRONTEND_INTEGRATION.md).
- **[`docs/governance/INTEGRITY_AND_SAFETY.md`](./docs/governance/INTEGRITY_AND_SAFETY.md)** — Threat model (`STRIDE + Epistemic`), `R3` contemporary case defamation & juvenile anti-doxxing firewall, privacy, and tombstoning.
- **[`docs/evaluation/EVALUATION_FRAMEWORK.md`](./docs/evaluation/EVALUATION_FRAMEWORK.md)** — Benchmarks, baselines, measured `Sonderance-Eval` results (incl. 11-manifest Parquet sidecars, 5 materialized real-world econometric/spatial `AnalyticalRun`s, 6 cross-community falsifiable hypotheses, Ring 1 retrieval/`R3` grounding, & corpus stratification gates), Vitest visual-invariant checks, and Playwright E2E / WCAG gates.
- **[`docs/adr/`](./docs/adr/)** — Architecture Decision Records `ADR-001` through `ADR-008`.
- **[`docs/DEVELOPMENT.md`](./docs/DEVELOPMENT.md)** — Full-stack workflow (`make dev`), `sonderance-harvest`, `sonderance-ingest`, catalog synthesis & hypothesis materialization, `sonderance-worker`, `sonderance-contracts`, PostgreSQL 16 parity, Docker Compose, and offline archival editions.
- **[`CONTRIBUTING.md`](./CONTRIBUTING.md)** & **[`SECURITY.md`](./SECURITY.md)** — Contribution standards and responsible disclosure policy.

---

## License

Software infrastructure licensed under **[Apache-2.0](./LICENSE)**, aligned with the **Principles of Open Scholarly Infrastructure (POSI v2.0)**; primary archival holdings and community-stewarded records retain their respective source rights (`RightsStatements.org` / Creative Commons) and `Local Contexts` Traditional Knowledge (`TK`) / Biocultural (`BC`) cultural protocols.
