# ADR-001: Three-Ring Concentric Modular Monolith & Python 3.12 Stack

- **Status:** Accepted (Ratified December 2026 · Edition `2026.12`)
- **Deciders:** Sonderance Founding Research & Architecture Team
- **Codebase Anchors:** `pyproject.toml`, `src/sonderance/config.py`, `src/sonderance/kernel/__init__.py`, `src/sonderance/kernel/jobs.py`, `src/sonderance/kernel/lineage.py`

---

## 1. Context

Project SONDERANCE spans primary archival document custody, multi-witness historical assertion reconstruction, probabilistic entity linkage, longitudinal and quasi-experimental econometrics, partial-identification forecasting bounds, polycentric community stewardship, and zero-hallucination visual synthesis. Built for lean public-interest operational sustainability over a 30-year survival horizon, the platform faces two acute failure modes documented in digital humanities and civic-tech post-mortems:

1. **The Poly-Store & Microservice Operations Death Spiral:** Deploying separate stateful daemons and polyglot microservices on Day 1 (e.g., Rust/Go API gateway + Python analytics service + Redis/Celery worker broker + Elasticsearch + external vector DB + graph DB) consumes $>80\%$ of engineering capacity on cross-service serialization, dual-write failure recovery, and daemon maintenance before curating a single historical collection.
2. **Ephemeral LLM Coupling on the Read Path:** Coupling core archival reading, querying, or citation verification to live third-party LLM API calls breaks deterministic scholarly reproducibility upon silent provider weight updates and creates a recurring token-cost cliff that kills public access when grant funding pauses.

---

## 2. Considered Alternatives

| Alternative | Summary | Why Rejected |
| :--- | :--- | :--- |
| **A1. Polyglot Microservices + Redis/Celery Queue** | Go or Rust HTTP API orchestrating Python worker microservices via gRPC/RabbitMQ/Redis. | Doubles schema maintenance (Protobuf/Pydantic drift), breaks single-transaction outbox atomicity between DB writes and job enqueueing, and imposes multi-daemon operational overhead unsuitable for a 30-year low-ops public infrastructure. |
| **A2. Pure Rust Stack (`Axum`, `SQLx`, `Polars`)** | Single compiled Rust binary across API, persistence, and analytics. | Maximum memory/CPU performance, **but** critically lacks battle-tested econometric, quasi-experimental causal inference, multiple systems estimation, and statistical diagnostics libraries comparable to Python's scientific ecosystem. |
| **A3. Pure TypeScript / Node.js 22 Stack** | Unified full-stack TypeScript (`Fastify`, `Drizzle`). | IEEE-754 `number`-only runtime ergonomics and near-zero native econometric, spatial-statistical, or historical OCR/ATR library ecosystem. |
| **A4. Flat Unstratified Python Monolith** | Single Python package without strict unidirectional ring boundaries or LLM isolation. | Allows experimental AI/ABM/marketplace dependencies to leak into core archival persistence, violating deterministic read-path survival. |

---

## 3. Decision

We adopt a **Three-Ring Concentric Modular Monolith** implemented in **Python 3.12+** (`requires-python = ">=3.12"`, `Apache-2.0` license), built on **FastAPI (`>=0.115`)**, **Pydantic v2 (`>=2.9`)**, **SQLAlchemy 2.0 (`>=2.0.36`)**, **Alembic (`>=1.14`)**, **DuckDB (`>=1.1`)**, **PyArrow (`>=18.0`)**, **NumPy (`>=2.1`) / SciPy (`>=1.14`) / Statsmodels (`>=0.14.4`) / Ruptures (`>=1.1.9`)**, enforced by strict static typing (`mypy`) and linting (`ruff`):

1. **Ring 0 — Immutable Epistemic Kernel (`sonderance.kernel`):**
   - Houses the Content-Addressed Store (`cas.py`), Dual-Target Relational Core (`db.py`, `models.py`), 5D Epistemic State Vector (`epistemic.py`), EDTF & Allen Interval compiler (`edtf.py`), ARK/RFC 8785/Merkle Snapshot & Tombstone engine (`ids.py`, `citations.py`), Universal Provenance & Lineage DAG (`lineage.py`), Polycentric Two-Lattice Stewardship engine (`stewardship.py`), and DB-backed Transactional Durable Job Queue (`jobs.py`).
   - **Hard Unidirectional Dependency Invariant (`kernel/__init__.py`):** `sonderance.kernel` **MUST NOT** import from `ingestion`, `discovery`, `dynamics`, `community`, `understanding`, or `api`. All outer rings depend unidirectionally on `kernel`.
   - **Zero Mandatory LLM Dependency:** Ring 0 and all public read, search, citation, and archival export paths execute deterministically with `SONDERANCE_LLM_PROVIDER=none` (`Settings.llm_provider = "none"` in `config.py`).
