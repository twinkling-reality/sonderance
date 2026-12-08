"""Measurement Science, HRDAG Multiple Systems Estimation (MSE), Charles Manski Nonparametric
Partial-Identification Bounds, and Duncan-Davis (1953) Ecological Bounds.
"""

from __future__ import annotations

import math
import warnings
from collections.abc import Mapping, Sequence
from typing import Any, Literal

import numpy as np
import statsmodels.api as sm
from numpy.typing import NDArray
from pydantic import BaseModel, ConfigDict
from scipy import stats
from statsmodels.tools.sm_exceptions import PerfectSeparationWarning


class MSEUnidentifiableSparsityError(ValueError):
    """Raised when capture-recapture overlap cells are zero or create contingency-polytope
    boundary separation causing Poisson log-linear MLE divergence (Fienberg & Rinaldo 2012;
    Lum, Price, & Banks 2013).
    """


class FrozenMeasurementModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


# ---------------------------------------------------------------------------
# 1. HRDAG Multiple Systems Estimation (Chapman K=2 & Poisson Log-Linear K=3)
# ---------------------------------------------------------------------------


class MSEResult(FrozenMeasurementModel):
    """Structured result of Multiple Systems Estimation for undocumented dark-figure prevalence."""

    num_lists: Literal[2, 3]
    estimator_name: str
    selected_model: str
    selection_criterion: Literal["aicc", "bic", "fixed"]
    n_observed: float
    dark_figure_estimate: float
    total_prevalence_estimate: float
    std_error: float
    ci_lower: float
    ci_upper: float
    confidence_level: float
    completeness_estimate: float
    interaction_terms: dict[str, float]
    candidate_models_summary: tuple[dict[str, float | int | str], ...]
    warnings: tuple[str, ...]


_K3_HISTORIES: tuple[tuple[int, int, int], ...] = (
    (1, 0, 0),
    (0, 1, 0),
    (0, 0, 1),
    (1, 1, 0),
    (1, 0, 1),
    (0, 1, 1),
    (1, 1, 1),
)

_K3_CANDIDATE_MODELS: tuple[tuple[str, tuple[tuple[int, int], ...]], ...] = (
    ("independent", ()),
    ("interaction_12", ((0, 1),)),
    ("interaction_13", ((0, 2),)),
    ("interaction_23", ((1, 2),)),
    ("interactions_12_13", ((0, 1), (0, 2))),
    ("interactions_12_23", ((0, 1), (1, 2))),
    ("interactions_13_23", ((0, 2), (1, 2))),
    ("all_pairwise", ((0, 1), (0, 2), (1, 2))),
)


type CaptureCountsMap = (
    Mapping[str, int | float]
    | Mapping[tuple[int, int], int | float]
    | Mapping[tuple[int, int, int], int | float]
    | Mapping[tuple[int, ...], int | float]
)


def _normalize_capture_table(
    capture_counts: CaptureCountsMap | None,
    incident_matrix: Sequence[Sequence[int]] | NDArray[Any] | None,
) -> tuple[int, dict[tuple[int, ...], float]]:
    if (capture_counts is None) == (incident_matrix is None):
        raise ValueError("Provide exactly one of `capture_counts` or `incident_matrix`.")

    if incident_matrix is not None:
        mat = np.asarray(incident_matrix, dtype=int)
        if mat.ndim != 2 or mat.shape[1] not in (2, 3):
            raise ValueError("incident_matrix must have shape (N_obs, K) with K in {2, 3}.")
        if not np.all((mat == 0) | (mat == 1)):
            raise ValueError("incident_matrix entries must be binary indicators in {0, 1}.")
        k = int(mat.shape[1])
        counts: dict[tuple[int, ...], float] = {}
        for row in mat:
            key = tuple(int(v) for v in row)
            if any(key):
                counts[key] = counts.get(key, 0.0) + 1.0
        return k, counts

    assert capture_counts is not None
    parsed: dict[tuple[int, ...], float] = {}
    inferred_k: int | None = None
    for raw_key, raw_val in capture_counts.items():
        if isinstance(raw_key, str):
            stripped = raw_key.strip()
            key_tuple = tuple(int(ch) for ch in stripped)
        else:
            key_tuple = tuple(int(v) for v in raw_key)

        if any(v not in (0, 1) for v in key_tuple):
            raise ValueError(f"Capture history key must consist of 0/1 indicators: {raw_key!r}")
        if inferred_k is None:
            inferred_k = len(key_tuple)
        elif len(key_tuple) != inferred_k:
            raise ValueError("Inconsistent capture history lengths in capture_counts.")

        val = float(raw_val)
        if not math.isfinite(val) or val < 0.0:
            raise ValueError(f"Capture cell count for {raw_key!r} must be >= 0 and finite.")
        if any(key_tuple):
            parsed[key_tuple] = parsed.get(key_tuple, 0.0) + val

    if inferred_k not in (2, 3):
        raise ValueError(f"estimate_mse_dark_figure supports K=2 or K=3 lists; got K={inferred_k}.")
    return inferred_k, parsed


