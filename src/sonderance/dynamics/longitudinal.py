"""Longitudinal, Small-Area Empirical Bayes, Structural Break Attribution, and Self-Exciting
Hawkes Point-Process Modeling for Sonderance Societal Dynamics Engine.
"""

from __future__ import annotations

import math
import re
from collections.abc import Sequence
from enum import StrEnum
from typing import Any, Literal

import numpy as np
import ruptures as rpt
from numpy.typing import NDArray
from pydantic import BaseModel, ConfigDict
from ruptures.base import BaseCost
from scipy import optimize, special, stats


class FrozenLongitudinalModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


# ---------------------------------------------------------------------------
# 1. Clayton & Kaldor (1987) Poisson-Gamma Empirical Bayes Rate Shrinkage
# ---------------------------------------------------------------------------


class EBShrinkageUnitResult(FrozenLongitudinalModel):
    """Per-area Empirical Bayes posterior stabilized rate & exact Gamma credible interval."""

    unit_id: str
    count: float
    population: float
    expected_count: float
    raw_sir: float
    crude_rate: float
    shrunk_relative_risk: float
    shrunk_rate: float
    shrinkage_weight: float
    ci_lower: float
    ci_upper: float


class EBShrinkageResult(FrozenLongitudinalModel):
    """Aggregate Clayton & Kaldor (1987) Empirical Bayes small-area shrinkage output."""

    estimation_method: Literal["mle", "moments"]
    prior_shape_nu: float
    prior_rate_alpha: float
    prior_mean_theta: float
    global_reference_rate: float
    rate_multiplier: float
    credible_level: float
    crude_rate_variance: float
    shrunk_rate_variance: float
    units: tuple[EBShrinkageUnitResult, ...]


def _fit_clayton_kaldor_moments(
    y: NDArray[np.float64],
    e: NDArray[np.float64],
    *,
    max_iter: int = 200,
    tol: float = 1e-9,
) -> tuple[float, float]:
    """Dempster-Laird-Rubin / Clayton-Kaldor (1987) iterative posterior moment matching."""
    mu_0 = 1.0
    excess_num = float(np.sum((y - e) ** 2 - e))
    denom = float(np.sum(e**2))
    var_0 = max(1e-3, excess_num / max(denom, 1e-12))
    alpha = min(max(mu_0 / var_0, 1e-3), 1e5)
    nu = min(max(mu_0 * alpha, 1e-3), 1e5)

    for _ in range(max_iter):
        theta_post = (y + nu) / (e + alpha)
        var_post = (y + nu) / ((e + alpha) ** 2)
        mu_new = float(np.mean(theta_post))
        sigma2_new = max(1e-5, float(np.mean((theta_post - mu_new) ** 2 + var_post)))
        alpha_new = min(max(mu_new / sigma2_new, 1e-4), 1e5)
        nu_new = min(max(mu_new * alpha_new, 1e-4), 1e5)
        if abs(nu_new - nu) / max(nu, 1e-8) < tol and abs(alpha_new - alpha) / max(alpha, 1e-8) < tol:
            nu, alpha = nu_new, alpha_new
            break
        nu, alpha = nu_new, alpha_new

    return float(nu), float(alpha)


def _fit_poisson_gamma_marginal_mle(
    y: NDArray[np.float64],
    e: NDArray[np.float64],
) -> tuple[float, float]:
    """Maximize exact marginal Negative-Binomial (Poisson-Gamma) log-likelihood."""
    nu_init, alpha_init = _fit_clayton_kaldor_moments(y, e)

    def neg_loglik(log_params: NDArray[np.float64]) -> float:
        nu = math.exp(float(log_params[0]))
        alpha = math.exp(float(log_params[1]))
        ll = np.sum(
            special.gammaln(y + nu)
            - special.gammaln(nu)
            - special.gammaln(y + 1.0)
            + nu * np.log(alpha)
            + np.where(y > 0.0, y * np.log(np.maximum(e, 1e-300)), 0.0)
            - (y + nu) * np.log(e + alpha)
        )
        return -float(ll)

    x0 = np.array([math.log(nu_init), math.log(alpha_init)], dtype=np.float64)
    res = optimize.minimize(
        neg_loglik,
        x0,
        method="L-BFGS-B",
        bounds=[(-9.0, 11.5), (-9.0, 11.5)],
    )
    if not res.success or not np.all(np.isfinite(res.x)):
        return nu_init, alpha_init
    return float(math.exp(float(res.x[0]))), float(math.exp(float(res.x[1])))


