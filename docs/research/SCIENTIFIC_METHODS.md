# Project SONDERANCE — Scientific, Statistical & Econometric Methods Reference

**Status:** Authoritative Mathematical & Methodological Specification (Edition `2026.12`)  
**Scope:** Formal Epistemic Algebra, Multimodal OCR Degradation & IIIF `xywh` Alignment, Quad-Temporal EDTF & Allen's Interval Algebra, Multiple Systems Estimation (MSE), Nonstationary Observation Models, Manski Partial Identification, Small-Area Empirical Bayes, Spatial Autocorrelation (Cliff-Ord Global Moran's $I$ & BH-FDR Anselin LISA), Historical Census Denominator Consistency Conditions, Structural Break Attribution, Hawkes Contagion, Quasi-Experimental Causal Inference, Rambachan-Roth `HonestDiD` ($\Delta^{\text{RM}}(\bar{M})$ & $\Delta^{\text{SD}}(M)$) & OVB Sensitivity Bounds, and Rolling-Origin Probabilistic Forecasting.

---

## 1. Epistemic State Algebra, Genealogical Independence & Multimodal Alignment

### 1.1 The Five-Dimensional Epistemic State Vector

Replacing scalar confidence floats (`confidence: 0.85`), which collapse extraction error, witness corroboration, legal verdicts, and open-world negation into an ill-posed number, every `AssertionRevision` in Sonderance ([`src/sonderance/kernel/epistemic.py`](../../src/sonderance/kernel/epistemic.py)) carries a typed element of the product space:

$$\mathbf{E}(r) = \big(m,\, \pi,\, \sigma,\, \mathbf{L},\, \mathbf{C},\, \mathbf{X}\big) \in \mathcal{M} \times \mathcal{P} \times \mathcal{S} \times \mathcal{L} \times \mathcal{C} \times \mathcal{X}$$

where:
- $m \in \mathcal{M} = \{\texttt{SOURCE\_INTENDED\_MEANING},\, \texttt{EVALUATED\_HISTORICAL\_ASSERTION},\, \texttt{CANDIDATE\_HYPOTHESIS}\}$ operationalizes the Bradley & Short (2005) Factoid / CIDOC CRMinf v1.2.1 (`I13_Intended_Meaning_Belief` vs. `I2_Belief`) distinction;
- $\pi \in \mathcal{P} = \{\texttt{AFFIRMED},\, \texttt{EXPLICITLY\_NEGATED},\, \texttt{DOCUMENTED\_ABSENCE\_OF\_EVIDENCE},\, \texttt{OPEN\_OR\_UNDETERMINED}\}$ encodes four-valued open-world polarity;
- $\sigma \in \mathcal{S}$ encodes historiographical evidentiary status (`EvidentiaryStatus`);
- $\mathbf{L} \in \mathcal{L}$ encodes scoped procedural/legal determinations (`proceeding_type`, `outcome`, `burden_of_proof`, `jurisdiction_label`);
- $\mathbf{C} = (n_{\text{span}},\, c_{\text{indep}},\, n_{\text{contra}},\, S_{\text{abs}}) \in \mathcal{C}$ encodes source genealogical corroboration (`CorroborationProfile`);
- $\mathbf{X} \in \mathcal{X}$ isolates machine extraction and OCR calibration (`ExtractionCalibration`).

### 1.2 Algebraic Invariants & Genealogical Root Counting

Let $\mathcal{E}_{\text{supp}}(r)$ be the set of supporting `EvidenceSpan` records linked to revision $r$, and let $\tau: \mathcal{V}_{\text{src}} \to \mathcal{V}_{\text{src}} \cup \{\varnothing\}$ be the parent-reprint pointer `provenance_chain_root_id` on `SourceArtifact`. Define the cycle-safe genealogical root operator $\operatorname{root}(s)$ (`resolve_provenance_root_id` in [`src/sonderance/kernel/lineage.py`](../../src/sonderance/kernel/lineage.py)) as the fixed point of $\tau$. Then the independent provenance chain count is:

$$c_{\text{indep}}(r) = \left|\big\{\operatorname{root}(\operatorname{source}(e)) : e \in \mathcal{E}_{\text{supp}}(r)\big\}\right| \le n_{\text{span}}(r) = \left|\mathcal{E}_{\text{supp}}(r)\right|$$

Thirty regional newspapers reprinting a single Associated Press wire dispatch yield $n_{\text{span}} = 30$ (measuring media diffusion) while enforcing $c_{\text{indep}} = 1$ (blocking echo-chamber corroboration). Three hard validation invariants govern $\mathbf{E}(r)$:
1. **Anti-Seshat Missingness Invariant (Beheim et al., *Nature* 2021):** $\pi = \texttt{DOCUMENTED\_ABSENCE\_OF\_EVIDENCE} \implies S_{\text{abs}} \neq \varnothing$. Missing records (`NA`) can never silently coerce to empirical zero (`0`).
2. **Anti-Wire-Echo Invariant:** $\sigma = \texttt{CORROBORATED\_MULTI\_SOURCE} \implies c_{\text{indep}}(r) \ge 2$.
3. **Machine Quarantine Invariant:** $\mathbf{X}.\texttt{origin\_mode} = \texttt{UNVERIFIED\_MACHINE\_CANDIDATE} \implies \sigma \notin \{\texttt{HISTORICAL\_CONSENSUS},\, \texttt{CORROBORATED\_MULTI\_SOURCE}\}$ and `publication_state == DRAFT_QUARANTINE`.

### 1.3 Multimodal IIIF 3.0 `xywh` Alignment & Calibrated OCR Degradation Scoring

Implemented in [`src/sonderance/ingestion/multimodal.py`](../../src/sonderance/ingestion/multimodal.py), an archival layout page $\mathcal{P} = (W, H, S, \{b_k\}_{k=1}^M)$ parsed from ALTO-XML, hOCR 1.2, or JSON token coordinates maps each word box $b_k = (x_k, y_k, w_k, h_k, c_k^-, c_k^+, \omega_k)$ to exact 0-indexed character offsets $[c_k^-, c_k^+)$ in reconstructed diplomatic text $S$. For any verified character span $[c_{\text{start}}, c_{\text{end}}) \subseteq [0, |S|)$, let $\mathcal{K}(c_{\text{start}}, c_{\text{end}}) = \{k : c_k^+ > c_{\text{start}} \land c_k^- < c_{\text{end}}\}$. Its clamped IIIF 3.0 Media Fragment bounding region (`align_span_to_iiif_xywh`) is:

$$x_{\min} = \max\!\Big(0, \min_{k \in \mathcal{K}} x_k\Big), \quad y_{\min} = \max\!\Big(0, \min_{k \in \mathcal{K}} y_k\Big), \quad x_{\max} = \min\!\Big(W, \max_{k \in \mathcal{K}}(x_k + w_k)\Big), \quad y_{\max} = \min\!\Big(H, \max_{k \in \mathcal{K}}(y_k + h_k)\Big)$$

emitting $\texttt{xywh}=x_{\min}, y_{\min}, \max(1, x_{\max}-x_{\min}), \max(1, y_{\max}-y_{\min})$ alongside per-line boxes for wrapped newspaper columns. Let $r_{\text{glyph}} \in [0, 1]$ denote the glyph-confusion / mixed-alphanumeric anomaly rate, $r_{\text{broken}} \in [0, 1]$ the vowel-less / fractured token ratio, $d_{\text{lig}} \in [0, 0.5]$ the archaic ligature density (`\u017f` long-$s$ / `f` confusion and `fi`/`fl`), and $\bar{\omega} \in [0, 1]$ mean word OCR confidence. Lexical legibility $L_{\text{lex}} = \operatorname{clip}_{[0,1]}(1 - 1.35\,r_{\text{glyph}} - 1.15\,r_{\text{broken}} - 0.08\,d_{\text{lig}})$ blends with $\bar{\omega}$ via $L = 0.55\,L_{\text{lex}} + 0.45\,\bar{\omega}$ (penalized whenever $\min(L_{\text{lex}}, \bar{\omega}) < 0.40$), routing scans with $L < 0.65$, $r_{\text{broken}} \ge 0.22$, or $r_{\text{glyph}} \ge 0.18$ directly to `CT-01` diplomatic human transcription.

---

## 2. Quad-Temporal EDTF Compilation & Generalized Allen's Interval Algebra

### 2.1 Four Orthogonal Temporal Axes

