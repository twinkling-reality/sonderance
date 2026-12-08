# Sonderance Frontend, Monograph Reader & Visualization Integration Guide

**Audience:** Frontend Engineers, Cartographers & Data Visualization Contributors  
**Backend Contract Version:** `sonderance.understanding_plan.v1` + REST `/api/v1/*`  
**Contract Sync Artifacts:** [`contracts/openapi.v1.json`](../../contracts/openapi.v1.json), [`contracts/understanding_plan.v1.schema.json`](../../contracts/understanding_plan.v1.schema.json), [`web/src/generated/contracts.ts`](../../web/src/generated/contracts.ts)  
**Reference Implementation:** [`web/`](../../web/) (React 19 + TypeScript + Vite + Vanilla CSS) & [`src/sonderance/understanding/static_viewer.py`](../../src/sonderance/understanding/static_viewer.py) (30-Year Offline Static HTML5 Reader)

---

## 1. Architectural Principle: Aesthetic-Agnostic Semantic Backend, Rigorous Editorial Clients

Rather than coupling Sonderance's epistemic kernel to a transient UI framework or requiring client applications to join raw database tables, the backend exposes **semantic, provenance-verified, zero-hallucination contracts** (`UnderstandingPlan` v1 and `/api/v1/*`). Any compliant client—including Sonderance's flagship React 19 archival monograph reader ([`web/`](../../web/)) and the zero-server 30-year offline HTML5 reader ([`static_viewer.py`](../../src/sonderance/understanding/static_viewer.py))—consumes deterministic schemas synchronized automatically via `uv run sonderance-contracts` ([`src/sonderance/api/contract_export.py`](../../src/sonderance/api/contract_export.py)).

```mermaid
flowchart LR
    Py["Pydantic v2 & FastAPI Schemas (contracts.py, schemas.py, app.py)"]
    CLI["sonderance-contracts (--check in CI)"]
    OA["contracts/openapi.v1.json"]
    JS["contracts/understanding_plan.v1.schema.json"]
    TS["web/src/generated/contracts.ts"]
    Web["web/ React 19 Archival Monograph Reader & Workbench"]
    Pet["static_viewer.py (index.html + viewer/* Offline Edition)"]

    Py --> CLI
    CLI --> OA
    CLI --> JS
    CLI --> TS
    TS --> Web
    Py --> Pet
```

---

## 2. Six Domain Capabilities Supported by the Backend & Reference Reader

1. **Interactive Multi-Scale Historical Atlas (`/api/v1/places`, `/api/v1/search`, `/api/v1/understand` with `modality_hint="spatial"`):**
   - Every historical location carries a mandatory **9-Tier `SpatialPrecision`** enum (`EXACT_PARCEL_OR_STRUCTURE` through `COUNTY_OR_ADMIN_DISTRICT_POLYGON`, `HISTORICAL_POLITY_OR_TERRITORY`, and `UNLOCATED_ATTESTED_TOPONYM`) plus `uncertainty_radius_meters` and diachronic `PlaceRelation` boundaries (e.g., *Sweetwater County, Wyoming Territory [1885]* overlapping *1868 Fort Bridger Shoshone-Bannock Treaty Territory*, prior to *State of Wyoming [1890]*).
   - **Client Pattern:** Render uncertainty-honest cartography (uncertainty halos, period-authentic territorial boundaries, and dedicated views for unlocated attested toponyms) rather than exact coordinate pin drops for approximate historical records.

2. **Quad-Temporal Chronicles & Fuzzy Timelines ([`FuzzyTimelineChart.tsx`](../../web/src/components/charts/FuzzyTimelineChart.tsx)):**
   - Every assertion revision provides both its raw **EDTF** expression (`1885-09-02`, `1921-05~`, `1942-02/1945-09`, `[1942-02..1945-09]`) and compiled 4-bound proleptic Gregorian day ordinals `(min_start, max_start, min_end, max_end)` with `set_semantics` (`SINGLE`, `CONTINUOUS_INTERVAL`, `ONE_OF_SET`, `ALL_OF_SET`), separated from Reporting Time (`reported_edtf`) and Epistemic Revision Time (`epistemic_effective_edtf`, e.g., 1944 *Korematsu* conviction $\to$ 1983 *coram nobis* vacatur).
   - **Client Pattern:** Visually distinguish *continuous durations* (guaranteed active core `[max_start, min_end]` with onset/offset uncertainty ramps) from *one-of-a-set archival uncertainty* (discrete uncertainty markers across `[min_start, max_end]`) and *reporting/redress intervals* (`T2 - T1`, `T4 - T1`).