def empirical_bayes_rate_shrinkage(
    counts: Sequence[int | float] | NDArray[Any],
    populations: Sequence[float] | NDArray[Any],
    *,
    unit_ids: Sequence[str] | None = None,
    rate_multiplier: float = 100_000.0,
    credible_level: float = 0.95,
    method: Literal["mle", "moments"] = "mle",
) -> EBShrinkageResult:
    """Stabilize small-area per-capita incidence rates via Clayton & Kaldor (1987)
    Poisson-Gamma Empirical Bayes shrinkage with exact Gamma posterior credible intervals.
    """
    y = np.asarray(counts, dtype=np.float64)
    p = np.asarray(populations, dtype=np.float64)
    if y.ndim != 1 or p.ndim != 1 or len(y) != len(p) or len(y) < 2:
        raise ValueError("counts and populations must be equal-length 1D sequences with N >= 2.")
    if np.any(~np.isfinite(y)) or np.any(y < 0.0):
        raise ValueError("counts must be finite and non-negative (>= 0).")
    if np.any(~np.isfinite(p)) or np.any(p <= 0.0):
        raise ValueError("populations must be finite and strictly positive (> 0).")
    if rate_multiplier <= 0.0:
        raise ValueError("rate_multiplier must be > 0.")
    if not (0.0 < credible_level < 1.0):
        raise ValueError("credible_level must lie in (0, 1).")

    n = len(y)
    resolved_ids = (
        [str(uid) for uid in unit_ids]
        if unit_ids is not None
        else [f"unit_{idx}" for idx in range(n)]
    )
    if len(resolved_ids) != n:
        raise ValueError("unit_ids length must match counts length.")

    total_y = float(np.sum(y))
    total_p = float(np.sum(p))
    if total_y <= 0.0:
        raise ValueError("Empirical Bayes rate shrinkage requires at least one positive event count.")

    r_bar = total_y / total_p
    e = p * r_bar

    if method == "moments":
        nu_hat, alpha_hat = _fit_clayton_kaldor_moments(y, e)
    else:
        nu_hat, alpha_hat = _fit_poisson_gamma_marginal_mle(y, e)

    prior_mean_theta = nu_hat / alpha_hat
    alpha_tail = 0.5 * (1.0 - credible_level)

    crude_rates = (y / p) * rate_multiplier
    post_shapes = y + nu_hat
    post_rates = e + alpha_hat
    weights = e / post_rates
    theta_eb = post_shapes / post_rates
    shrunk_rates = theta_eb * r_bar * rate_multiplier

    q_low_theta = stats.gamma.ppf(alpha_tail, a=post_shapes, scale=1.0 / post_rates)
    q_high_theta = stats.gamma.ppf(1.0 - alpha_tail, a=post_shapes, scale=1.0 / post_rates)
    ci_low_rates = q_low_theta * r_bar * rate_multiplier
    ci_high_rates = q_high_theta * r_bar * rate_multiplier

    unit_results = tuple(
        EBShrinkageUnitResult(
            unit_id=resolved_ids[i],
            count=float(y[i]),
            population=float(p[i]),
            expected_count=float(e[i]),
            raw_sir=float(y[i] / e[i]),
            crude_rate=float(crude_rates[i]),
            shrunk_relative_risk=float(theta_eb[i]),
            shrunk_rate=float(shrunk_rates[i]),
            shrinkage_weight=float(weights[i]),
            ci_lower=float(ci_low_rates[i]),
            ci_upper=float(ci_high_rates[i]),
        )
        for i in range(n)
    )

    return EBShrinkageResult(
        estimation_method=method,
        prior_shape_nu=nu_hat,
        prior_rate_alpha=alpha_hat,
        prior_mean_theta=prior_mean_theta,
        global_reference_rate=r_bar * rate_multiplier,
        rate_multiplier=rate_multiplier,
        credible_level=credible_level,
        crude_rate_variance=float(np.var(crude_rates, ddof=1)),
        shrunk_rate_variance=float(np.var(shrunk_rates, ddof=1)),
        units=unit_results,
    )


# ---------------------------------------------------------------------------
# 2. Exact PELT Structural Break Detection + 4-Gate Measurement Attribution
# ---------------------------------------------------------------------------


class BreakClassification(StrEnum):
    """Outcome taxonomy of the 4-Gate Measurement Attribution Protocol."""

    MEASUREMENT_COVERAGE_BREAK = "MEASUREMENT_COVERAGE_BREAK"
    SUBSTANTIVE_SOCIETAL_SHIFT = "SUBSTANTIVE_SOCIETAL_SHIFT"
    AMBIGUOUS_CONFOUNDED_BREAK = "AMBIGUOUS_CONFOUNDED_BREAK"


DEFAULT_ADMIN_MEASUREMENT_BREAKS: tuple[dict[str, Any], ...] = (
    {
        "year": 1929,
        "code": "1929_PUBLIC_DOMAIN_NEWSPAPER_COPYRIGHT_CLIFF",
        "description": "Public-domain digitization cliff in archival newspaper corpora.",
    },
    {
        "year": 1991,
        "code": "1991_HATE_CRIME_STATISTICS_ACT_ONSET",
        "description": "Initial voluntary LEA reporting onset under 1990 Hate Crime Statistics Act.",
    },
    {
        "year": 2021,
        "code": "2021_FBI_SRS_TO_NIBRS_TRANSITION",
        "description": "FBI retirement of UCR SRS for NIBRS-only reporting (21.8% LEA coverage drop).",
    },
    {
        "year": 2022,
        "code": "2022_CONNECTICUT_COUNTY_TO_PLANNING_REGION_FIPS",
        "description": "Census/FIPS replacement of 8 CT counties with 9 planning regions.",
    },
)


