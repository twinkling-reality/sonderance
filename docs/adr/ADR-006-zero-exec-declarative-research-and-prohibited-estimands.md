# ADR-006: Zero-`exec()` Declarative Research AST & Prohibited Estimand Guards

- **Status:** Accepted (Ratified December 2026 · Edition `2026.12`)
- **Deciders:** Sonderance Founding Research & Architecture Team
- **Codebase Anchors:** `src/sonderance/kernel/models.py` (`AnalyticalRun`), `src/sonderance/kernel/epistemic.py` (`AnalyticalEpistemicRung`), `src/sonderance/kernel/lineage.py`

---

## 1. Context

Sonderance enables researchers, domain reviewers, and assistive AI planners to execute reproducible quantitative analyses (`CT-15`)—including Empirical Bayes small-area rate shrinkage, PELT structural break detection, HRDAG Multiple Systems Estimation, Hawkes contagion tests, Callaway-Sant'Anna staggered Difference-in-Differences, Synthetic DiD, and omitted-variable sensitivity analyses—over curated `StatisticalDataset` snapshots.

A naive "computational notebook" design that executes user-supplied or LLM-generated Python/R code (`exec()`, `eval()`, arbitrary `pandas` scripts, or uploaded `pickle` artifacts) inside containers introduces four unacceptable risks:

1. **Sandbox Escape & Arbitrary Code Execution:** Turing-complete user scripts expose C-extension memory bugs, deserialization exploits, and denial-of-service bombs.
2. **Covert Microdata Exfiltration:** Even inside zero-network containers, arbitrary code can leak restricted `<100`-year or `R2` community attributes via execution-timing side channels or by steganographically encoding row bits into the trailing decimal digits of a regression coefficient.
3. **Opaque Researcher Degrees of Freedom:** Imperative scripts conceal ad-hoc row filtering, silent `NA -> 0` coercions, and $p$-hacked specification searches.
4. **Essentialist & Ecological-Fallacy Harm:** Unrestricted code permits regressions treating racial, Indigenous, or religious identity as an intrinsic biological/causal defect or inferring individual guilt/risk from county aggregates under Sonderance's citation banner.

---

## 2. Considered Alternatives

| Alternative | Summary | Why Rejected |
| :--- | :--- | :--- |
| **A1. Containerized Jupyter / Python `exec()` Runner** | Execute user or LLM Python scripts inside network-isolated Docker containers. | Fails to prevent timing/sub-decimal steganography exfiltration, hides silent data-cleaning mutations, and cannot statically enforce causal estimand ethics. |
| **A2. Unrestricted Text-to-SQL Generation** | Allow an LLM or user to submit raw SQL queries against the relational database and DuckDB Parquet files. | Arbitrary SQL joins across quasi-identifiers defeat small-cell Statistical Disclosure Control ($n \ge k$) and bypass Two-Lattice cultural protocol gates. |
| **A3. Pre-Computed Static Charts Only** | Prohibit user-configured causal or statistical specifications entirely. | Blocks legitimate scholarly replication, sensitivity testing (`CT-17` methodological critiques), and exploration of valid institutional policy exposures. |

---

## 3. Decision

We enforce a **Zero-`exec()` Declarative Computational Research Architecture** centered on typed specification Abstract Syntax Trees (`AnalyticalRun.spec_ast_json` pinned by RFC 8785 `spec_sha256` in `src/sonderance/kernel/models.py`):