def _estimate_chapman_two_list(
    counts: dict[tuple[int, ...], float],
    *,
    confidence_level: float,
    suspected_referral_dependence: bool,
) -> MSEResult:
    n10 = counts.get((1, 0), 0.0)
    n01 = counts.get((0, 1), 0.0)
    n11 = counts.get((1, 1), 0.0)

    n1_plus = n10 + n11
    n_plus_1 = n01 + n11
    n_obs = n10 + n01 + n11

    if n1_plus <= 0.0 or n_plus_1 <= 0.0:
        raise MSEUnidentifiableSparsityError(
            "Two-list MSE is unidentifiable when either list has zero captured records."
        )
    if n11 <= 0.0:
        raise MSEUnidentifiableSparsityError(
            "Two-list MSE is unidentifiable due to zero list overlap (n_11 == 0)."
        )

    n_hat = ((n1_plus + 1.0) * (n_plus_1 + 1.0)) / (n11 + 1.0) - 1.0
    n00_hat = max(0.0, n_hat - n_obs)
    var_hat = (
        (n1_plus + 1.0) * (n_plus_1 + 1.0) * n10 * n01 / (((n11 + 1.0) ** 2) * (n11 + 2.0))
    )
    se_hat = math.sqrt(max(0.0, var_hat))

    z_crit = float(stats.norm.ppf(1.0 - (1.0 - confidence_level) / 2.0))
    if n00_hat > 0.0 and var_hat > 0.0:
        # Chao (1987) log-transformed CI ensuring lower bound >= n_observed
        c_factor = math.exp(z_crit * math.sqrt(math.log(1.0 + var_hat / (n00_hat**2))))
        ci_low = n_obs + n00_hat / c_factor
        ci_high = n_obs + n00_hat * c_factor
    else:
        ci_low = n_obs
        ci_high = n_obs + z_crit * se_hat

    warnings_list = [
        "TWO_LIST_INDEPENDENCE_ASSUMPTION: K=2 capture-recapture cannot estimate list interaction "
        "lambda_12; positive referral/wire dependence biases N_hat downward, while list repulsion "
        "biases N_hat upward (Lum, Price, & Banks 2013)."
    ]
    if suspected_referral_dependence:
        warnings_list.append(
            "SUSPECTED_REFERRAL_DEPENDENCE: Caller flagged potential source/wire referral overlap; "
            "treat two-list Chapman estimate strictly as a lower/biased benchmark."
        )

    return MSEResult(
        num_lists=2,
        estimator_name="chapman_1951_two_list",
        selected_model="chapman_independent",
        selection_criterion="fixed",
        n_observed=n_obs,
        dark_figure_estimate=n00_hat,
        total_prevalence_estimate=n_hat,
        std_error=se_hat,
        ci_lower=ci_low,
        ci_upper=ci_high,
        confidence_level=confidence_level,
        completeness_estimate=n_obs / n_hat if n_hat > 0.0 else 1.0,
        interaction_terms={},
        candidate_models_summary=(
            {
                "model": "chapman_independent",
                "k_params": 3,
                "n_hat": n_hat,
                "n0_hat": n00_hat,
            },
        ),
        warnings=tuple(warnings_list),
    )


def _build_k3_design_matrix(
    interactions: tuple[tuple[int, int], ...],
) -> NDArray[np.float64]:
    rows: list[list[float]] = []
    for w1, w2, w3 in _K3_HISTORIES:
        w = (w1, w2, w3)
        feat = [1.0, float(w1), float(w2), float(w3)]
        for i, j in interactions:
            feat.append(float(w[i] * w[j]))
        rows.append(feat)
    return np.asarray(rows, dtype=np.float64)