class PoissonExposureDevianceCost(BaseCost):
    """Exact O(1)-query prefix-sum Poisson deviance segment cost for `ruptures.Pelt`."""

    model = "poisson_exposure_deviance"

    def __init__(self, min_size: int = 2) -> None:
        self.min_size = min_size
        self.signal: NDArray[np.float64] = np.empty((0, 2), dtype=np.float64)
        self._cum_y: NDArray[np.float64] = np.empty(0, dtype=np.float64)
        self._cum_e: NDArray[np.float64] = np.empty(0, dtype=np.float64)
        self._cum_sat: NDArray[np.float64] = np.empty(0, dtype=np.float64)

    def fit(self, signal: NDArray[np.float64]) -> PoissonExposureDevianceCost:
        arr = np.asarray(signal, dtype=np.float64)
        if arr.ndim == 1:
            y = arr
            e = np.ones_like(y)
        else:
            y = arr[:, 0]
            e = arr[:, 1] if arr.shape[1] >= 2 else np.ones_like(y)
        self.signal = np.column_stack((y, e))
        sat = np.where(y > 0.0, y * np.log(np.maximum(y, 1e-300) / e), 0.0)
        self._cum_y = np.concatenate(([0.0], np.cumsum(y)))
        self._cum_e = np.concatenate(([0.0], np.cumsum(e)))
        self._cum_sat = np.concatenate(([0.0], np.cumsum(sat)))
        return self

    def error(self, start: int, end: int) -> float:
        sy = float(self._cum_y[end] - self._cum_y[start])
        se = float(self._cum_e[end] - self._cum_e[start])
        ssat = float(self._cum_sat[end] - self._cum_sat[start])
        if sy <= 0.0:
            return 0.0
        return max(0.0, 2.0 * (ssat - sy * math.log(sy / se)))


def exact_dp_segmentation_cost(
    cost_obj: BaseCost,
    n_points: int,
    penalty: float,
    min_size: int = 2,
) -> tuple[float, tuple[int, ...]]:
    """Unpruned O(T^2) exact dynamic programming solver verifying PELT pruning optimality."""
    dp = np.full(n_points + 1, np.inf, dtype=np.float64)
    prev = np.full(n_points + 1, -1, dtype=int)
    dp[0] = -penalty  # offset so k segments (k-1 interior breaks) add (k-1)*penalty

    for t in range(min_size, n_points + 1):
        for s in range(0, t - min_size + 1):
            if not math.isfinite(float(dp[s])):
                continue
            cand = float(dp[s]) + float(cost_obj.error(s, t)) + penalty
            if cand < float(dp[t]) - 1e-13:
                dp[t] = cand
                prev[t] = s

    breaks: list[int] = []
    curr = n_points
    while curr > 0:
        p_idx = int(prev[curr])
        if p_idx > 0:
            breaks.append(p_idx)
        curr = p_idx
    breaks.reverse()
    return float(dp[n_points]), tuple(breaks)


class AttributedStructuralBreak(FrozenLongitudinalModel):
    """Detected changepoint annotated by the 4-Gate Measurement Attribution Protocol."""

    break_index: int
    break_period: int | str
    pre_segment_rate: float
    post_segment_rate: float
    relative_rate_change: float
    classification: BreakClassification
    gate1_admin_catalog_match: str | None
    gate2_coverage_ratio_invariant: bool
    gate3_negative_control_cojump: bool
    gate4_cross_modality_concordant: bool | None
    rationale: str


class StructuralBreakAnalysisResult(FrozenLongitudinalModel):
    """Complete PELT segmentation & 4-Gate attribution result."""

    cost_model: Literal["poisson_deviance", "l2"]
    penalty_value: float
    total_penalized_cost: float
    break_indices: tuple[int, ...]
    attributed_breaks: tuple[AttributedStructuralBreak, ...]


def _extract_year_int(period_label: int | str) -> int | None:
    if isinstance(period_label, int):
        return period_label
    m = re.match(r"^(\d{4})", str(period_label).strip())
    return int(m.group(1)) if m else None


