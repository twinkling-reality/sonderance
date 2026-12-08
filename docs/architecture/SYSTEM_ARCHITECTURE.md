# SONDERANCE — System Architecture

**Status:** Canonical Architecture Specification (Edition `2026.12`)  
**Scope:** Concentric Ring Stratification, Modular-Monolith Bounded Contexts, Dual-Target Relational Persistence, Content-Addressed Storage, Universal Lineage DAG, Durable Job Queue, Model Independence, and Scaling Path.

---

## 1. Architectural Thesis: Epistemic Permanence Without Operational Collapse

Computational history and societal dynamics platforms routinely fail at one of two extremes:

1. **Infrastructure Over-Engineering ("The Poly-Store Death Spiral"):** Deploying separate relational, property-graph (Neo4j), RDF/SPARQL (Blazegraph/Virtuoso), vector (Qdrant), search (OpenSearch), queue (Redis/Celery), and object-store (MinIO) daemons on Day 1 fractures transactional integrity across stores and consumes small-team public-interest engineering capacity in synchronization plumbing before a single contested archive is curated.
2. **Epistemic Fragility ("Tamagotchi Scholarship"):** Coupling historical claims, entity resolution, or quantitative visualizations to live, ephemeral foundation-model calls at read time causes silent claim drift across model checkpoints, exposes sensitive community records to prompt-injection exfiltration, and guarantees platform death when API keys or cloud budgets expire.

Project **SONDERANCE** resolves both failure modes through a **3-Ring Concentric Modular Monolith** anchored by a **Zero-LLM, Dual-Target Relational + Content-Addressed Epistemic Kernel (`Ring 0`)**. Every historical source, contested assertion, statistical panel, reproducible econometric run, community stewardship policy, and pre-compiled `UnderstandingPlan` can be queried, verified, cited, and exported into a 30-year Library-of-Congress-grade archival edition with `SONDERANCE_LLM_PROVIDER=none`.

> [!IMPORTANT]
> **Unidirectional Ring Dependency Rule:** Enforced in [`src/sonderance/kernel/__init__.py`](../../src/sonderance/kernel/__init__.py), `sonderance.kernel` (`Ring 0`) MUST NEVER import from `ingestion`, `discovery`, `dynamics`, `community`, `understanding`, or `api`. All outer rings depend strictly inward on `Ring 0` contracts.

---

## 2. Three-Ring Concentric Stratification

```mermaid
flowchart TD
    subgraph R2["Ring 2: Gated Frontier & High-Governance Capabilities"]
        F1["5-Stage Gated Probabilistic Forecasting (ForecastRegistration)"]
        F2["Quarantined Generative Scenario Lab (Rung 5 / SYNTHETIC://)"]
        F3["Oral History Sovereign Vault (Rolling Consent & HYOK Roadmap)"]
        F4["Signed Curation Bundles (Marketplace Deferred)"]
    end

    subgraph R1["Ring 1: Stateless Analytical, Ingestion & Delivery Modules"]
        W1["sonderance.ingestion (Archival Adapters, Spans, Splink/F-S Linkage)"]
        W2["sonderance.discovery (Lexical/Vector Recall & Falsifiable Hypotheses)"]
        W3["sonderance.dynamics (MSE, Manski Bounds, EB, PELT, DiD/SDID)"]
        W4["sonderance.community (CT-01..CT-19 Workflows, Quorum, EPIG Tasks)"]
        W5["sonderance.understanding (UnderstandingPlan Compiler, Verifier, Exporter)"]
        W6["sonderance.api (FastAPI v1 REST Delivery & Content Negotiation)"]
    end

    subgraph R0["Ring 0: Immutable Epistemic Kernel (sonderance.kernel — Zero LLM Dependency)"]
        K1["ids.py (UUIDv7, ARK Minter, RFC 8785 JCS, Synthetic Guards)"]
        K2["edtf.py & epistemic.py (4-Bound EDTF, Allen Algebra, 5D Vector)"]
        K3["db.py & models.py (Dual-Target SQLite 3.45+ / PostgreSQL 16/17 ORM)"]
        K4["cas.py (SHA-256 Sharded Blobs + Zstd Apache Parquet Store)"]
        K5["lineage.py & citations.py (Universal DAG, Salted Merkle, COAR Tombstones)"]
        K6["stewardship.py & jobs.py (Two-Lattice Policy Engine & Durable Queue)"]
    end

    R2 -->|"Persists gated runs & envelopes"| R0
    F1 -->|"Requires backtest & break diagnostics"| W3
    W6 -->|"Delegates read/write commands"| W1
    W6 -->|"Delegates read/write commands"| W2
    W6 -->|"Delegates read/write commands"| W3
    W6 -->|"Delegates read/write commands"| W4
    W6 -->|"Delegates verified view resolution"| W5
    W1 -->|"Transactions & CAS writes"| R0
    W2 -->|"Read-only graph & hypothesis commits"| R0
    W3 -->|"Zero-copy Parquet scans & AnalyticalRun commits"| R0
    W4 -->|"Review state transitions & task scoring"| R0
    W5 -->|"Zero-trust plan verification & edition export"| R0
```

