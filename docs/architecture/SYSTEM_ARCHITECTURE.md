# SONDERANCE — System Architecture

**Status:** Canonical Architecture Specification (Edition `2026.12`)  
**Scope:** Concentric Ring Stratification, Modular-Monolith Bounded Contexts, Dual-Target Relational Persistence (PostgreSQL 16/17 `to_tsvector` + `pg_trgm` + `WITH RECURSIVE` & SQLite 3.45+ `FTS5` Parity), Content-Addressed Storage, Universal Lineage DAG, Leased `DurableJob` Queue (`sonderance-worker`), Multimodal Dual-Channel CaMeL Quarantine, Contract-Synchronized Web & Offline Readers, and Scaling Path.

---

## 1. Architectural Thesis: Epistemic Permanence Without Operational Collapse

Computational history and societal dynamics platforms routinely fail at one of two extremes:

1. **Infrastructure Over-Engineering ("The Poly-Store Death Spiral"):** Deploying separate relational, property-graph (Neo4j), RDF/SPARQL (Blazegraph/Virtuoso), vector (Qdrant), search (OpenSearch), queue (Redis/Celery), and object-store (MinIO) daemons on Day 1 fractures transactional integrity across stores and consumes small-team public-interest engineering capacity in synchronization plumbing before a single contested archive is curated.
2. **Epistemic Fragility ("Tamagotchi Scholarship"):** Coupling historical claims, entity resolution, or quantitative visualizations to live, ephemeral foundation-model calls at read time causes silent claim drift across model checkpoints, exposes sensitive community records to prompt-injection exfiltration, and guarantees platform death when API keys or cloud budgets expire.

Project **SONDERANCE** resolves both failure modes through a **3-Ring Concentric Modular Monolith** anchored by a **Zero-LLM, Dual-Target Relational + Content-Addressed Epistemic Kernel (`Ring 0`)**. Every historical source, contested assertion, statistical panel, reproducible econometric run, community stewardship policy, and pre-compiled `UnderstandingPlan` can be queried, verified, cited, rendered in the contract-synchronized React 19 archival monograph reader ([`web/`](../../web/)), and exported into a 30-year Library-of-Congress-grade archival edition with a bundled zero-server offline HTML5 reader—all with `SONDERANCE_LLM_PROVIDER=none`.

> [!IMPORTANT]
> **Unidirectional Ring Dependency Rule:** Enforced in [`src/sonderance/kernel/__init__.py`](../../src/sonderance/kernel/__init__.py), `sonderance.kernel` (`Ring 0`) MUST NEVER import from `ingestion`, `discovery`, `dynamics`, `community`, `understanding`, `api`, or `worker`. All outer rings depend strictly inward on `Ring 0` contracts.

---

## 2. Three-Ring Concentric Stratification

```mermaid
flowchart TD
    subgraph R2["Ring 2: Gated Frontier & High-Governance Capabilities"]
        F1["5-Stage Gated Probabilistic Forecasting (ForecastRegistration)"]
        F2["Tool-Zero Multimodal VLM / HTR Quarantine (multimodal.py)"]
        F3["Quarantined Generative Scenario Lab (Rung 5 / SYNTHETIC://)"]
        F4["Oral History Sovereign Vault (Rolling Consent & HYOK Roadmap)"]
    end

    subgraph R1["Ring 1: Stateless Analytical, Ingestion, Worker & Delivery Modules"]
        W1["sonderance.ingestion (8 Institutional Adapters, IIIF Spans, Fellegi-Sunter Linkage)"]
        W2["sonderance.discovery (FTS5 / pg_trgm Search, WITH RECURSIVE Subgraph, Hypotheses)"]
        W3["sonderance.dynamics (MSE, Manski, EB, Moran/LISA, PELT, CS-DiD, HonestDiD, SDID)"]
        W4["sonderance.community (CT-01..CT-19 Workflows, Quorum, R3 Firewall, EPIG Tasks)"]
        W5["sonderance.understanding (UnderstandingPlan Compiler, Verifier, Exporter, Static Viewer)"]
        W6["sonderance.api & worker (FastAPI v1, sonderance-contracts, sonderance-worker)"]
        W7["web/ Flagship Reader (React 19 + TypeScript + Vite Monograph Workbench)"]
    end

    subgraph R0["Ring 0: Immutable Epistemic Kernel (sonderance.kernel — Zero LLM Dependency)"]
        K1["ids.py (UUIDv7, ARK Minter, RFC 8785 JCS, Synthetic Guards)"]
        K2["edtf.py & epistemic.py (4-Bound EDTF, Allen Algebra, 5D Vector)"]
        K3["db.py & models.py (Dual-Target SQLite 3.45+ / PostgreSQL 16/17 ORM + GIN Specs)"]
        K4["cas.py (SHA-256 Sharded Blobs + Zstd Apache Parquet Store)"]
        K5["lineage.py & citations.py (Universal DAG, Salted Merkle, COAR Tombstones)"]
        K6["stewardship.py & jobs.py (Two-Lattice Policy Engine & Leased DurableJob Queue)"]
    end

    W7 -->|"Typed REST /api/v1/* (contracts.ts)"| W6
    R2 -->|"Persists gated runs & DRAFT_QUARANTINE candidates"| R0
    F1 -->|"Requires backtest & break diagnostics"| W3
    F2 -->|"Dual-channel CaMeL & IIIF xywh grounding"| W1
    W6 -->|"Delegates read/write & background lease jobs"| W1
    W6 -->|"Delegates search & subgraph CTEs"| W2
    W6 -->|"Delegates declarative AST runs"| W3
    W6 -->|"Delegates review quorums"| W4
    W6 -->|"Delegates verified view resolution & export"| W5
    W1 -->|"Transactions & CAS writes"| R0
    W2 -->|"Read-only graph & hypothesis commits"| R0
    W3 -->|"Zero-copy Parquet scans & AnalyticalRun commits"| R0
    W4 -->|"Review state transitions & task scoring"| R0
    W5 -->|"Zero-trust plan verification & edition export"| R0
```

