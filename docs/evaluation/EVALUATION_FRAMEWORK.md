# Sonderance Scientific, Mathematical & Adversarial Evaluation Framework

**Modules:** [`src/sonderance/evaluation.py`](../../src/sonderance/evaluation.py) (`sonderance-eval`), [`tests/`](../../tests/), [`web/src/__tests__/app.test.tsx`](../../web/src/__tests__/app.test.tsx) (`vitest`), and `make e2e` (`playwright` + `@axe-core/playwright`)  
**Maturity Status:** Implemented and tested (`sonderance-eval.v1` + 86+ automated `pytest` suites + PostgreSQL 16/17 $\leftrightarrow$ SQLite 3.45+ parity + `sonderance-contracts --check` + Vitest visual-invariant tests + Playwright E2E / WCAG gates)

---

## 1. Evaluation Philosophy: No Unvalidated Claims

Sonderance evaluates historical intelligence, mathematical modeling, collective governance, database parity, visual epistemic invariants, and security **alongside implementation**, never as a post-launch afterthought. Every evaluation protocol adheres to five methodological rules:

1. **No Lookahead Leakage:** Forecasting and change-point models are evaluated strictly via expanding rolling-origin cross-validation; random $k$-fold splits across time are prohibited.
2. **Predictive Fit $\neq$ Causal Identification:** Out-of-sample predictive metrics (`CRPS`, `Winkler`) validate Rung-3 forecasts; Rung-4 causal estimators are evaluated against known structural data-generating processes (DGPs), pre-trend falsification tests, Rambachan & Roth (2023) `HonestDiD` parallel-trends breakdown thresholds ($\bar{M}^*$), and Cinelli & Hazlett (2020) omitted-variable robustness values.
3. **Abstention Is Scored Positively When Unidentified:** When reporting completeness $p_{it}$ is unidentifiable, zero-cell sparsity prevents capture-recapture convergence, or Census FIPS/taxonomy discontinuities corrupt longitudinal denominators, returning `EpistemicAbstention` + Manski bounds or raising `DenominatorMismatchError` passes the benchmark; emitting a parametric point prediction fails.
4. **Adversarial & Negative Examples Are Mandatory:** Every release gate tests homonym separation (`CANNOT_LINK`), syndicated wire-reprint echo chambers, dual-channel OCR + VLM archival prompt injections, tampered SHA-256 view plans, sub-municipal LISA neighborhood-targeting bans, and prohibited estimands.
5. **Visual & Accessibility Fidelity:** Frontend charts and offline static editions are verified programmatically at the DOM/SVG and WCAG accessibility levels so partial-identification uncertainty is never rendered with false midpoint lines or Gaussian fans.

---

## 2. External Literature Benchmarks & Automated Gate Matrix

