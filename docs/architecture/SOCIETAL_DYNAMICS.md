# SONDERANCE — Societal Dynamics, Econometrics & Gated Forecasting Architecture

**Status:** Canonical Quantitative & Causal Architecture Specification (Edition `2026.12`)  
**Scope:** Observation-Process Modeling, Declarative Analytical AST (`sonderance.dynamics`), Prohibited Estimand & Ecological Fallacy Static Analysis, Census Boundary & Racial-Taxonomy Denominator-Mismatch Guards (52-Jurisdiction State & All-3,221-County Decennial Census Panels + NY DCJS 62-County / Zero-PII NYC NYPD / Multi-Region MD-TX-IN Municipal Administrative Zstd Parquet Sidecars + Federal Register OMB Directive No. 15 Notices), Multi-Factor `CorpusStratificationSummary` Selection-Bias Diagnostics & 6-Bit `capture_signature` $\to$ HRDAG Dark-Figure MSE Projection, Manski Partial Identification, Empirical Bayes Shrinkage, Global Moran's $I$ & BH-FDR Anselin LISA Spatial Diagnostics, `PELT` + 4-Gate Measurement Break Attribution (Regional SRS-to-NIBRS vs. BJS NCVS Panel), Materialized Real-World Catalog `AnalyticalRun` Synthesis (`catalog_analyses.py`), Credibility-Revolution Causal Inference, Rambachan-Roth `HonestDiD` ($\Delta^{\text{RM}}(\bar{M})$ & $\Delta^{\text{SD}}(M)$) & OVB Sensitivity Bounds, 5-Stage `ForecastEligibilityGate`, and Quarantine of Societal World-Models / ABMs.

---

## 1. Fundamental Premise: Observed Counts Never Equal Latent Societal Prevalence

Across historical lynching inventories, digitized newspapers, and contemporary police or community hate-incident registries, **observed event counts never equal true societal incidence**:

$$Y^{\text{obs}}_{it} = g\!\left(Y^*_{it},\, p^{\text{report}}_{it},\, p^{\text{record}}_{it},\, \mathcal{A}_{it},\, \mathcal{B}_{it}\right)$$

where $Y^*_{it}$ is latent true incidence in unit $i$ at time $t$, $p^{\text{report}}_{it} \in [0, 1]$ is survivor/witness reporting propensity, $p^{\text{record}}_{it} \in [0, 1]$ is institutional classification compliance, $\mathcal{A}_{it}$ is agency or archival coverage (e.g., FBI NIBRS participation or surviving digitized newspaper pages), and $\mathcal{B}_{it}$ is geographic boundary and census denominator support.

By Stoner, Economou, & Drummond Marques da Silva's (2019) **Poisson-Binomial Non-Identifiability Result**, marginalizing $Y^{\text{obs}}_{it} \mid Y^*_{it} \sim \text{Binomial}(Y^*_{it}, \pi_{it})$ over $Y^*_{it} \sim \text{Poisson}(\lambda_{it})$ yields $Y^{\text{obs}}_{it} \sim \text{Poisson}(\pi_{it}\lambda_{it})$: from a single administrative count series alone, true prevalence $\lambda_{it}$ and reporting rate $\pi_{it}$ are **mathematically unidentifiable**. For example, in the initial December 2022 FBI NIBRS-only release for 2021 ([`fbi_cde.py`](../../src/sonderance/ingestion/adapters/fbi_cde.py)), law-enforcement participation dropped 21.8% to 64.8% U.S. population coverage (omitting NYPD, LAPD, and Chicago PD), creating an artifactual drop that reversed into an 11.6% national increase once March 2023 supplemental SRS reports restored 91.1% coverage—while concurrent BJS NCVS household victimization estimates ([`bjs_ncvs.py`](../../src/sonderance/ingestion/adapters/bjs_ncvs.py)) remained elevated across 1995–2024 with >50% police non-reporting. Sonderance ships the 2018–2023 U.S. Census-region dual-modality panel (`regional_nibrs_coverage_and_ncvs_dual_modality_2018_2023`, `24` region-year rows in [`us_state_census_and_dual_modality_panels_2010_2024.yaml`](../../src/sonderance/ingestion/manifests/us_state_census_and_dual_modality_panels_2010_2024.yaml)) juxtaposing regional FBI participating-agency covered population (where 2021 SRS retirement depressed Northeast coverage to `45.2%` and West coverage to `54.6%` prior to 2022–2023 major urban NIBRS/CIBRS onboarding rebounds) directly against regional BJS NCVS age-12+ victimization rates and police non-reporting shares.

The `sonderance.dynamics` engine enforces explicit observation-process modeling, denominator consistency auditing, partial identification, and strict methodological rungs ([`AnalyticalEpistemicRung`](../../src/sonderance/kernel/epistemic.py)) across [`StatisticalDataset`](../../src/sonderance/kernel/models.py), [`AnalyticalRun`](../../src/sonderance/kernel/models.py), and [`ForecastRegistration`](../../src/sonderance/kernel/models.py).

---

## 2. End-to-End Architecture & The 5-Rung Epistemic Ladder

```mermaid
flowchart TD
    DS["StatisticalDataset (CAS Zstd Parquet + MNAR Metadata + Denominator Consistency Audit)"]
    AST["Declarative AnalyticalSpec AST (Zero exec/eval/pickle)"]
    SA["Static Ethics, Granularity & Epistemic Analyzer (validate_analytical_spec)"]
    Rej["Hard Rejection: ProhibitedEstimandError / EcologicalFallacyError / DenominatorMismatchError"]

    subgraph Engine["sonderance.dynamics Deterministic Execution Kernels"]
        M1["Measurement & Dark Figure: MSE (Chapman / Log-Linear) & Manski Bounds"]
        M2["Longitudinal & Spatial: Clayton-Kaldor EB, Global Moran I & BH-FDR LISA, Hawkes O(N), PELT + 4-Gate"]
        M3["Causal Inference: Callaway-Sant'Anna DR DiD & Synthetic DiD + HonestDiD (RM/SD) & OVB Suite"]
        M4["Forecasting: 5-Stage ForecastEligibilityGate + Rolling-Origin CV + Pre-Reg Ledger"]
    end

    Run["Immutable AnalyticalRun / ForecastRegistration + LineageNode (FRESH)"]

    DS --> AST
    AST --> SA
    SA -->|"Violates P12 / Robinson 1950 / Sub-Municipal LISA / Unbridged FIPS"| Rej
    SA -->|"Valid AST"| M1
    SA -->|"Valid AST"| M2
    SA -->|"Valid AST"| M3
    SA -->|"Valid AST"| M4
    M1 --> Run
    M2 --> Run
    M3 --> Run
    M4 --> Run
```

