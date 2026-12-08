# SONDERANCE — Public REST API, `UnderstandingPlan` v1 & 30-Year Archival Contracts

**Status:** Canonical Public Interaction & Preservation Contract Specification (Edition `2026.12`)  
**Scope:** REST API v1 Surface ([`src/sonderance/api/app.py`](../../src/sonderance/api/app.py)), Deterministic Schema & TypeScript Contract Exporter (`sonderance-contracts`), Caching/Pagination/Async Job Lease Semantics, Zero-Hallucination `UnderstandingPlan` v1 Grammar (`sonderance.understanding`), 4-Tier Progressive Disclosure, `KernelPlanVerifier` Zero-Trust Verification Pipeline, and 30-Year "Pet Rock" Archival Editions with Bundled Zero-Server Static HTML5 Reader.

---

## 1. Contract Philosophy: Zero-Hallucination Grammar of Understanding

Allowing an LLM to generate raw chart-rendering code (React/D3/HTML) or inline JSON numeric arrays introduces two fatal flaws for a historical and econometric research platform: **(1) silent numerical and historical fabrication**, and **(2) brittle coupling to ephemeral frontend frameworks**.

Implemented in [`src/sonderance/understanding/contracts.py`](../../src/sonderance/understanding/contracts.py) and [`src/sonderance/understanding/compiler.py`](../../src/sonderance/understanding/compiler.py), Sonderance's public interaction layer enforces **four non-negotiable architectural invariants**:

1. **Zero Inline Data Arrays (`DataBindingRef` Only):** `UnderstandingPlan` contains *no field* capable of holding inline chart series or regression arrays. Visual blocks reference verified Kernel UUIDs (`StatisticalDataset`, `AnalyticalRun`, `ForecastRegistration`, or entity/assertion queries) pinned by 64-char `expected_content_sha256` digests. Backend resolvers materialize checksummed `ResolvedDataSlice` payloads directly from DuckDB/Parquet and SQL.
2. **Zero Ungrounded Factual Prose (`AnchoredTextRun` + `{{metric:...}}` Only):** Every narrative segment must cite $\ge 1$ verified `assertion_ids`, `evidence_span_ids`, or `MetricTokenPointer`s. Quantitative figures in prose use strict `{{metric:<token_key>}}` placeholders interpolated server-side from immutable Kernel runs.
3. **Honest Uncertainty Ontology (`UncertaintySemantics`):** Explicitly separates frequentist `sampling_confidence_interval`, `bayesian_credible_distribution`, `historical_temporal_imprecision`, and nonparametric `partial_identification_manski_bounds`—enforcing `forbid_central_point_line = True` and disallowing a central `y` channel on `manski_bounds_bracket` blocks so structural partial-identification ignorance is never rendered as a smooth Gaussian fan or midpoint trend.
4. **Total Aesthetic & UI Framework Agnosticism:** Emits semantic layout intents, mark intents, channel encodings, and declarative cross-view interactions with **zero CSS classes, hex colors, pixel dimensions, font names, or DOM/framework assumptions**.

---

## 2. Public REST API v1 Contract Overview (`sonderance.api`)

All HTTP endpoints are versioned under `/api/v1` (`Maturity: Implemented and tested` in [`src/sonderance/api/app.py`](../../src/sonderance/api/app.py)), operating deterministically with `SONDERANCE_LLM_PROVIDER=none`.

### 2.1 Canonical Endpoint Map