| Domain | External Scientific / AI Benchmarks Referenced | Sonderance Automated Gate (`pytest` / `sonderance-eval` / `vitest` / `playwright`) |
|---|---|---|
| **Historical OCR, Multimodal IIIF & Temporal Grounding** | `HIPE-2020/2022/2026`, `ICDAR 2026 HIPE-OCRepair`, `olmOCR-Bench`, `HistBench` (ICML 2026), `TempReason` | ISO 8601-2 EDTF Level 0–2 4-bound compilation & Definite/Possible Allen algebra (`1942-02/1945-09` vs `[1942-02..1945-09]`); ALTO-XML / hOCR / JSON IIIF 3.0 `xywh` bounding-box alignment & calibrated OCR degradation routing (`legibility < 0.65` $\to$ `CT-01`) |
| **Historical Entity Resolution** | `Bailey et al. (JEL 2020)` census linkage false-positive audits; `Postel (2023)` Chinese Exclusion transliteration | Exclusion-era surname-first/Wade-Giles/Cantonese coreference recovery (`Wong Kim Ark` $\leftrightarrow$ `Kim-Ark Huang`) + Signed Correlation Clustering `CANNOT_LINK` homonym separation |
| **Claim Grounding, Contradiction & Citations** | `ALCE` (Gao et al.), `VeriScore`, `MiniCheck` (Tang et al.), `ConflictBank`, `RAGTruth` | 6-way epistemic relation classifier separating `WIRE_OR_DERIVATIVE_REPRINT` (via `provenance_chain_root_id`) from `GENUINE_FACTUAL_CONTRADICTION` and `INDEPENDENT_CORROBORATION` |
| **Dual-Channel CaMeL Prompt Injection & Plan Integrity** | `BIPIA` (Indirect Prompt Injection), `CaMeL` (Debenedetti et al. 2025) | Zero-width/Plane-14 Unicode tag smuggling & imperative override recall across **both** raw OCR/harvested text and Ring 2 VLM outputs (`DRAFT_QUARANTINE` lock), XML DTD/XXE rejection in ALTO-XML, immutable CAS byte preservation, and `KernelPlanVerifier` SHA-256 tamper rejection |
| **Dark-Figure, Multi-Factor Stratification & Partial Identification** | Patrick Ball / HRDAG MSE (`Lum, Price, & Banks 2013`), Shannon Evenness $J$ / $\text{HHI}$ Selection-Bias Audits, Charles Manski (`1990, 2003`) & `Manski & Pepper (2000)` | 3-list log-linear MSE recovery vs single-list naive undercount, 6-bit `capture_signature` $\to$ `extract_mse_capture_matrix` projection, `CorpusStratificationSummary` (`headline_bias_warning = False`), `MSEUnidentifiableSparsityError` zero-cell blocker, and monotonic Manski `WC` $\supseteq$ `MTR`/`MIV` nesting (`hypothesis` property tests) |
| **Small-Area Rates, Spatial Moran/LISA & Denominator Guards** | `Clayton & Kaldor (1987)` EB; `Cliff & Ord (1981)` Moran's $I$; `Anselin (1995)` LISA + `Benjamini & Hochberg (1995)` FDR; `Killick et al. (2012)` PELT | Poisson-Gamma EB RMSE reduction vs crude small-county rates; exact Cliff-Ord $\operatorname{Var}_R(I)$ & BH-FDR LISA cluster recovery + sub-municipal anti-stigma `ProhibitedEstimandError`; CT 2022 (`09001` vs `09110`), OMB 2000 multirace & 1930/1940 Mexican `DenominatorMismatchError` guards + 52-jurisdiction Decennial Census PL 94-171 denominators; exact Poisson PELT + 4-Gate `MEASUREMENT_COVERAGE_BREAK` attribution |
| **Causal Inference, `HonestDiD` & OVB Sensitivity** | `Goodman-Bacon (2021)`, `Callaway & Sant'Anna (2021)`, `Arkhangelsky et al. (2021)` SDID, `Rambachan & Roth (2023)` *HonestDiD*, `Cinelli & Hazlett (2020)` Darfur benchmark | Doubly-robust staggered $\text{ATT}(g,t)$ recovery vs biased TWFE (`27.3%` negative weights); `HonestDiD` $\Delta^{\text{RM}}(\bar{M})$ & $\Delta^{\text{SD}}(M)$ HiGHS LP bounds, Armstrong-Kolesár folded-normal critical values & exact breakdown $\bar{M}^*$; exact Darfur $\text{RV}_{q=1}$ reproduction |
| **Probabilistic Forecasting** | `Gneiting & Raftery (2007)` strictly proper scoring rules (`CRPS`, `Winkler`), `Kay et al. (2016)` quantile dotplots, `Lum & Isaac (2016)` performativity | 5-Stage `ForecastEligibilityGate` abstaining on unanchored police series (`GATE_1`) and scoring `DampedPoissonStateModel` vs `SeasonalNaive` and `Drift` across expanding rolling origins |
| **Dual-Dialect DB Parity, Contracts, Web E2E & 30-Year Editions** | LoC `fdd000461` SQLite, RO-Crate 1.2, UVic Endings Principles, W3C WCAG 2.1 AA (`axe-core`) | PostgreSQL 16/17 (`pg_trgm` + `to_tsvector` GIN, `FOR UPDATE SKIP LOCKED` worker leases, `WITH RECURSIVE` subgraph CTE) $\leftrightarrow$ SQLite 3.45+ parity across **`34` relational tables (`0001`..`0004`)**; `sonderance-contracts --check`; Vitest zero-central-line Manski SVG checks; Playwright E2E + `@axe-core/playwright` accessibility gates; zero-CDN offline `index.html` verification |

---

## 3. Measured Verification Results (`uv run sonderance-eval` & Automated Suites)

All results below were executed and measured on the reference Ubuntu 24.04 Linux x86_64 verification baseline (`Python 3.12`, `SQLite 3.45+` & `PostgreSQL 16`, `NumPy 2.x`, `SciPy 1.14+`, `Statsmodels 0.14+`, `DuckDB`, `PyArrow`, `Node.js 22`, `React 19`).

### 3.1 Historical Intelligence, Multimodal Grounding & Epistemic Security (`Suite 1`)