3. **Evidentiary-Dispute Triptychs & Split-Screen IIIF Witness Inspection ([`EvidenceDrawer.tsx`](../../web/src/components/evidence/EvidenceDrawer.tsx)):**
   - When sources disagree (e.g., initial 1885 wire dispatch reporting 15 killed vs. Chinese Legation consular investigation documenting 28 killed, or War Relocation Authority bureaucratic euphemisms vs. forced incarceration), competing claims coexist without destructive overwriting. Calling `GET /api/v1/evidence/by-ark?ark=...` resolves any assertion, revision, span, source, dataset, run, or forecast ARK into a unified `EvidenceDossierResponse` carrying W3C Web Annotation selectors (`exact_quote`, `char_start`/`char_end`), IIIF 3.0 `iiif_canvas_uri` + `iiif_xywh` bounding boxes, 5D `EpistemicStateVector` dimensions, `independent_provenance_chain_count`, and multi-format cryptographic citation receipts (BibTeX, CSL-JSON, APA-7th, LOUD JSON-LD 1.1).

4. **Constellation & Falsifiable Connection Explorer ([`ChronicleExplorer.tsx`](../../web/src/components/explorer/ChronicleExplorer.tsx)):**
   - Bounded 1–4 hop cycle-safe subgraphs (`GET /api/v1/graph/subgraph/{entity_id}`) distinguish 11 explicit `RelationshipSemantics` (from `DIRECTLY_DOCUMENTED` and `DOCUMENTED_HISTORICAL_INFLUENCE` to `THEMATIC_CONSTELLATION_ANALOGY` and `DISPUTED_RELATIONSHIP`). Every published `ConnectionHypothesis` (`GET /api/v1/connections`) carries $\ge 3$ mandatory `structural_divergences`, a live `negative_control_summary` base-rate, and explicit `falsification_criteria`.

5. **Econometric Identification & Abstention-First Societal Dynamics Workbench ([`DynamicsWorkbench.tsx`](../../web/src/components/dynamics/DynamicsWorkbench.tsx)):**
   - Exposes Clayton-Kaldor Empirical Bayes small-area shrinkage ([`EmpiricalBayesShrinkageChart.tsx`](../../web/src/components/charts/EmpiricalBayesShrinkageChart.tsx)), exact Poisson-deviance PELT structural breaks annotated with 4-Gate Measurement Attribution ([`PeltBreakOverlayChart.tsx`](../../web/src/components/charts/PeltBreakOverlayChart.tsx)), Callaway-Sant'Anna dynamic event-study leads/lags ($\theta_{\text{es}}(e)$ simultaneous `sup-t` bands alongside classic TWFE negative-weight diagnostics and Rambachan-Roth *HonestDiD* $\Delta^{\text{RM}}(\bar{M})$ / $\Delta^{\text{SD}}(M)$ breakdown $\bar{M}^*$ in [`CausalEventStudyChart.tsx`](../../web/src/components/charts/CausalEventStudyChart.tsx)), Global Moran's $I$ / BH-FDR Anselin LISA spatial diagnostics, and 5-Stage gated Kay (2016) quantile dotplot forecasts ([`QuantileDotplotChart.tsx`](../../web/src/components/charts/QuantileDotplotChart.tsx)) or Manski partial-identification brackets ([`ManskiBoundsChart.tsx`](../../web/src/components/charts/ManskiBoundsChart.tsx) + [`EpistemicAbstentionCard.tsx`](../../web/src/components/understanding/EpistemicAbstentionCard.tsx)).

6. **Polycentric Community Perspectives, Legal-Scope Firewalls & 19-Type Collective Review ([`CommunityWorkbench.tsx`](../../web/src/components/community/CommunityWorkbench.tsx)):**
   - Surfaces non-overwriting Lattice-B `community_narratives`, rolling-agency `R2`/`R3` opt-in trauma content gates, [`LegalScopeBanner.tsx`](../../web/src/components/community/LegalScopeBanner.tsx) procedural-vs-historical divergence alerts, `R3ContemporaryCaseEnvelope` fair-report firewalls, SKOS-XL reparative terminology (`GET /api/v1/vocabulary`), Salted Merkle `PublicationSnapshot` verification (`GET /api/v1/snapshots/{id}/verify`), EPIG-ranked `ResearchTask` cards, and interactive submission/quorum adjudication across all 19 `ContributionType`s (`CT-01`..`CT-19`).