def _run_pelt_indices(
    y: NDArray[np.float64],
    e: NDArray[np.float64],
    *,
    cost_model: Literal["poisson_deviance", "l2"],
    penalty: float | None,
    penalty_scale: float,
    min_segment_size: int,
) -> tuple[tuple[int, ...], float, float]:
    n = len(y)
    if cost_model == "poisson_deviance":
        cost_fn: BaseCost = PoissonExposureDevianceCost(min_size=min_segment_size)
        sig = np.column_stack((y, e))
        cost_fn.fit(sig)
        pen_val = float(penalty) if penalty is not None else 2.0 * math.log(max(n, 2)) * penalty_scale
        algo = rpt.Pelt(custom_cost=cost_fn, min_size=min_segment_size, jump=1).fit(sig)
    else:
        rates = y / e
        diffs = np.diff(rates)
        mad = float(np.median(np.abs(diffs - np.median(diffs)))) if len(diffs) > 0 else 1.0
        robust_sigma = max(1.4826 * mad / math.sqrt(2.0), float(np.std(rates)) * 0.1, 1e-6)
        pen_val = (
            float(penalty)
            if penalty is not None
            else 2.0 * (robust_sigma**2) * math.log(max(n, 2)) * penalty_scale
        )
        sig = rates.reshape(-1, 1)
        algo = rpt.Pelt(model="l2", min_size=min_segment_size, jump=1).fit(sig)
        cost_fn = algo.cost

    bkps = [int(b) for b in algo.predict(pen=pen_val) if int(b) < n]
    boundaries = [0, *bkps, n]
    seg_cost = sum(
        float(cost_fn.error(boundaries[j], boundaries[j + 1]))
        for j in range(len(boundaries) - 1)
    )
    total_cost = seg_cost + len(bkps) * pen_val
    return tuple(bkps), pen_val, total_cost