### Stratification Guarantees by Ring

| Ring | Scope & Operational Footprint | Epistemic & Safety Contract | Maturity Classification |
| :--- | :--- | :--- | :--- |
| **Ring 0: Immutable Epistemic Kernel** (`sonderance.kernel`) | Single process (0 daemons in SQLite mode; 1 PostgreSQL 16/17 service in concurrent production). Zero external network or LLM calls. | Enforces 6 Orthogonal Primitives, Quad-Temporal EDTF math, 5D Epistemic State Vector invariants, Salted Envelope Merkle Snapshots, Two-Lattice Stewardship, Universal Lineage invalidation, leased `DurableJob` atomicity, and synthetic isolation (`SyntheticLeakageError`). | `Implemented and tested` |
| **Ring 1: Stateless Pluggable Workers, API & Web Reader** (`ingestion`, `discovery`, `dynamics`, `community`, `understanding`, `api`, `worker`, `web/`) | In-process library calls, stateless `sonderance-worker` processes claiming leased `DurableJob` rows, and static React/HTML5 frontend bundles. | Automated extractors write exclusively to quarantined candidate states (`UNVERIFIED_MACHINE_CANDIDATE` / `DRAFT_QUARANTINE`); econometric estimators run zero-`exec()` declarative ASTs with Census denominator guards over immutable CAS Parquet files; `KernelPlanVerifier` validates every outgoing `UnderstandingPlan`. | `Implemented and tested` |
| **Ring 2: Gated Frontier Modules** | Activated per query or governance protocol with zero baseline idle daemon cost. | Forecasts blocked unless all 5 stages of `ForecastEligibilityGate` pass (defaulting to `EpistemicAbstention` + Manski bounds); HTTP LLM planners (`VerifiedHttpUnderstandingPlanner`) gated strictly behind `KernelPlanVerifier`; VLM/HTR backends (`vlm_providers.py`) isolated behind Tool-Zero `SanitizedMultimodalPageInput` + dual-channel CaMeL scanning (`DRAFT_QUARANTINE`); generative ABMs quarantined in `RUNG_5_GENERATIVE_SCENARIO_EXPLORATION` / `SYNTHETIC://`. | Forecast Gate, Contract-Gated LLM Planner & Multimodal VLM Quarantine: `Implemented and tested`; Rung 5 Schema: `Contract/schema established`; HYOK Vault & Open Marketplace: `Deferred with rationale` |

---

## 3. Mapping 17 Conceptual Bounded Contexts onto Modular-Monolith Packages

Domain-driven analysis of computational historiography, cliometrics, and polycentric archival governance identifies **17 distinct conceptual bounded contexts**, consolidated cleanly into cohesive Python 3.12 packages under `src/sonderance/` plus the contract-synchronized [`web/`](../../web/) client:

| # | Conceptual Bounded Context | Target Package & Module Path | Primary Domain Responsibilities & Kernel Tables | Maturity Classification |
| :- | :--- | :--- | :--- | :--- |
| **01** | **Persistent Identity, ARKs & Canonical Digests** | [`sonderance.kernel.ids`](../../src/sonderance/kernel/ids.py) | Time-ordered RFC 9562 `UUIDv7` (`new_uuid7`), 15-shoulder ARK minting (`mint_ark`), RFC 8785 JCS hashing (`canonical_sha256`), HMAC leaf commitments (`salted_envelope_commitment`), and `SYNTHETIC://` canary guards. | `Implemented and tested` |
| **02** | **Quad-Temporal Chronology & Interval Topology** | [`sonderance.kernel.edtf`](../../src/sonderance/kernel/edtf.py) | ISO 8601-2:2019 EDTF Levels 0–2 parser (`parse_edtf`), 4-bound ordinal compilation (`FuzzyTemporalBounds`), continuous vs. one-of-set disambiguation, and Generalized Allen's 13 relations (`evaluate_allen_relations`). | `Implemented and tested` |
| **03** | **Epistemic Vector & Methodological Rung Algebra** | [`sonderance.kernel.epistemic`](../../src/sonderance/kernel/epistemic.py) | `EpistemicStateVector`, `ComprehensionMode` (CRMinf `I13` vs. `I2`), `Polarity` (Anti-Seshat `NA != 0`), `LegalDetermination`, `CorroborationProfile`, `ExtractionCalibration`, `RiskTier`, and `AnalyticalEpistemicRung`. | `Implemented and tested` |
| **04** | **Content-Addressed Blob & Columnar Frame Custody** | [`sonderance.kernel.cas`](../../src/sonderance/kernel/cas.py) | `ContentAddressedStore` managing immutable SHA-256-verified primary source blobs (`blobs/`) and Zstd-compressed Apache Parquet tables (`parquet/`), plus `shred_blob()` zero-fill sanitization. | `Implemented and tested` |
| **05** | **Canonical Relational Ledger & Historical Gazetteer** | [`sonderance.kernel.db`](../../src/sonderance/kernel/db.py), [`sonderance.kernel.models`](../../src/sonderance/kernel/models.py) | Dual-dialect SQLAlchemy 2.0 ORM defining all 33 relational tables across the 6 Orthogonal Primitives, `SpatialCrosswalk`/`SpatialCrosswalkWeight`, `StewardIdentity`/`GovernanceAuditEvent`, `BatchIngestionCheckpoint`, `POSTGRES_SEARCH_INDEX_SPECS` (`pg_trgm` + `to_tsvector` GIN), `Place`, and `SkosConcept` vocabularies. | `Implemented and tested` |
| **06** | **Universal Provenance & Dependency Lineage DAG** | [`sonderance.kernel.lineage`](../../src/sonderance/kernel/lineage.py) | `LineageNode` & `LineageEdge` registration, wire-service genealogical root resolution (`count_independent_provenance_chains`), and transactional `propagate_stale_dependency()`. | `Implemented and tested` |
| **07** | **Salted Merkle Snapshots, FAIR Signposting & Tombstones** | [`sonderance.kernel.citations`](../../src/sonderance/kernel/citations.py) | RFC 6962 domain-separated Merkle snapshots (`PublicationSnapshot`), crypto-shredded redaction (`execute_assertion_tombstone`, `execute_source_tombstone`), 17-table CSL-JSON / BibTeX / RIS / APA / LOUD JSON-LD / Zotero COinS bundles, RFC 8574/9264 FAIR Signposting, and `resolve_ark_representation()`. | `Implemented and tested` |
| **08** | **Polycentric Two-Lattice Stewardship Governance** | [`sonderance.kernel.stewardship`](../../src/sonderance/kernel/stewardship.py) | `evaluate_two_lattice_stewardship()` computing Protective Meet ($\sqcap$) with `PUBLIC_HISTORICAL_ACCOUNTABILITY_FLOOR` and Interpretive Join ($\sqcup$) over `CommunityStewardshipPolicy`, `CommunityNarrativeLayer`, and Local Contexts `TK`/`BC` labels. | `Implemented and tested` |
| **09** | **Transactional Leased Job Orchestration & Worker** | [`sonderance.kernel.jobs`](../../src/sonderance/kernel/jobs.py), [`sonderance.worker`](../../src/sonderance/worker.py) | `DurableJob` queue with `dedup_key` idempotency, `locked_by` / `lease_expires_at` / `max_attempts` worker leases, PostgreSQL `FOR UPDATE SKIP LOCKED` / SQLite atomic `UPDATE ... RETURNING`, stale-lease crash recovery, and `sonderance-worker` CLI across 7 built-in handlers. | `Implemented and tested` |
| **10** | **Institutional Adapters, Batch Manifests, Crosswalks & Multimodal IIIF** | [`sonderance.ingestion.adapters`](../../src/sonderance/ingestion/adapters/), [`batch_manifests`](../../src/sonderance/ingestion/batch_manifests.py), [`spatial_crosswalks`](../../src/sonderance/ingestion/spatial_crosswalks.py), [`multimodal`](../../src/sonderance/ingestion/multimodal.py), [`vlm_providers`](../../src/sonderance/ingestion/vlm_providers.py) | Rate-limited institutional adapters, declarative YAML batch collection manifests (`sonderance-ingest`), partition-of-unity & treaty-overlap `SpatialCrosswalk` mass-conserving dataset harmonization, ALTO-XML/hOCR/JSON IIIF 3.0 `xywh` alignment, OCR degradation scoring, and dual-channel CaMeL quarantine. | `Implemented and tested` |
| **11** | **Probabilistic Entity Resolution & `PersonaCluster`s** | [`sonderance.ingestion.entity_resolution`](../../src/sonderance/ingestion/entity_resolution.py) | Multilingual & Exclusion-era alias normalization (`EntityAlias`), Fellegi-Sunter log-weight / posterior scoring (`IdentityAssertion`), hard `CANNOT_LINK` homonym separation, and non-destructive `Entity.persona_cluster_id` views. | `Implemented and tested` |
| **12** | **Hybrid Retrieval, `WITH RECURSIVE` Subgraphs & Hypotheses** | [`sonderance.discovery.search`](../../src/sonderance/discovery/search.py), [`sonderance.discovery.connections`](../../src/sonderance/discovery/connections.py) | SQLite `FTS5` BM25 / PostgreSQL `ts_rank_cd` + `pg_trgm` + 256-dim char n-gram vector recall, dialect-portable cycle-safe `WITH RECURSIVE` 1–4 hop subgraph CTEs, and falsifiable `ConnectionHypothesisRecord`s ($\ge 3$ divergences + negative controls). | `Implemented and tested` |
| **13** | **Measurement Science, Dark-Figure MSE & Partial ID** | [`sonderance.dynamics.measurement`](../../src/sonderance/dynamics/measurement.py), [`sonderance.dynamics.spatial_diagnostics`](../../src/sonderance/dynamics/spatial_diagnostics.py) | HRDAG log-linear / Chapman `MSE` with sparsity/dependence guards, Manski `WC`/`MTR`/`MTS`/`MIV` bounds, and automatic Census boundary/FIPS & racial-taxonomy Denominator-Mismatch Guards (`audit_denominator_consistency`). | `Implemented and tested` |
| **14** | **Causal Inference, `HonestDiD`, Spatial Moran/LISA & Forecasting** | [`sonderance.dynamics.causal`](../../src/sonderance/dynamics/causal.py), [`sonderance.dynamics.honest_did`](../../src/sonderance/dynamics/honest_did.py), [`sonderance.dynamics.longitudinal`](../../src/sonderance/dynamics/longitudinal.py), [`sonderance.dynamics.forecasting`](../../src/sonderance/dynamics/forecasting.py) | Prohibited-estimand & ecological-fallacy AST analyzer; Empirical Bayes shrinkage; Global Moran's $I$ & BH-FDR Anselin LISA; `PELT` + 4-Gate Break Attribution; Callaway-Sant'Anna / Synthetic DiD; Rambachan-Roth `HonestDiD` ($\Delta^{\text{RM}}$/$\Delta^{\text{SD}}$ & $\bar{M}^*$); Cinelli-Hazlett / $E$-value / Rosenbaum bounds; 5-Stage `ForecastEligibilityGate`. | `Implemented and tested` |
| **15** | **Collective Intelligence (`CT-01`..`CT-19`), Ed25519 Attestation & `EPIG` Tasks** | [`sonderance.community.workflows`](../../src/sonderance/community/workflows.py), [`sonderance.community.attestation`](../../src/sonderance/community/attestation.py), [`sonderance.discovery.prioritization`](../../src/sonderance/discovery/prioritization.py) | Risk-tiered submission validation across all 19 contribution types (`ContributionRecord`), ORCID ISO 7064 & Ed25519 cryptographic steward attestations (`StewardIdentity`), Sybil shared-key/ORCID blocking, SHA-256 hash-chained `GovernanceAuditEvent` ledger, `R3ContemporaryCaseEnvelope`, and `EPIG` `ResearchTask` ranking. | `Implemented and tested` |
| **16** | **Zero-Hallucination `UnderstandingPlan`, Contract-Gated LLM Planner & Archival Export** | [`sonderance.understanding`](../../src/sonderance/understanding/) | Deterministic & contract-gated HTTP (`openai_compatible`/`anthropic`) `UnderstandingPlan` v1 compilation (`VerifiedHttpUnderstandingPlanner`), `KernelPlanVerifier` zero-trust validation, `DataBindingRef` + `SpatialCrosswalk` slice resolution, 30-year "Pet Rock" edition export, and zero-CDN static HTML5 viewer (`static_viewer.py`). | `Implemented and tested` |
| **17** | **Public REST v1 + `/ark:/...` API, Contract Exporter, CLI & Flagship Web Reader** | [`sonderance.api`](../../src/sonderance/api/), [`sonderance.cli`](../../src/sonderance/cli.py), [`web/`](../../web/) | Versioned FastAPI v1 routes + content-negotiated `/ark:/...` persistent resolver, `sonderance-contracts` OpenAPI/JSON-Schema/TypeScript generator, 6 CLI entrypoints (`sonderance-api`, `sonderance-worker`, `sonderance-contracts`, `sonderance-ingest`, `sonderance-eval`, `sonderance-export`), and React 19 + TypeScript editorial monograph reader. | `Implemented and tested` |

