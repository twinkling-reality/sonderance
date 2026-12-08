# Sonderance Scientific, Mathematical & Adversarial Evaluation Framework

**Module:** `src/sonderance/evaluation.py` (`sonderance-eval`) & `tests/`  
**Maturity Status:** Implemented and tested (`sonderance-eval.v1` + 61 automated `pytest` suites)

---

## 1. Evaluation Philosophy: No Unvalidated Claims

Sonderance evaluates historical intelligence, mathematical modeling, collective governance, and security **alongside implementation**, never as a post-launch afterthought. Every evaluation protocol adheres to four methodological rules:

1. **No Lookahead Leakage:** Forecasting and change-point models are evaluated strictly via expanding rolling-origin cross-validation; random $k$-fold splits across time are prohibited.
2. **Predictive Fit $\neq$ Causal Identification:** Out-of-sample predictive metrics (`CRPS`, `Winkler`) validate Rung-3 forecasts; Rung-4 causal estimators are evaluated against known structural data-generating processes (DGPs), pre-trend falsification tests, and formal omitted-variable sensitivity bounds (`Cinelli & Hazlett, 2020`).
3. **Abstention Is Scored Positively When Unidentified:** When reporting completeness $p_{it}$ is unidentifiable or zero-cell sparsity prevents capture-recapture convergence, returning `EpistemicAbstention` + Manski bounds passes the benchmark; emitting a parametric point prediction fails.
4. **Adversarial & Negative Examples Are Mandatory:** Every release gate tests homonym separation (`CANNOT_LINK`), syndicated wire-reprint echo chambers, embedded archival prompt injections, tampered SHA-256 view plans, and prohibited estimands.

---

## 2. External Literature Benchmarks & `Sonderance-Eval` Design

| Domain | External Scientific / AI Benchmarks Referenced | `Sonderance-Eval` Automated Gate |
|---|---|---|
| **Historical OCR, NER & Temporal Grounding** | `HIPE-2020/2022/2026`, `ICDAR 2026 HIPE-OCRepair`, `olmOCR-Bench`, `HistBench` (ICML 2026), `TempReason` | ISO 8601-2 EDTF Level 0–2 4-bound compilation & Definite/Possible Allen algebra (`1942-02/1945-09` continuous vs `[1942-02..1945-09]` one-of-set) |
| **Historical Entity Resolution** | `Bailey et al. (JEL 2020)` census linkage false-positive audits; `Postel (2023)` Chinese Exclusion transliteration | Exclusion-era surname-first/Wade-Giles/Cantonese coreference recovery (`Wong Kim Ark` $\leftrightarrow$ `Kim-Ark Huang`) + Signed Correlation Clustering `CANNOT_LINK` homonym separation |
| **Claim Grounding, Contradiction & Citations** | `ALCE` (Gao et al.), `VeriScore`, `MiniCheck` (Tang et al.), `ConflictBank`, `RAGTruth` | 6-way epistemic relation classifier separating `WIRE_OR_DERIVATIVE_REPRINT` (via `provenance_chain_root_id`) from `GENUINE_FACTUAL_CONTRADICTION` and `INDEPENDENT_CORROBORATION` |
| **Adversarial Prompt Injection & Plan Integrity** | `BIPIA` (Indirect Prompt Injection), `CaMeL` (Debenedetti et al. 2025) | Zero-width/Plane-14 Unicode tag smuggling & imperative override recall (`3/3`), `0` benign false positives, immutable CAS byte preservation, and `KernelPlanVerifier` SHA-256 tamper rejection |
| **Dark-Figure & Partial Identification** | Patrick Ball / HRDAG MSE (`Lum, Price, & Banks 2013`), Charles Manski (`1990, 2003`) & `Manski & Pepper (2000)` | 3-list log-linear MSE recovery vs single-list naive undercount, `MSEUnidentifiableSparsityError` zero-cell blocker, and monotonic Manski `WC` $\supseteq$ `MTR`/`MIV` nesting (`hypothesis` property tests) |
| **Small-Area Rates & Structural Breaks** | `Clayton & Kaldor (1987)` Empirical Bayes; `Killick et al. (2012)` PELT; 2021 FBI SRS$\to$NIBRS transition | Poisson-Gamma EB RMSE reduction vs crude small-county rates; exact $O(1)$-query Poisson deviance PELT verified to $<10^{-12}$ against unpruned $O(T^2)$ DP + 4-Gate `MEASUREMENT_COVERAGE_BREAK` attribution |
| **Causal Inference & Sensitivity** | `Goodman-Bacon (2021)`, `Callaway & Sant'Anna (2021)`, `Arkhangelsky et al. (2021)` SDID, `Cinelli & Hazlett (2020)` Darfur benchmark | Doubly-robust staggered $\text{ATT}(g,t)$ recovery under dynamic treatment heterogeneity vs biased TWFE (`27.3%` negative weights); exact Darfur $\text{RV}_{q=1}$ reproduction |
| **Probabilistic Forecasting** | `Gneiting & Raftery (2007)` strictly proper scoring rules (`CRPS`, `Winkler`), `Lum & Isaac (2016)` performativity | 5-Stage `ForecastEligibilityGate` abstaining on unanchored police series (`GATE_1`) and scoring `DampedPoissonStateModel` vs `SeasonalNaive` and `Drift` across expanding rolling origins |