Sonderance separates four temporal coordinates to prevent retrospective data leakage and historical anachronism:
- **$T_1$ (Historical / Valid Time):** When the event occurred or state held in the world (`AssertionRevision.valid_edtf`).
- **$T_2$ (Source / Reporting Time):** When the witness/source recorded or published the claim (`SourceArtifact.reported_edtf`).
- **$T_3$ (System Transaction Time):** Exact UTC ingestion timestamp (`ingested_at`).
- **$T_4$ (Epistemic Revision Time):** When the legal, institutional, or scholarly status changed (`epistemic_effective_edtf`, e.g., a 1983 *coram nobis* judicial vacatur of a 1942 conviction).

**Zero-Lookahead Cutoff Condition:** Any historical forecast backtest evaluated at origin cutoff $t_{\text{cut}}$ restricts input assertions and observations strictly to $\{r : T_2(r) \le t_{\text{cut}} \land T_4(r) \le t_{\text{cut}}\}$ against a pinned $T_3$ snapshot digest.

### 2.2 Four-Bound Fuzzy Interval Compilation of ISO 8601-2:2019 (EDTF Levels 0–2)

Every EDTF expression ([`src/sonderance/kernel/edtf.py`](../../src/sonderance/kernel/edtf.py)) compiles deterministically to a 4-tuple of proleptic Gregorian day ordinals (with unbounded sentinels $\pm \Omega = \pm 3{,}650{,}000$):

$$I = \big[s^-,\, s^+;\; e^-,\, e^+\big], \qquad s^- \le s^+,\quad e^- \le e^+,\quad s^- \le e^+$$

where $[s^-, s^+]$ bounds the start instant and $[e^-, e^+]$ bounds the end instant. Crucially, 4-bound compilation preserves the distinction between **continuous duration intervals** and **Level 2 one-of-a-set epistemic uncertainty** without artificial `Jan 1` or `15th-of-month` imputation:

- **Continuous Interval (`1942-02/1945-09`):** Started sometime in Feb 1942 and ended sometime in Sept 1945:
  $$s^- = \text{ord}(\texttt{1942-02-01}),\; s^+ = \text{ord}(\texttt{1942-02-28}),\; e^- = \text{ord}(\texttt{1945-09-01}),\; e^+ = \text{ord}(\texttt{1945-09-30})$$
  Here $s^+ < e^-$, yielding a guaranteed active core of $e^- - s^+ + 1 > 0$ days (`1942-03-01` through `1945-08-31`).
- **One-of-a-Set (`[1942-02..1945-09]`):** Occurred in *one* unknown month within the range:
  $$s^- = \text{ord}(\texttt{1942-02-01}),\; s^+ = \text{ord}(\texttt{1945-09-01}),\; e^- = \text{ord}(\texttt{1942-02-28}),\; e^+ = \text{ord}(\texttt{1945-09-30})$$
  Here $s^+ > e^-$, yielding a guaranteed core of $0$ days (`SetSemantics.ONE_OF_SET`).

### 2.3 Modal Generalized Allen's Interval Algebra

Given two 4-bound intervals $A = [A_s^-, A_s^+; A_e^-, A_e^+]$ and $B = [B_s^-, B_s^+; B_e^-, B_e^+]$, a classic Allen (1983) topological relation $R \in \mathcal{R}_{13}$ holds **Definitely** ($\Box R(A,B)$) iff $R(\tilde{A}, \tilde{B})$ holds for *all* valid realizations $\tilde{A} \in \mathcal{U}(A), \tilde{B} \in \mathcal{U}(B)$, and **Possibly** ($\Diamond R(A,B)$) iff there *exist* realizations satisfying $R(\tilde{A}, \tilde{B})$:

$$\Box\,\texttt{before}(A, B) \iff A_e^+ < B_s^-, \qquad \Diamond\,\texttt{before}(A, B) \iff A_e^- < B_s^+$$

$$\Box\,\texttt{during}(A, B) \iff (B_s^+ < B_e^-) \land (A_s^- > B_s^+) \land (A_e^+ < B_e^-)$$

$$\Diamond\,\texttt{overlaps\_or\_cooccurs}(A, B) \iff (A_s^- \le B_e^+) \land (B_s^- \le A_e^+)$$

$$\Box\,\texttt{cooccurs}(A, B) \iff \begin{cases} A_s^- = A_e^+ = B_s^- = B_e^+ & \text{if } A_s^+ > A_e^- \lor B_s^+ > B_e^- \\ \max(A_s^+, B_s^+) \le \min(A_e^-, B_e^-) & \text{otherwise.} \end{cases}$$

---

## 3. Multiple Systems Estimation (MSE) for Unrecorded Historical Violence

Following HRDAG methodology (Ball 1996; Fienberg 1972; Cormack 1989; Lum, Price, & Banks 2013; Manrique-Vallier 2016), let $K \ge 3$ partially overlapping lists index uniquely deduplicated incidents in a closed stratum. Each true incident $m \in \{1, \dots, N\}$ has capture history $\boldsymbol{\omega}_m \in \{0, 1\}^K$. Observing $n_{\boldsymbol{\omega}}$ for the $2^K - 1$ non-zero cells ($n_{\text{obs}} = \sum_{\boldsymbol{\omega} \neq \mathbf{0}} n_{\boldsymbol{\omega}}$), the target estimand is total incidence $N = n_{\text{obs}} + n_{\mathbf{0}}$, where $n_{\mathbf{0}}$ is the unobserved "dark figure."

### 3.1 Hierarchical Poisson Log-Linear, HRDAG BMA ($K=3\dots 5$) & Chapman Estimators

For $K \in \{3, 4, 5\}$ lists, expected cell counts $\mu_{\boldsymbol{\omega}} = \mathbb{E}[n_{\boldsymbol{\omega}}]$ across non-zero capture patterns $\boldsymbol{\omega} \in \{0, 1\}^K \setminus \{\mathbf{0}\}$ satisfy the hierarchical pairwise log-linear family:

$$\log \mu_{\boldsymbol{\omega}} = \lambda_0 + \sum_{k=1}^K \omega_k \lambda_k + \sum_{(j, k) \in \mathcal{E}_m} \omega_j \omega_k \lambda_{jk}$$

where $\mathcal{E}_m \subseteq \binom{\{1,\dots,K\}}{2}$ indexes candidate pairwise list-dependence interaction graphs ($|\mathcal{M}| = 2^{\binom{K}{2}}$ for $K \in \{3, 4\}$, tractable top-ranked / decomposable family for $K = 5$). Under the identifying assumption of zero highest-order interaction, each fitted model $m$ yields $\hat{n}_{\mathbf{0}}^{(m)} = \exp(\hat{\lambda}_0^{(m)})$. Rather than hiding model-selection uncertainty behind a single AIC winner, Sonderance's `estimate_mse_dark_figure(..., selection_criterion="bma")` ([`src/sonderance/dynamics/measurement.py`](../../src/sonderance/dynamics/measurement.py)) performs **Bayesian Model Averaging (BMA)** via BIC-Laplace posterior model weights $w_m \propto \exp(-\tfrac{1}{2}(\text{BIC}_m - \min_r \text{BIC}_r))$, emits pairwise interaction posterior inclusion probabilities $\text{PIP}_{jk} = \sum_{m : (j,k)\in \mathcal{E}_m} w_m$, decomposes total uncertainty by the Law of Total Variance ($\operatorname{Var}_{\text{BMA}} = \sum_m w_m \sigma_m^2 + \sum_m w_m (\hat{\theta}_m - \bar{\theta})^2$), and inverts the exact log-normal mixture CDF via Brent's root-finder to obtain honest 95% credible intervals (deployed live on the 4-list primary massacre rosters in `historical_massacre_4list_bma_mse`). For $K = 2$ independent lists ($\lambda_{12} = 0$), Chapman's (1951) finite-sample bias-corrected estimator is:

$$\hat{N}_{\text{Chapman}} = \frac{(n_{1+} + 1)(n_{+1} + 1)}{n_{11} + 1} - 1, \qquad \widehat{\operatorname{Var}}(\hat{N}_{\text{Chapman}}) = \frac{(n_{1+} + 1)(n_{+1} + 1) n_{10} n_{01}}{(n_{11} + 1)^2 (n_{11} + 2)}$$

### 3.2 Bayesian Non-Parametric Latent-Class MSE (`LCMCR`)

When $K \ge 5$ or individual visibility varies across events, Manrique-Vallier's (2016) Dirichlet Process stick-breaking latent-class mixture assumes conditional independence within latent classes $z_m \in \{1, \dots, J^*\}$:

$$\Pr(\boldsymbol{\omega}_m \mid \boldsymbol{\pi}, \boldsymbol{\theta}) = \sum_{j=1}^{J^*} \pi_j \prod_{k=1}^K \theta_{jk}^{\omega_{mk}} (1 - \theta_{jk})^{1 - \omega_{mk}}, \qquad \pi_j = V_j \prod_{\ell < j}(1 - V_\ell), \quad V_j \stackrel{\text{iid}}{\sim} \operatorname{Beta}(1, \alpha)$$

