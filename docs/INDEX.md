# SONDERANCE — Central Documentation Index & Capability Maturity Map

Welcome to the canonical technical, methodological, and governance documentation for **Project SONDERANCE** (*Edition `2026.12`*) — public-interest computational historical intelligence and societal dynamics infrastructure.

---

## 1. Documentation Navigation Topology

```mermaid
flowchart LR
    Idx["docs/INDEX.md (You Are Here)"]
    Found["Founding Charter (README.md, FOUNDATION.md)"]
    Res["Research & Methods (RESEARCH_SYNTHESIS, SCIENTIFIC_METHODS, DATA_SOURCE_AUDIT)"]
    Arch["System & Domain Architecture (6 Core Specs)"]
    Gov["Governance & Safety (INTEGRITY_AND_SAFETY.md)"]
    ADR["Architecture Decision Records (ADR-001 .. ADR-008)"]
    Eval["Evaluation Harness (EVALUATION_FRAMEWORK.md)"]
    Ops["Developer Operations & Contributing (DEVELOPMENT, CONTRIBUTING, SECURITY)"]

    Idx --> Found
    Idx --> Res
    Idx --> Arch
    Idx --> Gov
    Idx --> ADR
    Idx --> Eval
    Idx --> Ops
    Res --> Arch
    ADR --> Arch
    Gov --> Arch
    Arch --> Eval
    Arch --> Ops
```

---

## 2. Complete Documentation Catalog

### I. Founding Vision & Constitutional Charter
- **[`README.md`](../README.md)** — Repository entry point, quickstart commands, and architecture overview.
- **[`docs/FOUNDATION.md`](./FOUNDATION.md)** — Intellectual mission, scope boundaries, core epistemological commitments, and the 16 Mandatory Ethical & Epistemic Principles.

### II. Multidisciplinary Research & Source Audit (`docs/research/`)
- **[`docs/research/RESEARCH_SYNTHESIS.md`](./research/RESEARCH_SYNTHESIS.md)** — Critical synthesis across historiography, archival knowledge representation, historical NLP, cliometrics, collective intelligence, and independent red-team findings.
- **[`docs/research/SCIENTIFIC_METHODS.md`](./research/SCIENTIFIC_METHODS.md)** — Mathematical formulations for EDTF interval algebra, Fellegi-Sunter linkage, HRDAG MSE, Manski partial identification, Clayton-Kaldor EB shrinkage, `PELT` breaks, Callaway-Sant'Anna / Synthetic DiD, sensitivity bounds, and `EPIG` active learning.
- **[`docs/research/DATA_SOURCE_AUDIT.md`](./research/DATA_SOURCE_AUDIT.md)** — Live-verified audit of primary archival, statutory, census, victimization-survey, and administrative data sources across Tier-1/Tier-2 open endpoints and Tier-3 restricted partner ecosystems.