| Resource Group | Method & Path | Purpose & Governing Kernel/Ring-1 Contract | Caching & Sync/Async Mode |
| :--- | :--- | :--- | :--- |
| **Health, Readiness, Metrics & Auth** | `GET /api/v1/health`, `GET /api/v1/ready`, `GET /api/v1/metrics`, `GET /api/v1/edition/summary`, `GET /api/v1/auth/me`, `GET /api/v1/auth/orcid/login`, `GET /api/v1/auth/orcid/callback`, `POST /api/v1/auth/logout` | Liveness, active `auth_mode`, deep DB + `alembic_version` + atomic CAS readiness (`200`/`503`), `ADMIN`-gated Prometheus 0.0.4 metrics exposition, live corpus inventory, principal introspection, and ORCID OAuth 2.0 stateless HMAC-SHA256 session login/logout (`HttpOnly; SameSite=Lax; Secure`). | `no-store` (Sync) |
| **Sources, Tombstones & Batch Manifests** | `GET /api/v1/sources`, `POST /api/v1/sources`, `POST /api/v1/sources/seed-curated`, `GET /api/v1/sources/{source_id}`, `POST /api/v1/sources/{source_id}/extract`, `POST /api/v1/sources/{source_id}/extract-multimodal`, `POST /api/v1/sources/{source_id}/tombstone`, `GET /api/v1/ingestion/manifests`, `POST /api/v1/ingestion/manifests/execute` | Register or query `SourceArtifact`s, list all **11 bundled Public Domain YAML manifests (+ 4 content-hashed Zstd Parquet sidecars)**, execute a single slug, **`bundled_manifest: "all"`**, or an inline declarative manifest (`BatchIngestionCheckpoint` idempotent resume across SKOS concepts, places, sources, entities, assertions, relationships, crosswalks, `case_profiles`, `r3_case_envelopes`, and `statistical_datasets`), crypto-shred redacted sources (`execute_source_tombstone`), or run CaMeL-quarantined candidate extraction (`DRAFT_QUARANTINE`). | Sync (`200`/`201`) or async via `/api/v1/jobs` |
| **Witness Spans & ARK Evidence Drawer** | `GET /api/v1/spans/{span_id}`, `GET /api/v1/evidence/by-ark?ark=...` | Resolve any ARK (span, assertion, revision, source, entity, `cp` case profile, dataset, crosswalk, run, forecast, or tombstone) into a unified `EvidenceDossierResponse` with IIIF 3.0 `xywh`, 5D epistemic vector, provenance chain roots, and multi-format citation receipts. | Two-Lattice & `403 TRAUMA_CONTENT_GATE_REQUIRED` enforced |
| **Entities, Gazetteer & SKOS Vocabulary** | `GET /api/v1/entities`, `POST /api/v1/entities`, `GET /api/v1/entities/{entity_id}`, `POST /api/v1/entities/resolve`, `GET /api/v1/places`, `GET /api/v1/vocabulary` | Retrieve or create `Entity` records, run Fellegi-Sunter `PersonaCluster` linkage (honoring `CANNOT_LINK`), inspect 9-tier `Place` geometries, and browse SKOS-XL reparative terminology concepts. | Paginated (Sync) |
| **Case Taxonomy, Completeness & Corpus Stratification** | `GET /api/v1/cases/profiles`, `GET /api/v1/cases/profiles/{entity_id}`, `POST /api/v1/cases/profiles`, `GET /api/v1/cases/stratification` | Query or idempotently upsert 9-factor `CaseClassificationProfile` (`cp` ARK) vectors & 12-slot heterogeneous completeness metrics (`observed_dimension_ratio`, `record_uncertainty_entropy_bits`, 6-bit `capture_signature`), and compute live `CorpusStratificationSummary` Shannon evenness $J$, $\text{HHI}$, `headline_bias_warning`, and `mse_dark_figure_projection`. | Paginated / Sync (`200`/`201`) |
| **Assertions, Revisions & Tombstones** | `GET /api/v1/assertions`, `GET /api/v1/assertions/{assertion_id}`, `GET /api/v1/assertions/{assertion_id}/versions/{version_number}`, `POST /api/v1/assertions/{assertion_id}/publish`, `POST /api/v1/assertions/{assertion_id}/revise`, `POST /api/v1/assertions/{assertion_id}/tombstone` | Retrieve published `Assertion`s and immutable version history (`AssertionRevision`), promote reviewed claims, mint new revisions (optionally signed via Ed25519 `StewardAttestationEnvelope`, triggering `STALE_DEPENDENCY` propagation), or execute crypto-shredded COAR tombstones. | `ETag: "<canonical_sha256>"` |
| **Search, Subgraphs & Connections** | `GET /api/v1/search`, `GET /api/v1/graph/subgraph/{entity_id}`, `GET /api/v1/connections`, `POST /api/v1/connections/discover`, `POST /api/v1/connections/publish`, `POST /api/v1/connections/materialize-catalog-hypotheses` | Hybrid lexical (`FTS5` / PostgreSQL `ts_rank_cd` + `pg_trgm`) + vector search with EDTF Allen filters; cycle-safe 1–4 hop `WITH RECURSIVE` subgraph traversal; falsifiable `ConnectionHypothesisRecord` dossiers ($\ge 3$ divergences + negative controls); idempotent materialization of **6 cross-community structural hypotheses** ($\ge 4$ divergences + live-DB negative-control audits, yielding `9` published dossiers with the 3 foundational hypotheses). | Sync (`<1–15 ms` / `200`) |
| **Research Task Prioritization** | `GET /api/v1/research-tasks`, `POST /api/v1/research-tasks/prioritize` | Retrieve or recompute `EPIG` + Burt structural-hole prioritized `ResearchTask`s matched to contributor expertise tags. | Ordered by `priority_score DESC` |
| **Datasets, Spatial Crosswalks & Econometric Runs** | `GET /api/v1/dynamics/datasets`, `POST /api/v1/dynamics/datasets`, `GET /api/v1/dynamics/datasets/{dataset_id}`, `GET /api/v1/dynamics/crosswalks`, `POST /api/v1/dynamics/crosswalks`, `POST /api/v1/dynamics/crosswalks/{crosswalk_id}/harmonize`, `GET /api/v1/dynamics/runs`, `POST /api/v1/dynamics/runs`, `POST /api/v1/dynamics/materialize-catalog-analyses`, `GET /api/v1/dynamics/runs/{run_id}` | Register denominator-audited Zstd Parquet `StatisticalDataset`s, register or harmonize partition-of-unity & treaty-overlap `SpatialCrosswalk`s (preserving extensive mass conservation), execute zero-`exec()` `AnalyticalSpec` ASTs, or idempotently materialize all **5 lineage-linked real-world catalog `AnalyticalRun`s** (`9` total runs with the 4 foundational runs). | Sync `<1.5s` or `202 Accepted` (`DurableJob`) |
| **Forecasts & Abstentions** | `GET /api/v1/dynamics/forecasts`, `POST /api/v1/dynamics/forecasts`, `GET /api/v1/dynamics/forecasts/{forecast_id}`, `POST /api/v1/dynamics/forecasts/{forecast_id}/score` | Evaluate 5-Stage `ForecastEligibilityGate`, retrieve pre-registered `ForecastRegistration` / Manski fallback bounds, and score realized outcomes via `CRPS` / `Winkler`. | Pre-registration SHA-256 pinned |
| **Collective Intelligence, Steward Attestations & Audit Chain** | `GET /api/v1/community/contributions`, `POST /api/v1/community/contributions`, `POST /api/v1/community/contributions/{contribution_id}/reviews`, `POST /api/v1/community/contributions/{contribution_id}/adjudicate`, `GET /api/v1/community/stewards`, `POST /api/v1/community/stewards`, `POST /api/v1/community/stewards/{actor_id}/revoke`, `GET /api/v1/community/audit-chain`, `GET /api/v1/community/audit-chain/verify`, `GET /api/v1/community/stewardship-policies`, `POST /api/v1/community/stewardship-policies`, `GET /api/v1/community/r3-cases`, `POST /api/v1/community/r3-cases` | Submit `CT-01`..`CT-19` contributions, record independent COI/Sybil-checked reviews, adjudicate risk-tiered quorums, register/revoke ORCID-validated Ed25519 `StewardIdentity` keys, verify the contiguous SHA-256 `GovernanceAuditEvent` hash chain, and maintain Two-Lattice & `R3` firewalls. | Transactional ACID (Sync) |
| **Understanding Engine** | `POST /api/v1/understand`, `GET /api/v1/understand/{plan_id}` | Compile (`DeterministicUnderstandingCompiler` or contract-gated `VerifiedHttpUnderstandingPlanner`), verify (`KernelPlanVerifier`), persist (`SynthesisArtifact`), and slice an `UnderstandingPlan` v1 across `?depth=summary\|contextual\|scholarly\|raw_evidence`. | `ETag: "<response_sha256>"` |
| **Persistent ARK Resolver, FAIR Signposting & Merkle Snapshots** | `GET/HEAD /ark:/{naan}/{shoulder}/{ark_tail}`, `GET /api/v1/citations?ark=...`, `GET /api/v1/snapshots`, `POST /api/v1/snapshots`, `GET /api/v1/snapshots/{snapshot_id}/verify` | Content-negotiated persistent ARK resolution across all **18 ARK-bearing tables** & **16 `ArkObjectKind` shoulders** (including `cp` `CaseClassificationProfile`; `text/html` Zotero Highwire/COinS folio, `csl+json`, `x-bibtex`, `x-research-info-systems`, `ld+json`, `linkset+json`, `410 Gone` COAR Tombstones) with RFC 8574/9264 FAIR Signposting `Link` headers; mint and verify Salted Envelope RFC 6962 Merkle `PublicationSnapshot`s. | `Link` + `Vary: Accept` |
| **Durable Async Jobs** | `POST /api/v1/jobs`, `GET /api/v1/jobs/{job_id}`, `POST /api/v1/jobs/{job_id}/cancel` | Enqueue idempotent `DurableJob` tasks (`202 Accepted`), inspect `locked_by` / `lease_expires_at` / `progress_pct`, and request cooperative cancellation across all **9 built-in worker job types** (including `materialize_catalog_intelligence` and `run_verified_backup`, plus `--enable-scheduler`). | `no-store` (`sonderance-worker`) |