### Enforceable 5-Rung Epistemic Ladder ([`AnalyticalEpistemicRung`](../../src/sonderance/kernel/epistemic.py))

| Rung | Enum Value | Mathematical Object | Permitted Claims & Required Outputs | Maturity Classification |
| :-: | :--- | :--- | :--- | :--- |
| **1** | `RUNG_1_DESCRIPTIVE_OBSERVED` | $P(Y^{\text{obs}}, X \mid \mathcal{A})$ | Documented archival/administrative counts, coverage shares, Clayton-Kaldor EB smoothed rates, Global Moran's $I$ / BH-FDR LISA ecological diagnostics, `PELT` breaks, MSE / Manski missingness bounds. | `Implemented and tested` |
| **2** | `RUNG_2_CONDITIONAL_ASSOCIATION` | $\mathbb{E}[Y^{\text{obs}} \mid X=x]$ | Covariate-adjusted conditional associations and Hawkes intensity fits with **zero causal verbs**. | `Implemented and tested` |
| **3** | `RUNG_3_PREDICTIVE_NOWCAST_FORECAST` | $P(Y_{t+h} \mid \mathcal{F}_t)$ | Out-of-sample predictive intervals gated by `ForecastEligibilityGate`, rolling-origin CRPS/Winkler scorecards, and `preregistration_sha256`. | `Implemented and tested` |
| **4** | `RUNG_4_IDENTIFIED_OR_BOUNDED_CAUSAL` | $\text{ATT}(g,t)$ or $[L_{\text{ATE}}, U_{\text{ATE}}]$ | Quasi-experimental causal estimates (`CallawaySantAnna`, `SyntheticDiD`, Manski treatment bounds) paired with mandatory `HonestDiD` ($\Delta^{\text{RM}}$/$\Delta^{\text{SD}}$ & $\bar{M}^*$), Cinelli-Hazlett $\text{RV}_{q,\alpha}$, and $E$-value sensitivity bounds. | `Implemented and tested` |
| **5** | `RUNG_5_GENERATIVE_SCENARIO_EXPLORATION` | $P_{\mathcal{M}}(S_{0:T} \mid \theta)$ | Stylized equation-based generative mechanism exploration in `SYNTHETIC://` namespace; barred from calendar-dated forecasting. | `Contract/schema established` (Quarantined) |

---

## 3. Declarative Analytical AST, Static Analyzer & Denominator-Mismatch Guards

### 3.1 Zero-`exec()` Specification AST ([`src/sonderance/dynamics/specs.py`](../../src/sonderance/dynamics/specs.py))

Arbitrary user or LLM Python scripts (`exec()`, `eval()`, `pickle`, `subprocess`) are strictly prohibited across Sonderance to prevent container escape, timing/steganographic microdata exfiltration, and silent $p$-hacking. Every quantitative job is submitted as a frozen Pydantic v2 [`AnalyticalSpec`](../../src/sonderance/dynamics/specs.py) containing a discriminated union `MethodSpec` across eight deterministic estimators:

- `EBShrinkageConfig` (`method="eb_shrinkage"`)
- `MSECaptureRecaptureConfig` (`method="mse_capture_recapture"`)
- `ManskiBoundsConfig` (`method="manski_bounds"`)
- `PeltBreaksConfig` (`method="pelt_breaks"`)
- `HawkesContagionConfig` (`method="hawkes_contagion"`)
- `CallawaySantAnnaDidConfig` (`method="callaway_santanna_did"`, including `honest_did_restriction` and `honest_did_m_grid`)
- `SyntheticDidConfig` (`method="synthetic_did"`)
- `SpatialMoranConfig` (`method="spatial_moran"`)

### 3.2 Prohibited Estimand & Ecological Fallacy Static Analyzer (`validate_analytical_spec`)

Before any numerical solver executes, [`validate_analytical_spec()`](../../src/sonderance/dynamics/specs.py) enforces seven deterministic compile-time gates:

1. **AST Code-Token Purity Gate:** Rejects any specification containing `__import__`, `eval(`, `exec(`, `pickle.`, `subprocess.`, or `os.system`.
2. **Individual Dangerousness & Recidivism Ban (`ProhibitedEstimandError`):** Hard-blocks `TargetInferentialLevel.INDIVIDUAL_RISK_SCORE` and individual threat/criminality propensity estimands.
3. **Predictive Policing & Patrol Allocation Ban (`ProhibitedEstimandError`):** Following **Lum & Isaac (2016)**, hard-blocks `TargetInferentialLevel.PATROL_OR_ENFORCEMENT_ALLOCATION`, hotspot patrol routing, and tactical dispatch optimization due to runaway enforcement-feedback loops.
4. **Demographic Criminality Proxy Ban (`ProhibitedEstimandError`):** Rejects specifications modeling racial, ethnic, or Indigenous membership as a proxy for criminality or inherent violence.
5. **Ecological Fallacy Prohibition (`EcologicalFallacyError`):** Following **Robinson (1950)**, aggregate spatial correlations ($\rho_{\text{ecological}}$ across counties, states, tracts, or precincts) do not identify individual-level correlations ($\rho_{\text{individual}}$). Whenever `unit_of_analysis` is an aggregate geography and `target_inferential_level == INDIVIDUAL_BEHAVIOR_OR_MOTIVE`, compilation aborts with `ECOLOGICAL_FALLACY_VIOLATION`. Cross-level $2 \times 2$ accounting queries may report *only* **Duncan & Davis (1953)** deterministic nonparametric bounds:
   $$\beta_{bi} \in \left[\max\!\left(0,\, \frac{T_i - (1 - X_i)}{X_i}\right),\; \min\!\left(1,\, \frac{T_i}{X_i}\right)\right]$$
