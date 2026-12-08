# SONDERANCE — Public REST API, `UnderstandingPlan` v1 & 30-Year Archival Contracts

**Status:** Canonical Public Interaction & Preservation Contract Specification (Edition `2026.12`)  
**Scope:** REST API v1 Surface, Caching/Pagination/Async Job Semantics, Zero-Hallucination `UnderstandingPlan` v1 Grammar (`sonderance.understanding`), 4-Tier Progressive Disclosure, `KernelPlanVerifier` Zero-Trust Verification Pipeline, and 30-Year "Pet Rock" Archival Editions.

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

All HTTP endpoints are versioned under `/api/v1` (`Maturity: Implemented and tested`), operating deterministically with `SONDERANCE_LLM_PROVIDER=none`.

### 2.1 Canonical Endpoint Map

| Resource Group | Method & Path | Purpose & Governing Kernel/Ring-1 Contract | Caching & Sync/Async Mode |
| :--- | :--- | :--- | :--- |
| **Health & Edition Meta** | `GET /api/v1/health` | Runtime readiness, active `edition_tag`, dialect (`sqlite`/`postgresql`), and `llm_provider` status. | `no-cache` (Sync) |
| **Sources & Evidence Spans** | `GET /api/v1/sources`, `POST /api/v1/sources`, `GET /api/v1/sources/{source_id}/spans` | Query or register `SourceArtifact` & W3C/IIIF `EvidenceSpan` records (enforcing `assert_domain_permitted` & Two-Lattice stewardship). | `ETag: "<content_sha256>"` |
| **Entities & Gazetteer** | `GET /api/v1/entities`, `GET /api/v1/entities/{entity_id}`, `GET /api/v1/places` | Retrieve `Entity` records, `PersonaCluster` identity assertions, `Place` 9-tier geometries, and joined `CommunityNarrativeLayer`s. | Cursor paginated; `ETag` |
| **Assertions & Revisions** | `GET /api/v1/assertions`, `GET /api/v1/assertions/{assertion_id}` | Retrieve published `Assertion`s, full `AssertionRevision` history, 4-bound EDTF intervals, and 5D `EpistemicStateVector`s. | `ETag: "<canonical_sha256>"` |
| **Connections & Discovery** | `GET /api/v1/search`, `GET /api/v1/hypotheses`, `POST /api/v1/hypotheses` | FTS5/lexical search and falsifiable `ConnectionHypothesisRecord` dossiers ($\ge 3$ divergences + negative controls). | Cursor paginated (Sync) |
| **Datasets & Econometric Runs** | `GET /api/v1/datasets`, `POST /api/v1/runs`, `GET /api/v1/runs/{run_id}` | Inspect `StatisticalDataset` metadata or execute a zero-`exec()` `AnalyticalSpec` AST (`validate_analytical_spec` $\to$ `AnalyticalRun`). | Sync `<2s` or `202 Accepted` (`DurableJob`) |
| **Forecasts & Abstentions** | `POST /api/v1/forecasts`, `GET /api/v1/forecasts/{forecast_id}` | Evaluate 5-Stage `ForecastEligibilityGate` and retrieve pre-registered `ForecastRegistration` or Manski fallback bounds. | `ETag: "<preregistration_sha256>"` |
| **Collective Intelligence** | `GET /api/v1/tasks`, `POST /api/v1/contributions`, `POST /api/v1/contributions/{id}/reviews` | Retrieve `EPIG`-prioritized `ResearchTask`s, submit `CT-01`..`CT-19` `ContributionRecord`s, and record independent `ContributionReview`s. | Transactional ACID (Sync) |
| **Understanding Engine** | `POST /api/v1/understand`, `GET /api/v1/understand/{plan_id}` | Compile, verify (`KernelPlanVerifier`), and slice an `UnderstandingPlan` v1 at `?depth=summary\|contextual\|scholarly\|raw_evidence`. | `ETag: "<response_sha256>"` |
| **Citations & Tombstones** | `GET /api/v1/citations/{ark_id:path}`, `POST /api/v1/snapshots`, `POST /api/v1/tombstones` | Resolve CSL-JSON, BibTeX, APA-7th, LOUD JSON-LD 1.1, or COAR `Tombstone` (`200` tombstone metadata / `410` raw bytes); mint Salted Merkle `PublicationSnapshot`s. | Immutable `ETag` per version |
| **Durable Async Jobs** | `GET /api/v1/jobs/{job_id}`, `POST /api/v1/jobs/{job_id}/cancel` | Poll `DurableJob` status (`QUEUED`, `RUNNING`, `COMPLETED`, `FAILED`, `CANCELLED`), `progress_pct`, and cooperative cancellation. | `no-store` (Async control) |