def _estimate_k3_loglinear_glm(
    counts: dict[tuple[int, ...], float],
    *,
    selection_criterion: Literal["aicc", "bic"],
    confidence_level: float,
    fixed_model: str | None,
    suspected_referral_dependence: bool,
) -> MSEResult:
    y = np.asarray([counts.get(h, 0.0) for h in _K3_HISTORIES], dtype=np.float64)
    n_obs = float(np.sum(y))

    # Marginal list totals & pairwise overlaps
    m1 = y[0] + y[3] + y[4] + y[6]
    m2 = y[1] + y[3] + y[5] + y[6]
    m3 = y[2] + y[4] + y[5] + y[6]
    if m1 <= 0.0 or m2 <= 0.0 or m3 <= 0.0:
        raise MSEUnidentifiableSparsityError(
            "Three-list MSE is unidentifiable: at least one list has zero observed captures."
        )

    o12 = y[3] + y[6]  # n_110 + n_111
    o13 = y[4] + y[6]  # n_101 + n_111
    o23 = y[5] + y[6]  # n_011 + n_111
    if o12 <= 0.0 or o13 <= 0.0 or o23 <= 0.0:
        raise MSEUnidentifiableSparsityError(
            f"Three-list MSE unidentifiable due to zero pairwise list overlap "
            f"(O_12={o12}, O_13={o13}, O_23={o23}); contingency polytope MLE diverges."
        )

    candidates = (
        [(name, inter) for name, inter in _K3_CANDIDATE_MODELS if name == fixed_model]
        if fixed_model is not None
        else list(_K3_CANDIDATE_MODELS)
    )
    if not candidates:
        raise ValueError(f"Unknown K=3 MSE model name: {fixed_model!r}")

    warnings_list: list[str] = []
    fitted_records: list[dict[str, Any]] = []

    for model_name, interactions in candidates:
        # Saturated 7-parameter all_pairwise model requires strictly positive 7-cell interior
        if model_name == "all_pairwise" and np.any(y <= 0.0):
            if fixed_model == "all_pairwise":
                raise MSEUnidentifiableSparsityError(
                    "Saturated pairwise K=3 MSE model ('all_pairwise') diverges when any "
                    "capture-history cell count is zero."
                )
            warnings_list.append(
                "ZERO_CELL_BOUNDARY_EXCLUSION: Excluded 'all_pairwise' model due to zero count "
                "in at least one 3-list capture cell (Fienberg & Rinaldo 2012)."
            )
            continue

        x_mat = _build_k3_design_matrix(interactions)
        k_params = int(x_mat.shape[1])
        if n_obs <= k_params + 1:
            if fixed_model is not None:
                raise MSEUnidentifiableSparsityError(
                    f"Insufficient observed sample size (n_obs={n_obs}) for k={k_params} parameters."
                )
            continue

        if k_params == len(y):
            # Exact saturated 7x7 Poisson log-linear MLE (avoids statsmodels df_resid=0 warning)
            params = np.linalg.solve(x_mat, np.log(y))
            cov = np.linalg.inv((x_mat.T * y) @ x_mat)
            converged = True
            llf = float(sm.families.Poisson().loglike(y, y))
        else:
            try:
                glm = sm.GLM(y, x_mat, family=sm.families.Poisson())
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", PerfectSeparationWarning)
                    res = glm.fit(maxiter=250, tol=1e-12)
            except Exception as exc:
                if fixed_model is not None:
                    raise MSEUnidentifiableSparsityError(
                        f"Poisson log-linear GLM failed to converge for {model_name!r}: {exc}"
                    ) from exc
                continue
            params = np.asarray(res.params, dtype=np.float64)
            cov = np.asarray(res.cov_params(), dtype=np.float64)
            converged = bool(res.converged)
            llf = float(res.llf)

        if (
            not converged
            or not np.all(np.isfinite(params))
            or not np.all(np.isfinite(cov))
            or float(np.max(np.abs(params))) > 14.0
            or float(cov[0, 0]) < 0.0
            or float(cov[0, 0]) > 100.0
        ):
            if fixed_model is not None:
                raise MSEUnidentifiableSparsityError(
                    f"Poisson log-linear MLE diverged on boundary for {model_name!r}."
                )
            warnings_list.append(
                f"MLE_BOUNDARY_DIVERGENCE: Candidate model {model_name!r} exhibited boundary "
                f"instability and was excluded."
            )
            continue
        aicc = -2.0 * llf + 2.0 * k_params + (2.0 * k_params * (k_params + 1.0)) / max(
            1.0, n_obs - k_params - 1.0
        )
        bic = -2.0 * llf + k_params * math.log(max(n_obs, 2.0))
        lambda_0 = float(params[0])
        n000_hat = math.exp(lambda_0)

        if not math.isfinite(n000_hat) or n000_hat > 1e5 * n_obs:
            if fixed_model is not None:
                raise MSEUnidentifiableSparsityError(
                    f"Unbounded dark-figure explosion in {model_name!r} (n000_hat={n000_hat})."
                )
            continue

        inter_dict: dict[str, float] = {}
        inter_z: dict[str, float] = {}
        for idx, (i, j) in enumerate(interactions):
            col_idx = 4 + idx
            key = f"lambda_{i + 1}{j + 1}"
            val = float(params[col_idx])
            se_ij = math.sqrt(max(float(cov[col_idx, col_idx]), 1e-18))
            inter_dict[key] = val
            inter_z[key] = val / se_ij

        fitted_records.append(
            {
                "model": model_name,
                "k_params": k_params,
                "llf": llf,
                "aicc": aicc,
                "bic": bic,
                "lambda_0": lambda_0,
                "var_lambda_0": float(cov[0, 0]),
                "n000_hat": n000_hat,
                "n_hat": n_obs + n000_hat,
                "interactions": inter_dict,
                "interaction_z": inter_z,
            }
        )

    if not fitted_records:
        raise MSEUnidentifiableSparsityError(
            "All candidate K=3 Poisson log-linear capture-recapture models failed identifiability "
            "or diverged due to cell sparsity."
        )

    sort_key = "aicc" if selection_criterion == "aicc" else "bic"
    fitted_records.sort(key=lambda r: (float(r[sort_key]), int(r["k_params"])))
    best = fitted_records[0]

    n000_hat = float(best["n000_hat"])
    n_hat = float(best["n_hat"])
    var_lam0 = float(best["var_lambda_0"])

    # Cormack (1992) superpopulation variance: Var(N_hat - N) = n000^2 * Var(lambda_0) + n000
    var_n = (n000_hat**2) * var_lam0 + n000_hat
    se_n = math.sqrt(max(0.0, var_n))

    z_crit = float(stats.norm.ppf(1.0 - (1.0 - confidence_level) / 2.0))
    sigma_log_n0 = math.sqrt(var_lam0 + (1.0 / max(n000_hat, 1e-9)))
    ci_low = n_obs + n000_hat * math.exp(-z_crit * sigma_log_n0)
    ci_high = n_obs + n000_hat * math.exp(z_crit * sigma_log_n0)

    best_interactions: dict[str, float] = dict(best["interactions"])
    best_z: dict[str, float] = dict(best["interaction_z"])
    for key, val in best_interactions.items():
        if abs(val) >= 0.15 or abs(best_z.get(key, 0.0)) >= 1.96:
            direction = (
                "positive referral/wire dependence"
                if val > 0.0
                else "negative list repulsion/substitution"
            )
            warnings_list.append(
                f"LIST_DEPENDENCE_DETECTED: {key}={val:.4f} ({direction}) included in selected "
                f"log-linear model {best['model']!r}."
            )

    if suspected_referral_dependence:
        warnings_list.append(
            "SUSPECTED_THREE_WAY_REFERRAL_RISK: Caller flagged shared referral channels; note "
            "K=3 log-linear MSE requires zero 3-way interaction (lambda_123 = 0) and only "
            "estimates the catchable subpopulation (theta_k > 0)."
        )
    else:
        warnings_list.append(
            "IDENTIFIABILITY_SCOPE_NOTE: K=3 MSE assumes zero 3-way interaction (lambda_123 = 0) "
            "and estimates prevalence strictly within the catchable universe."
        )

    summary_list: list[dict[str, float | int | str]] = [
        {
            "model": str(r["model"]),
            "k_params": int(r["k_params"]),
            "aicc": float(r["aicc"]),
            "bic": float(r["bic"]),
            "n_hat": float(r["n_hat"]),
            "n0_hat": float(r["n000_hat"]),
        }
        for r in fitted_records
    ]

    return MSEResult(
        num_lists=3,
        estimator_name="fienberg_cormack_poisson_glm_k3",
        selected_model=str(best["model"]),
        selection_criterion="fixed" if fixed_model is not None else selection_criterion,
        n_observed=n_obs,
        dark_figure_estimate=n000_hat,
        total_prevalence_estimate=n_hat,
        std_error=se_n,
        ci_lower=ci_low,
        ci_upper=ci_high,
        confidence_level=confidence_level,
        completeness_estimate=n_obs / n_hat if n_hat > 0.0 else 1.0,
        interaction_terms=best_interactions,
        candidate_models_summary=tuple(summary_list),
        warnings=tuple(warnings_list),
    )