### III. System, Domain & Contract Architecture (`docs/architecture/`)
- **[`docs/architecture/SYSTEM_ARCHITECTURE.md`](./architecture/SYSTEM_ARCHITECTURE.md)** — 3-Ring Concentric Stratification (`Ring 0` Kernel, `Ring 1` Workers/API, `Ring 2` Gated Frontier), 17 bounded contexts mapped onto 7 modular-monolith packages, Dual-Target PostgreSQL/SQLite persistence, `CAS`, Universal Lineage DAG, `DurableJob` queue, and `SONDERANCE_LLM_PROVIDER=none` guarantee.
- **[`docs/architecture/KNOWLEDGE_MODEL.md`](./architecture/KNOWLEDGE_MODEL.md)** — Why a single `Assertion` primitive fails; the **6 Orthogonal Primitives**; Factoid + CIDOC CRMinf v1.2.1 (`SOURCE_INTENDED_MEANING` vs. `EVALUATED_HISTORICAL_ASSERTION`); the **5D Epistemic State Vector**; **Quad-Temporal EDTF** + Allen's Interval Algebra; 9-Tier `SpatialPrecision` gazetteer; SKOS-XL reparative terminology; W3C Web Annotation + IIIF 3.0; and ARK PIDs + Salted Envelope Merkle Snapshots.
- **[`docs/architecture/SOCIETAL_DYNAMICS.md`](./architecture/SOCIETAL_DYNAMICS.md)** — Observation-process non-identifiability, zero-`exec()` Declarative `AnalyticalSpec` AST, Prohibited Estimand & Ecological Fallacy Static Analyzer, HRDAG MSE & Manski bounds, Empirical Bayes & `PELT` + 4-Gate Measurement Break Attribution, Callaway-Sant'Anna / Synthetic DiD + sensitivity suite, 5-Stage `ForecastEligibilityGate`, and quarantine of societal world-models / ABMs.
- **[`docs/architecture/COLLECTIVE_INTELLIGENCE.md`](./architecture/COLLECTIVE_INTELLIGENCE.md)** — All 19 Contribution Types (`CT-01`–`CT-19`), monotonic `RiskTier`s (`R0`–`R3`), independent reviewer quorum state machine, plural scholarly disagreement preservation, `EPIG` + Burt structural-hole `ResearchTask` prioritization, and the **Asymmetric Two-Lattice Polycentric Stewardship Policy Engine**.
- **[`docs/architecture/PUBLIC_INTERACTION_CONTRACTS.md`](./architecture/PUBLIC_INTERACTION_CONTRACTS.md)** — Versioned `/api/v1` REST contracts, caching/pagination/async jobs, aesthetic-agnostic `UnderstandingPlan` v1 grammar (`DataBindingRef`, `AnchoredTextRun`, `GrammarVisualBlock`, `RelationalSubgraphBlock`, `EvidentiaryDisputeBlock`, `AbstentionDiagnosticBlock`), 4-tier `DisclosureDepth`, `KernelPlanVerifier`, and 30-Year "Pet Rock" Archival Editions.
- **[`docs/architecture/FRONTEND_INTEGRATION.md`](./architecture/FRONTEND_INTEGRATION.md)** — Aesthetic-agnostic integration guide for frontend clients consuming `UnderstandingPlan` v1, progressive disclosure tiers, Manski partial-identification rendering rules, and trauma-informed media gates.

### IV. Governance, Ethics, Privacy & Security (`docs/governance/`)
- **[`docs/governance/INTEGRITY_AND_SAFETY.md`](./governance/INTEGRITY_AND_SAFETY.md)** — Jurisdictional legal-review notice, 1:1 traceability of all 16 Mandatory Principles (`P01`–`P16`) to code invariants, `R3ContemporaryCaseEnvelope` defamation/fair-report firewall, living-person PII & Tier-3 domain protections, COAR cryptographic tombstoning, and the `STRIDE + Epistemic` threat model (CaMeL prompt-injection defense, anti-citogenesis/wire-echo, Sybil/capture resistance, and zero-`exec()` isolation).

### V. Architecture Decision Records (`docs/adr/`)
- **[`ADR-001`](./adr/ADR-001-three-ring-modular-monolith-and-python-stack.md)** — Three-Ring Concentric Modular Monolith and Python 3.12 Stack.
- **[`ADR-002`](./adr/ADR-002-dual-target-relational-core-over-graph-and-triple-stores.md)** — Dual-Target Relational Core (PostgreSQL + SQLite) Over Dedicated Graph and RDF Triple Stores.
- **[`ADR-003`](./adr/ADR-003-six-orthogonal-primitives-and-5d-epistemic-vector.md)** — Six Orthogonal Canonical Primitives and Five-Dimensional Epistemic State Vector.
- **[`ADR-004`](./adr/ADR-004-quad-temporal-edtf-and-uncertainty-graded-geography.md)** — Quad-Temporal ISO 8601-2 EDTF Intervals and Uncertainty-Graded Historical Geography.
- **[`ADR-005`](./adr/ADR-005-abstention-first-forecasting-and-manski-partial-identification.md)** — Abstention-First Forecasting (`ForecastEligibilityGate`) and Manski Partial Identification.
- **[`ADR-006`](./adr/ADR-006-zero-exec-declarative-research-and-prohibited-estimands.md)** — Zero-`exec()` Declarative Research ASTs and Compile-Time Prohibited Estimand Guards.
- **[`ADR-007`](./adr/ADR-007-polycentric-two-lattice-stewardship-and-redaction-tombstones.md)** — Asymmetric Two-Lattice Polycentric Stewardship and Salted Merkle Redaction Tombstones.
- **[`ADR-008`](./adr/ADR-008-zero-hallucination-understanding-plan-and-pet-rock-archival-editions.md)** — Zero-Hallucination `UnderstandingPlan` v1 Contract and 30-Year "Pet Rock" Archival Editions.