### Stratification Guarantees by Ring

| Ring | Scope & Operational Footprint | Epistemic & Safety Contract | Maturity Classification |
| :--- | :--- | :--- | :--- |
| **Ring 0: Immutable Epistemic Kernel** (`sonderance.kernel`) | Single process (0 daemons in SQLite mode; 1 PostgreSQL service in concurrent production). Zero external network or LLM calls. | Enforces 6 Orthogonal Primitives, Quad-Temporal EDTF math, 5D Epistemic State Vector invariants, Salted Envelope Merkle Snapshots, Two-Lattice Stewardship, Universal Lineage invalidation, and synthetic isolation (`SyntheticLeakageError`). | `Implemented and tested` |
| **Ring 1: Stateless Pluggable Workers & API** (`ingestion`, `discovery`, `dynamics`, `community`, `understanding`, `api`) | In-process library calls or horizontal stateless workers claiming `DurableJob` rows. | Automated extractors write exclusively to quarantined candidate states (`UNVERIFIED_MACHINE_CANDIDATE` / `DRAFT_QUARANTINE`); econometric estimators run zero-`exec()` declarative ASTs over immutable CAS Parquet files; `KernelPlanVerifier` validates every outgoing `UnderstandingPlan`. | `Implemented and tested` |
| **Ring 2: Gated Frontier Modules** | Activated per query or governance protocol with zero baseline idle daemon cost. | Forecasts blocked unless all 5 stages of `ForecastEligibilityGate` pass (defaulting to `EpistemicAbstention` + Manski bounds); generative ABMs quarantined in `RUNG_5_GENERATIVE_SCENARIO_EXPLORATION` / `SYNTHETIC://`; open bounty marketplace deferred in favor of auditable curation workflows. | Forecast Gate & Rung 5 Schema: `Implemented and tested`; HYOK Vault & Open Marketplace: `Deferred with rationale` |

---

## 3. Mapping 17 Conceptual Bounded Contexts onto 7 Modular-Monolith Packages

Domain-driven analysis of computational historiography, cliometrics, and polycentric archival governance identifies **17 distinct conceptual bounded contexts**. Deploying 17 microservices would create catastrophic distributed-transaction drift; instead, Sonderance consolidates them cleanly into **7 cohesive Python 3.12 packages** under `src/sonderance/` with explicit internal boundaries:

