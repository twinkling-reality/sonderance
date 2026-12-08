# Sonderance

**Public-Interest Computational Historical Intelligence & Societal Dynamics Infrastructure**

> *Sonder* — the realization that every stranger has a life as complex and meaningful as one's own.  
> *Remembrance* — the responsibility to preserve those lives, experiences, histories, and consequences beyond the limits of public attention and individual lifetimes.

Sonderance is an open-source, multi-decade public knowledge institution and computational social science backend for preserving, reconstructing, connecting, quantifying, challenging, and transmitting historical and contemporary evidence on racial injustice, collective violence, institutional change, and human resilience.

Explore **[`docs/INDEX.md`](./docs/INDEX.md)** for the complete technical, methodological, and governance documentation map, or **[`docs/FOUNDATION.md`](./docs/FOUNDATION.md)** for the mission, ethical invariants, and POSI v2.0 institutional charter.

---

## Core Architectural Guarantees

1. **Zero-LLM Read-Path Permanence:** Every published assertion, archival witness span, statistical dataset, econometric run, pre-registered forecast, and `UnderstandingPlan` view compiles, verifies, and resolves deterministically with `SONDERANCE_LLM_PROVIDER=none`.
2. **Six Orthogonal Primitives + Universal Lineage DAG:** Separates `SourceArtifact`/`EvidenceSpan`, `Entity`/`PersonaCluster`/`Place`, versioned `Assertion`s, `StatisticalDataset`s (Apache Parquet), `AnalyticalRun`s, and `SynthesisArtifact`s, propagating `STALE_DEPENDENCY` transactionally when upstream evidence is revised or tombstoned.
3. **5-Dimensional Epistemic State Vector & Quad-Temporal EDTF:** Replaces naive scalar confidence floats (`0.85`) with Polarity (enforcing anti-Seshat `NA != 0` documented-absence scopes), Evidentiary Status, Legal Determination Scope, Genealogical Source Independence (wire-reprint deduplication), and isolated Extraction Calibration across ISO 8601-2:2019 EDTF fuzzy bounds and Allen's Interval Algebra.
4. **Abstention-First Societal Dynamics Engine:** Implements HRDAG Multiple Systems Estimation (MSE), Charles Manski Nonparametric Partial-Identification Bounds (`WC`, `MTR`, `MTS`, `MIV`), Clayton-Kaldor Empirical Bayes small-area shrinkage, exact Poisson-deviance PELT + 4-Gate Measurement Break Attribution, Hawkes Ozaki $O(N)$ contagion, Callaway-Sant'Anna Doubly-Robust Staggered DiD, Synthetic DiD, formal sensitivity bounds ($\text{RV}_{q,\alpha}$, $E$-values, Rosenbaum $\Gamma$), and a 5-Stage `ForecastEligibilityGate` where unidentifiable series deterministically abstain and return Manski bounds.
5. **Polycentric Two-Lattice Stewardship & Redactable Merkle Tombstones:** Enforces CARE Principles, Local Contexts `TK`/`BC` cultural protocols, a `PUBLIC_HISTORICAL_ACCOUNTABILITY_FLOOR` for public statutes/treaties/rulings, `R3` contemporary case defamation firewalls, and Salted Envelope RFC 6962 Merkle Snapshots supporting COAR/DataCite PII crypto-shredding without invalidating sibling proofs.
6. **30-Year "Pet Rock" Archival Portability:** Exports self-contained editions (`archive.sqlite` + Zstd `.parquet` + LOUD `knowledge_graph.jsonld` + `ro-crate-metadata.json` + `MANIFEST.sha256`) readable offline decades from now with zero running cloud services.

---

## Quickstart

Requires **Python 3.12+** and **[`uv`](https://docs.astral.sh/uv/)** (zero external database or cache daemons needed for local development and testing).

```bash
# 1. Install dependencies
uv sync --dev

# 2. Run Alembic schema migrations
uv run alembic upgrade head

# 3. Execute lint, static typechecks, unit/vertical-slice/security tests & Sonderance-Eval
uv run ruff check src tests
uv run mypy src tests
uv run pytest -v
uv run sonderance-eval

# 4. Launch the FastAPI v1 server seeded with the verified Public Domain historical corpus
uv run sonderance-api --seed-curated --host 127.0.0.1 --port 8000

# 5. Export and verify a 30-Year "Pet Rock" Archival Edition
uv run sonderance-export --output-dir ./artifacts_out/edition-2026-12 --edition-tag 2026.12
```

---

## Documentation Map

- **[`docs/INDEX.md`](./docs/INDEX.md)** — Master documentation catalog and capability maturity matrix.
- **[`docs/FOUNDATION.md`](./docs/FOUNDATION.md)** — Mission, non-goals, 16 ethical/architectural invariants, and POSI v2.0 30-year institutional charter.
- **[`docs/research/RESEARCH_SYNTHESIS.md`](./docs/research/RESEARCH_SYNTHESIS.md)** — Historiography, 30-platform competitive matrix, tracker longevity forensics, and AI frontier evaluation.
- **[`docs/research/SCIENTIFIC_METHODS.md`](./docs/research/SCIENTIFIC_METHODS.md)** — Mathematical formulations, identification assumptions, and statistical failure boundaries.
- **[`docs/research/DATA_SOURCE_AUDIT.md`](./docs/research/DATA_SOURCE_AUDIT.md)** — Live-verified 18-source data ecosystem, licensing tiers, and synthetic fixture anti-contamination rules.
- **[`docs/architecture/`](./docs/architecture/)** — [`SYSTEM_ARCHITECTURE.md`](./docs/architecture/SYSTEM_ARCHITECTURE.md), [`KNOWLEDGE_MODEL.md`](./docs/architecture/KNOWLEDGE_MODEL.md), [`SOCIETAL_DYNAMICS.md`](./docs/architecture/SOCIETAL_DYNAMICS.md), [`COLLECTIVE_INTELLIGENCE.md`](./docs/architecture/COLLECTIVE_INTELLIGENCE.md), [`PUBLIC_INTERACTION_CONTRACTS.md`](./docs/architecture/PUBLIC_INTERACTION_CONTRACTS.md), and [`FRONTEND_INTEGRATION.md`](./docs/architecture/FRONTEND_INTEGRATION.md).
- **[`docs/governance/INTEGRITY_AND_SAFETY.md`](./docs/governance/INTEGRITY_AND_SAFETY.md)** — Threat model (`STRIDE + Epistemic`), `R3` contemporary case firewall, privacy, and tombstoning.
- **[`docs/evaluation/EVALUATION_FRAMEWORK.md`](./docs/evaluation/EVALUATION_FRAMEWORK.md)** — Benchmarks, baselines, and measured `Sonderance-Eval` results.
- **[`docs/adr/`](./docs/adr/)** — Architecture Decision Records `ADR-001` through `ADR-008`.
- **[`docs/DEVELOPMENT.md`](./docs/DEVELOPMENT.md)** — Developer workflow, configuration, PostgreSQL parity, and operations.
- **[`CONTRIBUTING.md`](./CONTRIBUTING.md)** & **[`SECURITY.md`](./SECURITY.md)** — Contribution standards and responsible disclosure policy.

---

## License

Software infrastructure licensed under **[Apache-2.0](./LICENSE)**, aligned with the **Principles of Open Scholarly Infrastructure (POSI v2.0)**; primary archival holdings and community-stewarded records retain their respective source rights (`RightsStatements.org` / Creative Commons) and `Local Contexts` Traditional Knowledge (`TK`) / Biocultural (`BC`) cultural protocols.