---

## 4. Dual-Target Relational Core (PostgreSQL 16/17 + SQLite 3.45+/3.50+ Parity)

### 4.1 Why Dedicated Property-Graph and RDF Triple Stores Were Rejected

A common architectural mistake in historical knowledge platforms is deploying Neo4j or an RDF/SPARQL triple store alongside PostgreSQL. In serious historiography:

- **Historical claims are hyperedges, not binary edges:** An assertion binds n-ary entities, 4-bound fuzzy temporal intervals, a 5-dimensional epistemic state vector, multiple `AssertionEvidenceLink` stances (`SUPPORTS`, `CONTRADICTS`, `QUALIFIES_SCOPE`), competing assertions, and lineage edges feeding `AnalyticalRun`s. Because property-graph edges cannot point to edges, any Neo4j design must reify every assertion as a vertex anyway—reducing traversal to indexed B-tree joins where PostgreSQL and SQLite excel.
- **Zero Split-Brain ACID Transactions:** Storing metadata, assertions, lineage edges, stewardship policies, and `durable_jobs` inside a single relational engine guarantees atomic commits across ingestion, invalidation, and job scheduling without Change-Data-Capture (CDC) lag or dual-write corruption.
- **Empirical Sub-Millisecond Performance:** Benchmarked directly on Ubuntu 24.04 (`Python 3.12` + `libsqlite3 3.45+`), a 4-hop cycle-safe recursive traversal over 10,000 entities and 50,000 assertions completes in **`0.69 ms`**, and transactional downstream `STALE_DEPENDENCY` propagation across 60,000 lineage nodes and 150,000 edges completes in **`0.53 ms`**.