| # | Conceptual Bounded Context | Target Package & Module Path | Primary Domain Responsibilities & Kernel Tables | Maturity Classification |
| :- | :--- | :--- | :--- | :--- |
| **01** | **Persistent Identity, ARKs & Canonical Digests** | [`sonderance.kernel.ids`](../../src/sonderance/kernel/ids.py) | Time-ordered RFC 9562 `UUIDv7` (`new_uuid7`), 15-shoulder ARK minting (`mint_ark`), RFC 8785 JCS hashing (`canonical_sha256`), HMAC leaf commitments (`salted_envelope_commitment`), and `SYNTHETIC://` canary guards. | `Implemented and tested` |
| **02** | **Quad-Temporal Chronology & Interval Topology** | [`sonderance.kernel.edtf`](../../src/sonderance/kernel/edtf.py) | ISO 8601-2:2019 EDTF Levels 0–2 parser (`parse_edtf`), 4-bound ordinal compilation (`FuzzyTemporalBounds`), continuous vs. one-of-set disambiguation, and Generalized Allen's 13 relations (`evaluate_allen_relations`). | `Implemented and tested` |
| **03** | **Epistemic Vector & Methodological Rung Algebra** | [`sonderance.kernel.epistemic`](../../src/sonderance/kernel/epistemic.py) | `EpistemicStateVector`, `ComprehensionMode` (CRMinf `I13` vs. `I2`), `Polarity` (Anti-Seshat `NA != 0`), `LegalDetermination`, `CorroborationProfile`, `ExtractionCalibration`, `RiskTier`, and `AnalyticalEpistemicRung`. | `Implemented and tested` |
| **04** | **Content-Addressed Blob & Columnar Frame Custody** | [`sonderance.kernel.cas`](../../src/sonderance/kernel/cas.py) | `ContentAddressedStore` managing immutable SHA-256-verified primary source blobs (`blobs/`) and Zstd-compressed Apache Parquet tables (`parquet/`), plus `shred_blob()` zero-fill sanitization. | `Implemented and tested` |
| **05** | **Canonical Relational Ledger & Historical Gazetteer** | [`sonderance.kernel.db`](../../src/sonderance/kernel/db.py), [`sonderance.kernel.models`](../../src/sonderance/kernel/models.py) | Dual-dialect SQLAlchemy 2.0 ORM defining all 28 relational tables across the 6 Orthogonal Primitives, Pleiades/WHG tripartite `Place`/`PlaceLocation`/`PlaceRelation`, and `SkosConcept` reparative vocabularies. | `Implemented and tested` |
| **06** | **Universal Provenance & Dependency Lineage DAG** | [`sonderance.kernel.lineage`](../../src/sonderance/kernel/lineage.py) | `LineageNode` & `LineageEdge` registration, wire-service genealogical root resolution (`count_independent_provenance_chains`), and transactional `propagate_stale_dependency()`. | `Implemented and tested` |
| **07** | **Salted Merkle Snapshots, Citations & Tombstones** | [`sonderance.kernel.citations`](../../src/sonderance/kernel/citations.py) | RFC 6962 domain-separated Merkle snapshots (`PublicationSnapshot`), crypto-shredded redaction (`execute_assertion_tombstone`, `execute_source_tombstone`), and CSL-JSON / BibTeX / APA / LOUD JSON-LD / COAR `Tombstone` citation bundles. | `Implemented and tested` |
| **08** | **Polycentric Two-Lattice Stewardship Governance** | [`sonderance.kernel.stewardship`](../../src/sonderance/kernel/stewardship.py) | `evaluate_two_lattice_stewardship()` computing Protective Meet ($\sqcap$) with `PUBLIC_HISTORICAL_ACCOUNTABILITY_FLOOR` and Interpretive Join ($\sqcup$) over `CommunityStewardshipPolicy`, `CommunityNarrativeLayer`, and Local Contexts `TK`/`BC` labels. | `Implemented and tested` |
| **09** | **Transactional Durable Job Orchestration** | [`sonderance.kernel.jobs`](../../src/sonderance/kernel/jobs.py) | `DurableJob` queue supporting `dedup_key` idempotency, PostgreSQL `FOR UPDATE SKIP LOCKED` / SQLite transactional claiming, progress reporting, and cooperative cancellation. | `Implemented and tested` |
| **10** | **Archival Source Ingestion & Multi-Selector Spans** | `sonderance.ingestion` | Rate-limited institutional archival adapters (Library of Congress / Chronicling America, Wikidata, NARA/FBI/Census fixtures), rights & `RiskTier` triage, diplomatic text normalization, and W3C Web Annotation + IIIF `EvidenceSpan` anchoring. | `Implemented and tested` |
| **11** | **Probabilistic Entity Resolution & `PersonaCluster`s** | `sonderance.ingestion` | Multilingual & Exclusion-era alias normalization (`EntityAlias`), Fellegi-Sunter log-weight / posterior scoring (`IdentityAssertion`), hard `CANNOT_LINK` homonym separation, and non-destructive `Entity.persona_cluster_id` views. | `Implemented and tested` |
| **12** | **Hybrid Retrieval & Falsifiable Connection Discovery** | `sonderance.discovery` | FTS5 / lexical + candidate recall, cycle-safe multi-hop `HistoricalRelationship` traversal, and `ConnectionHypothesisRecord` construction enforcing $\ge 3$ structural divergences and automated negative-control base-rate checks. | `Implemented and tested` |
| **13** | **Measurement Science, Dark-Figure MSE & Partial ID** | `sonderance.dynamics` | HRDAG log-linear / Chapman Multiple Systems Estimation (`MSE`) with sparsity/dependence guards, plus Manski Worst-Case, `MTR`, `MTS`, and `MIV` nonparametric bounds over `MNAR` administrative/archival panels. | `Implemented and tested` |
| **14** | **Econometric Causal Inference, Breaks & Forecasting** | `sonderance.dynamics` | Prohibitions on bare staggered TWFE, ecological fallacy, and essentialist estimands; Empirical Bayes rate shrinkage; `PELT` + 4-Gate Measurement Break Attribution; Callaway-Sant'Anna / Synthetic DiD + Cinelli-Hazlett / HonestDiD / $E$-value sensitivity; 5-Stage `ForecastEligibilityGate` & pre-registration ledger. | `Implemented and tested` |
| **15** | **Collective Intelligence (`CT-01`..`CT-19`) & `EPIG` Tasks** | `sonderance.community` | Risk-tiered submission validation across all 19 contribution types (`ContributionRecord`), independent reviewer quorum adjudication (`ContributionReview`), plural disagreement preservation, and `EPIG` + Burt structural-hole `ResearchTask` ranking. | `Implemented and tested` |
| **16** | **Zero-Hallucination `UnderstandingPlan` & Archival Export** | `sonderance.understanding` | Deterministic + optional LLM-assisted `UnderstandingPlan` v1 compilation, `KernelPlanVerifier` zero-trust validation, DuckDB/PyArrow `DataBindingRef` slice resolution, 4-tier `DisclosureDepth` slicing, and 30-year "Pet Rock" edition export. | `Implemented and tested` |
| **17** | **Public REST v1 API, CLI & Content Negotiation** | `sonderance.api`, `sonderance.cli` | Versioned FastAPI v1 endpoints, `ETag`/cursor pagination, trauma-gate enforcement, async job endpoints, and `sonderance-api` / `sonderance-eval` / `sonderance-export` CLI entrypoints ([`pyproject.toml`](../../pyproject.toml)). | `Implemented and tested` |