def estimate_mse_dark_figure(
    capture_counts: CaptureCountsMap | None = None,
    *,
    incident_matrix: Sequence[Sequence[int]] | NDArray[Any] | None = None,
    selection_criterion: Literal["aicc", "bic"] = "aicc",
    confidence_level: float = 0.95,
    fixed_model: str | None = None,
    suspected_referral_dependence: bool = False,
) -> MSEResult:
    """Estimate undocumented dark-figure incidence via Chapman (1951) 2-list estimator or
    K=3 hierarchical Poisson log-linear capture-recapture GLM (Fienberg 1972; Cormack 1989).
    """
    if not (0.0 < confidence_level < 1.0):
        raise ValueError(f"confidence_level must lie in (0, 1), got {confidence_level}.")

    k, table = _normalize_capture_table(capture_counts, incident_matrix)
    if k == 2:
        return _estimate_chapman_two_list(
            table,
            confidence_level=confidence_level,
            suspected_referral_dependence=suspected_referral_dependence,
        )
    return _estimate_k3_loglinear_glm(
        table,
        selection_criterion=selection_criterion,
        confidence_level=confidence_level,
        fixed_model=fixed_model,
        suspected_referral_dependence=suspected_referral_dependence,
    )


# ---------------------------------------------------------------------------
# 2. Charles Manski Nonparametric Partial-Identification Bounds
# ---------------------------------------------------------------------------