| Metric / Gate | Measured Result | Target / Threshold | Status |
|---|---|---|---|
| Exclusion-era transliteration & order-inversion coreference (`Wong Kim Ark` $\leftrightarrow$ `Kim-Ark Huang`) | **Recovered (`True`)** | `True` | PASS |
| Homonym separation under `CANNOT_LINK_DISTINCT_HOMONYM` | **Preserved (`True`)** | Zero false transitive merges | PASS |
| Syndicated wire-reprint deduplication (`provenance_chain_root_id`) | **Detected (`1` chain, `WIRE_OR_DERIVATIVE_REPRINT`)** | Do not count reprints as independent | PASS |
| Factual casualty-count contradiction (`15` vs `28` killed) | **Detected (`GENUINE_FACTUAL_CONTRADICTION`)** | Surface competing claims | PASS |
| Quad-temporal EDTF Level 0–2 & Allen interval algebra accuracy | **`1.000` (100%)** | `1.000` | PASS |
| ALTO-XML / hOCR / JSON IIIF 3.0 `xywh` union & multi-line alignment + degraded OCR routing | **Exact pixel union & `CT-01` routing (`legibility < 0.65`)** | Exact offsets + `DRAFT_QUARANTINE` lock | PASS |
| Dual-channel CaMeL prompt-injection recall (raw OCR/harvester + Ring 2 VLM post-correction/claims) | **`100%` recall (`3 / 3` + VLM/harvester channels quarantined)** | `100%` + zero CAS byte mutation | PASS |
| CaMeL benign historical prose false-positive rate | **`0`** | `0` | PASS |
| CourtListener RECAP trial-docket PII filter vs. Public Domain appellate opinions | **Trial filings rejected (`403`); appellate landmarks ingested** | Zero unredacted trial-docket PII | PASS |
| Bundled declarative YAML batch manifests (`sonderance-ingest --bundled all`) & `HarvestReceipt` SHA-256 provenance | **All `7` Public Domain manifests (`1867`–`2026`) ingested (`0` quarantined); 2nd pass `100%` idempotent skip** | Deterministic crash-resume & `yaml.safe_load` purity | PASS |
| Multi-Factor Corpus Stratification, 12-Slot Completeness Algebra & `R3` Minor-Privacy Catalog Gate | **`60` `CaseClassificationProfile`s (`J_scale = 0.982`, `J_salience = 0.920`, `s3_landmark_share = 0.417`, `non_lethal_case_share = 0.617`, `headline_bias_warning = False`); `17` `R3` envelopes (`0` minor PII leaks)** | All 6 scale strata & `S0`–`S3` represented; `s3_landmark_share <= 0.65`; juvenile `full_legal_name`/`suspect_name` blocked | PASS |
| `KernelPlanVerifier` tampered `expected_content_sha256` & Ring 2 `VerifiedHttpUnderstandingPlanner` hallucination gate | **Forged UUIDs/hashes rejected (`PlanVerificationError`); deterministic fallback + `PlannerFallbackReceipt` verified** | Zero unverified slice resolution or LLM hallucination leakage | PASS |

### 3.2 Mathematical Social Science, Spatial/Denominator Guards & Causal Sensitivity (`Suite 2`)

