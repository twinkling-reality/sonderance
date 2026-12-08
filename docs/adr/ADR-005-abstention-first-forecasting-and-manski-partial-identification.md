# ADR-005: Abstention-First Probabilistic Forecasting & Manski Partial Identification

- **Status:** Accepted (Ratified December 2026 · Edition `2026.12`)
- **Deciders:** Sonderance Founding Research & Architecture Team
- **Codebase Anchors:** `src/sonderance/kernel/models.py` (`ForecastRegistration`, `StatisticalDataset`), `src/sonderance/kernel/epistemic.py` (`AnalyticalEpistemicRung`), `src/sonderance/kernel/citations.py`

---

## 1. Context

Sonderance includes an *Anticipate* capability to evaluate contemporary nowcasts, structural risk trajectories, and pre-registered forecasts. However, applying off-the-shelf time-series forecasting (`ARIMA`, `Prophet`, deep neural forecasters) directly to historical or contemporary racial-violence and hate-crime series commits four severe scientific and ethical errors:

1. **Observational Non-Identifiability:** Observed administrative counts $Y^{\text{obs}}_{it}$ confound latent true prevalence $Y^*_{it}$ with victim reporting propensity $p^{\text{report}}_{it}$ and agency participation/classification $a_{it}$ ($Y^{\text{obs}}_{it} \sim \operatorname{Poisson}(\pi_{it} \lambda_{it})$). Extrapolating $Y^{\text{obs}}_{it}$ mistakes bureaucratic reporting reforms or coverage drops for societal shifts.
2. **Performativity & Stigmatizing Feedback Loops:** Publishing localized sub-municipal "hate-crime risk" or "racial conflict" point predictions alters policing deployment, municipal insurance/credit pricing, and real-estate redlining—creating self-fulfilling harms (Lum & Isaac 2016) and Goodhart reporting suppression.
3. **Lucas-Critique Regime Nonstationarity:** Civil-rights and violence dynamics undergo discrete statutory, judicial, and definitional breaks across which smooth Gaussian extrapolation has zero out-of-regime validity.
4. **Manski's "Lure of Incredible Certitude":** Imposing untestable Missing-at-Random (MAR) and stationarity assumptions to display narrow 95% confidence fans manufactures false precision over fundamentally Missing-Not-At-Random (MNAR) archives.

---

## 2. Considered Alternatives

| Alternative | Summary | Why Rejected |
| :--- | :--- | :--- |
| **A1. Always-On Parametric Fan-Chart Forecasting** | Fit `AutoARIMA` / `Prophet` / neural time-series models to any requested county/state series and display 80%/95% prediction intervals. | Scientifically invalid on unanchored single-source administrative counts; prone to catastrophic miscalibration across reporting breaks (e.g., 2021 NIBRS cutover) and neighborhood stigmatization. |
| **A2. Multiple Imputation (`MICE`) Under Assumed MAR** | Impute non-reporting police jurisdictions using observed covariates before running standard point forecasts. | Racial violence reporting suppression is structurally MNAR; MAR imputation hides ascertainment ignorance behind artificially tight standard errors. |
| **A3. Complete Elimination of Forward / Nowcast Capability** | Remove all predictive, nowcasting, and partial-identification modules from Sonderance. | Forfeits scientifically valid applications—such as survey-anchored national/regional reporting-delay nowcasting, pre-registered methodological benchmarking, and Manski partial-identification interval estimation. |

---

## 3. Decision

We adopt an **Abstention-First Forecasting & Nonparametric Partial-Identification Architecture** backed by an immutable cryptographic pre-registration ledger (`ForecastRegistration` in `src/sonderance/kernel/models.py`):