def detect_and_attribute_structural_breaks(
    values: Sequence[float] | NDArray[Any],
    *,
    periods: Sequence[int | str] | None = None,
    exposures: Sequence[float] | NDArray[Any] | None = None,
    coverage_series: Sequence[float] | NDArray[Any] | None = None,
    negative_control_series: Sequence[float] | NDArray[Any] | None = None,
    corroborating_series: Sequence[float] | NDArray[Any] | None = None,
    known_admin_breaks: Sequence[dict[str, Any]] | None = None,
    cost_model: Literal["poisson_deviance", "l2"] = "poisson_deviance",
    penalty: float | None = None,
    penalty_scale: float = 1.0,
    min_segment_size: int = 2,
) -> StructuralBreakAnalysisResult:
    """Detect exact changepoints via PELT and classify each break using the 4-Gate
    Measurement Attribution Protocol (`MEASUREMENT_COVERAGE_BREAK`,
    `SUBSTANTIVE_SOCIETAL_SHIFT`, or `AMBIGUOUS_CONFOUNDED_BREAK`).
    """
    y = np.asarray(values, dtype=np.float64)
    if y.ndim != 1 or len(y) < max(4, 2 * min_segment_size):
        raise ValueError("values must be a 1D series with length >= max(4, 2 * min_segment_size).")
    if np.any(~np.isfinite(y)):
        raise ValueError("values must be finite.")
    if cost_model == "poisson_deviance" and np.any(y < 0.0):
        raise ValueError("values must be non-negative for poisson_deviance cost model.")

    n = len(y)
    e = np.ones(n, dtype=np.float64) if exposures is None else np.asarray(exposures, dtype=np.float64)
    if e.ndim != 1 or len(e) != n or np.any(~np.isfinite(e)) or np.any(e <= 0.0):
        raise ValueError("exposures must be finite, strictly positive, and match values length.")

    resolved_periods: list[int | str] = (
        list(periods) if periods is not None else list(range(n))
    )
    if len(resolved_periods) != n:
        raise ValueError("periods length must match values length.")

    cov_arr: NDArray[np.float64] | None = None
    if coverage_series is not None:
        cov_arr = np.asarray(coverage_series, dtype=np.float64)
        if cov_arr.ndim != 1 or len(cov_arr) != n or np.any(cov_arr <= 0.0):
            raise ValueError("coverage_series must be strictly positive and match values length.")

    neg_arr: NDArray[np.float64] | None = None
    if negative_control_series is not None:
        neg_arr = np.asarray(negative_control_series, dtype=np.float64)
        if neg_arr.ndim != 1 or len(neg_arr) != n or np.any(~np.isfinite(neg_arr)):
            raise ValueError("negative_control_series must be finite and match values length.")

    corr_arr: NDArray[np.float64] | None = None
    if corroborating_series is not None:
        corr_arr = np.asarray(corroborating_series, dtype=np.float64)
        if corr_arr.ndim != 1 or len(corr_arr) != n or np.any(~np.isfinite(corr_arr)):
            raise ValueError("corroborating_series must be finite and match values length.")

    catalog = list(DEFAULT_ADMIN_MEASUREMENT_BREAKS)
    if known_admin_breaks:
        catalog.extend(known_admin_breaks)

    break_indices, pen_val, total_cost = _run_pelt_indices(
        y,
        e,
        cost_model=cost_model,
        penalty=penalty,
        penalty_scale=penalty_scale,
        min_segment_size=min_segment_size,
    )

    # Secondary PELT runs for Gate 2 (coverage-adjusted exposure E_t * A_t) & Gate 3 (negative control)
    cov_adj_breaks: set[int] = set()
    if cov_arr is not None:
        adj_bkps, _, _ = _run_pelt_indices(
            y,
            e * cov_arr,
            cost_model=cost_model,
            penalty=penalty,
            penalty_scale=penalty_scale,
            min_segment_size=min_segment_size,
        )
        cov_adj_breaks = set(adj_bkps)

    neg_ctrl_breaks: set[int] = set()
    if neg_arr is not None:
        neg_model: Literal["poisson_deviance", "l2"] = (
            "poisson_deviance" if np.all(neg_arr >= 0.0) and cost_model == "poisson_deviance" else "l2"
        )
        nbkps, _, _ = _run_pelt_indices(
            neg_arr,
            e,
            cost_model=neg_model,
            penalty=None,
            penalty_scale=penalty_scale,
            min_segment_size=min_segment_size,
        )
        neg_ctrl_breaks = set(nbkps)

    boundaries = [0, *break_indices, n]
    attributed: list[AttributedStructuralBreak] = []

    for seg_idx, tau in enumerate(break_indices):
        pre_s, pre_e = boundaries[seg_idx], tau
        post_s, post_e = tau, boundaries[seg_idx + 2]

        pre_rate = float(np.sum(y[pre_s:pre_e]) / np.sum(e[pre_s:pre_e]))
        post_rate = float(np.sum(y[post_s:post_e]) / np.sum(e[post_s:post_e]))
        rel_change = (post_rate - pre_rate) / max(abs(pre_rate), 1e-9)
        period_lbl = resolved_periods[tau]
        yr = _extract_year_int(period_lbl)

        # Gate 1: Administrative catalog check (within +/- 1 year/period)
        gate1_match: str | None = None
        for entry in catalog:
            cat_yr = entry.get("year")
            cat_period = entry.get("period")
            if yr is not None and isinstance(cat_yr, int) and abs(yr - cat_yr) <= 1:
                gate1_match = str(entry.get("code", f"CATALOG_BREAK_{cat_yr}"))
                break
            if cat_period is not None and str(cat_period) == str(period_lbl):
                gate1_match = str(entry.get("code", f"CATALOG_BREAK_{cat_period}"))
                break

        # Gate 2: Observation-coverage denominator ratio invariance (Y_t / (E_t * A_t))
        gate2_invariant = False
        cov_shifted = False
        if cov_arr is not None:
            cov_pre = float(np.mean(cov_arr[pre_s:pre_e]))
            cov_post = float(np.mean(cov_arr[post_s:post_e]))
            cov_rel = abs(cov_post - cov_pre) / max(cov_pre, 1e-9)
            cov_shifted = cov_rel >= 0.10

            adj_pre = float(np.sum(y[pre_s:pre_e]) / np.sum((e * cov_arr)[pre_s:pre_e]))
            adj_post = float(np.sum(y[post_s:post_e]) / np.sum((e * cov_arr)[post_s:post_e]))
            adj_rel = abs(adj_post - adj_pre) / max(abs(adj_pre), 1e-9)
            no_adj_pelt_break = not any(abs(b - tau) <= 1 for b in cov_adj_breaks)

            if cov_shifted and (no_adj_pelt_break or adj_rel <= 0.35 * abs(rel_change)):
                gate2_invariant = True

        # Gate 3: Negative-control co-jump falsification
        gate3_cojump = False
        if neg_arr is not None:
            neg_pre = float(np.sum(neg_arr[pre_s:pre_e]) / np.sum(e[pre_s:pre_e]))
            neg_post = float(np.sum(neg_arr[post_s:post_e]) / np.sum(e[post_s:post_e]))
            neg_rel = (neg_post - neg_pre) / max(abs(neg_pre), 1e-9)
            has_nearby_neg_break = any(abs(b - tau) <= 1 for b in neg_ctrl_breaks)
            same_sign = (neg_rel * rel_change) > 0.0
            if (has_nearby_neg_break and same_sign) or (same_sign and abs(neg_rel) >= 0.15):
                gate3_cojump = True

        # Gate 4: Cross-modality concordance check
        gate4_concordant: bool | None = None
        if corr_arr is not None:
            c_pre = float(np.mean(corr_arr[pre_s:pre_e]))
            c_post = float(np.mean(corr_arr[post_s:post_e]))
            c_rel = (c_post - c_pre) / max(abs(c_pre), 1e-9)
            gate4_concordant = bool((c_rel * rel_change) > 0.0 and abs(c_rel) >= 0.10)

        # Classification decision algebra across all 4 Gates
        if gate2_invariant:
            classification = BreakClassification.MEASUREMENT_COVERAGE_BREAK
            rationale = (
                f"Observed jump ({rel_change:+.1%}) at {period_lbl} vanishes under observation-"
                f"coverage normalization Y_t/A_t"
                + (f" [{gate1_match}]." if gate1_match else ".")
            )
        elif gate3_cojump and gate4_concordant is not True:
            classification = BreakClassification.MEASUREMENT_COVERAGE_BREAK
            rationale = (
                f"Negative-control baseline series co-jumped simultaneously at {period_lbl}, "
                f"indicating instrument/reporting discontinuity"
                + (f" [{gate1_match}]." if gate1_match else ".")
            )
        elif gate1_match is not None and gate4_concordant is False:
            classification = BreakClassification.MEASUREMENT_COVERAGE_BREAK
            rationale = (
                f"Break aligns with cataloged administrative transition {gate1_match} and "
                f"diverges from independent cross-modality benchmark."
            )
        elif not cov_shifted and not gate3_cojump and (
            gate4_concordant is True or (gate1_match is None and gate4_concordant is not False)
        ):
            classification = BreakClassification.SUBSTANTIVE_SOCIETAL_SHIFT
            rationale = (
                f"Break ({rel_change:+.1%}) at {period_lbl} persists across stable observation "
                f"coverage with no negative-control artifact"
                + (" and positive cross-modality concordance." if gate4_concordant else ".")
            )
        else:
            classification = BreakClassification.AMBIGUOUS_CONFOUNDED_BREAK
            rationale = (
                f"Break at {period_lbl} coincides with administrative/coverage shift or lacks "
                f"cross-modality concordance needed to separate reporting from prevalence."
            )

        attributed.append(
            AttributedStructuralBreak(
                break_index=tau,
                break_period=period_lbl,
                pre_segment_rate=pre_rate,
                post_segment_rate=post_rate,
                relative_rate_change=rel_change,
                classification=classification,
                gate1_admin_catalog_match=gate1_match,
                gate2_coverage_ratio_invariant=gate2_invariant,
                gate3_negative_control_cojump=gate3_cojump,
                gate4_cross_modality_concordant=gate4_concordant,
                rationale=rationale,
            )
        )

    return StructuralBreakAnalysisResult(
        cost_model=cost_model,
        penalty_value=pen_val,
        total_penalized_cost=total_cost,
        break_indices=break_indices,
        attributed_breaks=tuple(attributed),
    )