### 2.2 Pagination, Caching, Stewardship Headers & Error Semantics

- **Deterministic Cursor Pagination:** Collection endpoints accept `?limit=50&cursor=<opaque_uuid7_token>` ordered deterministically by time-ordered `UUIDv7` (or `priority_score DESC, id ASC` on `/api/v1/tasks`), avoiding `OFFSET` drift under concurrent ingestion.
- **Cryptographic Caching & FAIR Signposting:** Immutable versioned artifacts (`AssertionRevision`, `AnalyticalRun`, `PublicationSnapshot`, `ResolvedUnderstandingResponse`) emit strong `ETag` headers backed by their RFC 8785 JCS SHA-256 digest plus HTTP `Link: <https://sonderance.org/ark:/...>; rel="cite-as"` headers.
- **Stewardship & Trauma-Gate Headers:** Callers supply optional `X-Stewardship-Communities`, `X-Caller-Roles`, and explicit opt-in `X-Acknowledge-Trauma-Gate: true` headers evaluated by `evaluate_two_lattice_stewardship()` prior to payload serialization.
- **Structured Error Envelope:** Validation and policy rejections return deterministic machine-readable codes (`422` for `ProhibitedEstimandError`, `EcologicalFallacyError`, `EDTFParseError`, or `PlanVerificationError`; `403` for Two-Lattice stewardship/trauma-gate blocks or `RestrictedSourcePolicyError`; `404` for unknown IDs; `410 Gone` for shredded raw CAS blobs).

---

## 3. `UnderstandingPlan` v1 Semantic Specification

Defined in [`src/sonderance/understanding/contracts.py`](../../src/sonderance/understanding/contracts.py) (`contract_version = "sonderance.understanding_plan.v1"`), every plan classifies the user's inquiry into one of **six `QueryModality` types** (`chronological`, `spatial`, `relational`, `evidentiary_dispute`, `statistical_causal`, `forecast_or_abstention`) and one of **six `LayoutIntent` topologies** (`single_focus_with_caveats`, `coordinated_spatial_chronicle`, `relational_constellation_dossier`, `evidentiary_dispute_triptych`, `econometric_identification_workbench`, `abstention_and_partial_bounds_brief`).

### 3.1 Core Structural Components

| Contract Model | Key Fields & Type Constraints | Enforced Pydantic & Kernel Invariants |
| :--- | :--- | :--- |
| **[`DataBindingRef`](../../src/sonderance/understanding/contracts.py)** | `binding_id`, `source_kind` (`statistical_dataset_version`, `analytical_run_table`, `forecast_registration_bounds`, `temporal_assertion_query`, `spatial_assertion_query`, `entity_lineage_subgraph`, `contestation_evidence_matrix`), `target_artifact_id: UUID`, `expected_content_sha256` (`64` hex), `projected_fields`, `filters: tuple[FilterPredicate, ...]`, `spatial_crosswalk_id` | `extra="forbid"` blocks inline data arrays; safe identifier regex `^[a-zA-Z_][a-zA-Z0-9_]{0,63}$` prevents SQL/DuckDB injection; unique column names enforced. |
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
| `2` | **`scholarly`** | Historian, econometrician, peer reviewer | Unlocks `EvidentiaryDisputeBlock` matrices, econometric diagnostic & sensitivity tables (`Cinelli-Hazlett`, `HonestDiD`, `4-Gate` break attribution), and full lineage manifests. |
| `3` | **`raw_evidence`** | Archival verifier & replication auditor | Populates `raw_evidence_witnesses: tuple[RawEvidenceWitness, ...]` containing exact `EvidenceSpan` character offsets, `exact_quote`s, IIIF `xywh` crop coordinates, rights URIs, and `source_content_sha256` digests. |