1. **Total Ban on Imperative Code Execution:** `exec()`, `eval()`, `subprocess`, dynamic code loading, and `pickle`/`joblib` deserialization of untrusted inputs are strictly prohibited across all rings. Users and assistive planners submit purely declarative JSON/Pydantic specification ASTs naming registered `dataset_id`s, typed cohort predicates, explicit causal DAG roles, and enumerated `method_family` kernels.
2. **Compile-Time Four-Gate Validation Pipeline:**
   - **Gate 1 — Stewardship & Missingness Hygiene Check:** Evaluates `evaluate_two_lattice_stewardship` over target dataset protocols (blocking unauthorized `TK_SS`/`TK_CO` compute) and rejects any specification attempting silent `NA -> 0` recoding on `MNAR` fields.
   - **Gate 2 — Static Prohibited Estimand & Ecological-Fallacy Analyzer (`P12`):**
     - Types demographic attributes (`race`, `ethnicity`, `indigeneity`, `religion`) as `CONSTITUTIVE_SOCIAL_CATEGORY`. Any Rung-4 causal specification (`AnalyticalEpistemicRung.RUNG_4_IDENTIFIED_OR_BOUNDED_CAUSAL`) placing a constitutive social category as a root manipulable intervention node—rather than specifying a manipulable **institutional policy, structural exposure** (e.g., HOLC redlining grade, Rosenwald school construction, poll-tax statute, NIBRS mandate), or **audit-design perception signal**—is hard-rejected with `ERR_PROHIBITED_ESSENTIALIST_ESTIMAND`.
     - Hard-rejects target variables encoding racial hierarchy, collective blame, or individual behavioral attribution from aggregate spatial rates (`ECOLOGICAL_FALLACY_VIOLATION`).
   - **Gate 3 — Pre-Audited Deterministic Statistical Kernels & Mandatory Sensitivity Bounds:**
     - Dispatches exclusively to audited, seeded (`random_seed`) library kernels (`Clayton-Kaldor EB`, `PELT` + 4-Gate break attribution, `MSE`, `Hawkes`, `Callaway-Sant'Anna DR DiD`, `Synthetic DiD`, `Manski WC/MTR/MTS/MIV`). Bare staggered TWFE is prohibited as a Rung-4 causal estimator.
     - Every Rung-4 observational causal run automatically computes and attaches formal unmeasured-confounding sensitivity bounds (`Cinelli-Hazlett` $\operatorname{RV}_q, \operatorname{RV}_{q,\alpha}$, `VanderWeele` $E$-value, or `HonestDiD` $\bar{M}^*$) into `AnalyticalRun.sensitivity_json`.
   - **Gate 4 — Post-Execution Statistical Disclosure Control (`SDC`):**
     - Rounds output summary scalars to 4 significant figures (eliminating sub-decimal bit steganography) and suppresses cells with $n < k$ ($k = 10$ for `<100`-year historical slices; $k = 25$ for `R3` contemporary slices) with complementary secondary suppression.
3. **Automatic Lineage Dependency Tracking (`lineage.py`):**
   - Every `AnalyticalRun` registers a `LineageNode` connected via `LineageEdge` to its upstream `StatisticalDataset` (and any conditioning `Assertion` set) so upstream retractions or dataset revisions automatically transition `freshness_status` to `STALE_DEPENDENCY` or `INVALIDATED_RETRACTED`.

---

## 4. Empirical & Theoretical Evidence

- **Published Research Findings:**
  - **Causal Estimands & Race:** Holland (*JASA*, 1986, *"No causation without manipulation"*), Zuberi (*Thicker Than Blood*, 2001), Sen & Wasow (*Annual Review of Political Science*, 2016, *"Race as a 'Bundle of Sticks'"*), and Hu & Kohler-Hausmann (2020) establish that treating race itself as a counterfactual manipulation confuses constitutive social identity with the manipulable institutional and perceptual mechanisms of racism.
  - **Ecological Fallacy & Modern Econometrics:** Robinson (*ASR*, 1950) proved group-level correlations do not identify individual-level parameters; Goodman-Bacon (*J. Econometrics*, 2021) proved bare staggered TWFE assigns negative weights under dynamic effects; Cinelli & Hazlett (*JRSS-B*, 2020) formalized exact partial-$R^2$ omitted-variable breakdown bounds.
- **Verified Empirical Observations:** Declarative AST compilation completely eliminates arbitrary code-injection surfaces (`OWASP LLM01` / `E1` privilege escalation) while guaranteeing 100% self-documenting, citable (`ArkObjectKind.ANALYTICAL_RUN`) replication manifests.
- **Open Research Frontiers:** Expanding the declarative AST vocabulary to cover spatial regression discontinuity along 2D historical polygon borders (Conley spatial HAC + boundary segment fixed effects).

---

## 5. Tradeoffs & Consequences

- **Positive:** Provable elimination of arbitrary code execution, steganographic exfiltration, silent `NA -> 0` bugs, bare staggered TWFE sign-reversals, and essentialist pseudo-science; 100% bitwise deterministic reproducibility (`spec_sha256` + `parquet_sha256` + `random_seed`).
- **Negative / Accepted Costs:** Researchers needing bespoke novel estimators not yet registered in Sonderance's audited `method_family` catalog cannot run custom Python code on hosted servers—they must either export public Tier 1/2 `.parquet` editions locally or submit an open-source PR adding the audited kernel and `hypothesis` mathematical invariant tests to Ring 1.

---

## 6. Explicit Reversal Conditions

1. **Zero Reversal on Hosted `exec()` or Prohibited Estimands:** Hosted arbitrary `exec()` and the `P12` anti-essentialist / ecological-fallacy prohibitions **will never be reversed**.
2. **Declarative DSL Expressiveness Expansion:** If $>15\%$ of legitimate peer-reviewed `CT-15`/`CT-17` quantitative replication requests require a standard econometric design absent from the AST enum (e.g., instrumental-variables local average treatment effects with weak-IV Anderson-Rubin confidence sets or fuzzy-set QCA truth-table minimization), the AST schema version will be incremented to add that verified kernel rather than opening raw scripting.