# ---------------------------------------------------------------------------
# 3. Covariate-Adjusted Hawkes Self-Exciting Point Process (Ozaki 1979 O(N))
# ---------------------------------------------------------------------------


class HawkesProcessResult(FrozenLongitudinalModel):
    """Fitted covariate-adjusted exponential Hawkes self-exciting point process."""

    n_events: int
    horizon_start: float
    horizon_end: float
    baseline_mu0: float
    exogenous_weights_eta: tuple[float, ...]
    branching_ratio_alpha: float
    decay_rate_beta: float
    half_life: float | None
    cluster_size_multiplier: float
    log_likelihood: float
    aic: float
    meyer_ks_statistic: float
    meyer_ks_pvalue: float
    rescaled_uniforms_mean: float
    converged: bool


def hawkes_ozaki_loglik(
    timestamps: Sequence[float] | NDArray[Any],
    *,
    mu0: float,
    alpha: float,
    beta: float,
    horizon_start: float = 0.0,
    horizon_end: float | None = None,
    covariates_at_events: NDArray[np.float64] | None = None,
    covariate_integrals: NDArray[np.float64] | None = None,
    eta: Sequence[float] | NDArray[Any] | None = None,
) -> float:
    """Exact O(N) Ozaki (1979) recursive log-likelihood for an exponential Hawkes process."""
    if alpha < 0.0 or alpha >= 1.0:
        raise ValueError(f"Hawkes branching ratio alpha must lie in [0, 1), got {alpha}.")
    if mu0 <= 0.0 or beta <= 0.0:
        raise ValueError("Hawkes parameters mu0 and beta must be strictly positive (> 0).")

    t = np.asarray(timestamps, dtype=np.float64)
    if t.ndim != 1 or len(t) == 0:
        raise ValueError("timestamps must be a non-empty 1D array.")
    if np.any(np.diff(t) < 0.0):
        raise ValueError("timestamps must be sorted in non-decreasing order.")

    t_end = float(t[-1]) if horizon_end is None else float(horizon_end)
    if t_end < float(t[-1]) or float(t[0]) < horizon_start or t_end <= horizon_start:
        raise ValueError("Invalid Hawkes observation window [horizon_start, horizon_end].")

    eta_arr = np.asarray(eta, dtype=np.float64) if eta is not None else np.empty(0, dtype=np.float64)

    n = len(t)
    dt = np.diff(t)
    decays = np.exp(-beta * dt)

    r_vals = np.zeros(n, dtype=np.float64)
    for k in range(1, n):
        r_vals[k] = decays[k - 1] * (1.0 + r_vals[k - 1])

    mu_vec = np.full(n, mu0, dtype=np.float64)
    if covariates_at_events is not None and len(eta_arr) > 0:
        mu_vec = mu_vec + covariates_at_events @ eta_arr

    intensities = mu_vec + alpha * beta * r_vals
    if np.any(intensities <= 0.0):
        return -1e300

    log_sum = float(np.sum(np.log(intensities)))
    exo_int = (
        float(np.dot(covariate_integrals, eta_arr))
        if (covariate_integrals is not None and len(eta_arr) > 0)
        else 0.0
    )
    compensator = (
        mu0 * (t_end - horizon_start)
        + exo_int
        + alpha * float(np.sum(1.0 - np.exp(-beta * (t_end - t))))
    )
    return log_sum - compensator