### 2.2 Pagination, Caching, RBAC, Stewardship Headers & Error Semantics

- **Deterministic Pagination:** Collection endpoints support bounded `?limit=50&offset=0` ordering deterministically by `UUIDv7` / timestamp (or `priority_score DESC, id ASC` on `/api/v1/research-tasks` and `sequence_number ASC` on `/api/v1/community/audit-chain`).
- **Production RBAC, Rate Limits & Observability ([`src/sonderance/api/security.py`](../../src/sonderance/api/security.py), [`src/sonderance/api/observability.py`](../../src/sonderance/api/observability.py)):** Under `enforced` mode (default in `staging`/`production`), public reads (`GET`/`HEAD`/`OPTIONS` excluding `/api/v1/metrics`) plus `POST /api/v1/understand`, `POST /api/v1/connections/discover`, and `POST /api/v1/auth/logout` remain open (`PUBLIC_READER`), while research/governance mutations require `STEWARD` or `ADMIN` credentials (`Authorization: Bearer` API token or HMAC-SHA256 `sonderance_session` cookie minted via ORCID OAuth). Every response emits hardened security headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, `Content-Security-Policy`, and `HSTS` in staging/prod), `X-Request-ID`, and `X-RateLimit-*` telemetry (CORS exposes `ETag`, `Link`, `Vary`, `X-Request-ID`, `X-RateLimit-*`, `Retry-After`).
- **Cryptographic Caching & FAIR Signposting:** Immutable versioned artifacts (`AssertionRevision`, `ResolvedUnderstandingResponse`) emit strong `ETag` headers (`"<canonical_sha256>"` / `"<response_sha256>"`), while `/api/v1/citations` and `/ark:/...` emit RFC 8574 FAIR Signposting `Link` and `Vary` headers.
- **Stewardship & Rolling-Agency Trauma-Gate Headers ([`src/sonderance/api/deps.py`](../../src/sonderance/api/deps.py)):** Callers supply optional `X-Steward-Communities`, `X-Steward-Roles`, and explicit opt-in `X-Acknowledge-Trauma-Gate` (`true`/`false`) headers evaluated by `evaluate_two_lattice_stewardship()` prior to payload serialization.
- **Structured Error Envelope (`{"error": {"code": ..., "message": ...}}`):**
  - `400 INVALID_EDTF_EXPRESSION` (`EDTFParseError`) / `400 INVALID_CONTENT_LENGTH`
  - `401 AUTHENTICATION_REQUIRED` (`WWW-Authenticate: Bearer realm="sonderance"`) / `401 ORCID_EXCHANGE_FAILED`
  - `403 INSUFFICIENT_ROLE` / `403 READ_ONLY_MODE` / `403 ORCID_AUTH_DENIED`
  - `403 TRAUMA_CONTENT_GATE_REQUIRED` (unacknowledged `R2`/`R3` witness request; includes `ark_id`, `risk_tier`, `requires_trauma_content_gate`, `attribution_notices`, and `active_tk_bc_labels`)
  - `403 STEWARDSHIP_ACCESS_DENIED` / `403 CULTURAL_STEWARDSHIP_RESTRICTED` / `403 RESTRICTED_TIER3_SOURCE_DENIED` / `403 COURTLISTENER_PRIVACY_FILTER_BLOCKED` / `403 SYNTHETIC_ISOLATION_VIOLATION` / `403 STEWARD_ATTESTATION_FAILED` / `403 SELF_REVIEW_FORBIDDEN` / `403 CONFLICT_OF_INTEREST_BLOCKED`
  - `404 OBJECT_NOT_FOUND`
  - `409 DUPLICATE_REVIEW` / `409 REVIEW_QUORUM_NOT_MET`
  - `410 TOMBSTONED_REDACTED` (COAR ActivityStreams `Tombstone` returned by `/ark:/...` for redacted records)
  - `413 PAYLOAD_TOO_LARGE` / `429 RATE_LIMIT_EXCEEDED` (with `Retry-After`)
  - `422 PROHIBITED_ESTIMAND` / `422 ECOLOGICAL_FALLACY_VIOLATION` / `422 DENOMINATOR_MISMATCH_VIOLATION` / `422 SPATIAL_CROSSWALK_INVALID` / `422 BATCH_MANIFEST_INVALID` / `422 ORCID_VALIDATION_ERROR` / `422 DATASET_VALIDATION_ERROR` / `422 MSE_UNIDENTIFIABLE_SPARSITY` / `422 UNDERSTANDING_PLAN_VERIFICATION_FAILED` / `422 R3_CONTEMPORARY_CASE_FIREWALL_VIOLATION` / `422 CONNECTION_EPISTEMIC_VIOLATION`
  - `503 ORCID_OAUTH_NOT_CONFIGURED` / `503` deep readiness degradation on `/api/v1/ready`