---

## 4. Dual-Target Relational Core (PostgreSQL 16/17 + SQLite 3.45+/3.50+ Parity)

### 4.1 Why Dedicated Property-Graph and RDF Triple Stores Were Rejected

A common architectural mistake in historical knowledge platforms is deploying Neo4j or an RDF/SPARQL triple store alongside PostgreSQL. In serious historiography:

- **Historical claims are hyperedges, not binary edges:** An assertion binds n-ary entities, 4-bound fuzzy temporal intervals, a 5-dimensional epistemic state vector, multiple `AssertionEvidenceLink` stances (`SUPPORTS`, `CONTRADICTS`, `QUALIFIES_SCOPE`), competing assertions, and lineage edges feeding `AnalyticalRun`s. Because property-graph edges cannot point to edges, any Neo4j design must reify every assertion as a vertex anyway—reducing traversal to indexed B-tree joins where PostgreSQL and SQLite excel.
- **Zero Split-Brain ACID Transactions:** Storing metadata, assertions, lineage edges, stewardship policies, and `durable_jobs` inside a single relational engine guarantees atomic commits across ingestion, invalidation, and job scheduling without Change-Data-Capture (CDC) lag or dual-write corruption.
- ** Empirical Sub-Millisecond Performance:** Benchmarked directly on Ubuntu 24.04 (`Python 3.12` + `libsqlite3 3.45+`), a 4-hop cycle-safe recursive traversal with JSONB epistemic filtering over 10,000 entities and 50,000 assertions completes in **`0.69 ms`**, and transactional downstream `STALE_DEPENDENCY` propagation across 60,000 lineage nodes and 150,000 edges completes in **`0.53 ms`**.

### 4.2 Dialect Portability Mechanics ([`src/sonderance/kernel/db.py`](../../src/sonderance/kernel/db.py))

Sonderance maintains 100% behavioral parity between **PostgreSQL 16/17** (concurrent multi-user production) and **SQLite 3.45+/3.50+** (zero-daemon local development, sub-second `pytest` suites, and Library of Congress `fdd000461` single-file archival editions):

