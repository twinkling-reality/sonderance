# Sonderance Frontend & Visualization Integration Guide

**Audience:** Frontend Engineers, Cartographers & Data Visualization Contributors  
**Backend Contract Version:** `sonderance.understanding_plan.v1` + REST `/api/v1/*`  
**Design Principle:** Aesthetic-Agnostic Semantic Backend — Zero Prescribed CSS, Colors, Fonts, or UI Framework Lock-In

---

## 1. Capabilities Supported by the Backend

Rather than coupling Sonderance to a conventional dashboard layout or requiring client applications to join raw database tables, the backend exposes **semantic, provenance-verified, zero-hallucination representations**:

1. **Interactive Multi-Scale Historical Atlas (`/api/v1/search`, `/api/v1/understand` with `modality_hint="spatial"`):**
   - Every historical location carries a mandatory **9-Tier `SpatialPrecision`** enum (`EXACT_PARCEL_OR_STRUCTURE` through `COUNTY_OR_ADMIN_DISTRICT_POLYGON`, `HISTORICAL_POLITY_OR_TERRITORY`, and `UNLOCATED_ATTESTED_TOPONYM`) plus `uncertainty_radius_meters` and diachronic `PlaceRelation` boundaries (e.g., *Sweetwater County, Wyoming Territory [1885]* overlapping *1868 Fort Bridger Shoshone-Bannock Treaty Territory*, prior to *State of Wyoming [1890]*).
   - **Client Pattern:** Render uncertainty-honest cartography (uncertainty halos, period-authentic territorial boundaries, and dedicated views for unlocated attested toponyms) rather than exact coordinate pin drops for approximate historical records.

2. **Quad-Temporal Chronicles & Fuzzy Timelines (`valid_bounds` + ISO 8601-2 EDTF):**
   - Every assertion revision provides both its raw **EDTF** expression (`1885-09-02`, `1921-05~`, `1942-02/1945-09`, `[1942-02..1945-09]`) and compiled 4-bound proleptic Gregorian day ordinals `(min_start, max_start, min_end, max_end)` with `set_semantics` (`SINGLE`, `CONTINUOUS_INTERVAL`, `ONE_OF_SET`, `ALL_OF_SET`), separated from Reporting Time (`reported_edtf`) and Epistemic Revision Time (`epistemic_effective_edtf`, e.g., 1944 *Korematsu* conviction $\to$ 1983 *coram nobis* vacatur).
   - **Client Pattern:** Distinguish *continuous durations* (guaranteed core `[max_start, min_end]` with onset/offset uncertainty ramps) from *one-of-a-set archival uncertainty* (discrete uncertainty markers across `[min_start, max_end]`) and *reporting/redress intervals* (`T2 - T1`, `T4 - T1`).

3. **Evidentiary-Dispute Triptychs & Primary Witness Inspection (`EvidentiaryDisputeBlock` + `EvidenceSpan`):**
   - When sources disagree (e.g., initial 1885 wire dispatch reporting 15 killed vs. Chinese Legation consular investigation documenting 28 killed, or euphemistic wartime administrative language vs. forced incarceration), competing claims coexist without destructive overwriting. Responses surface `competing_assertion_ids`, genealogical wire-reprint deduplication (`independent_provenance_chain_count` vs. total `supporting_evidence_span_count`), and W3C Web Annotation selectors (`exact_quote`, `char_start`/`char_end`, and IIIF 3.0 `iiif_canvas_uri` + `iiif_xywh` region coordinates).
   - **Client Pattern:** Side-by-side witness comparison panels where inspecting any claim highlights or crops the corresponding primary archival scan region via IIIF Image API 3.0 (`{canvas}/{xywh}/max/0/default.webp`).

4. **Constellation & Falsifiable Connection Explorer (`/api/v1/graph/subgraph/{id}`, `/api/v1/connections/*`, `RelationalSubgraphBlock`):**
   - Bounded 1–4 hop cycle-safe subgraphs distinguish 11 explicit `RelationshipSemantics` (from `DIRECTLY_DOCUMENTED` and `DOCUMENTED_HISTORICAL_INFLUENCE` to `THEMATIC_CONSTELLATION_ANALOGY` and `DISPUTED_RELATIONSHIP`). Every published `ConnectionHypothesis` carries $\ge 3$ mandatory `structural_divergences`, a live `negative_control_summary` base-rate, and `falsification_criteria`.
   - **Client Pattern:** Visually separate documented institutional/legal lineages from non-causal thematic analogies, surfacing *how two historical episodes differ* alongside what connects them.

5. **Econometric Identification & Abstention-First Societal Dynamics Workbench (`/api/v1/dynamics/*`, `GrammarVisualBlock`, `AbstentionDiagnosticBlock`):**
   - Exposes Empirical Bayes small-area shrinkage (`crude_rate` vs. `shrunk_rate` + `shrinkage_weight`), PELT structural breaks annotated with 4-Gate Measurement Attribution (`MEASUREMENT_COVERAGE_BREAK` vs. `SUBSTANTIVE_SOCIETAL_SHIFT`), Callaway-Sant'Anna dynamic event-study leads/lags ($\theta_{\text{es}}(e)$ with simultaneous `sup-t` bands alongside classic TWFE negative-weight diagnostics), Cinelli-Hazlett $\text{RV}_{q,\alpha}$ sensitivity contours, and 5-Stage gated forecasts or Manski partial-identification bounds.

6. **Polycentric Community Perspectives & Participatory Research Tasks (`/api/v1/community/*`, `/api/v1/research-tasks`):**
   - Entities carry non-overwriting Lattice-B `community_narratives` across overlapping communities, opt-in trauma content-gate flags (`requires_trauma_content_gate`), Local Contexts `TK`/`BC` protocol notices, and EPIG-ranked open `ResearchTask` cards matched to contributor expertise tags.