### 2.3 Deterministic Contract Synchronization (`sonderance-contracts`)

Implemented in [`src/sonderance/api/contract_export.py`](../../src/sonderance/api/contract_export.py), `uv run sonderance-contracts` compiles the in-memory FastAPI v1 application and Pydantic v2 models into three tracked contract artifacts verified on every CI run via `uv run sonderance-contracts --check` (`make contracts-check`):
1. **[`contracts/openapi.v1.json`](../../contracts/openapi.v1.json)** — Canonical OpenAPI 3.1 specification across all `/api/v1/*` and `/ark:/...` routes and request/response schemas.
2. **[`contracts/understanding_plan.v1.schema.json`](../../contracts/understanding_plan.v1.schema.json)** — JSON Schema Draft 2020-12 for `ResolvedUnderstandingResponse` (`sonderance.understanding_plan.v1`).
3. **[`web/src/generated/contracts.ts`](../../web/src/generated/contracts.ts)** — Zero-drift TypeScript union types, const arrays, request DTOs, `EpistemicStateVector`, `ResolvedUnderstandingResponse`, and `EvidenceDossierResponse` interfaces consumed directly by [`web/`](../../web/).

### 2.4 Multi-Factor Case Taxonomy, Stratification, Batch-All Manifests & Catalog Materialization Contracts