6. **Sen & Wasow (2016) "Bundle of Sticks" Causal Treatment Rule & Rung Coherence (`ProhibitedEstimandError`):** Following **Holland (1986)** and **Sen & Wasow (2016)**, immutable constitutive identity categories (`race`, `ethnicity`, `is_black`, `ancestry`) cannot enter a causal estimator (`RUNG_4`, `callaway_santanna_did`, `synthetic_did`, or Manski `treatment_effect`) as an unmediated counterfactual intervention unless paired with a concrete, manipulable `institutional_mechanism` (e.g., statutory poll-tax exposure, HOLC redlining grade, Rosenwald school funding, or audit perception signal). Descriptive methods (`eb_shrinkage`, `mse_capture_recapture`, `pelt_breaks`, `spatial_moran`) are blocked from claiming `RUNG_4_IDENTIFIED_OR_BOUNDED_CAUSAL`.
7. **Spatial Moran / LISA Sub-Municipal Anti-Stigma Scope Guard (`assert_aggregate_spatial_scope`):** Enforced in [`spatial_diagnostics.py`](../../src/sonderance/dynamics/spatial_diagnostics.py), Anselin LISA and spatial autocorrelation diagnostics execute strictly over county, state, or macro-regional aggregate ecological jurisdictions to test residual spatial dependence—rejecting sub-municipal neighborhood, tract, ward, precinct, parcel, or street units to prevent neighborhood stigmatization and redlining (Lum & Isaac 2016).

### 3.3 Census Boundary & Racial-Taxonomy Denominator-Mismatch Guards (`audit_denominator_consistency`)

Implemented in [`src/sonderance/dynamics/spatial_diagnostics.py`](../../src/sonderance/dynamics/spatial_diagnostics.py) and [`src/sonderance/ingestion/adapters/census_denominators.py`](../../src/sonderance/ingestion/adapters/census_denominators.py), dataset registration (`register_statistical_dataset`) and analytical execution (`execute_analytical_run`) automatically audit longitudinal and spatial panels against six denominator discontinuities:

| Issue Code (`DenominatorIssueKind`) | Discontinuity Detected | Enforcement Outcome |
| :--- | :--- | :--- |
| **`CT_2022_FIPS_REGIME_MIX`** | Mixing pre-2022 legacy Connecticut county FIPS (`09001`–`09015`) with post-2022 planning-region FIPS (`09110`–`09190`) without an area/population crosswalk (`boundary_harmonized=True`). | `CRITICAL_FIPS_CORRUPTION` $\implies$ unconditionally raises `DenominatorMismatchError` (`HTTP 422`). |
| **`HISTORICAL_FIPS_CODE_DISCONTINUITY`** | Mixing mutually exclusive county renames/mergers (Dade `12025` $\to$ Miami-Dade `12086` [1997]; Shannon `46113` $\to$ Oglala Lakota `46102` [2015]; Bedford City `51515` $\to$ Bedford County `51019` [2013]) or unbridged 2001 Broomfield County (`08014`) creation. | Exclusive FIPS pairs raise `DenominatorMismatchError`; mid-panel splits record break warnings (or raise under `strict_denominator_guard=True`). |
| **`UNBRIDGED_POPULATION_DENOMINATOR_JUMP`** | Sudden within-unit longitudinal population jump $>45\%$ across adjacent census periods without `boundary_harmonized=True` or documented annexation/split metadata. | Appends structured `known_measurement_breaks_json` warning; raises `DenominatorMismatchError` when `strict_denominator_guard=True`. |
| **`OMB_2000_MULTIRACE_DENOMINATOR_BREAK`** | Pooling pre-2000 single-race denominators (1977 OMB Directive 15) with post-2000 `"race alone or in combination"` multiracial denominators (1997 OMB revision) without `denominator_harmonized=True` / NCHS bridged-race series. | Appends break warning; raises `DenominatorMismatchError` when `strict_denominator_guard=True`. |
| **`CENSUS_1930_1940_MEXICAN_TAXONOMY_BREAK`** | Pooling 1930 Decennial Census schedules (which enumerated `"Mexican"` as a separate non-White racial category) with 1940 schedules (which reclassified Mexican-origin residents into `"White"`). | Appends break warning; raises `DenominatorMismatchError` when `strict_denominator_guard=True`. |
| **`RACIAL_TAXONOMY_REGIME_MIX`** | Combining multiple unbridged `denominator_regime` / `taxonomy_vintage` schedules inside a single panel. | Appends break warning; raises `DenominatorMismatchError` when `strict_denominator_guard=True`. |

To provide out-of-the-box verified baselines for state, county, and municipal rate standardization—totaling **`9` versioned Parquet `StatisticalDataset` panels (`8,399` rows)** across the seeded catalog—Sonderance bundles both inline panels and **4 content-hashed Zstd Parquet sidecar datasets** (`ManifestStatisticalDatasetSpec` `rows_parquet_file` + `rows_parquet_sha256`, path-confined inside `src/sonderance/ingestion/manifests/` and parsed via `yaml.CSafeLoader`):

- **52-Jurisdiction State Decennial Census Panel (`104` rows):** `us_state_decennial_census_denominators_2010_2020` across all 50 states, D.C., and Puerto Rico for `2010` and `2020` in [`us_state_census_and_dual_modality_panels_2010_2024.yaml`](../../src/sonderance/ingestion/manifests/us_state_census_and_dual_modality_panels_2010_2024.yaml), annotated with explicit `2020_CENSUS_TOPDOWN_DAS_DIFFERENTIAL_PRIVACY` and `2020_CENSUS_TWO_QUESTION_WRITEIN_CODING_MULTIRACIAL_SHIFT` measurement breaks.
- **Nationwide All-County Decennial Census & NY/NYC Administrative Zstd Parquet Sidecars (`7,819` rows across 3 sidecars in [`us_county_census_and_ny_administrative_panels_2010_2026.yaml`](../../src/sonderance/ingestion/manifests/us_county_census_and_ny_administrative_panels_2010_2026.yaml)):**
  1. `us_county_decennial_denominators_2010_2020` ([`us_county_decennial_denominators_2010_2020.parquet`](../../src/sonderance/ingestion/manifests/data/us_county_decennial_denominators_2010_2020.parquet)): **`6,442` county-year rows** spanning all **`3,221` U.S. counties and county-equivalents** (50 states, D.C., and Puerto Rico) for `2010` (SF1 P3/P4) and `2020` (P.L. 94-171 P1/P2), documenting 2013–2019 county FIPS renames/splits (Bedford, Shannon/Oglala Lakota, Wade Hampton/Kusilvak, Valdez-Cordova), the 2022 Connecticut planning-region transition, and 2020 TopDown DAS differential privacy noise.
  2. `ny_state_dcjs_hate_crimes_by_county_2010_2024` ([`ny_state_dcjs_hate_crimes_by_county_2010_2024.parquet`](../../src/sonderance/ingestion/manifests/data/ny_state_dcjs_hate_crimes_by_county_2010_2024.parquet)): **`957` county-year-crime-type rows** across all **`62` New York counties** (`2010`–`2024`, `MNAR`, `ADMINISTRATIVE_POLICE`), FIPS-joined to 2010–2020 linearly interpolated and 2021–2024 constant-2020 county Census denominators with mutually exclusive bias-column accounting and exclusion of `28` non-county `County='Multiple'` rows to preserve denominator validity.
  3. `nyc_nypd_hate_crimes_borough_panel_2019_2026` ([`nyc_nypd_hate_crimes_borough_panel_2019_2026.parquet`](../../src/sonderance/ingestion/manifests/data/nyc_nypd_hate_crimes_borough_panel_2019_2026.parquet)): **`420` zero-PII borough-by-bias-by-offense aggregate rows** (`2019`–`2026`, `MNAR`, `ADMINISTRATIVE_POLICE`) stripped of all complaint/arrest IDs and deduplicated from **`4,575` raw NYC Open Data CSV rows to `4,217` unique complaints**, with `2026_PARTIAL_YEAR_Q1_Q3_RIGHT_TRUNCATION` explicitly annotated to prevent raw partial-year comparisons against full 12-month totals.