class ReportingSensitivityBound(FrozenMeasurementModel):
    """Underreported true incidence bracket Y* in [Y_obs, Y_obs / gamma] at reporting rate gamma."""

    gamma: float
    lower_incidence: float
    upper_incidence: float


class ManskiMissingBoundsResult(FrozenMeasurementModel):
    """Exact Manski (1989, 2003) worst-case missing-data bounds + underreporting sensitivity grid."""

    lower_bound: float
    upper_bound: float
    bound_width: float
    mean_observed: float
    p_observed: float
    y_min: float
    y_max: float
    observed_incidence: float
    reporting_sensitivity_grid: tuple[ReportingSensitivityBound, ...]
    underreporting_envelope: tuple[float, float]


def manski_missing_data_bounds(
    outcomes: Sequence[float | None] | NDArray[Any] | None = None,
    *,
    observed_mask: Sequence[bool | int] | NDArray[Any] | None = None,
    mean_observed: float | None = None,
    p_observed: float | None = None,
    y_min: float = 0.0,
    y_max: float = 1.0,
    observed_incidence: float | None = None,
    gamma_grid: Sequence[float] = (0.15, 0.25, 0.50, 0.75, 1.0),
) -> ManskiMissingBoundsResult:
    """Compute exact Manski worst-case bounds on E[Y] under arbitrary MNAR missingness,
    plus a reporting-propensity sensitivity grid for underreported incidence Y* in [Y_obs, Y_obs/gamma].
    """
    if y_min > y_max:
        raise ValueError(f"y_min ({y_min}) cannot exceed y_max ({y_max}).")

    if outcomes is not None:
        raw_list = list(outcomes)
        if not raw_list:
            raise ValueError("outcomes sequence cannot be empty.")
        n_total = len(raw_list)
        if observed_mask is not None:
            mask_arr = [bool(m) for m in observed_mask]
            if len(mask_arr) != n_total:
                raise ValueError("observed_mask must match length of outcomes.")
        else:
            mask_arr = [v is not None and math.isfinite(float(v)) for v in raw_list]

        obs_vals: list[float] = []
        for val, is_obs in zip(raw_list, mask_arr, strict=True):
            if is_obs:
                if val is None or not math.isfinite(float(val)):
                    raise ValueError("Observed entry marked R=1 contains None/NaN.")
                fval = float(val)
                if fval < y_min - 1e-9 or fval > y_max + 1e-9:
                    raise ValueError(
                        f"Observed outcome {fval} violates declared support [{y_min}, {y_max}]."
                    )
                obs_vals.append(min(max(fval, y_min), y_max))

        p_r = len(obs_vals) / n_total
        ey_obs = float(np.mean(obs_vals)) if obs_vals else 0.5 * (y_min + y_max)
    else:
        if mean_observed is None or p_observed is None:
            raise ValueError(
                "Provide either `outcomes` or both `mean_observed` and `p_observed`."
            )
        if not (0.0 <= p_observed <= 1.0):
            raise ValueError(f"p_observed must lie in [0, 1], got {p_observed}.")
        if p_observed > 0.0 and (mean_observed < y_min - 1e-9 or mean_observed > y_max + 1e-9):
            raise ValueError(
                f"mean_observed ({mean_observed}) outside [{y_min}, {y_max}]."
            )
        p_r = float(p_observed)
        ey_obs = float(mean_observed)

    lower = ey_obs * p_r + y_min * (1.0 - p_r)
    upper = ey_obs * p_r + y_max * (1.0 - p_r)

    y_obs_inc = float(observed_incidence) if observed_incidence is not None else ey_obs * p_r
    if y_obs_inc < 0.0:
        raise ValueError(f"observed_incidence for reporting grid must be >= 0, got {y_obs_inc}.")

    sorted_gammas = sorted(float(g) for g in gamma_grid)
    if not sorted_gammas or any(g <= 0.0 or g > 1.0 for g in sorted_gammas):
        raise ValueError("gamma_grid must be non-empty with all reporting rates in (0, 1].")

    grid_points = tuple(
        ReportingSensitivityBound(
            gamma=g,
            lower_incidence=y_obs_inc,
            upper_incidence=y_obs_inc / g,
        )
        for g in sorted_gammas
    )
    envelope = (y_obs_inc / sorted_gammas[-1], y_obs_inc / sorted_gammas[0])

    return ManskiMissingBoundsResult(
        lower_bound=lower,
        upper_bound=upper,
        bound_width=upper - lower,
        mean_observed=ey_obs,
        p_observed=p_r,
        y_min=y_min,
        y_max=y_max,
        observed_incidence=y_obs_inc,
        reporting_sensitivity_grid=grid_points,
        underreporting_envelope=envelope,
    )


