# Sonderance

**Public-Interest Computational Historical Intelligence & Societal Dynamics Infrastructure**

> *Sonder* — the realization that every stranger has a life as complex and meaningful as one's own.  
> *Remembrance* — the responsibility to preserve those lives, experiences, histories, and consequences beyond the limits of public attention and individual lifetimes.

Sonderance is an open-source, multi-decade public knowledge institution, computational social science platform, and interactive archival monograph reader for preserving, reconstructing, connecting, quantifying, challenging, and transmitting historical and contemporary evidence on racial injustice, collective violence, institutional change, and human resilience.

Explore **[`docs/INDEX.md`](./docs/INDEX.md)** for the complete technical, methodological, and governance documentation map, or **[`docs/FOUNDATION.md`](./docs/FOUNDATION.md)** for the mission, ethical invariants, and POSI v2.0 institutional charter.

---

## Core Architectural Guarantees

1. **Zero-LLM Read-Path Permanence & Contract-Gated Ring 2 Providers:** Every published assertion, archival witness span, multi-factor case profile, statistical dataset, econometric run, pre-registered forecast, and `UnderstandingPlan` v1 view compiles, verifies, and resolves deterministically with `SONDERANCE_LLM_PROVIDER=none`. When optional external OpenAI-compatible or Anthropic model providers are enabled, `VerifiedHttpUnderstandingPlanner` enforces CaMeL query scanning, zero-PII catalog grounding, and `KernelPlanVerifier` validation (failing closed or falling back deterministically), while multimodal VLM extractors remain locked inside `DRAFT_QUARANTINE` / `UNVERIFIED_MACHINE_CANDIDATE`.
2. **Six Orthogonal Primitives, 34-Table Relational Ledger & Universal Lineage DAG:** Separates `SourceArtifact`/`EvidenceSpan`, `Entity`/`PersonaCluster`/`Place`, versioned `Assertion`s & `CaseClassificationProfile`s (`cp` ARK shoulder across **18 ARK-bearing tables** and `0001`..`0004` Alembic migrations), `StatisticalDataset`s & mass-conserving `SpatialCrosswalk`s (Zstandard Apache Parquet), `AnalyticalRun`s, and `SynthesisArtifact`s, propagating `STALE_DEPENDENCY` and `INVALIDATED_RETRACTED` transactionally when upstream evidence is revised or tombstoned.
3. **5D Epistemic Vector, Multi-Factor Case Taxonomy, Heterogeneous Completeness Algebra & Live Harvester (`sonderance-harvest` / `sonderance-ingest`):** Replaces naive scalar confidence floats (`0.85`) with Polarity (anti-Seshat `NA != 0`), Evidentiary Status, Legal Determination Scope, Genealogical Source Independence (wire-reprint deduplication), and isolated Extraction Calibration across ISO 8601-2:2019 EDTF fuzzy bounds, Generalized Allen's Interval Algebra, IIIF 3.0 `xywh` ALTO-XML/hOCR alignment, and a **9-factor `CaseFeatureVector` + 12-slot Heterogeneous Completeness Algebra** (`observed_dimension_ratio` & Shannon uncertainty $H_{\text{record}}$) that preserves sparse `S0`/`S1` archival traces alongside national landmarks without penalizing `REDACTED_BY_LAW_OR_ETHICS` juvenile/living-person redaction. Ships **7 bundled Public Domain YAML manifests (`1867`–`2026`)** and a governed open-data harvester (`sonderance-harvest`) emitting cryptographic `HarvestReceipt` SHA-256 provenance headers.
4. **Abstention-First Societal Dynamics, Selection-Bias Stratification & Spatial Diagnostics Engine:** Implements `CorpusStratificationSummary` (Shannon evenness $J = H / \ln K$, $\text{HHI}$, `headline_bias_warning`) and 6-bit `capture_signature` projection (`extract_mse_capture_matrix`) into HRDAG Multiple Systems Estimation (MSE), Charles Manski Nonparametric Partial-Identification Bounds (`WC`, `MTR`, `MTS`, `MIV`), Clayton-Kaldor Empirical Bayes small-area shrinkage, Cliff-Ord Global Moran's $I$ and Benjamini-Hochberg FDR-controlled Anselin LISA spatial residual diagnostics (scoped strictly to county/state ecological aggregates), automatic Census boundary & racial-taxonomy Denominator-Mismatch Guards (`DenominatorMismatchError`) paired with 52-jurisdiction Decennial Census PL 94-171 denominators & `SpatialCrosswalk` harmonization, exact Poisson-deviance PELT + 4-Gate Measurement Break Attribution (with 2018–2023 regional SRS-to-NIBRS vs. BJS NCVS dual-modality panels), Hawkes Ozaki $O(N)$ contagion, Callaway-Sant'Anna Doubly-Robust Staggered DiD, Synthetic DiD, Rambachan & Roth (2023) *HonestDiD* ($\Delta^{\text{RM}}(\bar{M})$ and $\Delta^{\text{SD}}(M)$ bounds with breakdown $\bar{M}^*$), Cinelli-Hazlett $\text{RV}_{q,\alpha}$ / $E$-values / Rosenbaum $\Gamma$, and a 5-Stage `ForecastEligibilityGate` where unidentifiable series deterministically abstain and return Manski bounds.
5. **Polycentric Two-Lattice Stewardship, Juvenile Anti-Doxxing `R3` Firewall & 18-Table FAIR Signposting ARK Resolution:** Enforces CARE Principles, Local Contexts `TK`/`BC` cultural protocols, a `PUBLIC_HISTORICAL_ACCOUNTABILITY_FLOOR` for public statutes/treaties/judicial opinions, 4-compartment `R3ContemporaryCaseEnvelope` defamation & minor-respondent anti-doxxing firewalls (`ManifestR3CaseEnvelopeSpec`), opt-in `R2`/`R3` trauma content gates, ISO/IEC 7064 ORCID verification, Ed25519 cryptographic `StewardAttestationEnvelope`s over an immutable SHA-256 hash-chained `GovernanceAuditEvent` ledger, Salted Envelope RFC 6962 Merkle Snapshots, and content-negotiated `/ark:/...` persistent resolution across all 18 ARK-bearing tables (RFC 8574 / RFC 9264 FAIR Signposting, Zotero Highwire `<meta name="citation_*">` + NISO Z39.88 COinS folios, CSL-JSON, BibTeX, RIS, JSON-LD, and `410 Gone` COAR Tombstones).
6. **Contract-Synchronized Editorial Monograph Reader & Workbench (`web/`):** Pairs the dual-target relational backend (SQLite 3.45+ WAL & PostgreSQL 16/17 `to_tsvector` + `pg_trgm` + `WITH RECURSIVE` parity) and stateless `sonderance-worker` queue with a React 19 + TypeScript + Vite archival monograph interface synchronized via `sonderance-contracts` (`contracts/openapi.v1.json`, `contracts/understanding_plan.v1.schema.json`, `web/src/generated/contracts.ts`)—enforcing zero-central-line Manski bounds, Kay (2016) quantile dotplots, 4-tier progressive disclosure (`summary` $\to$ `raw_evidence`), split-screen IIIF witness inspection, and 19-type collective review quorums.
7. **30-Year "Pet Rock" Archival Portability with Zero-Server Static Reader:** Exports self-contained editions (`archive.sqlite` [34 tables] + Zstd `datasets/*.parquet` + zero-CDN offline HTML5 reader `index.html` & `viewer/*` + LOUD `knowledge_graph.jsonld` + `ro-crate-metadata.json` + cryptographic `MANIFEST.sha256`) readable and interactively browsable offline decades from now via `file://` with zero running cloud services.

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