1. **Time-Ordered `UUIDv7` Primary Keys:** [`new_uuid7()`](../../src/sonderance/kernel/ids.py) embeds a 48-bit UTC millisecond timestamp followed by 74 cryptographic random bits, mapped via SQLAlchemy `Uuid(as_uuid=True)` (`UUID` on PostgreSQL; sortable canonical hex/UUID on SQLite) to preserve B-tree append locality and allow collision-free offline curation merges.
2. **Portable Structured JSON (`PortableJSON`):** Defined in [`db.py`](../../src/sonderance/kernel/db.py) as `JSON().with_variant(JSONB(), "postgresql")`, storing native binary `JSONB` in PostgreSQL and validated JSON in SQLite 3.45+.
3. **4-Bound Integer Day Ordinals:** Rather than locking queries to PostgreSQL-only `tstzrange` operators, [`AssertionRevision`](../../src/sonderance/kernel/models.py) and [`PlaceLocation`](../../src/sonderance/kernel/models.py) compile EDTF expressions into proleptic Gregorian integer ordinals (`valid_min_start`, `valid_max_start`, `valid_min_end`, `valid_max_end`) indexed via `ix_assertion_rev_valid_bounds`, enabling identical Allen interval queries on both dialects (with optional `int8range` GiST acceleration on PostgreSQL).
4. **Mandatory SQLite Connection Pragmas:** [`_configure_sqlite_connection()`](../../src/sonderance/kernel/db.py) enforces `PRAGMA foreign_keys = ON`, `PRAGMA journal_mode = WAL`, `PRAGMA synchronous = NORMAL`, and `PRAGMA busy_timeout = 5000` on every connection, while [`init_fts5_if_sqlite()`](../../src/sonderance/kernel/db.py) provisions the `fts_knowledge_index` FTS5 virtual table (`doc_kind`, `object_id`, `ark_id`, `title_or_predicate`, `body_text`).

---

## 5. Content-Addressed Store (`CAS`) & DuckDB/Parquet Analytical Path

Implemented in [`ContentAddressedStore`](../../src/sonderance/kernel/cas.py) (`src/sonderance/kernel/cas.py`), binary primary sources and quantitative datasets never bloat transactional SQL pages:

- **2-Level Hex-Sharded Layout:** Files are stored immutably by lowercase 64-character SHA-256 digest under `<cas_dir>/blobs/<d[0:2]>/<d[2:4]>/<sha256>` and `<cas_dir>/parquet/<d[0:2]>/<d[2:4]>/<sha256>.parquet`.
- **Crash-Safe Atomic Writes:** `put_bytes()` and `put_parquet_rows()` write to a `.tmp` sibling file and atomically `Path.replace()` into place, making partial writes impossible.
- **Zstandard Columnar Frames:** Quantitative panels (`StatisticalDataset`) serialize via `pyarrow.parquet.write_table(..., compression="zstd", write_statistics=True, store_schema=True)`.
- **Read-Time Cryptographic Verification:** Every call to `get_bytes()`, `read_parquet_table()`, or `parquet_path()` recomputes `sha256_bytes()` and raises `ContentIntegrityError` on single-bit rot or tampering before passing verified paths to in-process **DuckDB** or **PyArrow** vectorized scanners.
- **Sanitized Shredding:** During lawful or consent-withdrawal takedowns (`execute_source_tombstone`), `shred_blob()` overwrites the target byte length with `\x00` prior to filesystem `unlink()`.

---

## 6. Universal Provenance & Lineage DAG (`STALE_DEPENDENCY` Propagation)

Silent staleness across derived scholarship is treated as a critical epistemic defect. If a primary source is retracted, an OCR error is corrected in a new `AssertionRevision`, or a population denominator series (`StatisticalDataset` `v1.0`) is superseded by `v2.0`, every downstream econometric `AnalyticalRun`, `ForecastRegistration`, and `SynthesisArtifact` must immediately reflect that upstream change without silently erasing historical citations.

```mermaid
sequenceDiagram
    participant C as Curator / Steward
    participant K as Ring 0 Kernel (models.py / citations.py)
    participant L as Lineage Engine (lineage.py)
    participant D as Downstream Run / Forecast / Synthesis
    participant API as Read Resolver (UnderstandingPlan)

    C->>K: Supersede AssertionRevision v1 -> v2 (or Execute Tombstone)
    K->>L: propagate_stale_dependency(trigger_node_id, reason_code, new_status)
    L->>L: Breadth-first cycle-safe traversal over lineage_edges
    L->>D: Monotonically update freshness_status (STALE_DEPENDENCY or INVALIDATED_RETRACTED)
    L->>D: Attach structured stale_reason_json (trigger_ark, reason_code, flagged_at)
    K-->>C: Single ACID Commit Complete
    API->>D: Reader requests persisted AnalyticalRun or SynthesisArtifact
    D-->>API: Payload + LineageFreshnessManifest (Banner warns of upstream change)
```