class IdentificationInterval(FrozenMeasurementModel):
    """Nonparametric partial-identification interval [lower, upper] for an ATE estimand."""

    lower: float
    upper: float
    is_empty: bool = False

    @property
    def width(self) -> float:
        return 0.0 if self.is_empty else self.upper - self.lower


class ManskiTreatmentBoundsResult(FrozenMeasurementModel):
    """Nested Manski (1990, 1997) & Manski-Pepper (2000) partial-identification bounds on ATE."""

    worst_case: IdentificationInterval
    mtr: IdentificationInterval
    mts: IdentificationInterval
    mtr_mts: IdentificationInterval
    miv: IdentificationInterval | None
    mtr_miv: IdentificationInterval | None
    naive_diff_in_means: float
    p_treated: float
    y_min: float
    y_max: float
    miv_falsified: bool


def _make_interval(lower: float, upper: float) -> IdentificationInterval:
    tol = 1e-12
    if lower > upper + tol:
        return IdentificationInterval(lower=lower, upper=upper, is_empty=True)
    if lower > upper:
        mid = 0.5 * (lower + upper)
        return IdentificationInterval(lower=mid, upper=mid, is_empty=False)
    return IdentificationInterval(lower=lower, upper=upper, is_empty=False)


def manski_treatment_bounds(
    outcomes: Sequence[float] | NDArray[Any],
    treatments: Sequence[int | bool] | NDArray[Any],
    *,
    y_min: float = 0.0,
    y_max: float = 1.0,
    miv: Sequence[float | int] | NDArray[Any] | None = None,
    mtr_direction: Literal["non_negative", "non_positive"] = "non_negative",
    mts_direction: Literal["positive", "negative"] = "positive",
) -> ManskiTreatmentBoundsResult:
    """Compute nested Manski worst-case (No-Assumptions), Monotone Treatment Response (MTR),
    Monotone Treatment Selection (MTS), and Manski-Pepper (2000) Monotone Instrumental
    Variable (MIV & MTR+MIV) partial-identification bounds on ATE = E[Y(1) - Y(0)].
    """
    if y_min > y_max:
        raise ValueError(f"y_min ({y_min}) cannot exceed y_max ({y_max}).")

    y = np.asarray(outcomes, dtype=np.float64)
    d_raw = np.asarray(treatments)
    if y.ndim != 1 or d_raw.ndim != 1 or len(y) != len(d_raw) or len(y) == 0:
        raise ValueError("outcomes and treatments must be equal-length non-empty 1D sequences.")
    if not np.all(np.isfinite(y)):
        raise ValueError("outcomes must be finite.")
    if np.any(y < y_min - 1e-9) or np.any(y > y_max + 1e-9):
        raise ValueError(f"outcomes must lie within [{y_min}, {y_max}].")
    y = np.clip(y, y_min, y_max)

    d = np.asarray(d_raw, dtype=int)
    if not np.all((d == 0) | (d == 1)):
        raise ValueError("treatments must be binary indicators in {0, 1}.")

    n = len(y)
    p1 = float(np.mean(d == 1))
    p0 = 1.0 - p1
    y1_bar = float(np.mean(y[d == 1])) if p1 > 0.0 else 0.0
    y0_bar = float(np.mean(y[d == 0])) if p0 > 0.0 else 0.0
    naive_diff = (y1_bar - y0_bar) if (p1 > 0.0 and p0 > 0.0) else 0.0

    # 1. No-Assumptions Worst-Case Bounds (Manski 1990)
    l1_wc = y1_bar * p1 + y_min * p0
    u1_wc = y1_bar * p1 + y_max * p0
    l0_wc = y0_bar * p0 + y_min * p1
    u0_wc = y0_bar * p0 + y_max * p1
    wc_ate = _make_interval(l1_wc - u0_wc, u1_wc - l0_wc)

    # 2. Monotone Treatment Response (MTR; Manski 1997)
    if mtr_direction == "non_negative":
        mtr_ate = _make_interval(0.0, u1_wc - l0_wc)
    else:
        mtr_ate = _make_interval(l1_wc - u0_wc, 0.0)

    # 3. Monotone Treatment Selection (MTS; Manski & Pepper 2000)
    if p1 > 0.0 and p0 > 0.0:
        if mts_direction == "positive":
            # E[Y(d)|D=1] >= E[Y(d)|D=0] => U1_MTS = y1_bar, L0_MTS = y0_bar
            mts_ate = _make_interval(l1_wc - u0_wc, y1_bar - y0_bar)
        else:
            # Negative selection: E[Y(d)|D=1] <= E[Y(d)|D=0] => L1_MTS = y1_bar, U0_MTS = y0_bar
            mts_ate = _make_interval(y1_bar - y0_bar, u1_wc - l0_wc)
    else:
        mts_ate = wc_ate

    # Joint MTR + MTS
    mtr_mts_ate = _make_interval(
        max(mtr_ate.lower, mts_ate.lower),
        min(mtr_ate.upper, mts_ate.upper),
    )

    # 4. Manski & Pepper (2000) Monotone Instrumental Variable (MIV & MTR+MIV) Bounds
    miv_ate: IdentificationInterval | None = None
    mtr_miv_ate: IdentificationInterval | None = None
    miv_falsified = False

    if miv is not None:
        z = np.asarray(miv, dtype=np.float64)
        if z.ndim != 1 or len(z) != n or not np.all(np.isfinite(z)):
            raise ValueError("miv must be a finite 1D sequence matching outcomes length.")

        unique_u = np.unique(z)
        m_strata = len(unique_u)
        weights = np.zeros(m_strata, dtype=np.float64)
        l1_s = np.zeros(m_strata, dtype=np.float64)
        u1_s = np.zeros(m_strata, dtype=np.float64)
        l0_s = np.zeros(m_strata, dtype=np.float64)
        u0_s = np.zeros(m_strata, dtype=np.float64)

        l1_mtr_s = np.zeros(m_strata, dtype=np.float64)
        u1_mtr_s = np.zeros(m_strata, dtype=np.float64)
        l0_mtr_s = np.zeros(m_strata, dtype=np.float64)
        u0_mtr_s = np.zeros(m_strata, dtype=np.float64)

        for idx, u_val in enumerate(unique_u):
            mask_u = z == u_val
            y_u = y[mask_u]
            d_u = d[mask_u]
            weights[idx] = len(y_u) / n

            p1_u = float(np.mean(d_u == 1))
            p0_u = 1.0 - p1_u
            y1_u = float(np.mean(y_u[d_u == 1])) if p1_u > 0.0 else 0.0
            y0_u = float(np.mean(y_u[d_u == 0])) if p0_u > 0.0 else 0.0
            ybar_u = y1_u * p1_u + y0_u * p0_u

            l1_s[idx] = y1_u * p1_u + y_min * p0_u
            u1_s[idx] = y1_u * p1_u + y_max * p0_u
            l0_s[idx] = y0_u * p0_u + y_min * p1_u
            u0_s[idx] = y0_u * p0_u + y_max * p1_u

            if mtr_direction == "non_negative":
                l1_mtr_s[idx] = ybar_u
                u1_mtr_s[idx] = u1_s[idx]
                l0_mtr_s[idx] = l0_s[idx]
                u0_mtr_s[idx] = ybar_u
            else:
                l1_mtr_s[idx] = l1_s[idx]
                u1_mtr_s[idx] = ybar_u
                l0_mtr_s[idx] = ybar_u
                u0_mtr_s[idx] = u0_s[idx]

        # Cumulative sup_{u1 <= u} L(u1) and reverse cumulative inf_{u2 >= u} U(u2)
        l1_miv_u = np.maximum.accumulate(l1_s)
        u1_miv_u = np.minimum.accumulate(u1_s[::-1])[::-1]
        l0_miv_u = np.maximum.accumulate(l0_s)
        u0_miv_u = np.minimum.accumulate(u0_s[::-1])[::-1]

        if np.any(l1_miv_u > u1_miv_u + 1e-12) or np.any(l0_miv_u > u0_miv_u + 1e-12):
            miv_falsified = True

        l1_miv = float(np.sum(weights * l1_miv_u))
        u1_miv = float(np.sum(weights * u1_miv_u))
        l0_miv = float(np.sum(weights * l0_miv_u))
        u0_miv = float(np.sum(weights * u0_miv_u))
        miv_ate = _make_interval(l1_miv - u0_miv, u1_miv - l0_miv)

        # Joint MTR + MIV
        l1_mm_u = np.maximum.accumulate(l1_mtr_s)
        u1_mm_u = np.minimum.accumulate(u1_mtr_s[::-1])[::-1]
        l0_mm_u = np.maximum.accumulate(l0_mtr_s)
        u0_mm_u = np.minimum.accumulate(u0_mtr_s[::-1])[::-1]

        if np.any(l1_mm_u > u1_mm_u + 1e-12) or np.any(l0_mm_u > u0_mm_u + 1e-12):
            miv_falsified = True

        l1_mm = float(np.sum(weights * l1_mm_u))
        u1_mm = float(np.sum(weights * u1_mm_u))
        l0_mm = float(np.sum(weights * l0_mm_u))
        u0_mm = float(np.sum(weights * u0_mm_u))

        if mtr_direction == "non_negative":
            mm_low = max(0.0, l1_mm - u0_mm)
            mm_high = u1_mm - l0_mm
        else:
            mm_low = l1_mm - u0_mm
            mm_high = min(0.0, u1_mm - l0_mm)

        if miv_falsified and mm_low <= mm_high:
            mtr_miv_ate = IdentificationInterval(lower=mm_low, upper=mm_high, is_empty=True)
        else:
            mtr_miv_ate = _make_interval(mm_low, mm_high)

        if miv_falsified and not miv_ate.is_empty:
            miv_ate = IdentificationInterval(
                lower=miv_ate.lower, upper=miv_ate.upper, is_empty=True
            )

    return ManskiTreatmentBoundsResult(
        worst_case=wc_ate,
        mtr=mtr_ate,
        mts=mts_ate,
        mtr_mts=mtr_mts_ate,
        miv=miv_ate,
        mtr_miv=mtr_miv_ate,
        naive_diff_in_means=naive_diff,
        p_treated=p1,
        y_min=y_min,
        y_max=y_max,
        miv_falsified=miv_falsified,
    )