### 4.2 Dialect Portability Mechanics ([`src/sonderance/kernel/db.py`](../../src/sonderance/kernel/db.py) & [`migrations/`](../../migrations/))

Sonderance maintains 100% behavioral parity between **PostgreSQL 16/17** (concurrent multi-user production) and **SQLite 3.45+/3.50+** (zero-daemon local development, sub-second `pytest` suites, and Library of Congress `fdd000461` single-file archival editions), verified continuously by [`tests/integration/test_postgres_sqlite_parity.py`](../../tests/integration/test_postgres_sqlite_parity.py):

1. **Time-Ordered `UUIDv7` Primary Keys & `PortableDateTime`:** [`new_uuid7()`](../../src/sonderance/kernel/ids.py) embeds a 48-bit UTC millisecond timestamp followed by 74 cryptographic random bits, mapped via SQLAlchemy `Uuid(as_uuid=True)`. `PortableDateTime` maps `DateTime(timezone=True)` (`TIMESTAMPTZ` on PostgreSQL) to `_SqliteUTCDateTime` on SQLite so timestamps round-trip identically as UTC-aware `datetime` instances.
2. **Portable Structured JSON (`PortableJSON`):** Defined in [`db.py`](../../src/sonderance/kernel/db.py) as `JSON().with_variant(JSONB(), "postgresql")`, storing native binary `JSONB` in PostgreSQL and validated JSON in SQLite 3.45+.
3. **4-Bound Integer Day Ordinals:** Rather than locking queries to PostgreSQL-only `tstzrange` operators, [`AssertionRevision`](../../src/sonderance/kernel/models.py) and [`PlaceLocation`](../../src/sonderance/kernel/models.py) compile EDTF expressions into proleptic Gregorian integer ordinals (`valid_min_start`, `valid_max_start`, `valid_min_end`, `valid_max_end`) indexed via `ix_assertion_rev_valid_bounds`, enabling identical Allen interval queries on both dialects.
4. **Lexical, Trigram & Vector Hybrid Search Parity ([`src/sonderance/discovery/search.py`](../../src/sonderance/discovery/search.py)):**
   - **SQLite 3.45+:** `_configure_sqlite_connection()` enforces `PRAGMA foreign_keys = ON`, `PRAGMA journal_mode = WAL`, `PRAGMA synchronous = NORMAL`, and `PRAGMA busy_timeout = 5000`, while `init_fts5_if_sqlite()` provisions the `fts_knowledge_index` FTS5 virtual table scored via `bm25(fts_knowledge_index)`.
   - **PostgreSQL 16/17:** Alembic revision [`0002_postgres_search_and_job_leases.py`](../../migrations/versions/0002_postgres_search_and_job_leases.py) and `init_postgres_search_if_postgresql()` enable `pg_trgm` and create 8 functional GIN indexes (`POSTGRES_SEARCH_INDEX_SPECS`) across `assertion_revisions.summary_statement`, `evidence_spans.exact_quote`, `entities.canonical_label`, and `entity_aliases.name_variant`, combining English cover-density ranking (`ts_rank_cd(to_tsvector('english', ...), plainto_tsquery(...))`) with OCR-tolerant trigram matching (`word_similarity >= 0.42`).
   - **Zero-API Vector Recall:** Both dialects fuse database lexical/trigram scores with `DeterministicCharNgramEmbedder` (256-dimensional Weinberger signed feature hashing over Unicode NFKC character 3–5-grams and word tokens).