- **`GET /api/v1/cases/profiles` & `GET /api/v1/cases/profiles/{entity_id}`:** Lists or retrieves persisted [`CaseClassificationProfile`](../../src/sonderance/kernel/models.py) records filtered by optional `scale_stratum`, `media_salience_tier`, `legal_track_posture`, `missingness_regime`, or `harm_mechanism` query parameters (`limit`/`offset` paginated) while enforcing `evaluate_two_lattice_stewardship()` on each parent `event_entity_id`. Single-case lookups return the full 9-factor taxonomy vector, 12-slot `field_observability` map, `observed_dimension_ratio`, `record_uncertainty_entropy_bits`, 6-bit `capture_signature`, `canonical_sha256`, `ark_id` (`ark:/99999/sond/cp/<id>`), and any attached `R3ContemporaryCaseEnvelope`.
- **`POST /api/v1/cases/profiles`:** Validates a `CaseFeatureVector` request payload (`scale_stratum`, `harm_mechanisms`, `primary_setting_domain`, `actor_categories`, `legal_track_posture`, `media_salience_tier`, `missingness_regime`, `capture_channels`, `field_observability`, `[affected_persons_lower, affected_persons_upper]`, `scope_and_completeness_note`), enforces `assert_synthetic_allowed()`, idempotently upserts via [`upsert_case_classification_profile()`](../../src/sonderance/kernel/case_taxonomy.py), mints a `cp` ARK, and registers a `CASE_PROFILE` node in `lineage_nodes`.
- **`GET /api/v1/cases/stratification`:** Evaluates [`summarize_case_profiles()`](../../src/sonderance/kernel/case_taxonomy.py) over visible non-tombstoned profiles, returning the complete [`CorpusStratificationSummary`](../../src/sonderance/kernel/case_taxonomy.py) (marginal distributions across all 8 categorical dimensions, `scale_by_salience_contingency`, `legal_posture_by_harm_contingency`, Shannon evenness $J$, $\text{HHI}$, `s3_landmark_share`, `non_lethal_case_share`, `headline_bias_warning`) alongside a live `mse_dark_figure_projection` block projecting $K \in \{2, 3\}$ selected `CaptureChannel`s via [`extract_mse_capture_matrix()`](../../src/sonderance/kernel/case_taxonomy.py) into [`estimate_mse_dark_figure()`](../../src/sonderance/dynamics/measurement.py) (gracefully reporting sparsity diagnostics if an ad-hoc subset triggers `MSEUnidentifiableSparsityError`).
- **`POST /api/v1/ingestion/manifests/execute` (`bundled_manifest: "all"`) & `/ark:/...` Resolution:** Passing `{"bundled_manifest": "all", "resume": true, "dry_run": false}` executes all **11 bundled Public Domain YAML manifests (+ 4 content-hashed Zstd Parquet sidecars)** sequentially with per-item `BatchIngestionCheckpoint` idempotency and FTS index synchronization, returning aggregate and per-manifest ingestion receipts (`131` primary sources, `190` verbatim IIIF spans, `120` entities, `89` places, `122` assertions, `89` case profiles, `17` `R3` envelopes, and `9` Parquet `StatisticalDataset` panels / `8,399` rows when combined with the foundational seed). Every minted `CaseClassificationProfile` ARK (`ark:/{naan}/{shoulder}/cp/{id}`) resolves directly through `GET/HEAD /ark:/{naan}/{shoulder}/{ark_tail}` and `GET /api/v1/citations?ark=...` across HTML/Zotero, CSL-JSON, BibTeX, RIS, JSON-LD, RFC 9264 Linkset, and `410 Gone` COAR Tombstone representations.
- **`POST /api/v1/dynamics/materialize-catalog-analyses`:** Invokes [`materialize_catalog_analytical_runs()`](../../src/sonderance/dynamics/catalog_analyses.py) to idempotently compute and persist **5 lineage-linked real-world econometric & spatial `AnalyticalRun`s** directly over live-harvested CAS Parquet panels (`ny_62_county_clayton_kaldor_eb_shrinkage_2024`, `ny_62_county_morans_i_spatial_clustering_2024`, `nyc_nypd_borough_pelt_breaks_2019_2025`, `nyc_nypd_vs_ny_dcjs_manski_partial_id_2019_2024`, and `catalog_multi_scale_hrdag_mse_completeness`), returning `created_keys`, `reused_keys`, `skipped_missing_datasets`, `count`, and `runs_by_key`. Auto-invoked by `sonderance-api --seed-bundled-manifests` (`9` total persisted `AnalyticalRun`s alongside the 4 foundational runs).
- **`POST /api/v1/connections/materialize-catalog-hypotheses`:** Invokes [`materialize_cross_community_hypotheses()`](../../src/sonderance/discovery/catalog_hypotheses.py) to idempotently validate and publish **6 multi-community falsifiable `ConnectionHypothesisRecord` dossiers** across the 120-entity catalog (each dynamically grounded to $\ge 3$ `PUBLISHED` assertions, $\ge 4$ explicit structural divergences, concrete `falsification_criteria`, live-DB `NegativeControlQuerySpec` audits, and `SUPPORTS_HYPOTHESIS` lineage edges), returning `total_blueprints`, `created_count`, `reused_count`, `skipped_missing_grounding_count`, `created_arks`, `reused_arks`, `skipped_titles`, and `items`. Auto-invoked by `sonderance-api --seed-bundled-manifests` (`9` total published dossiers alongside the 3 foundational hypotheses).

---

## 3. `UnderstandingPlan` v1 Semantic Specification

Defined in [`src/sonderance/understanding/contracts.py`](../../src/sonderance/understanding/contracts.py) (`contract_version = "sonderance.understanding_plan.v1"`), every plan classifies the user's inquiry into one of **six `QueryModality` types** (`chronological`, `spatial`, `relational`, `evidentiary_dispute`, `statistical_causal`, `forecast_or_abstention`) and one of **six `LayoutIntent` topologies** (`single_focus_with_caveats`, `coordinated_spatial_chronicle`, `relational_constellation_dossier`, `evidentiary_dispute_triptych`, `econometric_identification_workbench`, `abstention_and_partial_bounds_brief`).

### 3.1 Core Structural Components