# ---------------------------------------------------------------------------
# 3. Duncan & Davis (1953) Deterministic 2x2 Ecological Bounds
# ---------------------------------------------------------------------------


class DuncanDavisUnitBound(FrozenMeasurementModel):
    """Exact accounting bounds on subgroup rates beta_1, beta_0 in [0, 1] for area i."""

    unit_index: int
    group_share_x: float
    outcome_rate_t: float
    beta_group_lower: float
    beta_group_upper: float
    beta_complement_lower: float
    beta_complement_upper: float


class DuncanDavisEcologicalBoundsResult(FrozenMeasurementModel):
    """Deterministic cross-level 2x2 bounds preventing Robinson (1950) ecological fallacy."""

    aggregate_group_lower: float
    aggregate_group_upper: float
    aggregate_complement_lower: float
    aggregate_complement_upper: float
    unit_bounds: tuple[DuncanDavisUnitBound, ...]


def duncan_davis_ecological_bounds(
    group_shares: Sequence[float] | NDArray[Any],
    outcome_rates: Sequence[float] | NDArray[Any],
    *,
    populations: Sequence[float] | NDArray[Any] | None = None,
) -> DuncanDavisEcologicalBoundsResult:
    """Compute exact deterministic Duncan & Davis (1953) / King (1997) 2x2 ecological bounds
    for T_i = beta_{1,i} X_i + beta_{0,i} (1 - X_i) without parametric EI assumptions.
    """
    x_arr = np.asarray(group_shares, dtype=np.float64)
    t_arr = np.asarray(outcome_rates, dtype=np.float64)
    if x_arr.ndim != 1 or t_arr.ndim != 1 or len(x_arr) != len(t_arr) or len(x_arr) == 0:
        raise ValueError("group_shares and outcome_rates must be equal-length non-empty 1D arrays.")
    if np.any(~np.isfinite(x_arr)) or np.any((x_arr <= 0.0) | (x_arr >= 1.0)):
        raise ValueError("group_shares X_i must lie strictly in (0, 1) for 2x2 ecological bounds.")
    if np.any(~np.isfinite(t_arr)) or np.any((t_arr < 0.0) | (t_arr > 1.0)):
        raise ValueError("outcome_rates T_i must lie in [0, 1].")

    if populations is not None:
        pop_arr = np.asarray(populations, dtype=np.float64)
        if pop_arr.ndim != 1 or len(pop_arr) != len(x_arr) or np.any(pop_arr <= 0.0):
            raise ValueError("populations must be strictly positive and match group_shares length.")
    else:
        pop_arr = np.ones_like(x_arr)

    unit_records: list[DuncanDavisUnitBound] = []
    l1_vec = np.maximum(0.0, (t_arr - (1.0 - x_arr)) / x_arr)
    u1_vec = np.minimum(1.0, t_arr / x_arr)
    l0_vec = np.maximum(0.0, (t_arr - x_arr) / (1.0 - x_arr))
    u0_vec = np.minimum(1.0, t_arr / (1.0 - x_arr))

    for i in range(len(x_arr)):
        unit_records.append(
            DuncanDavisUnitBound(
                unit_index=i,
                group_share_x=float(x_arr[i]),
                outcome_rate_t=float(t_arr[i]),
                beta_group_lower=float(l1_vec[i]),
                beta_group_upper=float(u1_vec[i]),
                beta_complement_lower=float(l0_vec[i]),
                beta_complement_upper=float(u0_vec[i]),
            )
        )

    w_group = pop_arr * x_arr
    w_comp = pop_arr * (1.0 - x_arr)

    agg_g_low = float(np.sum(w_group * l1_vec) / np.sum(w_group))
    agg_g_high = float(np.sum(w_group * u1_vec) / np.sum(w_group))
    agg_c_low = float(np.sum(w_comp * l0_vec) / np.sum(w_comp))
    agg_c_high = float(np.sum(w_comp * u0_vec) / np.sum(w_comp))

    return DuncanDavisEcologicalBoundsResult(
        aggregate_group_lower=agg_g_low,
        aggregate_group_upper=agg_g_high,
        aggregate_complement_lower=agg_c_low,
        aggregate_complement_upper=agg_c_high,
        unit_bounds=tuple(unit_records),
    )