### VI. Scientific, Mathematical & Security Evaluation (`docs/evaluation/`)
- **[`docs/evaluation/EVALUATION_FRAMEWORK.md`](./evaluation/EVALUATION_FRAMEWORK.md)** — `Sonderance-Eval` empirical benchmark suite, property-based mathematical invariants, adversarial prompt-injection / wire-echo / homonym red-team gates, and reproducible evaluation metrics.

### VII. Developer Operations, Contributing & Security
- **[`docs/DEVELOPMENT.md`](./DEVELOPMENT.md)** — Environment setup (`uv`), database migrations (`alembic`), testing (`pytest` / `hypothesis`), static typing (`mypy`), linting (`ruff`), archival export, and operational checklists.
- **[`CONTRIBUTING.md`](../CONTRIBUTING.md)** — Architectural boundaries, scientific verification gates, and source-licensing rules for contributors.
- **[`SECURITY.md`](../SECURITY.md)** — Private vulnerability reporting and sensitive data redaction/tombstone procedures.

---

## 3. Platform Capability & Maturity Matrix

Every capability in Sonderance carries an explicit **Maturity Classification** across four strict levels:
- **`Implemented and tested`** — Production-grade Python 3.12 code in `src/sonderance/` verified by automated unit, property, slice, and/or adversarial tests.
- **`Contract/schema established`** — Strictly typed SQLAlchemy 2.0 tables, Pydantic v2 schemas, and invariants enforced in code, ready for external adapter or scale-out plug-in.
- **`Experimental prototype`** — Bounded exploratory implementation isolated behind explicit feature or synthetic flags.
- **`Deferred with rationale`** — Intentionally excluded from current runtime scope to prevent premature operational complexity, uncalibrated epistemic harm, or unconsented custodial exposure.