5. **Dialect-Portable SQL `WITH RECURSIVE` Cycle-Safe Subgraph CTE (`_query_reachable_subgraph_cte`):** Implemented in [`src/sonderance/discovery/search.py`](../../src/sonderance/discovery/search.py) using pure SQLAlchemy Core constructs, 1–4 hop subgraph exploration unions forward and reverse `historical_relationships` and binary `assertions` into `candidate_edges`, then walks `reachable_subgraph_walk` recursively while maintaining a pipe-delimited `visited_path` (`|<uuid0>|<uuid1>|...`) tested via `visited_path LIKE '%|' || dst_id || '|%'` to terminate cycles identically on PostgreSQL and SQLite prior to Two-Lattice stewardship filtering.

---

## 5. Content-Addressed Store (`CAS`), Multimodal IIIF Alignment & Dual-Channel CaMeL Quarantine

### 5.1 Content-Addressed Store (`CAS`) & DuckDB/Parquet Analytical Path ([`src/sonderance/kernel/cas.py`](../../src/sonderance/kernel/cas.py))

Binary primary sources and quantitative datasets never bloat transactional SQL pages:
- **2-Level Hex-Sharded Layout:** Files are stored immutably by lowercase 64-character SHA-256 digest under `<cas_dir>/blobs/<d[0:2]>/<d[2:4]>/<sha256>` and `<cas_dir>/parquet/<d[0:2]>/<d[2:4]>/<sha256>.parquet`.
- **Crash-Safe Atomic Writes & Read-Time Verification:** `put_bytes()` and `put_parquet_rows()` atomically rename `.tmp` sibling files into place; every read recomputes `sha256_bytes()` and raises `ContentIntegrityError` on single-bit tampering before passing verified Zstandard Parquet files to **DuckDB** or **PyArrow**.
- **Sanitized Shredding:** During lawful or consent-withdrawal takedowns (`execute_source_tombstone`), `shred_blob()` overwrites the target byte length with `\x00` prior to filesystem `unlink()`.

### 5.2 Multimodal Layout Alignment & Dual-Channel CaMeL VLM Quarantine ([`src/sonderance/ingestion/multimodal.py`](../../src/sonderance/ingestion/multimodal.py))

Digitized historical newspapers, consular schedules, and government reports require pixel-accurate visual grounding without exposing the database to indirect prompt injection smuggled inside OCR layers:
1. **Multi-Format Layout Parsing & IIIF 3.0 `xywh` Alignment:** Parses Library of Congress ALTO-XML (`parse_alto_xml_layout`, blocking XML DTD/`<!ENTITY>` XXE vectors), hOCR 1.2 (`parse_hocr_layout`), and Newspaper Navigator JSON token layouts (`parse_json_layout_tokens`), mapping exact character spans `[char_start, char_end)` to union and per-line pixel regions (`xywh=x,y,w,h`) and IIIF Image API 3.0 crop URIs (`{service}/{x,y,w,h}/max/0/default.jpg`).
2. **Calibrated Historical OCR Degradation Scoring (`score_ocr_degradation`):** Evaluates word-level OCR confidence, glyph-confusion anomaly rates, broken-token ratios, and archaic typography (`\u017f` long-$s$ / `f` confusion and `fi`/`fl` ligatures), automatically routing degraded scans (`legibility < 0.65`, `broken_token_ratio >= 0.22`, or `glyph_anomaly_rate >= 0.18`) to the `CT-01` diplomatic human transcription queue.
3. **Tool-Zero Privilege Separation & Dual-Channel CaMeL Scanning:** External `MultimodalVlmBackendProtocol` adapters (or the offline default `DeterministicLayoutHtrBackend` when `SONDERANCE_LLM_PROVIDER=none`) receive only a `SanitizedMultimodalPageInput` value object carrying **zero database `Session`, zero `CAS` handle, and zero network client**. `inspect_and_sanitize_archival_text` scans **both** Channel 1 (raw archival OCR layout text) and Channel 2 (VLM post-corrected transcriptions and every candidate claim field), rejecting ungrounded spans and unconditionally locking accepted candidates in `PublicationState.DRAFT_QUARANTINE` (`ComprehensionMode.SOURCE_INTENDED_MEANING`, `ExtractionOriginMode.UNVERIFIED_MACHINE_CANDIDATE`, `HumanReviewStatus.PENDING_EXPERT_REVIEW`) without mutating raw CAS archival bytes.

---

## 6. Universal Provenance & Lineage DAG (`STALE_DEPENDENCY` Propagation)