---

## 2. Generative Understanding Contract: `POST /api/v1/understand`

Calling `POST /api/v1/understand` returns a `ResolvedUnderstandingResponse` containing:
1. **`plan` (`UnderstandingPlan` v1):** Layout intent (`single_focus_with_caveats`, `coordinated_spatial_chronicle`, `evidentiary_dispute_triptych`, `econometric_identification_workbench`, `abstention_and_partial_bounds_brief`), `epistemic_headline_badge`, `view_blocks`, and `interactions` (`temporal_brush`, `entity_focus`, `spatial_region_select`, `sensitivity_slider`).
2. **`narrative_segments` (`ResolvedNarrativeSegment[]`):** Prose segments with server-interpolated `{{metric:...}}` values, explicit `assertion_arks`, `evidence_span_arks`, and `epistemic_status` badges.
3. **`resolved_slices` (`dict[binding_id, ResolvedDataSlice]`):** Checksummed tabular/subgraph rows (`slice_sha256`, `source_content_sha256`, `columns`, `rows`) resolved directly from SQL/Parquet via DuckDB/PyArrow. **Planners cannot emit inline numeric arrays.**
4. **`raw_evidence_witnesses` (`RawEvidenceWitness[]`):** Populated when `disclosure_depth == "raw_evidence"`.
5. **`freshness_banner` (`FreshnessBanner`):** Reflects live Universal Lineage DAG status (`FRESH` vs. `STALE_DEPENDENCY` if an upstream assertion or dataset was revised after compilation).

### Progressive Disclosure Depths (`disclosure_depth`)
A single underlying truth supports four monotonic depth levels without duplicating or distorting claims:
- `"summary"` — Headline epistemic badge, core lead segment, primary visual/abstention block.
- `"contextual"` — Historical context, institutional/legal scope divergence notes, Manski sensitivity brackets.
- `"scholarly"` — Full econometric diagnostics, sensitivity bounds ($\text{RV}_{q,\alpha}$, $E$-values, negative-weight share), competing historiographical assertions, and methodology metadata.
- `"raw_evidence"` — Full verbatim `EvidenceSpan` quotes, character offsets, IIIF bounding boxes, and cryptographic `content_sha256` custody hashes.

---

## 3. Mandatory Visual Epistemic Invariants

While visual styling is completely decoupled from the backend, four **scientific rendering invariants** encoded in `UnderstandingPlan` v1 must be honored by every compliant client:

1. **Manski Partial-Identification Bounds (`uncertainty_semantics == "partial_identification_manski_bounds"` / `forbid_central_point_line == true`):**
   - **Never** draw a central trend line or Gaussian bell/fan gradient inside a Manski bound `[bound_lower, bound_upper]`. Every point inside the identification region is equally consistent with the maintained assumptions; drawing a midpoint line induces false point-estimate anchoring. Render as hollow brackets, range bars, or uniform interval bands coupled to the `sel_gamma` sensitivity slider.
2. **Calibrated Probabilistic Forecasts (`mark_intent == "quantile_dotplot"` or `"distribution_interval_strip"`):**
   - Prefer discrete frequency framings (e.g., 20-dot or 50-dot Kay et al. 2016 quantile dotplots or explicit 50%/80%/95% interval strips) alongside the `RollingOriginScorecard` (`candidate_crps` vs. `seasonal_naive_crps` and empirical coverage).
3. **Legal Determination vs. Historical Reality (`epistemic_state.legal_determination`):**
   - Never collapse `NO_BILL_RETURNED`, `ACQUITTED`, or `NOT_STATUTORILY_AVAILABLE` into "event did not occur" or "not racially motivated." Surface `legal_determination.divergence_note` whenever procedural outcomes diverge from primary historical documentation.
4. **Trauma-Informed Opt-In Gating (`X-Acknowledge-Trauma-Gate`):**
   - For `R2_SENSITIVE_TRAUMA_OR_CULTURAL` and `R3_LIVING_PERSON_OR_ACTIVE_LEGAL` records, send `X-Acknowledge-Trauma-Gate: false` on initial unacknowledged browse loads and present a dignified, non-sensationalized contextual opt-in gate before requesting raw distressing testimony or imagery.

---

## 4. Latency Profile & Caching Strategy

- **Assertion & Revision Reads (`GET /api/v1/assertions/{id}`, `/versions/{v}`):** `< 2 ms` local SQLite / single-digit ms PostgreSQL; emits strong cryptographic **`ETag: "<canonical_sha256>"`** headers for HTTP caching. Version-pinned URLs (`/versions/1`) are immutable forever (unless tombstoned, in which case they transition cleanly to a COAR Tombstone JSON envelope).
- **1–4 Hop Subgraph Exploration (`GET /api/v1/graph/subgraph/{id}`):** Measured at **`0.685 ms`** over 50,000 assertions via cycle-safe indexed queries.
- **Deterministic `UnderstandingPlan` Compilation & DuckDB/Arrow Slice Resolution (`POST /api/v1/understand`):** `< 5–25 ms` with `SONDERANCE_LLM_PROVIDER=none`.
- **Heavy Econometric / Bootstrap Runs (`POST /api/v1/dynamics/runs`) & Bulk Archival Ingestion:** `50 ms – 1.5 s` synchronous for medium panels; use `POST /api/v1/jobs` (`202 Accepted` + progress polling & cancellation) for multi-million-row panel estimations or bulk archival harvesting.
- **Static Offline / Edge Portability:** Because `sonderance-export` compiles the public repository into a self-contained `archive.sqlite` + `.parquet` + `knowledge_graph.jsonld` bundle, client applications can also support offline/archival-kiosk browsing via `DuckDB-Wasm` or `sql.js`.