2. **Ring 1 — Stateless Pluggable Analytical, Ingestion & Planning Workers:**
   - Archival adapters, OCR/claim candidate extractors, econometric/partial-ID runners, falsifiable connection-hypothesis generators, and the `UnderstandingPlan` compiler operate as stateless modules claiming tasks from `DurableJob` (`claim_next_job`, using `FOR UPDATE SKIP LOCKED` on PostgreSQL and transactional `SELECT`/`UPDATE` on SQLite) and writing versioned outputs + `LineageEdge` dependencies back to Ring 0.
3. **Ring 2 — Gated Frontier & High-Governance Capabilities:**
   - Pre-registered probabilistic forecasting (`ForecastRegistration` behind the 5-Stage `ForecastEligibilityGate`), Rung-5 mathematical scenario exploration, sovereign oral-history consent vaults, and curated multi-reviewer contribution pipelines sit strictly outside Ring 0 behind explicit methodological and stewardship gates.
4. **Zero-Microservice Native Escape Hatch (`PyO3` / `maturin`):**
   - Because Pydantic v2 (`pydantic-core`), DuckDB, PyArrow, NumPy, and SciPy already execute hot loops in compiled C/C++/Rust, Python orchestrates high-level domain logic while preserving an in-process `PyO3` Rust wheel escape hatch if any bespoke numerical kernel ever becomes CPU-bound.

---

## 4. Empirical & Theoretical Evidence

- **Published Research Findings:** VandeCreek (*PDT&C*, 2022) and Holmes & Takeda (*UVic Endings Project*, 2023) demonstrate that digital humanities mortality correlates strongly with stateful multi-daemon complexity ("Tamagotchi" architectures) rather than algorithmic throughput limits. POSI v2.0 (POSI Adopters 2025, `doi:10.14454/G8WV-VM65`) mandates open-source portability and low-overhead operational continuity so infrastructure survives funding transitions.
- **Verified Empirical Observations:** Direct verification on our Ubuntu 24.04 reference VM confirmed Python `3.12` + `SQLite 3.45+` + `PyArrow 18` + `DuckDB 1.1` executes transactional DAG lineage invalidations (`propagate_stale_dependency`) in `<1 ms` with zero external broker daemons (no Redis/RabbitMQ required).
- **Open Research Frontiers:** Formalizing automated `PyO3` compilation boundaries for high-dimensional Monte Carlo record-linkage propagation across $>10^7$ census rows.

---

## 5. Tradeoffs & Consequences

- **Positive:** Single `pyproject.toml` dependency graph; zero split-brain between job enqueueing and database transactions; instant zero-Docker `pytest` + `hypothesis` execution; complete immunity to LLM vendor outages or pricing shocks on public read paths.
- **Negative / Accepted Costs:** Python's Global Interpreter Lock (GIL) restricts pure-Python CPU parallelism inside a single process (mitigated by C/Rust-backed Arrow/DuckDB/SciPy kernels and multi-process worker claims over `DurableJob`); requires automated import-boundary checks in CI to prevent accidental Ring 0 $\to$ Ring 1 coupling.

---

## 6. Explicit Reversal Conditions

This decision will be partially or wholly revisited **only if** one or more of the following measurable thresholds are crossed:

1. **Job Queue Contention Ceiling:** Sustained `DurableJob` claim throughput exceeds **2,500 jobs/second** on PostgreSQL `FOR UPDATE SKIP LOCKED` with measured lock-wait latency $>25\text{ ms}$ at p99, justifying extraction of `jobs.py` to an external durable broker while retaining transactional outbox relay tables.
2. **In-Process Memory / CPU Isolation Breach:** A specific Ring 1 CPU-bound numerical routine (e.g., nationwide $10^8$-pair blocking or MCMC sampling) exceeds `4 GiB` RSS per worker and cannot be vectorized via DuckDB/Arrow or isolated in a `PyO3` Rust extension, justifying an isolated worker binary consuming the same Ring 0 database/CAS contracts.