def hawkes_bruteforce_loglik(
    timestamps: Sequence[float] | NDArray[Any],
    *,
    mu0: float,
    alpha: float,
    beta: float,
    horizon_start: float = 0.0,
    horizon_end: float | None = None,
) -> float:
    """Reference O(N^2) double-sum Hawkes log-likelihood for mathematical verification."""
    if alpha < 0.0 or alpha >= 1.0:
        raise ValueError(f"Hawkes branching ratio alpha must lie in [0, 1), got {alpha}.")
    if mu0 <= 0.0 or beta <= 0.0:
        raise ValueError("Hawkes parameters mu0 and beta must be strictly positive (> 0).")

    t = np.asarray(timestamps, dtype=np.float64)
    t_end = float(t[-1]) if horizon_end is None else float(horizon_end)
    n = len(t)
    log_sum = 0.0
    for k in range(n):
        past = t[:k]
        lam_k = mu0 + alpha * beta * float(np.sum(np.exp(-beta * (t[k] - past))))
        log_sum += math.log(lam_k)
    compensator = mu0 * (t_end - horizon_start) + alpha * float(
        np.sum(1.0 - np.exp(-beta * (t_end - t)))
    )
    return log_sum - compensator


def simulate_hawkes_ogata(
    *,
    mu0: float,
    alpha: float,
    beta: float,
    horizon_end: float,
    seed: int = 42,
) -> NDArray[np.float64]:
    """Exact Ogata (1981) modified thinning simulator for stationary exponential Hawkes process."""
    if alpha < 0.0 or alpha >= 1.0 or mu0 <= 0.0 or beta <= 0.0 or horizon_end <= 0.0:
        raise ValueError("Invalid parameters for stationary Hawkes simulation.")

    rng = np.random.default_rng(seed)
    events: list[float] = []
    s = 0.0
    amp = 0.0

    while s < horizon_end:
        lam_bar = mu0 + alpha * beta * amp
        wait = float(rng.exponential(1.0 / lam_bar))
        s_cand = s + wait
        if s_cand > horizon_end:
            break
        amp_cand = amp * math.exp(-beta * wait)
        lam_cand = mu0 + alpha * beta * amp_cand
        if float(rng.uniform(0.0, 1.0)) * lam_bar <= lam_cand:
            events.append(s_cand)
            amp = amp_cand + 1.0
        else:
            amp = amp_cand
        s = s_cand

    return np.asarray(events, dtype=np.float64)


def _compute_meyer_rescaled_increments(
    t: NDArray[np.float64],
    *,
    mu0: float,
    eta: NDArray[np.float64],
    alpha: float,
    beta: float,
    horizon_start: float,
    covariates_at_events: NDArray[np.float64] | None,
) -> NDArray[np.float64]:
    """Compute exact inter-event compensator integrals Lambda(t_{k-1}, t_k) in O(N) time."""
    n = len(t)
    taus = np.zeros(n, dtype=np.float64)
    amp_prev = 0.0  # A(k-1) = sum_{j<=k-1} exp(-beta*(t_{k-1} - t_j))
    t_prev = horizon_start

    for k in range(n):
        dt_k = float(t[k] - t_prev)
        base_int = mu0 * dt_k
        if covariates_at_events is not None and len(eta) > 0:
            if k == 0:
                z_mid = covariates_at_events[0]
            else:
                z_mid = 0.5 * (covariates_at_events[k - 1] + covariates_at_events[k])
            base_int += float(np.dot(z_mid, eta)) * dt_k

        decay_k = math.exp(-beta * dt_k)
        excit_int = alpha * amp_prev * (1.0 - decay_k)
        taus[k] = max(0.0, base_int + excit_int)

        amp_prev = amp_prev * decay_k + 1.0
        t_prev = float(t[k])

    return taus