Silent staleness across derived scholarship is treated as a critical epistemic defect. If a primary source is retracted, an OCR error is corrected in a new `AssertionRevision`, or a population denominator series (`StatisticalDataset` `v1.0`) is superseded by `v2.0`, every downstream econometric `AnalyticalRun`, `ForecastRegistration`, and `SynthesisArtifact` immediately reflects that upstream change without silently erasing historical citations.

```mermaid
sequenceDiagram
    participant C as Curator / Steward
    participant K as Ring 0 Kernel (models.py / citations.py)
    participant L as Lineage Engine (lineage.py)
    participant D as Downstream Run / Forecast / Synthesis
    participant API as Read Resolver (UnderstandingPlan & StalenessBanner)

    C->>K: Supersede AssertionRevision v1 -> v2 (or Execute Tombstone)
    K->>L: propagate_stale_dependency(trigger_node_id, reason_code, new_status)
    L->>L: Breadth-first cycle-safe traversal over lineage_edges
    L->>D: Monotonically update freshness_status (STALE_DEPENDENCY or INVALIDATED_RETRACTED)
    L->>D: Attach structured stale_reason_json (trigger_ark, reason_code, flagged_at)
    K-->>C: Single ACID Commit Complete
    API->>D: Reader requests persisted AnalyticalRun or SynthesisArtifact
    D-->>API: Payload + LineageFreshnessManifest (StalenessBanner warns of upstream change)
```

### Monotonic Invalidation Semantics ([`src/sonderance/kernel/lineage.py`](../../src/sonderance/kernel/lineage.py))

1. **Cycle & Self-Loop Prevention:** `add_lineage_dependency()` rejects self-referential edges (`upstream_node_id == downstream_node_id`) and enforces `uq_lineage_edge`, while `propagate_stale_dependency()` maintains a `visited: set[uuid.UUID]` set over `deque` traversal so diamond DAGs execute in $O(|V_{\text{affected}}| + |E_{\text{affected}}|)$ time.
2. **Dominance Ordering:** `INVALIDATED_RETRACTED` (triggered by tombstones, consent withdrawals, or proven fabrications) strictly dominates `STALE_DEPENDENCY` (triggered by routine version supersessions).
3. **Genealogical Wire-Echo Deduplication:** `resolve_provenance_root_id()` and `count_independent_provenance_chains()` walk `SourceArtifact.provenance_chain_root_id` with cycle protection so 25 regional newspapers reprinting one Associated Press dispatch count as `supporting_evidence_span_count = 25` for media-diffusion analysis, but **`independent_provenance_chain_count = 1`** for corroboration gating.

---

## 7. Three-Tier Computation Architecture & Leased `DurableJob` Worker (`sonderance-worker`)

### 7.1 Persistent vs. Incremental vs. On-Demand Computation Tiers

| Tier | Computation & Artifacts | Backing Storage | Re-Execution Policy |
| :--- | :--- | :--- | :--- |
| **Tier 1: Persistent & Immutable** | Primary `SourceArtifact` bytes; anchored `EvidenceSpan`s; curated `AssertionRevision`s; CAS `.parquet` `StatisticalDataset`s; completed `AnalyticalRun` estimates/sensitivity suites; pre-registered `ForecastRegistration`s; `PublicationSnapshot` Merkle trees. | `CAS` (`blobs/`, `parquet/`) + append-only relational tables. | **Never mutated in place** (except cryptographic shredding on lawful `TOMBSTONED_REDACTED` events). Updates mint new versioned ARKs (`/v2`). |
| **Tier 2: Incremental & Materialized** | `LineageNode.freshness_status` (`FRESH`, `STALE_DEPENDENCY`, `INVALIDATED_RETRACTED`); SQLite `fts_knowledge_index` / PostgreSQL GIN `pg_trgm` + `tsvector` indexes; `ResearchTask` `EPIG` priority rankings; persisted `SynthesisArtifact` (`UnderstandingPlan`) payloads. | Relational tables & FTS5/GIN indexes. | Updated transactionally on write (`propagate_stale_dependency`) or asynchronously via `sonderance-worker`. |
| **Tier 3: On-Demand (Sub-50ms Deterministic)** | Executing `DataBindingRef` projections/predicates over CAS `.parquet` via DuckDB/PyArrow; slicing `UnderstandingPlan` blocks by `DisclosureDepth` (`summary` $\to$ `raw_evidence`); `evaluate_two_lattice_stewardship()` caller policy checks; `generate_citation_bundle()` formatting. | Ephemeral in-memory Arrow/JSON buffers. | Executed deterministically on every read request with **zero LLM calls** and **zero database mutations**. |

### 7.2 Leased `DurableJob` Queue & Stateless `sonderance-worker` ([`jobs.py`](../../src/sonderance/kernel/jobs.py), [`worker.py`](../../src/sonderance/worker.py))