yielding posterior conditional draws $n_{\mathbf{0}} \mid n_{\text{obs}}, \boldsymbol{\pi}, \boldsymbol{\theta} \sim \operatorname{NegativeBinomial}(n_{\text{obs}},\, 1 - P_{\mathbf{0}})$ where $P_{\mathbf{0}} = \sum_{j=1}^{J^*} \pi_j \prod_{k=1}^K (1 - \theta_{jk})$.

### 3.3 Identification Assumptions, Bias Directions & Hard Failure Boundaries

| Assumption / Failure Mode | Mathematical Mechanism & Bias Sign | Sonderance Hard Guardrail |
| :--- | :--- | :--- |
| **List Referral / Source Dependence** | In 2-list systems with odds ratio $\psi = \frac{\mu_{11}\mu_{00}}{\mu_{10}\mu_{01}}$, positive dependence ($\psi > 1$, e.g., copying wire dispatches) biases $\hat{N}$ **downward**; list repulsion ($\psi < 1$) biases $\hat{N}$ **upward**. | Pre-MSE genealogical deduplication (`count_independent_provenance_chains`) merges wire-reprint copies into a single list; requires $K \ge 3$ for pairwise interaction modeling. |
| **Contingency Polytope Sparsity** | Zero overlap cells ($n_{\boldsymbol{\omega}} = 0$) on boundary faces cause Poisson GLM MLEs to fail to exist ($\hat{\lambda}_0 \to +\infty$; Fienberg & Rinaldo 2012). | Singular-value / LP separation check raises `MSEUnidentifiableSparsityError` and abstains rather than emitting explosive estimates. |
| **Uncatchable Subpopulation** | Events with $\theta_{jk} = 0$ across *all* lists $k=1,\dots,K$ lie outside support; MSE estimates only the *catchable* universe (Lum et al. 2013). | Output metadata scopes $\hat{N}$ explicitly to *"estimated catchable universe across lists $\mathcal{L}_1,\dots,\mathcal{L}_K$."* |
| **Record-Linkage Errors** | False splits inflate singletons and bias $\hat{N}$ **upward**; false merges inflate overlaps and bias $\hat{N}$ **downward** (Johndrow et al. 2018). | Propagate `PersonaCluster` linkage posterior variance via Monte Carlo resampling across plausible linkage thresholds. |

---

## 4. Nonstationary Observation Process Models

### 4.1 Structural Observation Equation & Poisson-Binomial Non-Identifiability

Across administrative policing records (Knox, Lowe, & Mummolo 2020), hate-crime registries, and historical newspaper inventories (Putnam 2016), observed counts $Y^{\text{obs}}_{it}$ in geographic unit $i$ and period $t$ relate to latent true incidence $Y^*_{it}$ via:

$$Y^{\text{obs}}_{it} = g\!\left(Y^*_{it},\, p_{it},\, \mathcal{A}_{it},\, \mathcal{B}_{it}\right)$$

where $p_{it} \in [0, 1]$ is conditional victim/witness reporting and official classification propensity, $\mathcal{A}_{it}$ is institutional/archival coverage (e.g., NIBRS participating agency population fraction $a_{it} \in [0, 1]$ or digitized legible newspaper page-years), and $\mathcal{B}_{it}$ is spatial boundary geometry. Under hierarchical Poisson incidence $Y^*_{it} \sim \operatorname{Poisson}(\lambda_{it})$ ($\log \lambda_{it} = \mathbf{x}_{it}^\top \boldsymbol{\beta} + \phi_{it}$) and Binomial reporting $Y^{\text{obs}}_{it} \mid Y^*_{it}, \pi_{it} \sim \operatorname{Binomial}(Y^*_{it}, \pi_{it})$ ($\pi_{it} = p_{it} a_{it}$, $\operatorname{logit}(\pi_{it}) = \mathbf{w}_{it}^\top \boldsymbol{\gamma} + \psi_{it}$), marginalizing out $Y^*_{it}$ yields:

$$Y^{\text{obs}}_{it} \mid \lambda_{it}, \pi_{it} \sim \operatorname{Poisson}(\pi_{it} \lambda_{it}), \qquad \Delta \log \mathbb{E}[Y^{\text{obs}}_{it}] = \Delta \log \lambda_{it} + \Delta \log p_{it} + \Delta \log a_{it}$$

**Non-Identifiability Theorem (Stoner, Economou, & Drummond Marques da Silva 2019):** From a single count series $Y^{\text{obs}}_{it}$ alone, intercepts $(\beta_0, \gamma_0)$ and coefficients of any covariate entering both $\mathbf{x}_{it}$ and $\mathbf{w}_{it}$ are **likelihood-unidentifiable**. For example, in the initial December 2022 FBI release for 2021 (retirement of UCR SRS for NIBRS-only reporting), agency coverage $a_t$ fell 21.8% to $0.648$ of the U.S. population (recording 7,262 incidents), whereas the March 2023 supplemental backfill ($a_t = 0.911$) revealed 10,840 incidents (+11.6% on comparable agencies).

**Boundary Rule:** Sonderance separates $Y^*_{it}$ from $\pi_{it}$ as a point/posterior estimate **if and only if** anchored by: *(1)* multi-source probability survey calibration (e.g., BJS NCVS victimization totals with design-consistent Woodruff 1971 Taylor-linearized stratified-PSU variance `compute_ncvs_complex_survey_estimates` over `pseudostratum`, `secucode`, and `wgtviccy` with centered lonely-PSU adjustment in [`bjs_ncvs.py`](../../src/sonderance/ingestion/adapters/bjs_ncvs.py)), *(2)* verified exclusion-restriction instruments in $\mathbf{w}_{it} \setminus \mathbf{x}_{it}$ (e.g., NIBRS IT cutover dates or archive OCR error rates), or *(3)* replicated independent observers; otherwise, point estimation of $Y^*_{it}$ is blocked in favor of Manski bounds.

---

## 5. Manski Nonparametric Partial Identification & Ecological Bounds

When missingness is Missing Not At Random (MNAR, Rubin 1976—the default in suppressed racial violence) or treatment selection is unconfoundedness-violating, Sonderance follows Manski's *Law of Decreasing Credibility* (Manski 1990, 1997, 2003, 2013; Manski & Pepper 2000) to compute nested nonparametric **identification regions** for bounded outcomes $Y \in [y_{\min}, y_{\max}]$:

### 5.1 Missing-Data & Treatment-Effect Identification Regions

1. **Worst-Case Missing-Data Bounds (Zero Assumptions on MNAR):** With observation indicator $R \in \{0, 1\}$ and $p_R = \Pr(R = 1)$:
   $$\mathbb{E}[Y] \in \Big[\,\mathbb{E}[Y \mid R=1]\,p_R + y_{\min}(1 - p_R),\quad \mathbb{E}[Y \mid R=1]\,p_R + y_{\max}(1 - p_R)\,\Big]$$
   Under ascertainment lower bound $\pi_{it} \in [\gamma, 1]$ ($\gamma > 0$) on non-negative incidence rates $r^*_{it}$ bounded above by $r_{\max}$, latent prevalence satisfies $r^*_{it} \in \big[r^{\text{obs}}_{it},\; \min(r_{\max},\, r^{\text{obs}}_{it} / \gamma)\big]$.
2. **Worst-Case Average Treatment Effect Bounds (`WC`, Manski 1990):** For binary exposure $D \in \{0, 1\}$ with $p_d = \Pr(D = d)$:
   $$L_d^{\text{WC}} = \mathbb{E}[Y \mid D=d]\,p_d + y_{\min}(1 - p_d), \qquad U_d^{\text{WC}} = \mathbb{E}[Y \mid D=d]\,p_d + y_{\max}(1 - p_d)$$
   $$\operatorname{ATE} = \mathbb{E}[Y(1) - Y(0)] \in \left[L_1^{\text{WC}} - U_0^{\text{WC}},\; U_1^{\text{WC}} - L_0^{\text{WC}}\right] \quad (\text{width } y_{\max} - y_{\min}, \text{ always spanning } 0)$$
3. **Monotone Treatment Response (`MTR`, $Y_i(1) \ge Y_i(0)\ \forall i$) & Monotone Treatment Selection (`MTS`, $\mathbb{E}[Y(d) \mid D=1] \ge \mathbb{E}[Y(d) \mid D=0]$):**
   - Under `MTR`: $L_1^{\text{MTR}} = \mathbb{E}[Y \mid D=1]p_1 + \mathbb{E}[Y \mid D=0]p_0$ and $U_0^{\text{MTR}} = \mathbb{E}[Y \mid D=1]p_1 + \mathbb{E}[Y \mid D=0]p_0$, tightening the lower ATE bound to $\ge 0$.
   - Under `MTS`: $U_0^{\text{MTS}} = L_1^{\text{MTS}} = \mathbb{E}[Y] = \mathbb{E}[Y \mid D=1]p_1 + \mathbb{E}[Y \mid D=0]p_0$.