| Subsystem / Capability | Ring | Codebase Implementation Path | Maturity Classification | Governing Doc & ADR |
| :--- | :-: | :--- | :--- | :--- |
| **Persistent IDs (`UUIDv7`), 15-Shoulder ARKs, RFC 8785 JCS & Synthetic Guards** | Ring 0 | [`src/sonderance/kernel/ids.py`](../src/sonderance/kernel/ids.py), [`config.py`](../src/sonderance/config.py) | `Implemented and tested` | [`SYSTEM_ARCHITECTURE`](./architecture/SYSTEM_ARCHITECTURE.md), [`ADR-001`](./adr/ADR-001-three-ring-modular-monolith-and-python-stack.md) |
| **ISO 8601-2 EDTF Levels 0–2 Compiler & Generalized Allen's Interval Algebra** | Ring 0 | [`src/sonderance/kernel/edtf.py`](../src/sonderance/kernel/edtf.py) | `Implemented and tested` | [`KNOWLEDGE_MODEL`](./architecture/KNOWLEDGE_MODEL.md), [`ADR-004`](./adr/ADR-004-quad-temporal-edtf-and-uncertainty-graded-geography.md) |
| **5D Epistemic State Vector, CRMinf Modes, Risk Tiers & 9-Tier `SpatialPrecision`** | Ring 0 | [`src/sonderance/kernel/epistemic.py`](../src/sonderance/kernel/epistemic.py) | `Implemented and tested` | [`KNOWLEDGE_MODEL`](./architecture/KNOWLEDGE_MODEL.md), [`ADR-003`](./adr/ADR-003-six-orthogonal-primitives-and-5d-epistemic-vector.md) |
| **Dual-Target Relational Ledger (28 Tables + SQLite FTS5 / PostgreSQL `JSONB`)** | Ring 0 | [`src/sonderance/kernel/db.py`](../src/sonderance/kernel/db.py), [`models.py`](../src/sonderance/kernel/models.py) | `Implemented and tested` | [`SYSTEM_ARCHITECTURE`](./architecture/SYSTEM_ARCHITECTURE.md), [`ADR-002`](./adr/ADR-002-dual-target-relational-core-over-graph-and-triple-stores.md) |
| **Content-Addressed Store (`CAS` SHA-256 Blobs, Zstd Parquet & Blob Shredding)** | Ring 0 | [`src/sonderance/kernel/cas.py`](../src/sonderance/kernel/cas.py) | `Implemented and tested` | [`SYSTEM_ARCHITECTURE`](./architecture/SYSTEM_ARCHITECTURE.md) |
| **Universal Lineage DAG (`STALE_DEPENDENCY` Propagation & Wire-Echo Deduplication)** | Ring 0 | [`src/sonderance/kernel/lineage.py`](../src/sonderance/kernel/lineage.py) | `Implemented and tested` | [`SYSTEM_ARCHITECTURE`](./architecture/SYSTEM_ARCHITECTURE.md), [`KNOWLEDGE_MODEL`](./architecture/KNOWLEDGE_MODEL.md) |
| **Salted RFC 6962 Merkle Snapshots, COAR Tombstones & Multi-Format Citations** | Ring 0 | [`src/sonderance/kernel/citations.py`](../src/sonderance/kernel/citations.py) | `Implemented and tested` | [`KNOWLEDGE_MODEL`](./architecture/KNOWLEDGE_MODEL.md), [`ADR-007`](./adr/ADR-007-polycentric-two-lattice-stewardship-and-redaction-tombstones.md) |
| **Asymmetric Two-Lattice Polycentric Stewardship Policy Engine** | Ring 0 | [`src/sonderance/kernel/stewardship.py`](../src/sonderance/kernel/stewardship.py) | `Implemented and tested` | [`COLLECTIVE_INTELLIGENCE`](./architecture/COLLECTIVE_INTELLIGENCE.md), [`ADR-007`](./adr/ADR-007-polycentric-two-lattice-stewardship-and-redaction-tombstones.md) |
| **Transactional DB-Backed Durable Job Queue (`SKIP LOCKED` / SQLite)** | Ring 0 | [`src/sonderance/kernel/jobs.py`](../src/sonderance/kernel/jobs.py) | `Implemented and tested` | [`SYSTEM_ARCHITECTURE`](./architecture/SYSTEM_ARCHITECTURE.md) |
| **Archival Adapters, CaMeL Injection Sanitizer, Tier-3 Denylist & Span Extraction** | Ring 1 | [`src/sonderance/ingestion/security.py`](../src/sonderance/ingestion/security.py), [`extraction.py`](../src/sonderance/ingestion/extraction.py), [`adapters/`](../src/sonderance/ingestion/adapters/) | `Implemented and tested` | [`INTEGRITY_AND_SAFETY`](./governance/INTEGRITY_AND_SAFETY.md), [`DATA_SOURCE_AUDIT`](./research/DATA_SOURCE_AUDIT.md) |
| **Historical Entity Resolution, Fellegi-Sunter Linkage & `CANNOT_LINK` Clusters** | Ring 1 | [`src/sonderance/ingestion/entity_resolution.py`](../src/sonderance/ingestion/entity_resolution.py) | `Implemented and tested` | [`KNOWLEDGE_MODEL`](./architecture/KNOWLEDGE_MODEL.md), [`SCIENTIFIC_METHODS`](./research/SCIENTIFIC_METHODS.md) |
| **Lexical/Hybrid Search, Falsifiable Connection Hypotheses & `EPIG` Task Ranking** | Ring 1 | [`src/sonderance/discovery/search.py`](../src/sonderance/discovery/search.py), [`connections.py`](../src/sonderance/discovery/connections.py), [`prioritization.py`](../src/sonderance/discovery/prioritization.py) | `Implemented and tested` | [`COLLECTIVE_INTELLIGENCE`](./architecture/COLLECTIVE_INTELLIGENCE.md) |
| **Zero-`exec()` `AnalyticalSpec` AST & Prohibited Estimand / Ecological Static Analyzer** | Ring 1 | [`src/sonderance/dynamics/specs.py`](../src/sonderance/dynamics/specs.py) | `Implemented and tested` | [`SOCIETAL_DYNAMICS`](./architecture/SOCIETAL_DYNAMICS.md), [`ADR-006`](./adr/ADR-006-zero-exec-declarative-research-and-prohibited-estimands.md) |
| **HRDAG MSE Dark-Figure & Manski Partial-Identification Bounds (`WC`/`MTR`/`MIV`)** | Ring 1 | [`src/sonderance/dynamics/measurement.py`](../src/sonderance/dynamics/measurement.py) | `Implemented and tested` | [`SOCIETAL_DYNAMICS`](./architecture/SOCIETAL_DYNAMICS.md), [`ADR-005`](./adr/ADR-005-abstention-first-forecasting-and-manski-partial-identification.md) |
| **Clayton-Kaldor EB Shrinkage, Hawkes Ozaki $O(N)$ & `PELT` + 4-Gate Break Attribution** | Ring 1 | [`src/sonderance/dynamics/longitudinal.py`](../src/sonderance/dynamics/longitudinal.py) | `Implemented and tested` | [`SOCIETAL_DYNAMICS`](./architecture/SOCIETAL_DYNAMICS.md) |
| **Callaway-Sant'Anna DR DiD, Synthetic DiD & Omitted-Confounder Sensitivity Suite** | Ring 1 | [`src/sonderance/dynamics/causal.py`](../src/sonderance/dynamics/causal.py) | `Implemented and tested` | [`SOCIETAL_DYNAMICS`](./architecture/SOCIETAL_DYNAMICS.md) |
| **Risk-Tiered Collective Workflows (`CT-01`–`CT-19`) & Independent Quorum Review** | Ring 1 | [`src/sonderance/community/workflows.py`](../src/sonderance/community/workflows.py) | Core engine: `Implemented and tested`; Specialized `CT` UI forms: `Contract/schema established` | [`COLLECTIVE_INTELLIGENCE`](./architecture/COLLECTIVE_INTELLIGENCE.md) |
| **`UnderstandingPlan` v1 Compiler, `KernelPlanVerifier` & 30-Year Edition Exporter** | Ring 1 | [`src/sonderance/understanding/contracts.py`](../src/sonderance/understanding/contracts.py), [`compiler.py`](../src/sonderance/understanding/compiler.py), [`archival_export.py`](../src/sonderance/understanding/archival_export.py) | `Implemented and tested` | [`PUBLIC_INTERACTION_CONTRACTS`](./architecture/PUBLIC_INTERACTION_CONTRACTS.md), [`ADR-008`](./adr/ADR-008-zero-hallucination-understanding-plan-and-pet-rock-archival-editions.md) |
| **Versioned FastAPI `/api/v1` REST Backend & CLI (`sonderance-api` / `eval` / `export`)** | Ring 1 | `src/sonderance/api/`, `src/sonderance/cli.py` | `Implemented and tested` | [`PUBLIC_INTERACTION_CONTRACTS`](./architecture/PUBLIC_INTERACTION_CONTRACTS.md) |
| **5-Stage `ForecastEligibilityGate`, Rolling-Origin CV & Pre-Registration Ledger** | Ring 2 | [`src/sonderance/dynamics/forecasting.py`](../src/sonderance/dynamics/forecasting.py) | `Implemented and tested` | [`SOCIETAL_DYNAMICS`](./architecture/SOCIETAL_DYNAMICS.md), [`ADR-005`](./adr/ADR-005-abstention-first-forecasting-and-manski-partial-identification.md) |
| **Live External Foundation-Model Planner Adapter (`UnderstandingPlannerProtocol`)** | Ring 1/2 | [`src/sonderance/understanding/compiler.py`](../src/sonderance/understanding/compiler.py) | `Contract/schema established` (Read path guaranteed with `llm_provider=none`) | [`SYSTEM_ARCHITECTURE`](./architecture/SYSTEM_ARCHITECTURE.md), [`PUBLIC_INTERACTION_CONTRACTS`](./architecture/PUBLIC_INTERACTION_CONTRACTS.md) |
| **Equation-Based Generative Scenario / ABM Sandbox (`RUNG_5` / `SYNTHETIC://`)** | Ring 2 | [`src/sonderance/kernel/epistemic.py`](../src/sonderance/kernel/epistemic.py), [`ids.py`](../src/sonderance/kernel/ids.py) | `Contract/schema established` (LLM racial digital-twins permanently rejected) | [`SOCIETAL_DYNAMICS`](./architecture/SOCIETAL_DYNAMICS.md) |
| **Federated Hold-Your-Own-Key (`HYOK`) Oral History Audio/Video Sovereign Vault** | Ring 2 | [`src/sonderance/kernel/stewardship.py`](../src/sonderance/kernel/stewardship.py), [`citations.py`](../src/sonderance/kernel/citations.py) | `Deferred with rationale` (Requires institutional IRB/tribal custodial MOUs before hosting raw oral-history media) | [`COLLECTIVE_INTELLIGENCE`](./architecture/COLLECTIVE_INTELLIGENCE.md), [`INTEGRITY_AND_SAFETY`](./governance/INTEGRITY_AND_SAFETY.md) |
| **Open Public Bounty Marketplace & Dedicated Graph/SPARQL Triplestore Daemons** | — | — | `Deferred with rationale` (Avoids cold-start moderation toxicity and poly-store ops collapse) | [`SYSTEM_ARCHITECTURE`](./architecture/SYSTEM_ARCHITECTURE.md), [`ADR-001`](./adr/ADR-001-three-ring-modular-monolith-and-python-stack.md), [`ADR-002`](./adr/ADR-002-dual-target-relational-core-over-graph-and-triple-stores.md) |