| Contract Model | Key Fields & Type Constraints | Enforced Pydantic & Kernel Invariants |
| :--- | :--- | :--- |
| **[`DataBindingRef`](../../src/sonderance/understanding/contracts.py)** | `binding_id`, `source_kind` (`statistical_dataset_version`, `analytical_run_table`, `forecast_registration_bounds`, `temporal_assertion_query`, `spatial_assertion_query`, `entity_lineage_subgraph`, `contestation_evidence_matrix`), `target_artifact_id: UUID`, `expected_content_sha256` (`64` hex), `projected_fields`, `filters: tuple[FilterPredicate, ...]`, `spatial_crosswalk_id` | `extra="forbid"` blocks inline data arrays; safe identifier regex `^[a-zA-Z_][a-zA-Z0-9_]{0,63}$` prevents SQL/DuckDB injection; when `spatial_crosswalk_id` is set, `KernelPlanVerifier` verifies the `SpatialCrosswalk` and projects rows via `apply_crosswalk_to_rows()`. |
| **[`AnchoredTextRun`](../../src/sonderance/understanding/contracts.py)** & **[`MetricTokenPointer`](../../src/sonderance/understanding/contracts.py)** | `segment_id`, `min_disclosure_depth`, `template_text`, `assertion_ids`, `evidence_span_ids`, `metric_tokens`, `epistemic_status: EpistemicBadge` | Must cite $\ge 1$ verified UUID/token; `MetricTokenPointer` targets *exactly one* of `analytical_run_id`, `forecast_registration_id`, `dataset_id`, or `assertion_id`; all `{{...}}` must match declared `{{metric:<token_key>}}` keys. |
| **[`GrammarVisualBlock`](../../src/sonderance/understanding/contracts.py)** | `block_type="grammar_visual"`, `modality`, `data_binding_id`, `mark_intent` (`temporal_event_spans`, `regime_annotated_series`, `choropleth_boundary_layer`, `did_event_study_coefficients`, `manski_bounds_bracket`, `quantile_dotplot`, `distribution_interval_strip`), `encodings: dict[ChannelName, ChannelEncoding]`, `uncertainty_semantics`, `forbid_central_point_line` | `enforce_manski_no_central_line_invariant`: if `uncertainty_semantics == PARTIAL_IDENTIFICATION_MANSKI_BOUNDS` or `mark_intent == "manski_bounds_bracket"`, `forbid_central_point_line` **must be `True`** and channel `"y"` is forbidden (`y_lower` / `y_upper` required). |
| **[`RelationalSubgraphBlock`](../../src/sonderance/understanding/contracts.py)** | `block_type="relational_subgraph"`, `data_binding_id`, `max_verified_hops` ($1 \le k \le 4$), `allowed_connection_classes`, `require_edge_evidence_counts`, `require_contrast_and_negative_controls` | Caps multi-hop walks at $\le 4$ verified hops and restricts edges to the 5 falsifiable connection classes. |
| **[`EvidentiaryDisputeBlock`](../../src/sonderance/understanding/contracts.py)** | `block_type="evidentiary_dispute"`, `focal_question`, `data_binding_id`, `competing_assertion_ids` ($\ge 2$ distinct UUIDs), `comparison_axes` (`primary_witness_proximity`, `institutional_custody_bias`, `corroborating_span_count`, `contradicting_span_count`, `temporal_recording_lag`) | `enforce_distinct_competing_assertions` guarantees genuine multi-perspective comparison without single-claim flattening. |
| **[`AbstentionDiagnosticBlock`](../../src/sonderance/understanding/contracts.py)** | `block_type="abstention_diagnostic"`, `failed_gate` (`GATE_1`..`GATE_5`), `requested_target_description`, `formal_obstruction_summary: AnchoredTextRun`, `fallback_bounds_block_id`, `unlock_requirements` | Elevates `ForecastEligibilityGate` refusal into an authoritative methodological explanation linked to fallback Manski bounds. |
| **[`CrossViewSelection`](../../src/sonderance/understanding/contracts.py)** & **[`LineageFreshnessManifest`](../../src/sonderance/understanding/contracts.py)** | `trigger_kind` (`temporal_brush`, `entity_focus`, `spatial_region_select`, `sensitivity_slider`), `source_block_id`, `target_block_ids`, `bound_field`; `merkle_lineage_sha256`, `overall_freshness` (`FRESH`, `STALE_DEPENDENCY`, `INVALIDATED_RETRACTED`) | `enforce_internal_plan_topology` verifies referential integrity across all `data_binding_id`, `fallback_bounds_block_id`, `source_block_id`, and `target_block_ids` within the plan. |

---

## 4. Four-Tier Monotonic Progressive Disclosure (`DisclosureDepth`)

Implemented via [`DisclosureDepth.includes()`](../../src/sonderance/understanding/contracts.py) and [`resolve_understanding_plan()`](../../src/sonderance/understanding/compiler.py), a single verified `UnderstandingPlan` serves four reader depths **without re-invoking any planner or LLM**:

| Rank | `DisclosureDepth` | Target Reader | Deterministically Unlocked Response Elements (`ResolvedUnderstandingResponse`) |
| :-: | :--- | :--- | :--- |
| `0` | **`summary`** | General public, journalist, policymaker | Top-level `epistemic_headline_badge`, `FreshnessBanner`, core `summary`-tier `ResolvedNarrativeSegment`s, and primary visual or `AbstentionDiagnosticBlock`. |
| `1` | **`contextual`** | Engaged civic reader & educator | Unlocks coordinated secondary visual blocks, cross-view `CrossViewSelection` interactions, and multi-perspective contextual narrative segments. |
| `2` | **`scholarly`** | Historian, econometrician, peer reviewer | Unlocks `EvidentiaryDisputeBlock` matrices, econometric diagnostic & sensitivity tables (`Cinelli-Hazlett`, `HonestDiD` $\Delta^{\text{RM}}$/$\Delta^{\text{SD}}$ & $\bar{M}^*$, `4-Gate` break attribution, Moran's $I$ / LISA), and full lineage manifests. |
| `3` | **`raw_evidence`** | Archival verifier & replication auditor | Populates `raw_evidence_witnesses: tuple[RawEvidenceWitness, ...]` containing exact `EvidenceSpan` character offsets, `exact_quote`s, IIIF `xywh` crop coordinates, rights URIs, and `source_content_sha256` digests. |

---

## 5. `KernelPlanVerifier` & Deterministic Resolution Pipeline

Whether a candidate `UnderstandingPlan` is produced by [`DeterministicUnderstandingCompiler`](../../src/sonderance/understanding/compiler.py) (`planner_mode="deterministic_template_compiler"`, active when `SONDERANCE_LLM_PROVIDER=none`) or by [`VerifiedHttpUnderstandingPlanner`](../../src/sonderance/understanding/llm_planners.py) (`planner_mode="llm_verified_compiler"`, supporting `openai_compatible` and `anthropic` behind CaMeL query scanning and zero-PII catalog grounding), `Ring 0` treats the planner as **untrusted**:

```mermaid
sequenceDiagram
    participant Client as Client (web/ Reader or API Consumer)
    participant API as FastAPI (/api/v1/understand)
    participant Comp as Planner (DeterministicUnderstandingCompiler or VerifiedHttpUnderstandingPlanner)
    participant Ver as KernelPlanVerifier (verify_understanding_plan)
    participant Store as SQLite/PostgreSQL + DuckDB/CAS Parquet

    Client->>API: POST /api/v1/understand (UnderstandingQuery, depth="scholarly")
    API->>Comp: compile_plan(session, query, cas)
    Comp-->>API: Candidate UnderstandingPlan (zero inline numeric arrays)
    API->>Ver: verify_understanding_plan(session, plan, cas, caller_context)
    Ver->>Store: Verify all UUIDs exist, PUBLISHED, non-tombstoned, non-synthetic
    Ver->>Store: Verify expected_content_sha256 == CAS/Canonical SHA-256 & SpatialCrosswalk
    Ver->>Store: Enforce evaluate_two_lattice_stewardship & Manski no-central-line
    alt Any Verification Check Fails
        Ver-->>API: Raise PlanVerificationError (or deterministic fallback + PlannerFallbackReceipt)
        API-->>Client: HTTP 422 UNDERSTANDING_PLAN_VERIFICATION_FAILED (when fail-closed)
    else All Checks Pass
        API->>Store: Persist SynthesisArtifact + resolve_understanding_plan()
        Store-->>API: Checksummed ResolvedUnderstandingResponse (response_sha256)
        API-->>Client: HTTP 200 Verified Plan + Slices + FreshnessBanner
    end
```

### Zero-Trust Checks Enforced by `KernelPlanVerifier` (`verify_understanding_plan`)

`PlanVerificationError` (collecting all `violations`) aborts execution if *any* of the following fail:
1. **Existence & Publication State:** Every referenced `Assertion` must exist with `publication_state == "PUBLISHED"` and `tombstoned_at IS NULL` (`DRAFT_QUARANTINE`, `RETRACTED`, and `TOMBSTONED_REDACTED` are hard-rejected).
2. **Cryptographic Digest Pinning:** Every `DataBindingRef.expected_content_sha256` must match the live `parquet_sha256` / `canonical_sha256` of its target Kernel record and pass `CAS` byte verification (`ContentIntegrityError` guard).
3. **Column & Metric Existence:** Every column in `DataBindingRef.projected_fields` must exist in the target schema, and every `MetricTokenPointer` key must resolve to a finite scalar in the target `AnalyticalRun` / `ForecastRegistration` / `StatisticalDataset`.
4. **Two-Lattice Stewardship & Living-PII Gate:** Every referenced `SourceArtifact`, `Entity`, and `Assertion` must pass `evaluate_two_lattice_stewardship()` for the caller's communities and roles.
5. **Production Anti-Synthetic Guard:** Blocks any `is_synthetic` record, `SYNTHETIC://` URI, or `00000000-5359-...` UUID when `allow_synthetic_records == False`.

### 5.1 Ring 1 Deterministic Retrieval, `AnalyticalRun` Routing & `R3`/Completeness Grounding ([`compiler.py`](../../src/sonderance/understanding/compiler.py))

When `SONDERANCE_LLM_PROVIDER=none` (or whenever Ring 2 falls back deterministically), [`DeterministicUnderstandingCompiler`](../../src/sonderance/understanding/compiler.py) resolves natural-language queries across the full 120-entity, 9-run catalog with zero opaque embeddings or generative drift:

1. **4-Tier Deterministic Anchor Entity Selection (`_select_anchor_entity`):**
   - **Tier 1 (Exact Canonical Label):** Word-boundary, Unicode-NFC full-phrase matching against `Entity.canonical_label` (applying NFKD Latin diacritic folding while preserving non-Latin scripts verbatim), prioritizing entities with published accessible assertions.
   - **Tier 2 (Multilingual `EntityAlias` Match):** Exact phrase and non-Latin substring matching across persisted `EntityAlias.name_variant` records (supporting multilingual Wikidata labels and archival transliterations across CJK, Spanish, Arabic, Hebrew, etc.).
   - **Tier 3 (Weighted Token-Overlap Scoring):** Stopword-filtered discriminative token overlap across `canonical_label` (weight `3.0`), `EntityAlias` (`2.5`), and `description` (`0.5`), deterministically tie-broken by publication status and `ark_id`.
   - **Tier 4 (Deterministic Fallback):** Falls back deterministically to the first accessible published subject entity so zero-overlap queries remain reproducible across calls.
2. **Estimator & Geography-Aware `AnalyticalRun` Routing (`_select_analytical_run`):** Scores non-retracted `AnalyticalRun` candidates by estimator family markers (Clayton-Kaldor EB shrinkage, Global Moran's $I$/LISA, exact Poisson PELT breaks, Manski partial-ID bounds, HRDAG MSE, Callaway-Sant'Anna/Synthetic DiD), geographic/domain markers (NY 62 counties, NYC/NYPD boroughs, national FBI/NCVS, multi-scale catalog), exact `analysis_key`, and `StatisticalDataset.slug`. Both `STATISTICAL_CAUSAL` and `SPATIAL` plans use this router (e.g., routing spatial Moran's $I$/LISA queries to `ny_62_county_morans_i_spatial_clustering_2024` as `spatial_analytical_run`).
3. **Automatic Span-Anchored `CaseClassificationProfile` & `R3` Legal-Scope Grounding (`_append_entity_classification_and_r3_runs`):** Verified across all **`89/89` `CaseClassificationProfile`s** and **`17/17` `R3ContemporaryCaseEnvelope`s**, whenever an anchor entity has an attached `R3` envelope or case profile, the compiler emits span-anchored, metric-tokenized `AnchoredTextRun` segments passing `KernelPlanVerifier`:
   - `seg_r3_legal_scope` (`min_disclosure_depth = SUMMARY`): Discloses the quadripartite legal-scope firewall (PII-redacted documented event summary, count of official charge tracks under presumption of innocence, attributed alleged motive count, adjudicated findings count, explicit `bias_motive_established_in_law`, and `private_living_persons_redacted=True`) interpolated with `{{metric:r3_valid_edtf}}` and `{{metric:r3_supporting_spans}}`.
   - `seg_case_classification_profile` (`min_disclosure_depth = CONTEXTUAL`): Discloses the 9-factor taxonomy and 12-slot heterogeneous completeness summary (`scale_stratum`, `media_salience_tier`, `legal_track_posture`, `observed_dimension_ratio`, `unobserved_dimension_count`, `redacted_dimension_count`, sanitized `scope_and_completeness_note`, and `{{metric:profile_supporting_spans}}`).

---

## 6. 30-Year "Pet Rock" Archival Editions & Zero-Server Static Reader (`sonderance-export`)

Guided by the University of Victoria's **Endings Principles for Digital Longevity** (*"From Tamagotchis to Pet Rocks"*, Holmes & Takeda 2023) and the **U.S. Library of Congress Recommended Formats Statement**, Sonderance ensures that published historical and quantitative scholarship survives for **30–50+ years (2026–2056+)** with zero running cloud servers, zero Docker daemons, zero external CDNs, and zero API keys.

Implemented in [`src/sonderance/understanding/archival_export.py`](../../src/sonderance/understanding/archival_export.py) and [`src/sonderance/understanding/static_viewer.py`](../../src/sonderance/understanding/static_viewer.py), every `sonderance-export` bundle compiles:

```text
sonderance-edition-2026-12/
├── index.html                  # Zero-server, zero-CDN offline HTML5 archival monograph reader
├── viewer/
│   ├── styles.css              # Self-contained offline editorial stylesheet (zero external fonts/CDNs)
│   ├── edition_data.js         # Deterministic JCS-sanitized window.__SONDERANCE_ARCHIVAL_EDITION__ payload
│   └── app.js                  # Pure ES2022 offline search, IIIF witness, citation & Manski/EB/DiD viewer
├── archive.sqlite              # LoC Recommended Format (fdd000461): Complete 34-table relational ledger + FTS5
├── datasets/
│   └── *.parquet               # Verified immutable Zstandard Apache Parquet statistical datasets
├── knowledge_graph.jsonld      # Deterministic LOUD JSON-LD 1.1 (W3C Web Annotation + PROV-O + SKOS + CRMinf)
├── ro-crate-metadata.json      # RO-Crate 1.2 (https://w3id.org/ro/crate/1.2/context) research object manifest
└── MANIFEST.sha256             # Root cryptographic SHA-256 manifest across every file in the edition
```

### Preservation & Offline Verification Guarantees (`verify_archival_edition`)

1. **Zero Synthetic, Tombstone, or Restricted PII Leakage:** `export_archival_edition` materializes `archive.sqlite` via `VACUUM INTO` after filtering out all `is_synthetic`, `SYNTHETIC://`, `DRAFT_QUARANTINE`, tombstoned, `R3` living-private-person, and `EMBARGOED_OR_SACRED` / `COMMUNITY_STEWARD_GATED` records, and `verify_archival_edition` scans every SQLite table, JSON-LD graph, and static viewer file for zero canary/tombstone leakage.
2. **Zero-CDN Static HTML5 Browsability (`file://` Ready):** `verify_archival_edition` explicitly scans `index.html` and `viewer/styles.css` to forbid external network/CDN references (`fonts.googleapis.com`, `cdn.jsdelivr.net`, `unpkg.com`, `cdnjs.cloudflare.com`, external `<script>` or `<link>` tags) and verifies `forbid_central_point_line: true` on all Manski and forecast specifications inside `viewer/edition_data.js`—guaranteeing that opening `index.html` from a local disk or USB drive in 2056 renders the complete interactive archive immediately.