---

## 3. Generative Understanding Contract & Reference Reader Architecture (`web/`)

Calling `POST /api/v1/understand` (or re-slicing a persisted plan via `GET /api/v1/understand/{plan_id}?depth=...`) returns a `ResolvedUnderstandingResponse` rendered by [`UnderstandingReader.tsx`](../../web/src/components/understanding/UnderstandingReader.tsx) and [`ViewBlockRenderer.tsx`](../../web/src/components/understanding/ViewBlockRenderer.tsx):

1. **`plan` (`UnderstandingPlan` v1):** Layout intent (`single_focus_with_caveats`, `coordinated_spatial_chronicle`, `relational_constellation_dossier`, `evidentiary_dispute_triptych`, `econometric_identification_workbench`, `abstention_and_partial_bounds_brief`), `epistemic_headline_badge`, `view_blocks`, and `interactions` (`temporal_brush`, `entity_focus`, `spatial_region_select`, `sensitivity_slider`).
2. **`narrative_segments` (`ResolvedNarrativeSegment[]`):** Prose segments with server-interpolated `{{metric:...}}` values, clickable `assertion_arks` and `evidence_span_arks` opening [`EvidenceDrawer.tsx`](../../web/src/components/evidence/EvidenceDrawer.tsx), and `epistemic_status` badges.
3. **`resolved_slices` (`dict[binding_id, ResolvedDataSlice]`):** Checksummed tabular/subgraph rows (`slice_sha256`, `source_content_sha256`, `columns`, `rows`) resolved directly from SQL/Parquet via DuckDB/PyArrow. **Planners cannot emit inline numeric arrays.**
4. **`raw_evidence_witnesses` (`RawEvidenceWitness[]`):** Populated when `disclosure_depth == "raw_evidence"`.
5. **`freshness_banner` (`FreshnessBanner`):** Rendered by [`StalenessBanner.tsx`](../../web/src/components/understanding/StalenessBanner.tsx) whenever Universal Lineage DAG propagation marks an artifact `STALE_DEPENDENCY` or `INVALIDATED_RETRACTED`.

### Monotonic Four-Tier Progressive Disclosure (`L0`..`L3`)
A single verified `UnderstandingPlan` supports four monotonic reader depths without duplicating or distorting claims:
- **`L0` (`"summary"`):** Headline epistemic badge, freshness banner, core lead segment, and primary visual or `AbstentionDiagnosticBlock`.
- **`L1` (`"contextual"`):** Historical context, institutional/legal scope divergence notes, coordinated secondary views, and Manski $\gamma$ sensitivity brackets.
- **`L2` (`"scholarly"`):** Full econometric diagnostics, sensitivity bounds (Cinelli-Hazlett $\text{RV}_{q,\alpha}$, Rambachan-Roth *HonestDiD* $\bar{M}^*$, $E$-values, TWFE negative-weight share, 4-Gate break attribution), competing historiographical assertions, and lineage manifests.
- **`L3` (`"raw_evidence"`):** Verbatim `EvidenceSpan` quotes, character offsets, IIIF 3.0 `xywh` bounding boxes, Local Contexts `TK`/`BC` protocol notices, and cryptographic `content_sha256` custody hashes.

---

## 4. Mandatory Visual Epistemic Invariants

While visual styling is decoupled from the backend, four **scientific rendering invariants** encoded in `UnderstandingPlan` v1 are enforced by automated Vitest and Playwright assertions across [`web/src/__tests__/app.test.tsx`](../../web/src/__tests__/app.test.tsx):

1. **Manski Partial-Identification Bounds (`uncertainty_semantics == "partial_identification_manski_bounds"` / `forbid_central_point_line == true`):**
   - **Never** draw a central trend line, midpoint dot, or Gaussian bell/fan gradient inside a Manski or HonestDiD partial-identification interval `[bound_lower, bound_upper]`. Every point inside the identification region is equally consistent with the maintained assumptions; drawing a midpoint line induces false point-estimate anchoring. [`ManskiBoundsChart.tsx`](../../web/src/components/charts/ManskiBoundsChart.tsx) renders strictly hollow range brackets (`data-forbid-central-line="true"`, verified to emit zero `<path>`, `<polyline>`, `<line>`, `<circle>`, or `<linearGradient>` central/fan SVG elements) coupled to the interactive $\gamma$ ascertainment slider.