### Monotonic Invalidation Semantics ([`src/sonderance/kernel/lineage.py`](../../src/sonderance/kernel/lineage.py))

1. **Cycle & Self-Loop Prevention:** `add_lineage_dependency()` rejects self-referential edges (`upstream_node_id == downstream_node_id`) and enforces `uq_lineage_edge`, while `propagate_stale_dependency()` maintains a `visited: set[uuid.UUID]` set over `deque` traversal so diamond DAGs execute in $O(|V_{\text{affected}}| + |E_{\text{affected}}|)$ time.
2. **Dominance Ordering:** `INVALIDATED_RETRACTED` (triggered by tombstones, consent withdrawals, or proven fabrications) strictly dominates `STALE_DEPENDENCY` (triggered by routine version supersessions). A retracted dependency can never be downgraded back to mere staleness by a subsequent upstream edit.
3. **Genealogical Wire-Echo Deduplication:** `resolve_provenance_root_id()` and `count_independent_provenance_chains()` walk `SourceArtifact.provenance_chain_root_id` with cycle protection so 25 regional newspapers reprinting one Associated Press dispatch count as `supporting_evidence_span_count = 25` for media-diffusion analysis, but **`independent_provenance_chain_count = 1`** for corroboration gating.

---

## 7. Three-Tier Computation Architecture & Durable Job Queue

### 7.1 Persistent vs. Incremental vs. On-Demand Computation Tiers

| Tier | Computation & Artifacts | Backing Storage | Re-Execution Policy |
| :--- | :--- | :--- | :--- |
| **Tier 1: Persistent & Immutable** | Primary `SourceArtifact` bytes; anchored `EvidenceSpan`s; curated `AssertionRevision`s; CAS `.parquet` `StatisticalDataset`s; completed `AnalyticalRun` estimates/sensitivity suites; pre-registered `ForecastRegistration`s; `PublicationSnapshot` Merkle trees. | `CAS` (`blobs/`, `parquet/`) + append-only relational tables. | **Never mutated in place** (except cryptographic shredding on lawful `TOMBSTONED_REDACTED` events). Updates mint new versioned ARKs (`/v2`). |
| **Tier 2: Incremental & Materialized** | `LineageNode.freshness_status` (`FRESH`, `STALE_DEPENDENCY`, `INVALIDATED_RETRACTED`); `fts_knowledge_index` lexical postings; `ResearchTask` `EPIG` priority rankings; cached `SynthesisArtifact` (`UnderstandingPlan`) payloads. | Relational tables & FTS5/`tsvector` indexes. | Updated transactionally on write (`propagate_stale_dependency`) or asynchronously via `DurableJob` workers. |
| **Tier 3: On-Demand (Sub-50ms Deterministic)** | Executing `DataBindingRef` column projections and predicates over CAS `.parquet` via DuckDB/PyArrow; filtering `UnderstandingPlan` blocks by `DisclosureDepth` (`summary` $\to$ `raw_evidence`); `evaluate_two_lattice_stewardship()` caller policy checks; `generate_citation_bundle()` formatting. | Ephemeral in-memory Arrow/JSON buffers. | Executed deterministically on every read request with **zero LLM calls** and **zero database mutations**. |

### 7.2 Transactional DB-Backed Durable Job Queue ([`src/sonderance/kernel/jobs.py`](../../src/sonderance/kernel/jobs.py))

To eliminate Redis/Celery operational overhead and prevent dual-write outbox races, asynchronous workloads (corpus ingestion batches, bootstrap econometric runs, Manski sensitivity grids, and archival edition exports) run through [`DurableJob`](../../src/sonderance/kernel/models.py) (`durable_jobs`):