4. **Monotone Instrumental Variables (`MIV`, Manski & Pepper 2000):** Given ordered covariate $Z \in \mathcal{Z}$ satisfying weak mean monotonicity $\mathbb{E}[Y(d) \mid Z=u_1] \le \mathbb{E}[Y(d) \mid Z=u_2]$ for $u_1 \le u_2$, stratum bounds $[L_d(u), U_d(u)]$ sharpen via:
   $$\sum_{u \in \mathcal{Z}} \Pr(Z=u)\!\left(\sup_{u_1 \le u} L_d(u_1)\right) \;\le\; \mathbb{E}[Y(d)] \;\le\; \sum_{u \in \mathcal{Z}} \Pr(Z=u)\!\left(\inf_{u_2 \ge u} U_d(u_2)\right)$$
   *Finite-Sample Failure Mode:* Sample-analog $\sup/\inf$ operators suffer inward bias in small strata (narrowing bounds too optimistically); Sonderance requires Kreider-Pepper / Chernozhukov-Lee-Rosen (2013) precision-corrected bootstrap confidence sets and verifies the strict nesting invariant $[L_{\text{MTR+MIV}}, U_{\text{MTR+MIV}}] \subseteq [L_{\text{MTR}}, U_{\text{MTR}}] \subseteq [L_{\text{WC}}, U_{\text{WC}}]$.

### 5.2 Ecological Fallacy Prohibition & Duncan-Davis Bounds

By Robinson's (1950) theorem, ecological correlations across counties do not identify individual-level correlations. Sonderance hard-blocks individual motive or risk inference from spatial aggregates (`ECOLOGICAL_FALLACY_VIOLATION`). When cross-level $2 \times 2$ marginal bounds are explicitly queried (group share $X_i \in (0, 1)$, aggregate outcome rate $T_i = \beta_{bi} X_i + \beta_{wi}(1 - X_i)$), only Duncan & Davis (1953) deterministic bounds (`forbid_central_point_line=True`, materialized live over the 120-county CA+NY 2024 panel in `ca_ny_120county_duncan_davis_2024`) are emitted:

$$\beta_{bi} \in \left[\max\!\left(0,\, \frac{T_i - (1 - X_i)}{X_i}\right),\; \min\!\left(1,\, \frac{T_i}{X_i}\right)\right]$$

---

## 6. Small-Area Shrinkage, Spatial Autocorrelation & Census Denominator Consistency

### 6.1 Clayton-Kaldor Empirical Bayes & Spatial BYM2 Shrinkage

Crude per-capita rates $r_i = Y_i / P_i$ exhibit small-denominator variance explosion ($\operatorname{Var}(r_i \mid \theta_i) = \theta_i / P_i$). Let baseline expected counts be $E_i = P_i \bar{r}$ ($\bar{r} = \sum_k Y_k / \sum_k P_k$). Under **Clayton & Kaldor (1987)** Poisson-Gamma Empirical Bayes ($Y_i \mid \theta_i \sim \operatorname{Poisson}(E_i \theta_i)$, $\theta_i \sim \operatorname{Gamma}(\nu, \alpha)$), marginalizing $\theta_i$ yields a Negative Binomial marginal likelihood used to estimate $(\hat{\nu}, \hat{\alpha})$, giving the exact closed-form posterior $\theta_i \mid Y_i \sim \operatorname{Gamma}(Y_i + \hat{\nu},\, E_i + \hat{\alpha})$:

$$\hat{\theta}_i^{\text{EB}} = \frac{Y_i + \hat{\nu}}{E_i + \hat{\alpha}} = w_i \left(\frac{Y_i}{E_i}\right) + (1 - w_i)\left(\frac{\hat{\nu}}{\hat{\alpha}}\right), \qquad w_i = \frac{E_i}{E_i + \hat{\alpha}} \in (0, 1), \qquad \hat{r}_i^{\text{EB}} = \bar{r}\,\hat{\theta}_i^{\text{EB}}$$

When spatial autocorrelation across neighboring counties is substantial (avoiding oversmoothing regional clusters toward a national mean), Sonderance executes **Riebler et al. (2016) BYM2 Spatial Empirical Bayes** (`spatial_bym2_eb_shrinkage` in [`spatial_diagnostics.py`](../../src/sonderance/dynamics/spatial_diagnostics.py), materialized live on NY 62 counties in `ny_62_county_bym2_spatial_eb_2024`):

$$Y_i \sim \operatorname{Poisson}(\mu_i), \qquad \log \mu_i = \log E_i + \mu + \tau^{-1/2}\!\left(\sqrt{1 - \rho}\, v_i + \sqrt{\rho}\, u^*_i\right)$$

where $v_i \stackrel{\text{iid}}{\sim} \mathcal{N}(0, 1)$, $u^*_i$ is an Intrinsic Conditional Autoregressive (ICAR) field scaled to unit geometric-mean marginal variance, $(\tau, \rho)$ are optimized via Laplace marginal likelihood, and `assert_aggregate_spatial_scope` enforces county/state anti-stigma boundaries.

### 6.2 Cliff-Ord Global Moran's $I$ & Benjamini-Hochberg FDR-Controlled Anselin LISA

Implemented in [`src/sonderance/dynamics/spatial_diagnostics.py`](../../src/sonderance/dynamics/spatial_diagnostics.py) and scoped strictly to county, state, or regional ecological aggregates (`assert_aggregate_spatial_scope`), let $\mathbf{W} = (w_{ij}) \in \mathbb{R}_{\ge 0}^{N \times N}$ ($w_{ii} = 0$) be a spatial weight matrix constructed from polygon Queen/Rook contiguity or great-circle Haversine distances, with Cliff & Ord (1981) moment invariants:

$$S_0 = \sum_{i=1}^N \sum_{j=1}^N w_{ij}, \qquad S_1 = \frac{1}{2}\sum_{i=1}^N \sum_{j=1}^N (w_{ij} + w_{ji})^2, \qquad S_2 = \sum_{i=1}^N \left(\sum_{j=1}^N w_{ij} + \sum_{j=1}^N w_{ji}\right)^2$$

For centered deviations $z_i = x_i - \bar{x}$ with sample kurtosis $b_2 = N \sum_{i=1}^N z_i^4 / \big(\sum_{i=1}^N z_i^2\big)^2$, **Global Moran's $I$** and its exact non-normal randomization second moment $\mathbb{E}_R[I^2]$ (Cliff & Ord 1981, eq. 1.42) are:

$$I = \frac{N}{S_0} \frac{\sum_{i=1}^N \sum_{j=1}^N w_{ij} z_i z_j}{\sum_{i=1}^N z_i^2}, \qquad \mathbb{E}_R[I] = -\frac{1}{N - 1}$$

$$\mathbb{E}_R[I^2] = \frac{N\big[(N^2 - 3N + 3)S_1 - N S_2 + 3S_0^2\big] - b_2\big[(N^2 - N)S_1 - 2N S_2 + 6S_0^2\big]}{(N - 1)(N - 2)(N - 3)S_0^2}, \qquad \operatorname{Var}_R(I) = \mathbb{E}_R[I^2] - \mathbb{E}_R[I]^2$$