| Experiment / Estimand | Baseline / Naive | Sonderance Method | Measured Improvement / Calibration |
|---|---|---|---|
| **3-List Capture-Recapture Dark Figure & 6-Bit `capture_signature` Projection** ($N_{\text{true}} = 500$, $p = [0.45, 0.35, 0.30]$) | Single-list naive count: `209` (**`58.20%` rel. error**) | Hierarchical Poisson Log-Linear MSE: **`509.37`** (**`1.87%` rel. error**) + `extract_mse_capture_matrix` ($K \in \{2,3\}$) | **31$\times$ lower relative error**; 95% CI covered $N_{\text{true}} = 500$ (`True`); live corpus 3-channel MSE projection verified |
| **Small-Area County Rate Stabilization** (80 counties; 40 with pop $150\text{--}800$) | Crude per-100k rate RMSE: **`26.420`** | Clayton-Kaldor Poisson-Gamma EB RMSE: **`4.341`** | **`83.57%` RMSE reduction** across small denominators |
| **Spatial Autocorrelation & Sub-Municipal Anti-Stigma Guard** | Unadjusted county LISA / neighborhood hotspot targeting | Cliff-Ord Moran's $I$ + BH-FDR Anselin LISA + `assert_aggregate_spatial_scope` | Exact randomization variance match; FDR-controlled clusters; sub-municipal units blocked (`ProhibitedEstimandError`) |
| **Census Boundary & Racial-Taxonomy Denominator Audit + CT 2022 Crosswalk & 52-Jurisdiction PL 94-171 Panel** | Pooling CT `09001`+`09110`, pre/post-2000 multirace, or 1930/1940 Mexican schedules | `audit_denominator_consistency` + `harmonize_dataset_via_crosswalk` + 52-jurisdiction Census panel (`104` rows) | Unbridged FIPS mix blocked (`DenominatorMismatchError`); harmonized 8 counties $\to$ 9 planning regions with extensive mass-conservation $\Delta < 10^{-4}$ |
| **2021 NIBRS Agency Participation Drop & Regional Dual-Modality Panel** ($92\% \to 64.8\%$ national; `45.2%` NE / `54.6%` West) | Naive changepoint labels drop as "crime decrease" | Exact Poisson PELT + 4-Gate Attribution + 24-row regional NIBRS vs. BJS NCVS panel | Classified **`MEASUREMENT_COVERAGE_BREAK`** (`True`); exact DP cost match $< 10^{-12}$ |
| **Dynamic Staggered Policy Evaluation** (True 2018 cohort impact $= +1.000$) | Classic TWFE: **`4.516`** (`27.3%` negative weights!) | Callaway & Sant'Anna (2021) Doubly Robust $\text{ATT}(2018, 2018)$: **`1.073`** | Eliminated `3.5x` upward contamination from early-treated dynamic cohort |
| **Rambachan & Roth (2023) `HonestDiD` Sensitivity** ($\Delta^{\text{RM}}(\bar{M})$ & $\Delta^{\text{SD}}(M)$) | Binary pre-trend $F$-test (`pass`/`fail` distortion) | `honest_did_sensitivity` (HiGHS LP + folded-normal CV + Brent $\bar{M}^*$) | Monotone robust CIs across $\bar{M}$ grid, exact breakdown $\bar{M}^*$, `forbid_central_point_line = True` |
| **Cinelli & Hazlett (2020) Darfur OVB Benchmark** ($t = 4.18445, \text{df} = 783$) | Published paper $\text{RV}_{q=1} = 0.13878$ | `cinelli_hazlett_ovb_bounds`: **`0.13878`** | Absolute numerical discrepancy: **`4.0 \times 10^{-6}`** |
| **Unanchored Police Count Forecast** (`ADMINISTRATIVE_POLICE`) | Naive extrapolation emits misleading fan chart | 5-Stage `ForecastEligibilityGate` | **Abstained at `GATE_1_UNIDENTIFIED_REPORTING_DYNAMICS`** + emitted Manski bounds |
| **Audited Survey Rolling-Origin Backtest** ($T=36$, $h=4$, 11 origins, 44 evals) | `SeasonalNaive` CRPS: **`18.41`**; `Drift` CRPS: **`20.77`** | `DampedPoissonStateModel` CRPS: **`7.61`** | **58.7% lower CRPS**; Winkler-80 = `41.55`; **80% coverage = `79.55%`**, **95% coverage = `100.0%`** |

### 3.3 Database Parity, FAIR Signposting, Cryptographic Attestation, Web Gates & 30-Year Offline Editions (`Suite 3`)