def fit_hawkes_contagion_process(
    timestamps: Sequence[float] | NDArray[Any],
    *,
    horizon_start: float = 0.0,
    horizon_end: float | None = None,
    covariates_at_events: Sequence[Sequence[float]] | NDArray[Any] | None = None,
    covariate_integrals: Sequence[float] | NDArray[Any] | None = None,
) -> HawkesProcessResult:
    """Fit covariate-adjusted exponential Hawkes self-exciting point process via exact O(N)
    Ozaki recursion and evaluate Meyer Random Time-Change Kolmogorov-Smirnov goodness-of-fit.
    """
    t = np.sort(np.asarray(timestamps, dtype=np.float64))
    if t.ndim != 1 or len(t) < 5:
        raise ValueError("fit_hawkes_contagion_process requires at least 5 event timestamps.")
    if np.any(~np.isfinite(t)):
        raise ValueError("timestamps must be finite.")

    t_end = float(t[-1]) if horizon_end is None else float(horizon_end)
    if t_end <= horizon_start or float(t[0]) < horizon_start or t_end < float(t[-1]):
        raise ValueError("Invalid observation horizon [horizon_start, horizon_end] for timestamps.")

    n = len(t)
    z_mat: NDArray[np.float64] | None = None
    z_int: NDArray[np.float64] | None = None
    k_cov = 0

    if covariates_at_events is not None:
        z_mat = np.asarray(covariates_at_events, dtype=np.float64)
        if z_mat.ndim == 1:
            z_mat = z_mat.reshape(-1, 1)
        if z_mat.shape[0] != n or np.any(~np.isfinite(z_mat)) or np.any(z_mat < 0.0):
            raise ValueError(
                "covariates_at_events must have shape (N, K) with finite non-negative entries."
            )
        k_cov = int(z_mat.shape[1])
        if covariate_integrals is not None:
            z_int = np.asarray(covariate_integrals, dtype=np.float64)
            if z_int.ndim != 1 or len(z_int) != k_cov or np.any(z_int < 0.0):
                raise ValueError("covariate_integrals must be a non-negative 1D vector of length K.")
        else:
            # Deterministic trapezoidal integration across [horizon_start, t_end]
            grid_t = np.concatenate(([horizon_start], t, [t_end]))
            grid_z = np.vstack((z_mat[0:1], z_mat, z_mat[-1:]))
            z_int = np.trapezoid(grid_z, x=grid_t, axis=0)

    duration = max(t_end - horizon_start, 1e-6)
    mean_rate = n / duration
    pos_diffs = np.diff(t)
    pos_diffs = pos_diffs[pos_diffs > 0.0]
    mean_dt = float(np.mean(pos_diffs)) if len(pos_diffs) > 0 else duration / n

    bounds: list[tuple[float, float]] = [
        (max(1e-6, 1e-4 * mean_rate), 1e3 * mean_rate),  # mu0
        (0.0, 0.995),  # alpha in [0, 1)
        (max(1e-4, 1e-3 / max(duration, 1.0)), 1e3 / max(mean_dt, 1e-6)),  # beta
    ]
    for _ in range(k_cov):
        bounds.append((0.0, 1e3 * mean_rate))

    def objective(theta: NDArray[np.float64]) -> float:
        mu0_c = float(theta[0])
        alpha_c = float(theta[1])
        beta_c = float(theta[2])
        eta_c = theta[3:] if k_cov > 0 else None
        ll = hawkes_ozaki_loglik(
            t,
            mu0=mu0_c,
            alpha=alpha_c,
            beta=beta_c,
            horizon_start=horizon_start,
            horizon_end=t_end,
            covariates_at_events=z_mat,
            covariate_integrals=z_int,
            eta=eta_c,
        )
        return -ll

    starts = [
        [0.7 * mean_rate, 0.15, 1.0 / max(mean_dt, 1e-4), *([0.05 * mean_rate] * k_cov)],
        [0.5 * mean_rate, 0.45, 2.0 / max(mean_dt, 1e-4), *([0.10 * mean_rate] * k_cov)],
        [0.9 * mean_rate, 0.02, 0.5 / max(mean_dt, 1e-4), *([0.01 * mean_rate] * k_cov)],
    ]

    best_res: optimize.OptimizeResult | None = None
    for s0 in starts:
        clipped_s0 = np.array(
            [min(max(val, b[0]), b[1]) for val, b in zip(s0, bounds, strict=True)],
            dtype=np.float64,
        )
        res = optimize.minimize(objective, clipped_s0, method="L-BFGS-B", bounds=bounds)
        if best_res is None or float(res.fun) < float(best_res.fun):
            best_res = res

    assert best_res is not None
    opt_x = np.asarray(best_res.x, dtype=np.float64)
    mu0_hat = float(opt_x[0])
    alpha_hat = float(opt_x[1])
    beta_hat = float(opt_x[2])
    eta_hat = opt_x[3:] if k_cov > 0 else np.empty(0, dtype=np.float64)
    max_ll = -float(best_res.fun)
    k_total_params = 3 + k_cov
    aic_val = -2.0 * max_ll + 2.0 * k_total_params

    taus = _compute_meyer_rescaled_increments(
        t,
        mu0=mu0_hat,
        eta=eta_hat,
        alpha=alpha_hat,
        beta=beta_hat,
        horizon_start=horizon_start,
        covariates_at_events=z_mat,
    )
    uniforms = 1.0 - np.exp(-taus)
    ks_res = stats.kstest(uniforms, "uniform")

    return HawkesProcessResult(
        n_events=n,
        horizon_start=horizon_start,
        horizon_end=t_end,
        baseline_mu0=mu0_hat,
        exogenous_weights_eta=tuple(float(v) for v in eta_hat),
        branching_ratio_alpha=alpha_hat,
        decay_rate_beta=beta_hat,
        half_life=(math.log(2.0) / beta_hat) if alpha_hat > 1e-6 else None,
        cluster_size_multiplier=1.0 / (1.0 - alpha_hat),
        log_likelihood=max_ll,
        aic=aic_val,
        meyer_ks_statistic=float(ks_res.statistic),
        meyer_ks_pvalue=float(ks_res.pvalue),
        rescaled_uniforms_mean=float(np.mean(uniforms)),
        converged=bool(best_res.success),
    )