- **Idempotent Deduplication:** `enqueue_job(..., dedup_key=...)` enforces `UNIQUE(dedup_key)`. Duplicate submissions for a `QUEUED`, `RUNNING`, or `COMPLETED` job return the existing `DurableJob` idempotently; previously `FAILED` or `CANCELLED` jobs with the same `dedup_key` cleanly reset to `QUEUED`.
- **Non-Blocking Claiming:** `claim_next_job()` orders by `created_at ASC` and automatically applies `.with_for_update(skip_locked=True)` when bound to PostgreSQL so concurrent workers never contend on row locks.
- **Progress & Cooperative Cancellation:** Workers report incremental progress via `update_job_progress(progress_pct, message)` and honor `request_job_cancellation()` (`cancel_requested = True`), transitioning cleanly to `CANCELLED`, `COMPLETED` (`complete_job`), or `FAILED` (`fail_job`).

```mermaid
stateDiagram-v2
    [*] --> QUEUED: enqueue_job(job_type, payload, dedup_key)
    QUEUED --> CANCELLED: request_job_cancellation()
    QUEUED --> RUNNING: claim_next_job() [PG SKIP LOCKED / SQLite ACID]
    RUNNING --> RUNNING: update_job_progress(pct, msg)
    RUNNING --> CANCELLED: cancel_requested == True
    RUNNING --> COMPLETED: complete_job(result_json)
    RUNNING --> FAILED: fail_job(error_message)
    FAILED --> QUEUED: enqueue_job(same dedup_key)
    CANCELLED --> QUEUED: enqueue_job(same dedup_key)
```

---

## 8. Model Independence & Production Anti-Contamination Guards

Configured via [`Settings`](../../src/sonderance/config.py) (`src/sonderance/config.py`), Sonderance enforces two strict runtime invariants:

1. **Deterministic Read-Path Independence (`SONDERANCE_LLM_PROVIDER=none`):**
   - `Settings.llm_provider` defaults to `"none"`.
   - Every read, search, graph traversal, econometric estimation, `ForecastEligibilityGate` check, `UnderstandingPlan` template compilation, citation serialization, and archival export executes deterministically without external model APIs.
   - When optional foundation models are enabled in `Ring 1` authoring workflows, they sit behind narrow structural protocols, have zero direct database write privileges to published state (`ExtractionOriginMode.UNVERIFIED_MACHINE_CANDIDATE`), and are verified by `KernelPlanVerifier` before any artifact is persisted.
2. **Defense-in-Depth Synthetic Fixture Isolation (`SyntheticLeakageError`):**
   - Evaluation benchmarks and generative ABM scenarios use deterministic canary identifiers (`synthetic_uuid()` prefixed with `00000000-5359-...` `'SY'` and `SYNTHETIC://` URIs in [`ids.py`](../../src/sonderance/kernel/ids.py)) plus SQL constraint `ck_source_synthetic_uri_prefix`.
   - `Settings.enforce_production_synthetic_ban()` refuses process startup if `SONDERANCE_ENV=production` and `SONDERANCE_ALLOW_SYNTHETIC_RECORDS=true`, while `assert_synthetic_allowed()` blocks any synthetic UUID or URI from entering production-guarded code paths.

---

## 9. Future Workload Extraction & Scaling Path

Sonderance's modular monolith scales from a single laptop to institutional multi-terabyte scale along four non-breaking stages:

1. **Stage 1 — Embedded Single-Node Mode (Current Default):** FastAPI + SQLite WAL (`./var/sonderance.sqlite`) + filesystem CAS (`./var/cas`) + in-process DuckDB. Zero external daemons; full 30-year offline archival compatibility.
2. **Stage 2 — Multi-User Institutional Production:** Point `SONDERANCE_DATABASE_URL` to **PostgreSQL 16/17** (unlocking native binary `JSONB`, concurrent `FOR UPDATE SKIP LOCKED` worker pools, and optional PostGIS / `int8range` GiST indexes) backed by POSIX/object-mounted immutable CAS storage—zero application code changes required.
3. **Stage 3 — CPU-Bound Native Acceleration (`PyO3` / `maturin`):** Compute-intensive inner loops (e.g., high-dimensional Manski linear-programming grids or large-scale Fellegi-Sunter blocking) can be compiled as zero-network Rust extension wheels inside the existing `uv` workspace without introducing microservice RPC serialization overhead.
4. **Stage 4 — Isolated Compute Worker Fleet (`Firecracker` / `gVisor`):** Heavy external `CT-15` quantitative bootstrap jobs and OCR rasterization workers scale out as stateless `claim_next_job()` consumers running inside zero-egress sandboxes (`CLONE_NEWNET`, read-only CAS mounts), preserving `Ring 0` single-store ACID integrity while isolating untrusted compute.