1. **Mandatory 5-Stage `ForecastEligibilityGate`:**
   No predictive model can execute directly. Every request is evaluated sequentially against five deterministic gates:
   - **Gate 1 — Ascertainment & Construct Identifiability:** Requires reporting completeness $\pi_t$ to be anchored by probability victimization surveys (e.g., BJS NCVS), $K \ge 3$ Multiple Systems Estimation (MSE), or verified $\ge 95\%$ stable agency coverage with zero unresolved $>10\%$ `MEASUREMENT_COVERAGE_BREAK` in the trailing $2s$ cycles.
   - **Gate 2 — Ethical Performativity & Harm Screen:** Hard-blocks individual behavioral prediction, single-incident date/location prediction, and localized sub-municipal risk heatmaps (`ABSTAIN_ETHICAL_PERFORMATIVITY`).
   - **Gate 3 — Regime Stability & Sample Adequacy:** Requires $T \ge 24$ contiguous periods ($\ge 3$ seasonal cycles), $\le 80\%$ zero-count sparsity, and subcritical temporal roots ($\hat{\alpha} < 0.95$, $|\hat{\phi}| < 1$).
   - **Gate 4 — Expanding-Window Rolling-Origin Calibration:** Prohibits random $k$-fold CV. Evaluated strictly via expanding-window rolling-origin CV (with zero-lookahead quad-temporal cutoffs $\max(T_2, T_4) \le t_{\text{origin}}$), the model must outperform *both* Random-Walk-with-Drift and Seasonal-Naive baselines (`baseline_comparison_json`) on **Continuous Ranked Probability Score (CRPS)** and maintain nominal 80%/95% empirical coverage within tolerance (`backtest_metrics_json`), evaluated alongside **Logarithmic Score (LogS)**, **Winkler Interval Score**, and **Czado-Gneiting-Held randomized PIT**.
   - **Gate 5 — Point vs. Partial Identification Routing:** When Gates 2–3 pass but reporting completeness is only bounded ($\pi_t \in [\gamma, 1]$), the engine halts point/fan forecasting and emits **Manski Nonparametric Partial-Identification Bounds** (`manski_bounds_fallback_json`) with central trend lines strictly forbidden (`forbid_central_point_line = True`).
2. **Abstention as a First-Class Citable Scientific Record:**
   - ~90% of naive violence forecast queries deterministically fail Gates 1–4. Rather than returning an HTTP error, Sonderance persists and cites (`ArkObjectKind.FORECAST`, `fcst`) a structured `ForecastRegistration` with `eligibility_gate_passed = False`, `failed_gate_code`, `abstention_rationale`, `manski_bounds_fallback_json`, and concrete `invalidation_conditions_json` / unlock requirements.
3. **Immutable Cryptographic Pre-Registration (`preregistration_sha256`):**
   - Every prospective forecast or methodological abstention commits `canonical_sha256` (RFC 8785 JCS) over its model specification, input dataset `parquet_sha256`, training window, and horizon prior to realization (`realized_evaluation_json` appended post-window without mutating the pre-registration digest).

---

## 4. Empirical & Theoretical Evidence

- **Published Research Findings:** Grounded in Manski (1990, 2003, 2013) and Manski & Pepper (2000) partial identification; Knox, Lowe, & Mummolo (*APSR*, 2020) and Stoner et al. (*JASA*, 2019) on administrative under-reporting non-identifiability; Lum & Isaac (*Significance*, 2016) on spatial predictive policing feedback loops; Gneiting & Raftery (*JASA*, 2007) on strictly proper scoring rules; and Czado, Gneiting, & Held (*Biometrics*, 2009) on discrete count PIT calibration.
- **Verified Empirical Observations:** Validated directly against the 2021 FBI SRS-to-NIBRS transition shock, where naive time-series models trained through initial 2021 releases ($64.8\%$ U.S. population coverage, 7,262 incidents) falsely projected declining national hate crimes before the March 2023 DOJ supplemental backfill ($91.1\%$ coverage, 10,840 incidents) revealed an 11.6% comparable-baseline increase. Gate 1 + Manski worst-case bounds ($1 - p_R = 0.352$) capture this exact structural uncertainty without fabrication.
- **Open Research Frontiers:** Joint Bayesian hierarchical nowcasting combining delayed FBI CDE agency submissions with national BJS NCVS probability-survey anchors.

---

## 5. Tradeoffs & Consequences

- **Positive:** Immunizes Sonderance against sensationalist false precision, Goodhart distortion, and hindsight cherry-picking; educates policymakers and journalists on *why* unanchored hate-crime series cannot be naively extrapolated.
- **Negative / Accepted Costs:** Users expecting instant predictive fan charts for arbitrary counties receive a `METHODOLOGICAL_ABSTENTION` diagnostic + wide Manski identification brackets; rolling-origin CV across multiple baselines increases compute time per registered forecast (`DurableJob` execution).

---

## 6. Explicit Reversal Conditions

1. **Sub-Regional Ascertainment Calibration Unlock:** Gate 1's automatic abstention on sub-national administrative hate-crime series will unlock for specific state/metro strata **if and only if** BJS releases state-representative NCVS sub-samples or $\ge 3$ genealogically independent reporting lists enable identifiable MSE / hierarchical capture calibration passing Gate 4 rolling-origin CRPS and PIT thresholds across $\ge 20$ quarters.
2. **Gate 2 Performativity Prohibition Is Permanent:** The ethical ban on individual behavioral profiling and localized neighborhood punitive risk scoring is a foundational charter invariant (`P12`, Non-Goal 1) and **has no reversal condition**.