### 3. Live Open-Data Harvesting, 7-Manifest Corpus Ingestion, Background Worker, Docker & 30-Year Export

```bash
# Inspect and execute all 7 bundled Public Domain archival, panel & R3 manifests (1867-2026)
uv run sonderance-ingest --list-bundled
uv run sonderance-ingest --bundled all

# Harvest live Public Domain open-data records with cryptographic HarvestReceipt SHA-256 headers
uv run sonderance-harvest --help

# Launch FastAPI seeded with both foundational corpus and all 7 bundled YAML manifests
uv run sonderance-api --seed-curated --seed-bundled-manifests --host 127.0.0.1 --port 8000

# Drain queued DurableJob tasks (or omit --drain for continuous worker lease polling)
uv run sonderance-worker --drain

# Launch production-profile PostgreSQL 16 + FastAPI + sonderance-worker + Nginx web (:8080)
docker compose up --build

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
- **[`docs/research/DATA_SOURCE_AUDIT.md`](./docs/research/DATA_SOURCE_AUDIT.md)** — Live-verified 18-source data ecosystem, `sonderance-harvest` `HarvestReceipt` SHA-256 provenance, 7-manifest multi-scale corpus (`1867`–`2026`), and `SYNTHETIC://` anti-contamination rules.
- **[`docs/architecture/`](./docs/architecture/)** — [`SYSTEM_ARCHITECTURE.md`](./docs/architecture/SYSTEM_ARCHITECTURE.md), [`KNOWLEDGE_MODEL.md`](./docs/architecture/KNOWLEDGE_MODEL.md), [`SOCIETAL_DYNAMICS.md`](./docs/architecture/SOCIETAL_DYNAMICS.md), [`COLLECTIVE_INTELLIGENCE.md`](./docs/architecture/COLLECTIVE_INTELLIGENCE.md), [`PUBLIC_INTERACTION_CONTRACTS.md`](./docs/architecture/PUBLIC_INTERACTION_CONTRACTS.md), and [`FRONTEND_INTEGRATION.md`](./docs/architecture/FRONTEND_INTEGRATION.md).
- **[`docs/governance/INTEGRITY_AND_SAFETY.md`](./docs/governance/INTEGRITY_AND_SAFETY.md)** — Threat model (`STRIDE + Epistemic`), `R3` contemporary case defamation & juvenile anti-doxxing firewall, privacy, and tombstoning.
- **[`docs/evaluation/EVALUATION_FRAMEWORK.md`](./docs/evaluation/EVALUATION_FRAMEWORK.md)** — Benchmarks, baselines, measured `Sonderance-Eval` results (incl. multi-factor corpus stratification & `R3` catalog gates), Vitest visual-invariant checks, and Playwright E2E / WCAG gates.
- **[`docs/adr/`](./docs/adr/)** — Architecture Decision Records `ADR-001` through `ADR-008`.
- **[`docs/DEVELOPMENT.md`](./docs/DEVELOPMENT.md)** — Full-stack workflow (`make dev`), `sonderance-harvest`, `sonderance-ingest`, `sonderance-worker`, `sonderance-contracts`, PostgreSQL 16 parity, Docker Compose, and offline archival editions.
- **[`CONTRIBUTING.md`](./CONTRIBUTING.md)** & **[`SECURITY.md`](./SECURITY.md)** — Contribution standards and responsible disclosure policy.

---

## License

Software infrastructure licensed under **[Apache-2.0](./LICENSE)**, aligned with the **Principles of Open Scholarly Infrastructure (POSI v2.0)**; primary archival holdings and community-stewarded records retain their respective source rights (`RightsStatements.org` / Creative Commons) and `Local Contexts` Traditional Knowledge (`TK`) / Biocultural (`BC`) cultural protocols.