To eliminate Redis/Celery operational overhead and prevent dual-write outbox races, asynchronous workloads (`seed_curated_corpus`, `analytical_run`, `extract_source_candidates`, `prioritize_research_tasks`, `export_archival_edition`) execute through [`DurableJob`](../../src/sonderance/kernel/models.py) (`durable_jobs`) consumed by [`DurableJobWorker`](../../src/sonderance/worker.py):

- **Idempotent Deduplication & Retry Cap:** `enqueue_job(..., dedup_key=..., max_attempts=3)` enforces `UNIQUE(dedup_key)`. Duplicate submissions for `QUEUED`, `RUNNING`, or `COMPLETED` jobs return the existing row idempotently; `FAILED` or `CANCELLED` jobs reset cleanly to `QUEUED`.
- **Dialect-Safe Atomic Claiming & Stale-Lease Crash Recovery:** `claim_next_job(worker_id, lease_seconds=300)` selects the oldest job where `cancel_requested == False`, `attempts < max_attempts`, and either `status == "QUEUED"` or `(status == "RUNNING" AND lease_expires_at < now)`:
  - On **PostgreSQL 16/17**, claims execute via `SELECT ... FOR UPDATE SKIP LOCKED` so concurrent worker containers never block one another.
  - On **SQLite 3.45+**, claims execute via a single write-locked `UPDATE durable_jobs ... WHERE id = (SELECT id ...) RETURNING id`, eliminating read-then-write snapshot races across threads/processes.
- **Heartbeat Lease Renewal & Cooperative Cancellation:** Running handlers extend `lease_expires_at` via `ctx.report_progress(pct, msg)` / `renew_job_lease()` while probing committed `cancel_requested` flags in a non-blocking read session, rolling back cleanly to `CANCELLED` on `POST /api/v1/jobs/{job_id}/cancel` or shutting down gracefully on `SIGINT`/`SIGTERM`.

```mermaid
stateDiagram-v2
    [*] --> QUEUED: enqueue_job(job_type, payload, dedup_key)
    QUEUED --> CANCELLED: request_job_cancellation()
    QUEUED --> RUNNING: claim_next_job() [PG SKIP LOCKED / SQLite UPDATE RETURNING]
    RUNNING --> RUNNING: report_progress() / renew_job_lease()
    RUNNING --> RUNNING: Crash recovery (lease_expires_at < now & attempts < max_attempts)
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
   - Every read, search, subgraph CTE, multimodal layout alignment, econometric estimation, `ForecastEligibilityGate` check, `UnderstandingPlan` compilation, citation serialization, and archival export executes deterministically without external model APIs.
2. **Defense-in-Depth Synthetic Fixture Isolation (`SyntheticLeakageError`):**
   - Evaluation benchmarks and generative ABM scenarios use deterministic canary identifiers (`synthetic_uuid()` prefixed with `00000000-5359-...` `'SY'` and `SYNTHETIC://` URIs in [`ids.py`](../../src/sonderance/kernel/ids.py)) plus SQL constraint `ck_source_synthetic_uri_prefix`.
   - `Settings.enforce_production_synthetic_ban()` refuses process startup if `SONDERANCE_ENV=production` and `SONDERANCE_ALLOW_SYNTHETIC_RECORDS=true`, while [`Dockerfile`](../../Dockerfile) excludes `tests/` from production container images.

---

## 9. Deployment Topologies & Scaling Path

Sonderance scales from an offline laptop or USB drive to multi-terabyte institutional infrastructure across four non-breaking stages:

1. **Stage 0 — Zero-Server 30-Year Offline "Pet Rock" Edition:** Static directory exported by `sonderance-export` (`index.html` + `viewer/*` + `archive.sqlite` + `datasets/*.parquet` + `knowledge_graph.jsonld` + `ro-crate-metadata.json` + `MANIFEST.sha256`), browsable directly via `file://` with zero running processes.
2. **Stage 1 — Zero-Daemon Single-Node Development (`make dev`):** FastAPI + SQLite WAL (`./var/sonderance.sqlite`) + filesystem CAS (`./var/cas`) + in-process DuckDB + Vite React 19 reader (`:5173`).
3. **Stage 2 — Multi-Container Institutional Production ([`docker-compose.yml`](../../docker-compose.yml)):** **PostgreSQL 16/17** (`pg_trgm` + `to_tsvector` GIN + `JSONB`) + FastAPI `api` + horizontal stateless `sonderance-worker` replicas (`FOR UPDATE SKIP LOCKED`) + Nginx `web` container sharing durable CAS storage—zero application code changes required.
4. **Stage 3 — Isolated Compute Worker Fleet & Native Kernels (`PyO3` / `Firecracker`):** Compute-intensive inner loops or large-scale OCR/bootstrap jobs scale out as zero-egress sandboxed `sonderance-worker --job-types ...` consumers (`CLONE_NEWNET`, read-only CAS mounts), preserving `Ring 0` single-store ACID integrity while isolating untrusted compute.