---

## 5. `KernelPlanVerifier` & Deterministic Resolution Pipeline

Whether a candidate `UnderstandingPlan` is produced by [`DeterministicUnderstandingCompiler`](../../src/sonderance/understanding/compiler.py) (`planner_mode="deterministic_template_compiler"`, active when `SONDERANCE_LLM_PROVIDER=none`) or an optional `UnderstandingPlannerProtocol` LLM adapter (`planner_mode="llm_verified_compiler"`), `Ring 0` treats the planner as **untrusted**:

```mermaid
sequenceDiagram
    participant Client as Client / Future Frontend
    participant API as FastAPI (/api/v1/understand)
    participant Comp as Planner (DeterministicUnderstandingCompiler or LLM)
    participant Ver as KernelPlanVerifier (verify_understanding_plan)
    participant Store as SQLite/PostgreSQL + DuckDB/CAS Parquet

    Client->>API: POST /api/v1/understand (UnderstandingQuery, depth="scholarly")
    API->>Comp: compile_plan(session, query, cas)
    Comp-->>API: Candidate UnderstandingPlan (zero inline numeric arrays)
    API->>Ver: verify_understanding_plan(session, plan, cas, caller_context)
    Ver->>Store: Verify all UUIDs exist, PUBLISHED, non-tombstoned, non-synthetic
    Ver->>Store: Verify expected_content_sha256 == CAS/Canonical SHA-256
    Ver->>Store: Enforce evaluate_two_lattice_stewardship & Manski no-central-line
    alt Any Verification Check Fails
        Ver-->>API: Raise PlanVerificationError(violations=[...])
        API-->>Client: HTTP 422 Problem Details (Zero unverified data leaked)
    else All Checks Pass
        API->>Store: resolve_understanding_plan() -> DuckDB/SQL slices + {{metric:...}} interpolation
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

---

## 6. 30-Year "Pet Rock" Archival Editions (`sonderance-export`)

Guided by the University of Victoria's **Endings Principles for Digital Longevity** (*"From Tamagotchis to Pet Rocks"*, Holmes & Takeda 2023) and the **U.S. Library of Congress Recommended Formats Statement**, Sonderance ensures that published historical and quantitative scholarship survives for **30–50+ years (2026–2056+)** with zero running cloud servers, zero Docker daemons, and zero API keys:

```text
sonderance-edition-2026.12/
├── archive.sqlite              # LoC Recommended Format (fdd000461): Complete 28-table relational ledger + FTS5
├── cas/
│   ├── blobs/                  # Immutable SHA-256-addressed non-restricted primary witnesses
│   └── parquet/                # Self-describing Zstandard Apache Parquet statistical datasets
├── knowledge_graph.jsonld      # Streaming LOUD JSON-LD 1.1 (W3C Web Annotation + PROV-O + dcterms)
├── ro-crate-metadata.json      # RO-Crate 1.2 + DataCite 4.5 scholarly research object manifest
└── MANIFEST.sha256             # Root cryptographic manifest + Salted Envelope Merkle Snapshot roots
```

### Preservation & Offline Verification Guarantees

1. **Zero Tombstone or Restricted PII Leakage:** Before exporting an edition, the exporter filters out `DRAFT_QUARANTINE` records, `R3` living private PII, and `EMBARGOED_OR_SACRED` / `COMMUNITY_STEWARD_GATED` raw blobs while preserving COAR `Tombstone` stubs and Salted Envelope Merkle roots so every published citation remains verifiable.
2. **Serverless Static Reader Compatibility:** Because `archive.sqlite`, `.parquet` frames, and pre-compiled `UnderstandingPlan` JSON artifacts are 100% self-contained and aesthetic-agnostic, any library mirror, community archive, or offline USB bundle can host a static HTML5 + `sql.js` / `DuckDB-Wasm` reader indefinitely without backend maintenance.