- **Multi-Region Municipal & County Zero-PII Administrative Sidecar (`179` rows, `10.8 KB` Zstd in [`us_multi_region_municipal_bias_panels_2016_2026.yaml`](../../src/sonderance/ingestion/manifests/us_multi_region_municipal_bias_panels_2016_2026.yaml)):**
  4. `us_multi_region_municipal_bias_panels_2016_2026` ([`us_multi_region_municipal_bias_panels_2016_2026.parquet`](../../src/sonderance/ingestion/manifests/data/us_multi_region_municipal_bias_panels_2016_2026.parquet)): **`179` jurisdiction-year-bias rows** totaling **`2,709` deduplicated zero-PII incidents** joined to 2020 Decennial Census county denominators across three official `.gov` portals spanning Mid-Atlantic, South, and Midwest—**Montgomery County, MD MCPD** (`7bhj-887p`, FIPS `24031`, `MCPD_CRIMINAL_AND_NONCRIMINAL_BIAS_INCIDENTS`, `2016`–`2026`, `2,338` unique incidents), **City of Austin, TX APD** (`t99n-5ib4`, Travis County FIPS `48453`, `APD_CRIMINAL_HATE_CRIMES_ONLY`, `2017`–`2026`, `325` unique incidents), and **City of Bloomington, IN BPD** (`vzyb-ttns`, Monroe County FIPS `18105`, `BPD_CRIMINAL_HATE_CRIMES_ONLY`, `2016`–`2025`, `46` unique incidents). Enforces two mandatory measurement guardrails:
     - **Cross-Jurisdiction `reporting_scope_regime` Guard (`REPORTING_SCOPE_REGIME_INCOMPARABILITY_MCPD_VS_APD_BPD`):** Montgomery County MD logs *both* statutory criminal offenses and non-criminal bias incidents (flyers, non-criminal slurs, social-media reports), whereas Austin TX and Bloomington IN publish *criminal hate crimes only*. Analysts must never naively rank or pool raw counts/rates across `reporting_scope_regime` values; cross-jurisdiction inference must stay stratified within regime or use within-jurisdiction trend indices.
     - **2026 Partial-Year Right-Truncation Flag (`is_partial_year_right_truncated`):** Every `2026` observation carries `is_partial_year_right_truncated = True` (reflecting cutoffs through `2026-11-23` for MCPD, `2026-11-12` for APD, and `0` 2026 rows for BPD at harvest), preventing raw 2026 comparisons against complete 12-month years.
- **Primary-Source Regulatory Grounding for Measurement & Taxonomy Breaks:** [`federal_register_taxonomy_and_civil_rights_notices_1997_2026.yaml`](../../src/sonderance/ingestion/manifests/federal_register_taxonomy_and_civil_rights_notices_1997_2026.yaml) anchors Sonderance's `known_measurement_breaks_json` directly to live-harvested U.S. Federal Register notices (`17 U.S.C. § 105`), including OMB's 1997 (`62 FR 58782`) and 2024 (`89 FR 22182`) Statistical Policy Directive No. 15 race/ethnicity + Middle Eastern or North African (MENA) revisions, the 2022 Census 2020 DHC DAS Tribal Consultation (`87 FR 50833`), and 2021/2026 FBI Hate Crime & NIBRS voluntary-reporting PRA renewals (`86 FR 7417`, `91 FR 7525`).

---

## 4. Dark-Figure MSE, Manski Partial Identification & Multi-Factor Corpus Stratification

### 4.1 HRDAG Multiple Systems Estimation (`MSECaptureRecaptureConfig`)

Following Patrick Ball, Kristian Lum, and Daniel Manrique-Vallier (HRDAG), historical lynching inventories (e.g., Tuskegee, NAACP, *Chicago Tribune*) and overlapping incident registries are modeled as incomplete capture histories $\boldsymbol{\omega} \in \{0, 1\}^K \setminus \{\mathbf{0}\}$ estimating the unobserved dark figure $n_{\mathbf{0}}$ ($N = n_{\text{obs}} + n_{\mathbf{0}}$):

- **$K = 2$ Independent Lists (Chapman Bias-Corrected Petersen-Lincoln):**
  $$\hat{N}_{\text{Chapman}} = \frac{(n_{1+} + 1)(n_{+1} + 1)}{n_{11} + 1} - 1$$
- **$K = 3$ Overlapping Lists (Hierarchical Poisson Log-Linear GLM):** Fits interaction subsets under $\lambda_{123} = 0$ selected by `AICc` or `BIC`, estimating $\hat{n}_{000} = \exp(\hat{\lambda}_0)$ (with Bayesian latent-class Dirichlet Process `LCMCR` mapped for $K \ge 5$ heterogeneous lists).
- **Mandatory MSE Failure-Mode Abstention Guards:** Sonderance blocks or flags point estimates whenever: (1) lists share wire-service referral dependence (`count_independent_provenance_chains == 1`, which biases 2-list $\hat{N}$ downward), (2) zero-overlap cells ($n_{11} = 0$ or contingency polytope separation) cause MLE divergence (`MSEUnidentifiableSparsityError`), (3) subpopulations have structurally zero capture probability across all lists ($\theta_k = 0$, scoping estimates strictly to the *catchable* universe), or (4) record-linkage uncertainty dominates cell counts.

### 4.2 Manski Nonparametric Partial-Identification Bounds (`ManskiBoundsConfig`)

Because racial terror and bias-crime reporting default to **Missing Not At Random (`MNAR`)**, multiple imputation (`MICE`) fabricates false precision. Following **Charles F. Manski's Law of Decreasing Credibility**, Sonderance computes exact closed-form identification intervals for bounded outcomes $Y \in [y_{\min}, y_{\max}]$:

1. **Worst-Case Missingness & Reporting-Rate Bounds:** Under observed reporting share $p_R$ (or parameterized minimum ascertainment $\gamma \in \text{gamma\_grid}$):
   $$\mathbb{E}[Y] \in \Big[\mathbb{E}[Y \mid R=1]p_R + y_{\min}(1 - p_R),\quad \mathbb{E}[Y \mid R=1]p_R + y_{\max}(1 - p_R)\Big]$$
2. **Nested Treatment-Effect Bounds (`WC` $\supseteq$ `MTR` / `MTS` $\supseteq$ `MTR+MIV`):** Computes no-assumptions Worst-Case ATE bounds $[L_1^{\text{WC}} - U_0^{\text{WC}}, U_1^{\text{WC}} - L_0^{\text{WC}}]$ alongside optional **Monotone Treatment Response (`MTR`)**, **Monotone Treatment Selection (`MTS`)**, and **Monotone Instrumental Variable (`MIV`, Manski & Pepper 2000)** sharpenings, verified by property tests to obey strict set inclusion:
   $$[L_{\text{MTR+MIV}},\, U_{\text{MTR+MIV}}] \;\subseteq\; [L_{\text{MTR}},\, U_{\text{MTR}}] \;\subseteq\; [L_{\text{WC}},\, U_{\text{WC}}]$$

### 4.3 Multi-Factor Corpus Stratification, Selection-Bias Diagnostics & 6-Bit `capture_signature` $\to$ MSE Projection

Qualitative-quantitative case catalogs that accumulate only national `S3` headlines or high-profile appellate landmarks suffer severe **media-salience selection bias**, distorting downstream inferential claims about everyday workplace, municipal, transit, and school exclusion. Implemented in [`src/sonderance/kernel/case_taxonomy.py`](../../src/sonderance/kernel/case_taxonomy.py), [`summarize_case_feature_vectors()`](../../src/sonderance/kernel/case_taxonomy.py) and [`summarize_case_profiles()`](../../src/sonderance/kernel/case_taxonomy.py) compile persisted [`CaseClassificationProfile`](../../src/sonderance/kernel/models.py) rows into an immutable [`CorpusStratificationSummary`](../../src/sonderance/kernel/case_taxonomy.py):

1. **Normalized Shannon Evenness ($J$) & Herfindahl-Hirschman Concentration ($\text{HHI}$):** Across $K$-category taxonomy axes (`ScaleAndScopeStratum` with $K=6$ and `MediaSalienceTier` `S0`–`S3` with $K=4$) with empirical shares $p_k = n_k / N_{\text{cases}}$:
   $$J = \frac{H}{\ln K} = -\frac{1}{\ln K}\sum_{k : p_k > 0} p_k \ln p_k \in [0, 1], \qquad \text{HHI} = \sum_{k=1}^{K} p_k^2 \in \left[\frac{1}{K},\, 1\right]$$
   paired with 2D contingency matrices (`scale_by_salience_contingency` and `legal_posture_by_harm_contingency`), `non_lethal_case_share`, `s3_landmark_share`, and 12-slot completeness moments (`mean_observed_dimension_ratio`, `mean_uncertainty_entropy_bits`).