supplemented by $B$ seeded Monte Carlo permutations ($p_{\text{perm}} = \frac{1 + \#\{b : |I^{(b)} - \mathbb{E}_R[I]| \ge |I - \mathbb{E}_R[I]|\}}{B + 1}$). For **Anselin (1995) Local Moran's $I_i$** with $m_2 = \frac{1}{N}\sum_{k=1}^N z_k^2$ and $w_{i\cdot} = \sum_{j \neq i} w_{ij}$, $w_{i\cdot}^{(2)} = \sum_{j \neq i} w_{ij}^2$:

$$I_i = \frac{z_i}{m_2}\sum_{j \neq i} w_{ij} z_j, \qquad \mathbb{E}_C[I_i \mid z_i] = -\frac{w_{i\cdot}\, z_i^2}{(N - 1)m_2}, \qquad \operatorname{Var}_C(I_i \mid z_i) = \left(\frac{z_i}{m_2}\right)^2 \frac{\sigma_{-i}^2}{N - 2}\Big[(N - 1)w_{i\cdot}^{(2)} - w_{i\cdot}^2\Big]$$

where $\sigma_{-i}^2 = \frac{1}{N-1}\sum_{j \neq i} z_j^2 - \big(\frac{-z_i}{N-1}\big)^2$ is the exact conditional variance of the remaining $N - 1$ units (Sokal, Oden, & Thomson 1998). Because simultaneous testing across $N \approx 3{,}143$ U.S. counties at unadjusted $\alpha = 0.05$ fabricates $\sim 157$ false clusters under spatial randomness, Sonderance orders unit $p$-values $p_{(1)} \le \dots \le p_{(N)}$ and enforces **Benjamini & Hochberg (1995) step-up False Discovery Rate** $q$-values:

$$q_{(k)} = \min_{j \ge k}\!\left(1,\; \frac{N}{j}\,p_{(j)}\right)$$

assigning `HIGH_HIGH` ($z_i > 0, \sum_j w_{ij}z_j > 0$), `LOW_LOW`, `HIGH_LOW`, or `LOW_HIGH` if and only if $q_i < \alpha_{\text{FDR}}$ (and `NOT_SIGNIFICANT` otherwise).

### 6.3 Pycnophylactic Boundary Harmonization & Census Denominator Consistency Conditions

To eliminate denominator jumps across U.S. county splits, annexations, and boundary reassignments—materialized across **6 mass-conserving spatial crosswalks** in [`historical_county_and_treaty_crosswalks_1870_2024.yaml`](../../src/sonderance/ingestion/manifests/historical_county_and_treaty_crosswalks_1870_2024.yaml) (2022 Connecticut 8-county $\to$ 9-planning-region, 1885–1923 Wyoming Sweetwater splits, 1868 Fort Bridger treaties, 1889–1907 California splits, 1898–1914 New York consolidation/Bronx/Nassau, and 1940–2020 Sundown Towns / Broomfield CO 2001 FIPS)—extensive counts $P_{s, t}$ on source polygons $G_s$ map to reference vintage polygons $G_\tau$ in equal-area projection `EPSG:5070` via target-density / dasymetric weights (Schroeder 2007; Eckert et al. 2020; Ferrara, Testa, & Zhou 2024):

$$\widehat{P}_{\tau, t} = \sum_s w_{s \to \tau}^{\text{dasy}}\, P_{s, t}, \qquad w_{s \to \tau}^{\text{dasy}} = \frac{\int_{G_s \cap G_\tau} D_t(x)\,dx}{\int_{G_s} D_t(x)\,dx}, \qquad \sum_\tau w_{s \to \tau}^{\text{dasy}} = 1 \implies \sum_\tau \widehat{P}_{\tau, t} = \sum_s P_{s, t}$$

More generally, longitudinal subgroup rates $r_{it}^{(g)} = Y_{it}^{(g)} / P_{it}^{(G_{it}, \mathcal{T}_t)}(g)$ are comparable across $[t_0, t_1]$ **if and only if** both spatial boundary support $G_{it} \equiv G_i^*$ and federal racial enumeration taxonomy $\mathcal{T}_t \equiv \mathcal{T}^*$ ([`census_denominators.py`](../../src/sonderance/ingestion/adapters/census_denominators.py)) are harmonized across periods. `audit_denominator_consistency` ([`spatial_diagnostics.py`](../../src/sonderance/dynamics/spatial_diagnostics.py)) detects violations whenever: *(1)* mutually exclusive FIPS regimes coexist (`CT_2022_FIPS_REGIME_MIX` or county rename pairs `12025`/`12086`, `46113`/`46102`, `51515`/`51019`), *(2)* adjacent census observations exhibit unbridged jumps $|P_{i,t} - P_{i,t-1}| / P_{i,t-1} > 0.45$, or *(3)* panels span the 1930/1940 `"Mexican"` schedule reclassification or the 2000 OMB 1997 single-race vs. `"race alone or in combination"` break without bridged-race harmonization (`DenominatorMismatchError`).

---

## 7. Structural Break Detection & The 4-Gate Measurement Break Protocol

### 7.1 Exact $O(T)$ PELT with Exposure-Offset Poisson Deviance

Given count sequence $y_{1:T}$ and exposure denominators $E_{1:T}$, **Pruned Exact Linear Time (PELT; Killick, Fearnhead, & Eckley 2012)** (`ruptures>=1.1.9`) minimizes penalized segment cost across partitions $0 = \tau_0 < \tau_1 < \dots < \tau_m < \tau_{m+1} = T$:

$$F(T) = \min_{m,\, \boldsymbol{\tau}} \left\{ \sum_{j=0}^m \mathcal{C}_{\text{Pois}}\!\left(y_{(\tau_j + 1):\tau_{j+1}},\, E_{(\tau_j + 1):\tau_{j+1}}\right) + m \beta_{\text{pen}} \right\}, \qquad \mathcal{C}_{\text{Pois}}(y_{a:b}, E_{a:b}) = 2\!\left[S_Y - S_Y \log\!\left(\frac{S_Y}{S_E}\right)\right]$$

where $S_Y = \sum_{t=a}^b y_t$, $S_E = \sum_{t=a}^b E_t$ ($0 \log 0 \equiv 0$), and $\beta_{\text{pen}} = p \log T$. Because $\mathcal{C}_{\text{Pois}}$ satisfies exact subadditivity ($K = 0$), PELT prunes provably suboptimal candidates while guaranteeing the exact global dynamic-programming optimum in $O(T)$ expected time. (Supplemented by **Adams & MacKay 2007** conjugate Gamma-Poisson BOCPD for sequential monitoring and **Bai & Perron 1998, 2003** HAC-robust regression breaks.)

### 7.2 Mandatory 4-Gate Measurement Break Attribution Protocol

Every detected break $\hat{\tau}$ is quarantined from substantive historical interpretation until evaluated across four diagnostic gates:
1. **Gate 1 — Cataloged Administrative Discontinuity Alignment:** Checks $[\hat{\tau}-1, \hat{\tau}+1]$ against `StatisticalDataset.known_measurement_breaks_json` (e.g., 1991 Hate Crime Statistics Act onset; 2021 SRS-to-NIBRS cutover; 1931 public-domain newspaper copyright cliff; 2024 NCVS redesign).
2. **Gate 2 — Denominator / Coverage Ratio Invariance:** Tests whether $a_t$ jumps at $\hat{\tau}$ while $Y^{\text{obs}}_t / a_t$ remains continuous ($\implies$ `MEASUREMENT_COVERAGE_BREAK`).
3. **Gate 3 — Negative-Control Outcome Falsification (Lipsitch, Tchetgen Tchetgen, & Cohen 2010):** Tests whether causally unrelated series recorded by the *same* measurement apparatus (e.g., OCR-extracted marriage notices in the same newspaper batch) jump simultaneously at $\hat{\tau}$.
4. **Gate 4 — Cross-Modality Concordance:** Verifies whether independent modalities (administrative police, probability survey, community intake) move concordantly.

---

## 8. Self-Exciting Hawkes Contagion vs. Exogenous Overdispersion

To test whether temporal clustering reflects **endogenous copycat/retaliatory contagion** rather than **exogenous media/political shocks** (Reinhart & Greenhouse 2018), Sonderance estimates a covariate-adjusted exponential **Hawkes Process** (Hawkes 1971; Mohler et al. 2011) over exact event timestamps $0 < t_1 < \dots < t_N \le T$:

$$\lambda^*(t \mid \mathcal{H}_t) = \mu_0 + \mathbf{z}(t)^\top \boldsymbol{\eta} + \sum_{t_k < t} \alpha \beta \exp\!\big(-\beta(t - t_k)\big), \qquad 0 \le \alpha < 1,\; \beta > 0$$

where $\alpha \in [0, 1)$ is the subcritical branching ratio (expected direct offspring per incident; total cluster multiplier $(1 - \alpha)^{-1}$) and $\beta^{-1}$ is mean decay timescale. Using **Ozaki's (1979) exact $O(N)$ recursion** $R(k) = e^{-\beta(t_k - t_{k-1})}(1 + R(k-1))$ ($R(1) = 0$):

$$\ell(\mu_0, \boldsymbol{\eta}, \alpha, \beta) = \sum_{k=1}^N \log\!\big(\mu(t_k) + \alpha \beta R(k)\big) - \int_0^T \mu(s)\,ds - \alpha \sum_{k=1}^N \Big(1 - e^{-\beta(T - t_k)}\Big)$$

**Goodness-of-Fit & Failure Boundary:** By Meyer's (1971) Random Time-Change Theorem, rescaled compensators $\Lambda_k = \int_{t_{k-1}}^{t_k} \lambda^*(s \mid \mathcal{H}_s)\,ds$ must satisfy $\Lambda_k \stackrel{\text{iid}}{\sim} \operatorname{Exp}(1)$ (verified via Kolmogorov-Smirnov and Ljung-Box tests). Live execution on the **California DOJ 300-month anti-Asian hate-crime series (`2001`–`2025`, `1,642` events; `ca_doj_300month_hawkes_with_shock_falsification`)** demonstrates why falsification controls are mandatory: unadjusted branching ratio $\hat{\alpha} = 0.861$ drops to $\hat{\alpha} = 0.652$ ($\Delta\text{AIC} = +18.3$, `reporting_shock_confounding_detected = True`) once exogenous pandemic-era reporting and administrative shocks $\mathbf{z}(t)$ are modeled. Sonderance refuses to label administrative surges as behavioral contagion without surviving shock controls.

---

## 9. Quasi-Experimental Causal Inference & Prohibited Estimands

### 9.1 Staggered Difference-in-Differences (Callaway-Sant'Anna & HonestDiD)

Classic staggered Two-Way Fixed Effects ($Y_{it} = \alpha_i + \lambda_t + \beta^{\text{TWFE}} D_{it} + \varepsilon_{it}$) compares later-treated units against already-treated units, inducing **negative weights** under dynamic treatment effects that can reverse the sign of $\hat{\beta}^{\text{TWFE}}$ (Goodman-Bacon 2021; de Chaisemartin & D'Haultfœuille 2020). Sonderance prohibits bare staggered TWFE for Rung-4 causal claims and implements **Callaway & Sant'Anna (2021)** doubly-robust group-time treatment effects for cohort $G = g$ at time $t$ (against never-treated $C = 1$ or not-yet-treated controls, with propensity score $p_g(X)$ and outcome regression $m_{g, t}^{\text{nev}}(X) = \mathbb{E}[Y_t - Y_{g-1} \mid X, C=1]$):

$$\operatorname{ATT}_{\text{DR}}(g, t) = \mathbb{E}\!\left[\left(\frac{\mathbf{1}\{G = g\}}{\mathbb{E}[\mathbf{1}\{G = g\}]} - \frac{\frac{p_g(X)\,C}{1 - p_g(X)}}{\mathbb{E}\!\left[\frac{p_g(X)\,C}{1 - p_g(X)}\right]}\right)\!\Big(Y_t - Y_{g-1} - m_{g, t}^{\text{nev}}(X)\Big)\right]$$

Event-study parameters at relative exposure $e = t - g$ aggregate strictly with non-negative cohort shares: $\theta_{\text{es}}(e) = \sum_g \mathbf{1}\{g + e \le T\}\,\Pr(G = g \mid G + e \le T)\,\operatorname{ATT}_{\text{DR}}(g, g + e)$, propagating influence functions $\boldsymbol{\Psi}_{\text{es}}$ to compute both simultaneous multiplier-bootstrap `sup-t` confidence bands and the joint variance-covariance matrix $\widehat{\boldsymbol{\Sigma}}_{\text{es}} = \frac{1}{N^2}\boldsymbol{\Psi}_{\text{es}}^\top \boldsymbol{\Psi}_{\text{es}}$ passed directly into Rambachan & Roth (2023) `HonestDiD` (Section 10.2).

### 9.2 Synthetic Difference-in-Differences (`SDID`) & Regression Discontinuity (`RD`)

- **Synthetic DiD (Arkhangelsky, Athey, Hirshberg, Imbens, & Wager 2021, *AER*):** Materialized live over the real 51-state FBI CDE + Census + verified state reporting-statute longitudinal panel (`2010`–`2025`, `state_51_synthetic_did_reporting_statutes`) alongside Cinelli–Hazlett `RV_q`, VanderWeele–Ding $E$-values, and Rosenbaum $\Gamma^*$ bounds, `SDID` learns regularized simplex unit weights $\hat{\omega}_i \in \Delta^{N_{\text{co}}}$ (matching pre-trends up to additive level intercepts) and simplex time weights $\hat{\lambda}_t \in \Delta^{T_{\text{pre}}}$, solving:
  $$\left(\hat{\tau}^{\text{sdid}}, \hat{\mu}, \hat{\alpha}, \hat{\beta}\right) = \arg\min_{\tau, \mu, \alpha, \beta} \sum_{i=1}^N \sum_{t=1}^T \left(Y_{it} - \mu - \alpha_i - \beta_t - W_{it}\tau\right)^2 \hat{\omega}_i \hat{\lambda}_t$$
- **Regression Discontinuity (Calonico, Cattaneo, & Titiunik 2014):** For statutory cutoffs $X_i \ge c$ (e.g., 1965/1975 Voting Rights Act Section 5 coverage thresholds), Sonderance requires MSE-optimal local linear estimation with robust bias-corrected confidence intervals plus Cattaneo-Jansson-Ma (2020) density manipulation tests at $c$.
- **Prohibited Estimand Boundary (Holland 1986; Sen & Wasow 2016):** Constitutive social categories (`race`, `ethnicity`, `indigeneity`, `religion`) are rejected at compile time as root causal intervention nodes (`ERR_PROHIBITED_ESSENTIALIST_ESTIMAND`); valid Rung-4 DAGs must specify manipulable institutional policies, structural exposures, or audit-design perception signals.

---

## 10. Mandatory Formal Sensitivity Analysis to Parallel-Trends & Unmeasured Confounding

Every Rung-4 observational causal `AnalyticalRun` (`sensitivity_json` in `models.py`) emits formal quantitative breakdown bounds across four complementary frameworks:

### 10.1 Cinelli & Hazlett (2020), VanderWeele-Ding $E$-Values & Rosenbaum $\Gamma$

1. **Cinelli & Hazlett (2020, *JRSS-B*) Omitted-Variable Bias & Robustness Values:** Given treatment $t$-statistic $t_{\hat{\tau}}$, residual degrees of freedom $\text{df}$, partial Cohen's $f_{Y \sim D \mid \mathbf{X}} = |t_{\hat{\tau}}| / \sqrt{\text{df}}$, and $f_q = q \cdot f_{Y \sim D \mid \mathbf{X}}$ ($q \in (0, 1]$), an unobserved confounder $Z$ with partial $R^2$ values $(R^2_{Y \sim Z \mid D, \mathbf{X}},\, R^2_{D \sim Z \mid \mathbf{X}})$ induces bias:
   $$|\widehat{\text{bias}}| = \widehat{\operatorname{SE}}(\hat{\tau}_{\text{obs}})\sqrt{\frac{R^2_{Y \sim Z \mid D, \mathbf{X}}\, R^2_{D \sim Z \mid \mathbf{X}}}{1 - R^2_{D \sim Z \mid \mathbf{X}}}\,\text{df}}$$
   The minimum equal partial $R^2$ required to reduce the point estimate by fraction $q$ ($\operatorname{RV}_q$) and to reduce statistical significance below level $\alpha$ ($\operatorname{RV}_{q, \alpha}$, with $f_{\text{crit}, \alpha} = |t_{1-\alpha/2, \text{df}-1}| / \sqrt{\text{df}-1}$ and $f_{q, \alpha} = \max(0, f_q - f_{\text{crit}, \alpha})$) are:
   $$\operatorname{RV}_q = \frac{1}{2}\!\left(\sqrt{f_q^4 + 4f_q^2} - f_q^2\right), \qquad \operatorname{RV}_{q, \alpha} = \frac{1}{2}\!\left(\sqrt{f_{q, \alpha}^4 + 4f_{q, \alpha}^2} - f_{q, \alpha}^2\right)$$
2. **VanderWeele & Ding (2017) Multiplicative $E$-Value:** For incidence rate ratio or risk ratio $\operatorname{RR}$ (setting $\operatorname{RR}^* = \operatorname{RR}$ if $\operatorname{RR} \ge 1$, else $1/\operatorname{RR}$):
   $$E\text{-value} = \operatorname{RR}^* + \sqrt{\operatorname{RR}^*(\operatorname{RR}^* - 1)}$$
3. **Rosenbaum (2002) Matched-Pair Odds Bounds ($\Gamma$):** Bounds within-pair treatment assignment odds ratios by $\frac{1}{\Gamma} \le \frac{\pi_{i1}(1-\pi_{i2})}{\pi_{i2}(1-\pi_{i1})} \le \Gamma$ ($\Gamma \ge 1$), reporting the exact breakdown $\Gamma^*$ at which the upper bound Wilcoxon signed-rank $p$-value $p_{\text{upper}}(\Gamma^*) > \alpha$.

### 10.2 Rambachan & Roth (2023) `HonestDiD` Parallel-Trends Partial-Identification Bounds

Implemented in [`src/sonderance/dynamics/honest_did.py`](../../src/sonderance/dynamics/honest_did.py), let $\hat{\boldsymbol{\beta}} = (\hat{\boldsymbol{\beta}}_{\text{pre}}^\top,\, \hat{\boldsymbol{\beta}}_{\text{post}}^\top)^\top \in \mathbb{R}^{T_{\text{pre}} + T_{\text{post}}}$ denote event-study coefficients normalized to reference period $t = 0$ ($\delta_0 = 0$) with asymptotic distribution $\hat{\boldsymbol{\beta}} \sim \mathcal{N}\!\left(\boldsymbol{\delta} + \begin{pmatrix}\mathbf{0} \\ \boldsymbol{\tau}_{\text{post}}\end{pmatrix},\, \boldsymbol{\Sigma}\right)$ and target parameter $\theta = \mathbf{l}^\top \boldsymbol{\tau}_{\text{post}}$. Rather than conditioning on a brittle pre-trend $F$-test (which suffers severe low-power pre-test distortion), Sonderance bounds $\theta$ under two polyhedral parallel-trends violation sets:

1. **Relative Magnitudes Restriction ($\Delta^{\text{RM}}(\bar{M})$, $\bar{M} \ge 0$):** Bounds post-treatment counterfactual trend changes by a multiple $\bar{M}$ of the maximum observed pre-treatment period-to-period violation:
   $$\Delta^{\text{RM}}(\bar{M}) = \left\{\boldsymbol{\delta} \in \mathbb{R}^{T_{\text{pre}} + T_{\text{post}}} : |\delta_{t+1} - \delta_t| \le \bar{M} \max_{s \in \{-T_{\text{pre}}, \dots, -1\}} |\delta_{s+1} - \delta_s|,\;\; \forall t \ge 0\right\}$$
   Defining the post-period unit-slope worst-case bias multiplier $\kappa(\mathbf{l}) = \max_{\|\mathbf{D}_{\text{post}}\boldsymbol{\delta}_{\text{post}}\|_\infty \le 1} \mathbf{l}^\top \boldsymbol{\delta}_{\text{post}} = \sum_{t=1}^{T_{\text{post}}}\big|\sum_{k=t}^{T_{\text{post}}} l_k\big|$ (verified via SciPy HiGHS LP), the plug-in identified set is $\big[\mathbf{l}^\top \hat{\boldsymbol{\beta}}_{\text{post}} \pm \bar{M}\,\kappa(\mathbf{l})\,\|\mathbf{D}_{\text{pre}}\hat{\boldsymbol{\beta}}_{\text{pre}}\|_\infty\big]$, and the $(1-\alpha)$ robust confidence interval takes the union over signed pre-period difference rows $\xi\,\mathbf{g}_j^\top \hat{\boldsymbol{\beta}}_{\text{pre}}$ ($\xi \in \{-1, +1\}$) accounting for full pre-post covariance $\boldsymbol{\Sigma}$.

2. **Smoothness / Bounded Second-Differences Restriction ($\Delta^{\text{SD}}(M)$, $M \ge 0$):** Bounds how much the counterfactual trend slope can change per period across the treatment boundary ($\|\mathbf{A}_{\text{SD}}\boldsymbol{\delta}\|_\infty \le M$):
   $$\Delta^{\text{SD}}(M) = \left\{\boldsymbol{\delta} : \big|(\delta_{t+1} - \delta_t) - (\delta_t - \delta_{t-1})\big| \le M,\;\; \forall t \in \{-T_{\text{pre}} + 1, \dots, T_{\text{post}} - 1\}\right\}$$
   Under exact linearity ($M = 0$), Sonderance solves the KKT system for Gauss-Markov minimum-variance linear-trend weights $\mathbf{w}_{\text{GM}} = \arg\min_{\mathbf{t}_{\text{pre}}^\top \mathbf{w} = \mathbf{t}_{\text{post}}^\top \mathbf{l}} \mathbf{v}(\mathbf{w})^\top \boldsymbol{\Sigma}\,\mathbf{v}(\mathbf{w})$ where $\mathbf{v}(\mathbf{w}) = (-\mathbf{w}^\top, \mathbf{l}^\top)^\top$. For $M > 0$, worst-case bias $\bar{b}(M) = M \sup_{\|\mathbf{A}_{\text{SD}}\boldsymbol{\delta}\|_\infty \le 1} \mathbf{v}(\mathbf{w}_{\text{GM}})^\top \boldsymbol{\delta}$ is solved via HiGHS LP, and fixed-length bias-aware $(1-\alpha)$ confidence intervals $\hat{\theta}_{\text{GM}} \pm \operatorname{SE}(\hat{\theta}_{\text{GM}})\cdot \operatorname{cv}_{1-\alpha}\!\big(\bar{b}(M) / \operatorname{SE}(\hat{\theta}_{\text{GM}})\big)$ use the **Armstrong & Kolesár (2018) folded-normal quantile** $\operatorname{cv}_{1-\alpha}(r)$ solving $\Phi(c - r) + \Phi(c + r) - 1 = 1 - \alpha$ (alongside Imbens & Manski 2004 $c_{\text{IM}}$).

3. **Parallel-Trends Breakdown Threshold ($\bar{M}^*$):** Solves monotonically via Brent's root-finding algorithm for:
   $$\bar{M}^* = \inf\big\{M \ge 0 : 0 \in \mathcal{CS}_{1-\alpha}(M)\big\}$$
   quantifying the exact magnitude of post-treatment trend deviation required to overturn a causal conclusion.

---

## 11. Abstention-First Rolling-Origin Forecasting & Proper Scoring Rules

### 11.1 The 5-Stage `ForecastEligibilityGate`

Every predictive request (`ForecastRegistration` in `models.py`) must pass five sequential deterministic gates before emitting probabilistic forecasts:
1. **Gate 1 (Ascertainment Identifiability):** Rejects raw single-source counts lacking survey/MSE/coverage anchoring or exhibiting an unresolved $>10\%$ `MEASUREMENT_COVERAGE_BREAK` within the last $2s$ cycles.
2. **Gate 2 (Ethical Performativity & Harm Screen; Lum & Isaac 2016):** Hard-blocks individual prediction, single-incident location/date prediction, and sub-municipal neighborhood risk forecasts that risk stigmatization, redlining, or punitive enforcement feedback loops.
3. **Gate 3 (Regime Stability & Sample Adequacy):** Requires $T \ge 24$ contiguous periods ($\ge 3$ seasonal cycles), $\le 80\%$ zero-count sparsity, and subcritical dynamics ($\hat{\alpha} < 0.95$, $|\hat{\phi}| < 1$).
4. **Gate 4 (Rolling-Origin Backtest Calibration):** Using strictly expanding-window rolling-origin cross-validation (train on $\mathcal{D}_{1:t}$, score $\widehat{F}_{t+h \mid t}$ on $y_{t+h}$; random $k$-fold CV is forbidden), the candidate model must beat *both* Random-Walk-with-Drift and Seasonal-Naive baselines on out-of-sample CRPS and achieve nominal 80%/95% empirical coverage within tolerance.
5. **Gate 5 (Point vs. Partial Identification):** When Gates 2–3 pass on partially identified ascertainment regimes, emits **Manski Partial-Identification Bounds** (`manski_bounds_fallback_json`) rather than parametric Gaussian fan charts.

### 11.2 Strictly Proper Scoring Rules & Discrete Count PIT Calibration

Full predictive distributions $F$ against realized outcomes $y$ are scored via strictly proper rules (Gneiting & Raftery 2007) and rendered via **Kay, Kola, Hullman, & Munson (2016)** discrete frequency quantile dotplots:

- **Continuous Ranked Probability Score (CRPS) & Discrete RPS:**
  $$\operatorname{CRPS}(F, y) = \int_{-\infty}^{\infty} \big(F(x) - \mathbf{1}\{y \le x\}\big)^2\,dx = \mathbb{E}_F|X - y| - \frac{1}{2}\mathbb{E}_F|X - X'|$$
- **Logarithmic Score:** $\operatorname{LogS}(p, y) = -\log p(y)$.
- **Winkler $(1 - \alpha)$ Interval Score:** For central interval $[l_\alpha, u_\alpha] = [F^{-1}(\alpha/2), F^{-1}(1 - \alpha/2)]$:
  $$S^{\text{int}}_\alpha(l_\alpha, u_\alpha; y) = (u_\alpha - l_\alpha) + \frac{2}{\alpha}(l_\alpha - y)\mathbf{1}\{y < l_\alpha\} + \frac{2}{\alpha}(y - u_\alpha)\mathbf{1}\{y > u_\alpha\}$$
- **Randomized Distributional PIT for Discrete Counts (Czado, Gneiting, & Held 2009):** Corrects step-function discreteness via $u_t = F(y_t - 1) + v_t\big(F(y_t) - F(y_t - 1)\big)$ ($v_t \sim \operatorname{Uniform}(0, 1)$), testing $u_t \sim \operatorname{Uniform}(0, 1)$.

### 11.3 The 5-Rung Epistemic Ladder Boundary

Every `AnalyticalRun` is typed by `AnalyticalEpistemicRung` (`epistemic.py`):
- `RUNG_1_DESCRIPTIVE_OBSERVED`: $P(Y^{\text{obs}}, X)$ with coverage $a_{it}$, Clayton-Kaldor EB intervals, and Moran's $I$ / BH-FDR LISA diagnostics.
- `RUNG_2_CONDITIONAL_ASSOCIATION`: $\mathbb{E}[Y^{\text{obs}} \mid X]$ (causal verbs prohibited).
- `RUNG_3_PREDICTIVE_NOWCAST_FORECAST`: Pre-registered $P(Y_{t+h} \mid \mathcal{F}_t)$ passing `ForecastEligibilityGate`.
- `RUNG_4_IDENTIFIED_OR_BOUNDED_CAUSAL`: Quasi-experimental or Manski-bounded $P(Y(d))$ with mandatory `HonestDiD` / Cinelli-Hazlett / $E$-value sensitivity JSON.
- `RUNG_5_GENERATIVE_SCENARIO_EXPLORATION`: Seeded mathematical ABMs (Epstein 2006) testing *generative sufficiency* across Sobol parameter sweeps—strictly quarantined from Rung-3 forecasts and forbidding LLM racial persona simulations.

---

## 12. References

- Adams, R. P., & MacKay, D. J. C. (2007). Bayesian online changepoint detection. `arXiv:0710.3742`.
- Allen, J. F. (1983). Maintaining knowledge about temporal intervals. *Communications of the ACM*, 26(11), 832–843.
- Anselin, L. (1995). Local indicators of spatial association—LISA. *Geographical Analysis*, 27(2), 93–115.
- Arkhangelsky, D., Athey, S., Hirshberg, D. A., Imbens, G. W., & Wager, S. (2021). Synthetic difference-in-differences. *American Economic Review*, 111(12), 4088–4118.
- Armstrong, T. B., & Kolesár, M. (2018). Optimal inference in a class of regression models. *Econometrica*, 86(2), 655–683.
- Bai, J., & Perron, P. (1998). Estimating and testing linear models with multiple structural changes. *Econometrica*, 66(1), 47–78.
- Benjamini, Y., & Hochberg, Y. (1995). Controlling the false discovery rate: A practical and powerful approach to multiple testing. *JRSS Series B*, 57(1), 289–300.
- Callaway, B., & Sant'Anna, P. H. C. (2021). Difference-in-differences with multiple time periods. *Journal of Econometrics*, 225(2), 200–230.
- Calonico, S., Cattaneo, M. D., & Titiunik, R. (2014). Robust nonparametric confidence intervals for regression-discontinuity designs. *Econometrica*, 82(6), 2295–2326.
- Cinelli, C., & Hazlett, C. (2020). Making sense of sensitivity: Extending omitted variable bias. *JRSS Series B*, 82(1), 39–67.
- Clayton, D., & Kaldor, J. (1987). Empirical Bayes estimates of age-standardized relative risks for use in disease mapping. *Biometrics*, 43(3), 671–681.
- Cliff, A. D., & Ord, J. K. (1981). *Spatial Processes: Models & Applications*. Pion.
- Czado, C., Gneiting, T., & Held, L. (2009). Predictive model assessment for count data. *Biometrics*, 65(4), 1254–1261.
- Duncan, O. D., & Davis, B. (1953). An alternative to ecological correlation. *American Sociological Review*, 18(6), 665–666.
- Eckert, F., Gvirtz, A., Liang, J., & Peters, M. (2020). A method to construct geographical crosswalks with an application to US counties since 1790. *NBER Working Paper 26770*.
- Epstein, J. M. (2006). *Generative Social Science: Studies in Agent-Based Computational Modeling*. Princeton University Press.
- Ferrara, A., Testa, P. A., & Zhou, L. (2024). New area- and population-based geographic crosswalks for U.S. counties and congressional districts, 1790–2020. *NBER Working Paper 32206*.
- Fienberg, S. E., & Rinaldo, A. (2012). Maximum likelihood estimation in log-linear models. *Annals of Statistics*, 40(2), 996–1023.
- Gneiting, T., & Raftery, A. E. (2007). Strictly proper scoring rules, prediction, and estimation. *JASA*, 102(477), 359–378.
- Goodman-Bacon, A. (2021). Difference-in-differences with variation in treatment timing. *Journal of Econometrics*, 225(2), 254–277.
- Hawkes, A. G. (1971). Spectra of some self-exciting and mutually exciting point processes. *Biometrika*, 58(1), 83–90.
- Imbens, G. W., & Manski, C. F. (2004). Confidence intervals for partially identified parameters. *Econometrica*, 72(6), 1845–1857.
- Kay, M., Kola, T., Hullman, J. R., & Munson, S. A. (2016). When (ish) is my bus? User-centered visualizations of uncertainty in everyday, mobile predictive systems. *ACM CHI*, 5092–5103.
- Killick, R., Fearnhead, P., & Eckley, I. A. (2012). Optimal detection of changepoints with a linear computational cost. *JASA*, 107(500), 1590–1598.
- Knox, D., Lowe, W., & Mummolo, J. (2020). Administrative records mask racially biased policing. *American Political Science Review*, 114(3), 619–637.
- Lipsitch, M., Tchetgen Tchetgen, E., & Cohen, T. (2010). Negative controls: A tool for detecting confounding and bias in observational studies. *Epidemiology*, 21(3), 383–388.
- Lum, K., & Isaac, W. (2016). To predict and serve? *Significance*, 13(5), 14–19.
- Lum, K., Price, M. E., & Banks, D. (2013). Applications of multiple systems estimation in human rights research. *The American Statistician*, 67(4), 191–200.
- Manrique-Vallier, D. (2016). Bayesian population size estimation using Dirichlet process mixtures. *Biometrics*, 72(4), 1246–1254.
- Manski, C. F. (1990). Nonparametric bounds on treatment effects. *American Economic Review*, 80(2), 319–323.
- Manski, C. F. (2003). *Partial Identification of Probability Distributions*. Springer.
- Manski, C. F., & Pepper, J. V. (2000). Monotone instrumental variables: With an application to the returns to schooling. *Econometrica*, 68(4), 997–1010.
- Mohler, G. O., Short, M. B., Brantingham, P. J., Schoenberg, F. P., & Tita, G. E. (2011). Self-exciting point process modeling of crime. *JASA*, 106(493), 100–108.
- Ozaki, T. (1979). Maximum likelihood estimation of Hawkes' self-exciting point processes. *Annals of the Institute of Statistical Mathematics*, 31(1), 145–155.
- Rambachan, A., & Roth, J. (2023). A more credible approach to parallel trends. *Review of Economic Studies*, 90(5), 2555–2591.
- Riebler, A., Sørbye, S. H., Simpson, D., & Rue, H. (2016). An intuitive Bayesian spatial model for disease mapping that accounts for scaling. *Statistical Methods in Medical Research*, 25(4), 1145–1165.
- Robinson, W. S. (1950). Ecological correlations and the behavior of individuals. *American Sociological Review*, 15(3), 351–357.
- Rosenbaum, P. R. (2002). *Observational Studies* (2nd ed.). Springer.
- Schroeder, J. P. (2007). Target-density weighting interpolation and uncertainty evaluation for temporal analysis of census data. *Geographical Analysis*, 39(3), 311–335.
- Sen, M., & Wasow, O. (2016). Race as a "bundle of sticks": Designs that estimate effects of seemingly immutable characteristics. *Annual Review of Political Science*, 19, 499–522.
- Sokal, R. R., Oden, N. L., & Thomson, B. A. (1998). Local spatial autocorrelation in a biological model. *Geographical Analysis*, 30(4), 331–354.
- Stoner, O., Economou, T., & Drummond Marques da Silva, G. (2019). A hierarchical framework for correcting under-reporting in count data. *JASA*, 114(528), 1481–1492.
- Sun, L., & Abraham, S. (2021). Estimating dynamic treatment effects in event studies with heterogeneous treatment effects. *Journal of Econometrics*, 225(2), 175–199.
- VanderWeele, T. J., & Ding, P. (2017). Sensitivity analysis in observational research: Introducing the E-value. *Annals of Internal Medicine*, 167(4), 268–274.