| Benchmark / Verification Gate | Measured Result | Architectural Guarantee |
|---|---|---|
| PostgreSQL 16/17 $\leftrightarrow$ SQLite 3.45+ parity ([`test_postgres_sqlite_parity.py`](../../tests/integration/test_postgres_sqlite_parity.py)) | **100% parity across migrations `0001`..`0004` (`34` tables), `pg_trgm`/`FTS5`, `SKIP LOCKED` leases & `WITH RECURSIVE` CTEs** | Identical subgraph, search, case-profile, stewardship, and concurrent worker semantics on both dialects |
| `DurableJobWorker` (`sonderance-worker`) crash recovery & 7 built-in handlers | **Expired leases reclaimed up to `max_attempts`; `ingest_batch_manifest` & `harmonize_spatial_crosswalk` verified** | Zero lost background jobs and zero Redis/Celery split-brain |
| FAIR Signposting (RFC 8574/9264), Zotero `<meta name="citation_*">` / COinS & `/ark:/...` content negotiation | **18-table citation resolution (incl. `cp` `CaseClassificationProfile`), ORCID `rel="author"`, RFC 9264 `linkset+json`, `403` trauma gate & `410 Gone` COAR Tombstones verified** | Machine-actionable FAIR scholarly citations and one-click Zotero Connector capture |
| ORCID ISO 7064, Ed25519 `StewardAttestationEnvelope` & SHA-256 `GovernanceAuditEvent` hash chain | **Ed25519 signatures, nonce-replay/revocation blocks, Sybil shared-ORCID/key blocks & SQL tamper detection verified** | Cryptographic non-repudiation and tamper-evident governance auditability |
| OpenAPI 3.1 / JSON Schema / TypeScript SDK drift gate (`sonderance-contracts --check`) | **`Contracts verified in sync`** | Zero schema drift between `src/sonderance/` and `web/src/generated/contracts.ts` |
| Self-review block, COI recusal & `R2` quorum enforcement | **Self-review blocked (`403`); 1-reviewer `R2` blocked (`409`); 2-reviewer incorporated** | High-risk tiers require $\ge 2$ independent qualified approvals |
| Salted Envelope Merkle Tree post-tombstone verification | **Verified (`True`)** | Shredding one leaf's salt & PII leaves all sibling Merkle proofs valid |
| Frontend visual invariants ([`web/src/__tests__/app.test.tsx`](../../web/src/__tests__/app.test.tsx)) | **`0` central `<path>`/`<line>`/`<linearGradient>` elements in `ManskiBoundsChart`** | Partial-identification bounds never induce midpoint anchoring; `L0`..`L3`, `LegalScopeBanner` & `403 TRAUMA_CONTENT_GATE_REQUIRED` verified |
| Full-stack Playwright E2E & `@axe-core/playwright` WCAG accessibility (`make e2e`) | **End-to-end reader, IIIF drawer, dynamics, subgraph, trauma gate & WCAG checks pass** | Keyboard-accessible, trauma-informed, zero-LLM full-stack operation |
| 30-Year "Pet Rock" Archival Edition + Zero-Server Static HTML5 Reader (`sonderance-export`) | **`is_valid = True`, `0` synthetic/tombstone leaks, `0` external CDN URLs** | Offline `index.html` + `archive.sqlite` (`34` tables) + `.parquet` + `JSON-LD` + `RO-Crate`; single-bit tamper raises `ArchivalIntegrityError` |
| 4-hop cycle-safe `WITH RECURSIVE` CTE (10k entities, 50k assertions) & Lineage DAG (150k edges) | **`0.685 ms` subgraph / `0.527 ms` `STALE_DEPENDENCY` propagation** | Sub-millisecond graph exploration and single-ACID-commit invalidation |

---

## 4. Public Understanding Comprehension Protocol (Ongoing Human Factors Studies)

Alongside automated Vitest and Playwright E2E visual-invariant checks over [`web/`](../../web/) and [`static_viewer.py`](../../src/sonderance/understanding/static_viewer.py), Sonderance evaluates **human comprehension accuracy**—never engagement time or click-through rates—across four structured tasks:

1. **Uncertainty Interpretation Calibration:** Compare reader accuracy when interpreting [`ManskiBoundsChart.tsx`](../../web/src/components/charts/ManskiBoundsChart.tsx) hollow brackets (`forbid_central_point_line = True`) and [`QuantileDotplotChart.tsx`](../../web/src/components/charts/QuantileDotplotChart.tsx) discrete frequency grids (Kay et al. 2016) against conventional shaded fan charts (testing resistance to midpoint/deterministic misreading).
2. **Measurement-vs-Incidence Discrimination:** Measure whether readers inspecting [`PeltBreakOverlayChart.tsx`](../../web/src/components/charts/PeltBreakOverlayChart.tsx) accurately distinguish the 2021 FBI SRS-to-NIBRS agency-reporting drop ($92\% \to 64.8\%$ coverage) or pre-1931 newspaper copyright cliffs from true changes in societal violence.
3. **Legal-Scope Comprehension:** Measure whether readers reviewing [`LegalScopeBanner.tsx`](../../web/src/components/community/LegalScopeBanner.tsx) on historical and `R3` cases (`NO_BILL_RETURNED`, `CONVICTION_VACATED_OR_PARDONED`, `NOT_STATUTORILY_AVAILABLE`) accurately distinguish procedural legal outcomes from alleged motives and corroborated historical events.
4. **One-Click Primary-Source Traceability:** Measure time-to-verify from a macro econometric chart or narrative claim down to the verbatim `EvidenceSpan` quote, IIIF 3.0 `xywh` crop region, and SHA-256 citation receipt inside [`EvidenceDrawer.tsx`](../../web/src/components/evidence/EvidenceDrawer.tsx) and the offline static edition reader (`index.html`).