2. **Automated `headline_bias_warning` Gate:** Whenever `total_cases >= 5` and `s3_landmark_share > 0.65`, `CorpusStratificationSummary` raises `headline_bias_warning = True`—signaling that national/landmark records exceed 65% of the catalog and insufficient `S0` archival traces, `S1` local/ethnic press, or `S2` regional cases are represented. (Across Sonderance's 89-case foundational + 11-manifest catalog, $J_{\text{scale}} = 0.987$, $J_{\text{salience}} = 0.934$, `s3_landmark_share` $= 37.1\%$ [`0.371`], `non_lethal_case_share` $= 68.5\%$ [`0.685`], `observed_dimension_ratio` spans `0.458`–`1.000`, and `headline_bias_warning = False`.)
3. **Direct 6-Bit `capture_signature` Projection into HRDAG MSE (`extract_mse_capture_matrix`):** Every `CaseClassificationProfile` records a 6-bit `capture_signature` over `CANONICAL_CAPTURE_CHANNEL_ORDER` (`JUDICIAL_OR_COURT_RECORD`, `POLICE_OR_ADMINISTRATIVE_LEDGER`, `CONTEMPORANEOUS_PERIODICAL_PRESS`, `GOVERNMENT_COMMISSION_OR_STATUTE`, `CIVIL_RIGHTS_ORG_OR_COMMUNITY_INTAKE`, `RETROSPECTIVE_ORAL_HISTORY_OR_MONOGRAPH`). Calling [`extract_mse_capture_matrix(vectors, channels)`](../../src/sonderance/kernel/case_taxonomy.py) for any $K \in \{2, 3\}$ distinct `CaptureChannel`s extracts all non-zero binary capture histories $\boldsymbol{\omega} \in \{0, 1\}^K \setminus \{\mathbf{0}\}$ directly into [`estimate_mse_dark_figure(incident_matrix=...)`](../../src/sonderance/dynamics/measurement.py)—unifying qualitative archival case curation with quantitative capture-recapture dark-figure estimation (exposed live via `mse_dark_figure_projection` on `GET /api/v1/cases/stratification`).

---

## 5. Longitudinal Stabilization, Spatial Diagnostics, Contagion & 4-Gate Break Attribution

### 5.1 Clayton-Kaldor Empirical Bayes Small-Area Shrinkage (`EBShrinkageConfig`)

Crude per-capita rates $r_i = Y_i / P_i$ explode in low-population counties ($\text{Var}(r_i \mid \theta_i) = \theta_i / P_i$). Modeling $Y_i \mid \theta_i \sim \text{Poisson}(E_i \theta_i)$ with baseline expected count $E_i = P_i \bar{r}$ and conjugate prior $\theta_i \sim \text{Gamma}(\nu, \alpha)$ yields exact posterior shrinkage:

$$\hat{\theta}_i^{\text{EB}} = \frac{Y_i + \hat{\nu}}{E_i + \hat{\alpha}} = w_i \left(\frac{Y_i}{E_i}\right) + (1 - w_i)\left(\frac{\hat{\nu}}{\hat{\alpha}}\right), \qquad w_i = \frac{E_i}{E_i + \hat{\alpha}} \in (0, 1)$$

Small-denominator units shrink smoothly toward the prior mean with honest wide Gamma credible intervals, while large-population jurisdictions retain their empirical rates ($w_i \to 1$).

### 5.2 Spatial Autocorrelation Diagnostics: Global Moran's $I$ & BH-FDR Anselin LISA (`SpatialMoranConfig`)

Implemented in [`src/sonderance/dynamics/spatial_diagnostics.py`](../../src/sonderance/dynamics/spatial_diagnostics.py), Sonderance tests county, state, and regional cross-sections or regression residuals for unmodeled spatial dependence:
- **Row-Standardized Spatial Weight Construction (`build_spatial_weights`):** Supports explicit adjacency dictionaries (`neighbors_col`), exact GeoJSON `Polygon`/`MultiPolygon` segment topology (`geojson_queen` vertex-or-edge touch and `geojson_rook` shared-edge contiguity), and great-circle Haversine centroid distances (`knn`, `inverse_distance`, `distance_band`), computing Cliff-Ord weight invariants $(S_0, S_1, S_2)$ and isolating zero-neighbor `island_units`.
- **Global Moran's $I$ (`global_morans_i`):** Evaluates $I = \frac{N}{S_0}\frac{\mathbf{z}^\top \mathbf{W}\mathbf{z}}{\mathbf{z}^\top\mathbf{z}}$ against exact Cliff & Ord (1981) analytical randomization variance $\operatorname{Var}_R(I)$ and seeded Monte Carlo permutations.
- **FDR-Controlled Anselin (1995) Local Moran's $I_i$ (`local_morans_lisa`):** Computes exact Sokal-Oden-Thomson conditional randomization moments holding $z_i$ fixed alongside seeded conditional neighbor permutations, and applies **Benjamini & Hochberg (1995)** step-up False Discovery Rate control (`p_value_fdr_bh < fdr_alpha`) before assigning quadrant labels (`HIGH_HIGH`, `LOW_LOW`, `HIGH_LOW`, `LOW_HIGH`, `NOT_SIGNIFICANT`)—preventing unadjusted multiple-testing false hotspot artifacts across 3,100+ U.S. counties.

### 5.3 Covariate-Adjusted Hawkes Contagion (`HawkesContagionConfig`)

To avoid mistaking exogenous media/political shocks for endogenous copycat contagion, Sonderance evaluates the exact $O(N)$ **Ozaki (1979) recursive log-likelihood** for self-exciting intensity $\lambda^*(t) = \mu_0 + \mathbf{z}(t)^\top\boldsymbol{\eta} + \sum_{t_k < t}\alpha\beta e^{-\beta(t - t_k)}$ ($\alpha \in [0, 1)$), audited via Meyer/Ogata time-rescaling Kolmogorov-Smirnov tests against $\text{Exponential}(1)$ and compared against overdispersed Negative Binomial baselines.

### 5.4 Exact `PELT` Segmentation & The 4-Gate Measurement Break Attribution Protocol (`PeltBreaksConfig`)

Sonderance detects structural changepoints $\hat{\tau}$ in $O(T)$ expected time via **PELT (Killick et al. 2012)** using an exact exposure-weighted Poisson deviance cost $\mathcal{C}_{\text{Pois}}(y_{a:b}, E_{a:b})$. Crucially, **no detected changepoint is ever automatically labeled a substantive societal shift**; every $\hat{\tau}$ passes through a mandatory **4-Gate Measurement Attribution Protocol**:

| Gate | Diagnostic Test | Classification Outcome |
| :--- | :--- | :--- |
| **Gate 1: Cataloged Metadata Alignment** | Cross-checks $[\hat{\tau}-1, \hat{\tau}+1]$ against `StatisticalDataset.known_measurement_breaks_json` (e.g., 1991 HCSA onset, 2021 SRS-to-NIBRS cutover, 1931 newspaper copyright cliff, 2022 CT planning-region switch). | Flags `KNOWN_ADMINISTRATIVE_REGIME_CHANGE` if aligned. |
| **Gate 2: Coverage / Effort Ratio Invariance** | Tests whether `coverage_col` ($A_t$: agency population coverage or digitized page volume) jumps at $\hat{\tau}$ while coverage-adjusted rate $Y^{\text{obs}}_t / A_t$ remains continuous. | Classifies as `MEASUREMENT_COVERAGE_BREAK` (blocks naive trend narrative). |
| **Gate 3: Negative-Control Falsification** | Tests whether an unrelated baseline series sharing the same observation instrument (`negative_control_col`, e.g., general property-crime filings or newspaper obituary counts) breaks simultaneously at $\hat{\tau}$. | Classifies as `INSTRUMENT_ARTIFACT_BREAK` if negative control co-jumps. |
| **Gate 4: Cross-Modality Concordance** | Compares direction and magnitude at $\hat{\tau}$ against an independent observation modality (`corroborating_modality_col`, e.g., BJS NCVS survey or community self-reports). | Labels `CORROBORATED_SOCIETAL_SHIFT` *only* when independent modalities concord and Gates 1–3 clear; otherwise `AMBIGUOUS_REGIME_SHIFT`. |

### 5.5 Materialized Real-World Econometric & Spatial Catalog Runs ([`catalog_analyses.py`](../../src/sonderance/dynamics/catalog_analyses.py))

Implemented in [`src/sonderance/dynamics/catalog_analyses.py`](../../src/sonderance/dynamics/catalog_analyses.py), exposed via `POST /api/v1/dynamics/materialize-catalog-analyses`, and auto-invoked by `sonderance-api --seed-bundled-manifests`, [`materialize_catalog_analytical_runs()`](../../src/sonderance/dynamics/catalog_analyses.py) executes and persists **5 lineage-linked, idempotent `AnalyticalRun`s** directly over Sonderance's live-harvested CAS Parquet panels and multi-scale case catalog (bringing the seeded catalog to **`9` persisted `AnalyticalRun`s** alongside the 4 foundational runs):

| # | `analysis_key` | Method & Rung | Live Inputs & Verified Quantitative Results | Epistemic & Lineage Safeguards |
| :-: | :--- | :--- | :--- | :--- |
| **1** | `ny_62_county_clayton_kaldor_eb_shrinkage_2024` | `EB_SHRINKAGE`<br>(`RUNG_1_DESCRIPTIVE_OBSERVED`) | `ny_state_dcjs_hate_crimes_by_county_2010_2024` + `us_county_decennial_denominators_2010_2020`: all **`62` NY counties**, **`966`** 2024 incidents (`12` zero-incident counties); cross-county rate variance reduced from **`9.70` $\to$ `5.22`** (Hamilton County `36041` exhibits strongest shrinkage). | `DATASET` lineage to both DCJS and 2020 Census Parquet sidecars; `MNAR` reporting caveat preserved. |
| **2** | `ny_62_county_morans_i_spatial_clustering_2024` | `SPATIAL_MORAN`<br>(`RUNG_2_CONDITIONAL_ASSOCIATION`) | Upstream 2024 62-county EB rates over verified symmetric Queen contiguity + NYC bridge/ferry connectivity (`NY_62_COUNTY_CONTIGUITY_ADJACENCY`, `0` islands, `999` seeded permutations): **Global Moran's $I = 0.1356$, $p_{\text{perm}} = 0.040$** + BH-FDR Anselin LISA clusters. | Strictly county-aggregate anti-stigma scope (`assert_aggregate_spatial_scope` + Robinson 1950 / Lum & Isaac 2016 disclaimer); upstream `ANALYTICAL_RUN` lineage to Run #1. |
| **3** | `nyc_nypd_borough_pelt_breaks_2019_2025` | `PELT_BREAKS`<br>(`RUNG_1_DESCRIPTIVE_OBSERVED`) | `nyc_nypd_hate_crimes_borough_panel_2019_2026`: exact Poisson-deviance PELT + 4-Gate attribution over **`3,737` complete-year complaints** (`2019`–`2025`) citywide and across all 5 NYC boroughs. | Explicit right-truncation guard excludes partial-year Q1–Q3 **`2026`** (`480` complaints) so truncated 9-month counts are never misclassified as a decline. |
| **4** | `nyc_nypd_vs_ny_dcjs_manski_partial_id_2019_2024` | `MANSKI_BOUNDS`<br>(`RUNG_1_DESCRIPTIVE_OBSERVED`) | Reconciles overlapping `2019`–`2024` 5-borough NYC totals across NYPD (`3,168`) and NY State DCJS (`3,086`, verifying exact 2019 parity) under documented BJS NCVS `50%`–`65%` non-reporting regimes ($\gamma \in [0.35, 0.50]$). | Enforces **`forbid_central_point_line = True`** across all bounds; dual-dataset lineage edges to both NYPD and DCJS CAS Parquet files. |
| **5** | `catalog_multi_scale_hrdag_mse_completeness` | `MSE_CAPTURE_RECAPTURE`<br>(`RUNG_1_DESCRIPTIVE_OBSERVED`) | $K=3$ HRDAG Poisson log-linear capture-recapture (`AICc`) across active non-tombstoned `CaseClassificationProfile`s (`JUDICIAL_OR_COURT_RECORD`, `CONTEMPORANEOUS_PERIODICAL_PRESS`, `GOVERNMENT_COMMISSION_OR_STATUTE`): **`n_observed = 85`**, **`total_prevalence_estimate = 85.80`**. | Links all active `CASE_PROFILE` nodes in Universal Lineage DAG; gracefully abstains on `MSEUnidentifiableSparsityError` if sparse. |

Every run is keyed deterministically by `(dataset_id, spec_sha256)` so repeated calls to `POST /api/v1/dynamics/materialize-catalog-analyses` reuse existing `AnalyticalRun` records with zero duplication, while any upstream Parquet or `CaseClassificationProfile` revision propagates `STALE_DEPENDENCY` transactionally across dependent runs.

---

## 6. Credibility-Revolution Causal Inference & Mandatory Sensitivity Suite

### 6.1 Prohibition of Bare Staggered TWFE & Modern Estimators

**Goodman-Bacon (2021)** proved that classic staggered Two-Way Fixed Effects ($Y_{it} = \alpha_i + \lambda_t + \beta^{\text{TWFE}} D_{it} + \varepsilon_{it}$) uses already-treated cohorts as controls for later-treated cohorts, assigning **negative weights** under dynamic treatment effects that can reverse the true sign of $\tau_{it}$. Sonderance restricts TWFE/Bacon decomposition strictly to diagnostic reporting and implements two modern heterogeneity-robust estimators in [`src/sonderance/dynamics/causal.py`](../../src/sonderance/dynamics/causal.py):

1. **Doubly Robust Staggered DiD (`CallawaySantAnnaDidConfig`, Callaway & Sant'Anna 2021):** Estimates disaggregated group-time effects $\text{ATT}_{\text{DR}}(g, t)$ combining outcome regression and propensity-score weighting against clean `never_treated` or `not_yet_treated` controls, aggregating into negative-weight-free event-study curves $\theta_{\text{es}}(e)$ with multiplier wild bootstrap simultaneous confidence bands, joint pre-trend Wald statistics, and full influence-function joint covariance matrices $\widehat{\boldsymbol{\Sigma}}_{\text{es}}$.
2. **Synthetic Difference-in-Differences (`SyntheticDidConfig`, Arkhangelsky et al. 2021):** Learns both regularized unit simplex weights $\hat{\omega}_i$ (aligning pre-treatment trajectories up to level shifts) and time simplex weights $\hat{\lambda}_t$ via constrained quadratic optimization, paired with donor-pool placebo (Algorithm 4) or leave-one-unit-out jackknife (Algorithm 3) standard errors for single- or few-jurisdiction policy shocks (e.g., Alien Land Laws, state anti-lynching statutes, Rosenwald school expansions).

### 6.2 Mandatory Quantitative Sensitivity Suite & `HonestDiD` ([`honest_did.py`](../../src/sonderance/dynamics/honest_did.py))

Every observational `RUNG_4` causal run automatically computes and persists formal unmeasured-confounding and parallel-trends breakdown diagnostics inside `AnalyticalRun.sensitivity_json`:

- **Rambachan & Roth (2023) `HonestDiD` Partial-Identification Sensitivity (`honest_did_sensitivity`):** Evaluates post-treatment causal targets $\theta = \mathbf{l}^\top \boldsymbol{\tau}_{\text{post}}$ across both polyhedral parallel-trends violation classes using SciPy HiGHS linear programming, setting `forbid_central_point_line = True` across all identified sets:
  - **Relative Magnitudes ($\Delta^{\text{RM}}(\bar{M})$):** Bounds post-treatment trend changes by $|\delta_{t+1} - \delta_t| \le \bar{M} \max_{s < 0}|\delta_{s+1} - \delta_s|$, constructing $(1 - \alpha)$ robust confidence intervals over the joint influence-function covariance matrix $\widehat{\boldsymbol{\Sigma}}_{\text{es}}$.
  - **Smoothness / Bounded Second-Differences ($\Delta^{\text{SD}}(M)$):** Bounds slope changes across periods by $|\delta_{t+1} - 2\delta_t + \delta_{t-1}| \le M$ ($\|\mathbf{A}_{\text{SD}}\boldsymbol{\delta}\|_\infty \le M$), computing Gauss-Markov minimum-variance linear-trend weights, L1 pre-trend feasibility projection under finite-sample noise, and Armstrong-Kolesár (2018) folded-normal / Imbens-Manski (2004) critical values.
  - **Exact Breakdown Threshold ($\bar{M}^*$):** Solves via Brent root-finding (`_solve_breakdown_root`) for the smallest violation multiplier $\bar{M}^* \ge 0$ at which $0$ enters the $(1 - \alpha)$ robust confidence interval.
- **Cinelli & Hazlett (2020) Omitted-Variable Robustness Values:** Computes partial $R^2_{Y \sim D \mid \mathbf{X}}$, point-estimate $\text{RV}_{q=1}$, and significance breakdown $\text{RV}_{q=1, \alpha=0.05}$.
- **VanderWeele & Ding (2017) $E$-Value & Rosenbaum $\Gamma$ Bounds:** Closed-form risk-ratio confounding threshold $E = \text{RR}^* + \sqrt{\text{RR}^*(\text{RR}^* - 1)}$ for count/rate models and matched-pair hidden-bias odds bounds $\Gamma$.

---

## 7. 5-Stage `ForecastEligibilityGate` & Pre-Registration Ledger

Naively forecasting racial violence or administrative hate-crime counts produces uncalibrated, stigmatizing artifacts. Every projection request in Sonderance passes sequentially through the **5-Stage `ForecastEligibilityGate`** before persisting an immutable [`ForecastRegistration`](../../src/sonderance/kernel/models.py):

```mermaid
flowchart TD
    Req["Forecast / Projection Request"] --> G1{"Gate 1: Ascertainment Identifiability (Audited p_t or MSE/Survey Anchor?)"}
    G1 -->|"Fail"| A1["Abstain: GATE_1_UNIDENTIFIED_REPORTING_DYNAMICS + Manski Bounds"]
    G1 -->|"Pass"| G2{"Gate 2: Ethical Performativity & Stigma Screen (Safe Aggregate Scope?)"}
    G2 -->|"Fail"| A2["Abstain: GATE_2_ETHICAL_PERFORMATIVITY_AND_STIGMA_RISK"]
    G2 -->|"Pass"| G3{"Gate 3: Regime Stability & Sample Adequacy (T >= 24, Zero Unbridged Break, <=80% Zeros?)"}
    G3 -->|"Fail"| A3["Abstain: GATE_3_STRUCTURAL_REGIME_OR_TAXONOMY_BREAK"]
    G3 -->|"Pass"| G4{"Gate 4: Rolling-Origin Calibration (Beats Naive/Seasonal on CRPS & 80%/95% Coverage?)"}
    G4 -->|"Fail"| A4["Abstain: GATE_4_FAILED_OUT_OF_SAMPLE_CALIBRATION"]
    G4 -->|"Pass"| G5{"Gate 5: Point vs. Partial Identification"}
    G5 -->|"Partial ID Only"| B5["Gate 5 Fallback: GATE_5_PARTIAL_IDENTIFICATION_ONLY (Manski Interval Brackets)"]
    G5 -->|"Point-Identified (~10%)"| Pub["Pre-Register Calibrated Probabilistic Forecast (Quantile Dotplot + Horizon Cap)"]
```

### Verification & Pre-Registration Guarantees

1. **Abstention as a Primary Scientific Product (~90% of Naive Queries):** When any gate fails, `ForecastRegistration` records `eligibility_gate_passed = False`, `failed_gate_code`, `abstention_rationale`, and `manski_bounds_fallback_json`—surfacing via `AbstentionDiagnosticBlock` in `UnderstandingPlan` with zero fabricated Gaussian fan charts.
2. **Zero-Leakage Rolling-Origin Cross-Validation:** Random $k$-fold CV is prohibited on temporal panels. Models are evaluated strictly via expanding-window rolling-origin splits against Random Walk with Drift, Seasonal Naive, and Exposure-Offset Poisson/NegBin baselines using **strictly proper scoring rules**: **Continuous Ranked Probability Score (`CRPS`)**, **Logarithmic Score (`LogS`)**, **Winkler Interval Score**, empirical 80%/95% coverage, and **Czado et al. (2009) randomized PIT**.
3. **Cryptographic Pre-Registration (`preregistration_sha256`):** Commits `canonical_sha256` over `(dataset_id, parquet_sha256, model_spec_json, training_period, horizon_periods, forecast_intervals_json)` prior to realization so post-hoc model cherry-picking and data-vintage leakage are mathematically detectable.

---

## 8. Quarantine & Rejection of Ungrounded "Societal World-Models" and Racial Digital-Twin ABMs

### 8.1 Scientific Rejection of LLM "Silicon Sampling" & Demographic Persona Twins

Sonderance **categorically rejects** "AI societal world-models" that prompt LLMs to roleplay racial, ethnic, or Indigenous personas ("digital twins") to predict intergroup conflict or policy responses:

- **Stereotype Amplification & Mode Collapse:** Autoregressive LLMs reproduce uncalibrated web-corpus caricatures while flattening within-group variance.
- **Zero Structural Identification & Non-Reproducibility:** Prompt-driven persona simulations lack identifiable parameters, violate Manski's partial-identification discipline, and drift across model weight updates.

### 8.2 Strict Quarantine Rules for Equation-Based Generative ABMs (Epstein 2006)

Following **Joshua M. Epstein's *Generative Social Science* (2006)**, explicit mathematical Agent-Based Models (e.g., threshold collective action or network signaling) demonstrate *generative sufficiency*, **never** unique causal identification or point prediction (**equifinality**: multiple distinct micro-mechanisms can generate the same macro-pattern). Any generative scenario module in Sonderance is permanently quarantined under three invariants:

1. **Mathematical State Vectors Only:** Zero LLM persona roleplay; agents are pure numerical state vectors driven by explicit equations and seeded `numpy.random.Generator(PCG64(seed))`.
2. **Mandatory `SYNTHETIC://` & Rung 5 Isolation:** Tagged `RUNG_5_GENERATIVE_SCENARIO_EXPLORATION` and isolated via `assert_synthetic_allowed()` so simulated trajectories can never contaminate empirical `StatisticalDataset` queries.
3. **Parameter-Space Bifurcation Sweeps Only:** Must report Sobol / Latin Hypercube sensitivity sweeps and equifinality caveats—never calendar-dated future forecasts.