---

## 4. Recommended Reading Paths by Role

- **Systems Architect & Maintainer:** [`FOUNDATION.md`](./FOUNDATION.md) $\to$ [`SYSTEM_ARCHITECTURE.md`](./architecture/SYSTEM_ARCHITECTURE.md) $\to$ [`DEVELOPMENT.md`](./DEVELOPMENT.md) $\to$ [`CONTRIBUTING.md`](../CONTRIBUTING.md).
- **Historian, Archivist & Community Steward:** [`FOUNDATION.md`](./FOUNDATION.md) $\to$ [`KNOWLEDGE_MODEL.md`](./architecture/KNOWLEDGE_MODEL.md) $\to$ [`COLLECTIVE_INTELLIGENCE.md`](./architecture/COLLECTIVE_INTELLIGENCE.md) $\to$ [`DATA_SOURCE_AUDIT.md`](./research/DATA_SOURCE_AUDIT.md).
- **Quantitative Social Scientist & Econometrician:** [`SCIENTIFIC_METHODS.md`](./research/SCIENTIFIC_METHODS.md) $\to$ [`SOCIETAL_DYNAMICS.md`](./architecture/SOCIETAL_DYNAMICS.md) $\to$ [`EVALUATION_FRAMEWORK.md`](./evaluation/EVALUATION_FRAMEWORK.md).
- **Frontend & Visualization Engineer:** [`FRONTEND_INTEGRATION.md`](./architecture/FRONTEND_INTEGRATION.md) $\to$ [`PUBLIC_INTERACTION_CONTRACTS.md`](./architecture/PUBLIC_INTERACTION_CONTRACTS.md).
- **Legal, Privacy & Security Auditor:** [`INTEGRITY_AND_SAFETY.md`](./governance/INTEGRITY_AND_SAFETY.md) $\to$ [`ADR-006`](./adr/ADR-006-zero-exec-declarative-research-and-prohibited-estimands.md) $\to$ [`ADR-007`](./adr/ADR-007-polycentric-two-lattice-stewardship-and-redaction-tombstones.md).
