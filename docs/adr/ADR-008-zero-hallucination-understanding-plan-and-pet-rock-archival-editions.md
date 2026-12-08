# ADR-008: Zero-Hallucination `UnderstandingPlan` Contract & 30-Year "Pet Rock" Archival Editions

- **Status:** Accepted (Ratified December 2026 · Edition `2026.12`)
- **Deciders:** Sonderance Founding Research & Architecture Team
- **Codebase Anchors:** `src/sonderance/kernel/models.py` (`SynthesisArtifact`, `PublicationSnapshot`), `src/sonderance/kernel/cas.py`, `src/sonderance/kernel/citations.py`, `src/sonderance/config.py`, `pyproject.toml` (`sonderance-export`)

---

## 1. Context

Two structural hazards threaten the presentation and multi-decade survival of computational historical scholarship:

1. **Generative UI Numerical & Evidentiary Hallucination:** Modern "generative UI" architectures frequently prompt an LLM to emit executable React/HTML/D3 code or inline Vega-Lite JSON `values: [...]` arrays alongside free-form narrative summaries. On historical atrocities and econometric panels, autoregressive token generation silently fabricates dates, casualty counts, regression coefficients, and confidence bands, while rendering structural partial-identification ignorance (Manski bounds) as misleadingly smooth Gaussian bell curves or central trend lines.
2. **Digital Humanities "Tamagotchi" Mortality:** As documented by the University of Victoria *Endings Project* (Holmes & Takeda 2023) and our 30-platform audit (e.g., *Stop AAPI Hate*'s Tableau Server embed errors, *Racial Violence Archive*'s proprietary ArcGIS StoryMaps lock-in, *Documenting Hate*'s 2019 shutdown), dynamic web applications coupled to proprietary BI SaaS embeds, live cloud APIs, or continuous developer maintenance inevitably break within 3–10 years of a grant or maintainer transition.

---

## 2. Considered Alternatives

| Alternative | Summary | Why Rejected |
| :--- | :--- | :--- |
| **A1. LLM-Generated Executable Chart Code (React / D3 / HTML)** | Prompt an LLM to generate bespoke visualization components and prose per user query. | Unacceptable numerical hallucination risk, XSS/CSP security exposure, non-deterministic rendering across model updates, and brittle frontend coupling. |
| **A2. Third-Party SaaS Visualization Embeds (Tableau / ArcGIS)** | Host dashboards and spatial narratives inside commercial BI/GIS iframes. | Violates POSI v2.0 open-standards insurance, blocks bulk offline archival preservation, and introduces third-party server failure points verified in our 2026 prior-art audit. |
| **A3. Cloud-Only Dynamic Read Path Without Static Archival Editions** | Serve all queries exclusively from a live PostgreSQL + FastAPI cloud cluster. | Fails the 30-year survival test if institutional hosting budgets lapse or political/vendor disruptions occur. |

---

## 3. Decision

### 3.1 The Zero-Hallucination `UnderstandingPlan` Data-By-Reference Contract

All backend-to-frontend analytical, spatial, chronological, relational, and evidentiary-dispute views serialize through a strictly validated, framework-agnostic **`UnderstandingPlan`** schema (persisted as `SynthesisArtifact.plan_payload_json` in `src/sonderance/kernel/models.py`) governed by four invariants:

1. **Zero Inline Data Arrays (`DataBindingRef` Only):**
   - `UnderstandingPlan` contains **no field capable of holding arbitrary chart numbers**. Every visual block binds exclusively to a `DataBindingRef` pointing to a persisted `StatisticalDataset`, `AnalyticalRun`, or relational subgraph query pinned by `expected_content_sha256`. A deterministic backend resolver slices the verified Parquet/SQL artifact and returns checksummed data frames alongside the plan—making LLM numerical fabrication structurally impossible.
2. **Zero Ungrounded Factual Prose (`AnchoredTextRun` + Server-Interpolated Metric Tokens):**
   - Every empirical prose segment must carry non-empty `assertion_ids`, `evidence_span_ids`, or `metric_tokens` (`{{metric:run_id:metric_name}}`), which the Ring 0 contract verifier interpolates directly from `AnalyticalRun.estimates_json` and checks against tombstones/retractions before serialization.
3. **Typed Uncertainty Visualization Semantics:**
   - Explicitly distinguishes `SAMPLING_CONFIDENCE_INTERVAL`, `BAYESIAN_CREDIBLE_DISTRIBUTION` (quantile dotplots / interval strips), `PARTIAL_IDENTIFICATION_MANSKI_BOUNDS` (**requiring `forbid_central_point_line = True`** so set-identified intervals are never misread as unimodal central predictions), and `HISTORICAL_TEMPORAL_IMPRECISION` (EDTF 4-bound fuzzy caps).
4. **Four-Tier Deterministic Progressive Disclosure & Aesthetic Agnosticism:**
   - Supports monotonic disclosure across `summary` $\to$ `contextual` $\to$ `scholarly` $\to$ `raw_evidence` without re-invoking any LLM, emits zero CSS/color/framework tokens, and always maintains a deterministic `DeterministicTemplatePlanner` fallback (`SONDERANCE_LLM_PROVIDER=none`).

### 3.2 Thirty-Year "Pet Rock" Self-Contained Archival Editions (`sonderance-export`)

Aligned with **POSI v2.0 Insurance Principles** (`doi:10.14454/G8WV-VM65`) and **UVic Endings Principles**, every periodic Sonderance release (`Settings.edition_tag`, e.g., `"2026.12"`) compiles deterministically into a self-contained, server-free **Archival Edition** bundle containing:

1. **`archive.sqlite`:** Complete relational database of all 6 primitives, Quad-Temporal bounds, 5D epistemic vectors, Two-Lattice policies, tombstones, and lineage DAGs in **Library of Congress Recommended Format `fdd000461` (SQLite 3)**—supported with backward-compatible binary stability committed through 2050+.
2. **`cas/parquet/*.parquet` & `cas/blobs/*`:** Self-describing Zstandard-compressed **Apache Parquet** statistical frames (`cas.py`) with embedded Arrow schemas and SHA-256 digests (`parquet_sha256`), queryable offline via DuckDB, Python, R, or browser-native `DuckDB-Wasm` / `sql.js`.
3. **`citations_and_snapshot.jsonld` & `MANIFEST.sha256`:** LOUD JSON-LD 1.1 / W3C PROV-O / CSL-JSON metadata (`citations.py`) plus the signed `PublicationSnapshot` RFC 6962 Salted-Envelope Merkle root, allowing any library mirror (Internet Archive, Zenodo, university repository) or scholar in 2056 to verify and browse the archive from static storage or a USB drive with **zero cloud accounts and zero running backend servers**.

---

## 4. Empirical & Theoretical Evidence

- **Published Research Findings:**
  - **Uncertainty Visualization:** Hullman, Resnick, & Adar (2015), Kay et al. (*CHI*, 2016), and Padilla, Kay, & Hullman (2022) prove readers systematically misinterpret shaded central cones as deterministic point forecasts unless discrete quantile dotplots or unshaded partial-identification brackets (`Manski 2013`) are enforced at the grammar level.
  - **Declarative Visual Verification & Digital Longevity:** UW Interactive Data Lab (*Vega-Lite* / *Mosaic*), *ScholarQA* (Singh et al., *ACL* 2025), Holmes & Takeda (*"From Tamagotchis to Pet Rocks"*, 2023), Library of Congress *Recommended Formats Statement* (`fdd000461`), and POSI v2.0 (2025).
- **Verified Empirical Observations:** Mirrors the exact static-first longevity pattern that enables *Our World in Data* and *Mapping Inequality* (static GeoJSON/Parquet on object storage) to serve global scholarship at near-zero marginal hosting cost without database outages.
- **Open Research Frontiers:** Zero-server browser-side verification of RFC 6962 Salted-Envelope Merkle proofs and `DataBindingRef` slices over HTTP Range-requested `.parquet` and `.sqlite` files via `DuckDB-Wasm`.

---

## 5. Tradeoffs & Consequences

- **Positive:** Eliminates LLM chart/stat fabrication by construction; decouples backend scientific contracts from future frontend UI redesigns; guarantees 30-year survival even under complete organizational wind-down (operationalizing Sonderance's POSI v2.0 Living Will).
- **Negative / Accepted Costs:** New visualization archetypes require adding explicit `mark_intent` enums to the `UnderstandingPlan` contract rather than letting an LLM improvise arbitrary SVG/JS; full offline SQLite + Parquet editions require periodic build-and-checksum export runs (`sonderance-export`).

---

## 6. Explicit Reversal Conditions

1. **Zero Reversal on Data-By-Reference or "Pet Rock" Editions:** The ban on inline LLM-generated chart data arrays and the commitment to LoC-grade SQLite + Parquet archival editions are permanent architectural invariants.
2. **Contract Version Evolution (`v1` $\to$ `v2`):** When interactive Warburgian *Mnemosyne* multi-artifact spatial canvases or synchronized audio-transcript oral-history players are introduced in frontend builds, `UnderstandingPlan` will add backward-compatible discriminated `ViewBlock` variants (`constellation_canvas`, `time_aligned_media_transcript`) under `sonderance.understanding_plan.v2` while retaining strict `EvidenceSpan` / `SourceArtifact` SHA-256 reference binding.