2. **Calibrated Probabilistic Forecasts (`mark_intent == "quantile_dotplot"` or `"distribution_interval_strip"`):**
   - [`QuantileDotplotChart.tsx`](../../web/src/components/charts/QuantileDotplotChart.tsx) renders discrete frequency framings (Kay et al. 2016 quantile dotplots plus explicit 50%/80%/95% interval strips) paired directly with the `RollingOriginScorecard` (`candidate_crps` vs. `seasonal_naive_crps` and `drift_crps`, Winkler scores, empirical 80%/95% coverage) and cryptographic `preregistration_sha256`.
3. **Legal Determination vs. Historical Reality (`epistemic_state.legal_determination`):**
   - [`LegalScopeBanner.tsx`](../../web/src/components/community/LegalScopeBanner.tsx) ensures `NO_BILL_RETURNED`, `ACQUITTED`, or `NOT_STATUTORILY_AVAILABLE` (e.g., the 1885 Sweetwater County territorial grand jury refusal to indict following the Rock Springs Massacre, or 1982–1987 state vs. federal rulings in the killing of Vincent Chin) never collapse into *"event did not occur"* or *"not racially motivated,"* displaying `burden_of_proof`, `jurisdiction_label`, and `divergence_note` alongside corroborated historical findings.
4. **Rolling-Agency Trauma-Informed Opt-In Gating (`X-Acknowledge-Trauma-Gate`):**
   - [`App.tsx`](../../web/src/App.tsx) and [`EvidenceDrawer.tsx`](../../web/src/components/evidence/EvidenceDrawer.tsx) maintain a persistent masthead rolling-agency toggle (`acknowledgeTraumaGate`). When set to `false`, requests for `R2_SENSITIVE_TRAUMA_OR_CULTURAL` or `R3_LIVING_PERSON_OR_ACTIVE_LEGAL` witnesses receive structured `HTTP 403 TRAUMA_CONTENT_GATE_REQUIRED` responses and present a dignified, non-sensationalized contextual opt-in card allowing readers to opt in or re-enable protection at any time.

---

## 5. Latency Profile, Caching & 30-Year Offline Static Reader Portability

- **Assertion, Revision & Unified ARK Dossier Reads (`GET /api/v1/assertions/{id}`, `/versions/{v}`, `GET /api/v1/evidence/by-ark`):** `< 2 ms` local SQLite / single-digit ms PostgreSQL; emits strong cryptographic **`ETag: "<canonical_sha256>"`** headers. Version-pinned URLs (`/versions/1`) are immutable forever (unless tombstoned, transitioning cleanly to a COAR Tombstone JSON envelope).
- **1–4 Hop Subgraph Exploration (`GET /api/v1/graph/subgraph/{entity_id}`):** Sub-millisecond traversal (`0.69 ms` over 50,000 assertions) via dialect-portable SQL `WITH RECURSIVE` cycle-safe CTEs across SQLite 3.45+ and PostgreSQL 16/17.
- **Deterministic `UnderstandingPlan` Compilation & Slice Resolution (`POST /api/v1/understand`, `GET /api/v1/understand/{plan_id}`):** `< 5–25 ms` with `SONDERANCE_LLM_PROVIDER=none`.
- **Heavy Econometric / Bootstrap Runs (`POST /api/v1/dynamics/runs`) & Async Worker Leases (`POST /api/v1/jobs`):** Synchronous `< 1.5 s` for medium panels; multi-worker asynchronous execution via `sonderance-worker` (`202 Accepted` + progress polling & cooperative cancellation).
- **Zero-Server 30-Year Offline Archival Edition Reader ([`static_viewer.py`](../../src/sonderance/understanding/static_viewer.py)):** Every `sonderance-export` archival edition bundles a self-contained HTML5/CSS/ES2022 monograph reader (`index.html`, `viewer/styles.css`, `viewer/edition_data.js`, `viewer/app.js`) compiled deterministically from `archive.sqlite` and `datasets/*.parquet` with **zero external CDN dependencies**, enabling full offline search, IIIF `xywh` witness inspection, SHA-256 citation verification, and Manski/EB/DiD chart exploration directly from `file:///.../index.html` decades after cloud servers are gone.