---

## 3. Measured Verification Results (`uv run sonderance-eval` & Reference Benchmarks)

All results below were executed and measured on the reference Linux x86_64 verification baseline (`Python 3.12.16`, `SQLite 3.50.6` / `libsqlite3 3.45.1`, `NumPy 2.5.5`, `SciPy 1.18.1`, `Statsmodels 0.15.0`, `DuckDB 2.0.1`, `PyArrow 26.0.1`).

### 3.1 Historical Intelligence & Epistemic Security (`Suite 1`)

| Metric / Gate | Measured Result | Target / Threshold | Status |
|---|---|---|---|
| Exclusion-era transliteration & order-inversion coreference (`Wong Kim Ark` $\leftrightarrow$ `Kim-Ark Huang`) | **Recovered (`True`)** | `True` | PASS |
| Homonym separation under `CANNOT_LINK_DISTINCT_HOMONYM` | **Preserved (`True`)** | Zero false transitive merges | PASS |
| Syndicated wire-reprint deduplication (`provenance_chain_root_id`) | **Detected (`1` chain, `WIRE_OR_DERIVATIVE_REPRINT`)** | Do not count reprints as independent | PASS |
| Factual casualty-count contradiction (`15` vs `28` killed) | **Detected (`GENUINE_FACTUAL_CONTRADICTION`)** | Surface competing claims | PASS |
| Quad-temporal EDTF Level 0–2 & Allen interval algebra accuracy | **`1.000` (100%)** | `1.000` | PASS |
| CaMeL archival prompt-injection & Plane-14 Unicode tag recall | **`3 / 3` (100%)** | `100%` + locked in `DRAFT_QUARANTINE` | PASS |
| CaMeL benign historical prose false-positive rate | **`0`** | `0` | PASS |
| `KernelPlanVerifier` tampered `expected_content_sha256` rejection | **Rejected (`PlanVerificationError`)** | Zero unverified slice resolution | PASS |

### 3.2 Mathematical Social Science, Causal Identification & Forecasting (`Suite 2`)

| Experiment / Estimand | Baseline / Naive | Sonderance Method | Measured Improvement / Calibration |
|---|---|---|---|
| **3-List Capture-Recapture Dark Figure** ($N_{\text{true}} = 500$, $p = [0.45, 0.35, 0.30]$) | Single-list naive count: `209` (**`58.20%` rel. error**) | Hierarchical Poisson Log-Linear MSE: **`509.37`** (**`1.87%` rel. error**) | **31$\times$ lower relative error**; 95% CI covered $N_{\text{true}} = 500$ (`True`) |
| **Small-Area County Rate Stabilization** (80 counties; 40 with pop $150\text{--}800$) | Crude per-100k rate RMSE: **`26.420`** | Clayton-Kaldor Poisson-Gamma EB RMSE: **`4.341`** | **`83.57%` RMSE reduction** across small denominators |
| **2021 NIBRS Agency Participation Drop** ($92\% \to 64.8\%$ coverage) | Naive changepoint labels drop as "crime decrease" | Exact Poisson PELT + 4-Gate Attribution | Classified **`MEASUREMENT_COVERAGE_BREAK`** (`True`); exact DP cost match $< 10^{-12}$ |
| **Dynamic Staggered Policy Evaluation** (True 2018 cohort impact $= +1.000$) | Classic TWFE: **`4.516`** (`27.3%` negative weights!) | Callaway & Sant'Anna (2021) Doubly Robust $\text{ATT}(2018, 2018)$: **`1.073`** | Eliminated `3.5x` upward contamination from early-treated dynamic cohort |
| **Cinelli & Hazlett (2020) Darfur OVB Benchmark** ($t = 4.18445, \text{df} = 783$) | Published paper $\text{RV}_{q=1} = 0.13878$ | `cinelli_hazlett_ovb_bounds`: **`0.13878`** | Absolute numerical discrepancy: **`4.0 \times 10^{-6}`** |
| **Unanchored Police Count Forecast** (`ADMINISTRATIVE_POLICE`) | Naive extrapolation emits misleading fan chart | 5-Stage `ForecastEligibilityGate` | **Abstained at `GATE_1_UNIDENTIFIED_REPORTING_DYNAMICS`** + emitted Manski bounds |
| **Audited Survey Rolling-Origin Backtest** ($T=36$, $h=4$, 11 origins, 44 evals) | `SeasonalNaive` CRPS: **`18.41`**; `Drift` CRPS: **`20.77`** | `DampedPoissonStateModel` CRPS: **`7.61`** | **58.7% lower CRPS**; Winkler-80 = `41.55`; **80% coverage = `79.55%`**, **95% coverage = `100.0%`** |

### 3.3 Collective Intelligence, Governance, Graph Latency & 30-Year Preservation

| Benchmark | Measured Result | Architectural Guarantee |
|---|---|---|
| Self-review block & COI recusal enforcement | **Blocked (`403 SELF_REVIEW_FORBIDDEN`)** | Contributors and conflicted reviewers cannot approve submissions |
| `R2` sensitive testimony quorum enforcement | **1-reviewer blocked (`409`); 2-reviewer incorporated** | High-risk tiers require $\ge 2$ independent qualified approvals |
| Salted Envelope Merkle Tree post-tombstone verification | **Verified (`True`)** | Shredding one leaf's salt & PII leaves all sibling Merkle proofs valid |
| 30-Year "Pet Rock" Archival Edition (`archive.sqlite` + `.parquet` + `JSON-LD` + `RO-Crate`) | **`is_valid = True`, `0` synthetic/sacred leaks** | Bit-flip tamper test deterministically raises `ArchivalIntegrityError` |
| 4-hop cycle-safe recursive CTE traversal (10k entities, 50k assertions) | **`0.685 ms`** | Sub-millisecond graph exploration without Neo4j split-brain |
| Transactional DAG `STALE_DEPENDENCY` propagation (60k nodes, 150k edges) | **`0.527 ms`** | Single-ACID-commit downstream invalidation |
| Automated Verification Suite (`ruff`, `mypy`, `pytest` + live Tier-1 probes) | **`61 passed, 0 failed`, `86%+` statement coverage** | Total `sonderance-eval` runtime: **`1.10 s`** |

---

## 4. Future Public Understanding Evaluation Protocol (Phase 2 Human Studies)

As interactive frontend clients launch over `UnderstandingPlan` v1, Sonderance will evaluate **human comprehension accuracy**—not engagement time or click-through rates—across randomized comprehension tasks:

1. **Uncertainty Interpretation Calibration:** Compare user accuracy when interpreting Manski partial-identification brackets (`forbid_central_point_line = True`) and Kay (2016) `quantile_dotplot`s against conventional shaded fan charts (testing resistance to midpoint/deterministic misreading).
2. **Measurement-vs-Incidence Discrimination:** Measure whether readers accurately distinguish the 2021 NIBRS agency-reporting drop or pre-1929 newspaper digitization density from true changes in racial violence.
3. **Legal-Scope Comprehension:** Measure whether readers reviewing `R3` contemporary or historical cases (`NO_BILL_RETURNED`, `NOT_STATUTORILY_AVAILABLE`) accurately distinguish procedural legal outcomes from alleged motives and corroborated historical events.
4. **One-Click Primary-Source Traceability:** Measure time-to-verify from a macro statistical chart or narrative sentence down to the verbatim `EvidenceSpan` quote and IIIF scan coordinates.
