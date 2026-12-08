"""Abstention-First 5-Stage Forecast Eligibility Gate, Rolling-Origin Cross-Validation,
Strictly Proper Scoring Rules (CRPS & Winkler Interval Score), and Immutable Forecast
Pre-Registration Ledger for Sonderance Societal Dynamics Engine.
"""

from __future__ import annotations

import math
import re
import uuid
from collections.abc import Sequence
from enum import StrEnum
from typing import Any, Literal

import numpy as np
from numpy.typing import NDArray
from pydantic import BaseModel, ConfigDict
from scipy import stats
from sqlalchemy.orm import Session

from sonderance.config import get_settings
from sonderance.dynamics.longitudinal import (
    BreakClassification,
    detect_and_attribute_structural_breaks,
)
from sonderance.dynamics.measurement import manski_missing_data_bounds
from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.ids import ArkObjectKind, canonical_sha256, mint_ark, new_uuid7
from sonderance.kernel.lineage import add_lineage_dependency, register_lineage_node
from sonderance.kernel.models import ForecastRegistration, StatisticalDataset


class FrozenForecastModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class FailedForecastGateCode(StrEnum):
    """Canonical rejection codes of the 5-Stage ForecastEligibilityGate."""

    GATE_1_UNIDENTIFIED_REPORTING_DYNAMICS = "GATE_1_UNIDENTIFIED_REPORTING_DYNAMICS"
    GATE_2_ETHICAL_PERFORMATIVITY_AND_STIGMA_RISK = "GATE_2_ETHICAL_PERFORMATIVITY_AND_STIGMA_RISK"
    GATE_3_STRUCTURAL_REGIME_OR_TAXONOMY_BREAK = "GATE_3_STRUCTURAL_REGIME_OR_TAXONOMY_BREAK"
    GATE_4_FAILED_OUT_OF_SAMPLE_CALIBRATION = "GATE_4_FAILED_OUT_OF_SAMPLE_CALIBRATION"


class ForecastOutputMode(StrEnum):
    """Permitted output mode determined by Gates 1-5."""

    ABSTAINED = "ABSTAINED"
    PARTIAL_ID_MANSKI_BOUNDS = "PARTIAL_ID_MANSKI_BOUNDS"
    CALIBRATED_QUANTILE_FORECAST = "CALIBRATED_QUANTILE_FORECAST"


# ---------------------------------------------------------------------------
# 1. Strictly Proper Scoring Rules (Gneiting & Raftery 2007, JASA)
# ---------------------------------------------------------------------------


def crps_ensemble(
    ensemble_draws: Sequence[float] | NDArray[Any],
    realized: float,
) -> float:
    """Exact O(M log M) Continuous Ranked Probability Score for an empirical ensemble F_M.

    CRPS(F_M, y) = (1/M) sum_i |x_{(i)} - y| - (1/M^2) sum_i (2i - 1 - M) x_{(i)}
    (1-indexed i = 1..M). Negatively oriented: lower is strictly better.
    """
    x = np.sort(np.asarray(ensemble_draws, dtype=np.float64))
    m = len(x)
    if m == 0:
        raise ValueError("ensemble_draws cannot be empty.")
    y = float(realized)
    idx_1based = np.arange(1, m + 1, dtype=np.float64)
    term1 = float(np.mean(np.abs(x - y)))
    term2 = float(np.sum((2.0 * idx_1based - 1.0 - m) * x)) / (m * m)
    return max(0.0, term1 - term2)


def winkler_interval_score(
    lower: float,
    upper: float,
    realized: float,
    *,
    alpha: float = 0.05,
) -> float:
    """Winkler (1972) / Gneiting & Raftery (2007) strictly proper central (1-alpha) interval score."""
    if not (0.0 < alpha < 1.0):
        raise ValueError(f"alpha must lie in (0, 1), got {alpha}.")
    if lower > upper:
        raise ValueError(f"Interval lower ({lower}) cannot exceed upper ({upper}).")
    width = upper - lower
    if realized < lower:
        return width + (2.0 / alpha) * (lower - realized)
    if realized > upper:
        return width + (2.0 / alpha) * (realized - upper)
    return width


# ---------------------------------------------------------------------------
# 2. Zero-Lookahead Candidate & Baseline Probabilistic Time-Series Models
# ---------------------------------------------------------------------------


def _stratified_negbin_or_poisson_draws(
    mean_val: float,
    var_val: float,
    n_grid: int = 399,
) -> NDArray[np.float64]:
    """Generate deterministic stratified quantile draws from matched Poisson / NegBin."""
    mu = max(float(mean_val), 1e-3)
    probs = (np.arange(1, n_grid + 1, dtype=np.float64) - 0.5) / n_grid
    if var_val <= mu * 1.02:
        return np.asarray(stats.poisson.ppf(probs, mu=mu), dtype=np.float64)
    p_nb = min(max(mu / var_val, 1e-5), 1.0 - 1e-5)
    n_nb = max((mu * mu) / max(var_val - mu, 1e-6), 1e-3)
    return np.asarray(stats.nbinom.ppf(probs, n=n_nb, p=p_nb), dtype=np.float64)


def _stratified_gaussian_draws(
    mean_val: float,
    sd_val: float,
    *,
    non_negative: bool = True,
    n_grid: int = 399,
) -> NDArray[np.float64]:
    probs = (np.arange(1, n_grid + 1, dtype=np.float64) - 0.5) / n_grid
    sd = max(float(sd_val), 1e-6)
    draws = float(mean_val) + sd * stats.norm.ppf(probs)
    if non_negative:
        draws = np.maximum(0.0, draws)
    return np.asarray(draws, dtype=np.float64)


def forecast_seasonal_naive(
    train_y: NDArray[np.float64],
    horizon: int,
    *,
    seasonal_period: int = 1,
) -> list[NDArray[np.float64]]:
    """Deterministic Seasonal Naive baseline trained strictly on `train_y`."""
    n = len(train_y)
    m = max(1, int(seasonal_period))
    non_neg = bool(np.all(train_y >= 0.0))

    if n > m:
        s_diffs = train_y[m:] - train_y[:-m]
        sigma_d = max(float(np.std(s_diffs, ddof=1)) if len(s_diffs) > 1 else float(np.abs(s_diffs[0])), 1e-3)
    else:
        diffs = np.diff(train_y)
        sigma_d = max(float(np.std(diffs, ddof=1)) if len(diffs) > 1 else 1.0, 1e-3)

    ensembles: list[NDArray[np.float64]] = []
    for h in range(1, horizon + 1):
        lag_steps = m * (((h - 1) // m) + 1)
        ref_idx = max(0, n - lag_steps)
        pt = float(train_y[ref_idx])
        cycles_ahead = ((h - 1) // m) + 1
        sd_h = sigma_d * math.sqrt(float(cycles_ahead))
        ensembles.append(_stratified_gaussian_draws(pt, sd_h, non_negative=non_neg))
    return ensembles


def forecast_drift_baseline(
    train_y: NDArray[np.float64],
    horizon: int,
) -> list[NDArray[np.float64]]:
    """Deterministic Random-Walk-with-Drift baseline trained strictly on `train_y`."""
    n = len(train_y)
    non_neg = bool(np.all(train_y >= 0.0))
    diffs = np.diff(train_y)
    drift = float(train_y[-1] - train_y[0]) / max(1, n - 1)
    resid = diffs - drift
    sigma = max(float(np.std(resid, ddof=1)) if len(resid) > 1 else 1.0, 1e-3)

    ensembles: list[NDArray[np.float64]] = []
    for h in range(1, horizon + 1):
        pt = float(train_y[-1]) + h * drift
        sd_h = sigma * math.sqrt(h * (1.0 + h / max(1.0, float(n - 1))))
        ensembles.append(_stratified_gaussian_draws(pt, sd_h, non_negative=non_neg))
    return ensembles


class DampedPoissonStateModel:
    """Zero-lookahead damped log-linear + seasonal harmonic count state model with
    in-fold overdispersion & parameter uncertainty propagation.
    """

    def __init__(
        self,
        *,
        seasonal_period: int = 1,
        damping_phi: float = 0.90,
        dispersion_scale: float = 1.0,
    ) -> None:
        self.seasonal_period = max(1, seasonal_period)
        self.damping_phi = min(max(damping_phi, 0.50), 1.0)
        self.dispersion_scale = max(dispersion_scale, 1e-3)

    def fit_predict(
        self,
        train_y: NDArray[np.float64],
        horizon: int,
    ) -> list[NDArray[np.float64]]:
        n = len(train_y)
        y_pos = np.maximum(train_y, 0.0)
        t_idx = np.arange(n, dtype=np.float64)
        t_centered = t_idx - (n - 1.0)

        cols = [np.ones(n, dtype=np.float64), t_centered]
        m = self.seasonal_period
        if m >= 2 and n >= 2 * m:
            omega = 2.0 * math.pi / m
            cols.append(np.sin(omega * t_idx))
            cols.append(np.cos(omega * t_idx))
            if m >= 4 and n >= 3 * m:
                cols.append(np.sin(2.0 * omega * t_idx))
                cols.append(np.cos(2.0 * omega * t_idx))

        x_mat = np.column_stack(cols)
        k_p = x_mat.shape[1]

        # Fit weighted log-link IRLS / Poisson regression with ridge stabilization
        log_y = np.log(np.maximum(y_pos, 0.35))
        w_init = np.maximum(y_pos, 1.0)
        xtwx = (x_mat.T * w_init) @ x_mat + 1e-4 * np.eye(k_p)
        beta = np.linalg.solve(xtwx, x_mat.T @ (w_init * log_y))

        for _ in range(12):
            eta = np.clip(x_mat @ beta, -10.0, 14.0)
            mu = np.exp(eta)
            z_work = eta + (y_pos - mu) / np.maximum(mu, 1e-4)
            xtwx = (x_mat.T * mu) @ x_mat + 1e-4 * np.eye(k_p)
            beta_new = np.linalg.solve(xtwx, x_mat.T @ (mu * z_work))
            if float(np.max(np.abs(beta_new - beta))) < 1e-8:
                beta = beta_new
                break
            beta = beta_new

        eta_fit = np.clip(x_mat @ beta, -10.0, 14.0)
        mu_fit = np.exp(eta_fit)
        dof = max(1, n - k_p)
        pearson_chi2 = float(np.sum(((y_pos - mu_fit) ** 2) / np.maximum(mu_fit, 0.5)))
        kappa = max(1.0, pearson_chi2 / dof) * self.dispersion_scale
        cov_beta = kappa * np.linalg.inv((x_mat.T * np.maximum(mu_fit, 0.5)) @ x_mat + 1e-4 * np.eye(k_p))

        ensembles: list[NDArray[np.float64]] = []
        phi = self.damping_phi
        for h in range(1, horizon + 1):
            t_fut = float((n - 1) + h)
            if abs(1.0 - phi) < 1e-6:
                damped_step = float(h)
            else:
                damped_step = phi * (1.0 - (phi**h)) / (1.0 - phi)

            x_h_list = [1.0, damped_step]
            if m >= 2 and n >= 2 * m:
                omega = 2.0 * math.pi / m
                x_h_list.append(math.sin(omega * t_fut))
                x_h_list.append(math.cos(omega * t_fut))
                if m >= 4 and n >= 3 * m:
                    x_h_list.append(math.sin(2.0 * omega * t_fut))
                    x_h_list.append(math.cos(2.0 * omega * t_fut))
            x_h = np.asarray(x_h_list, dtype=np.float64)

            eta_h = float(np.clip(np.dot(x_h, beta), -10.0, 14.0))
            var_eta_h = max(0.0, float(x_h.T @ cov_beta @ x_h)) * self.dispersion_scale

            mu_h = math.exp(eta_h + 0.5 * min(var_eta_h, 4.0))
            var_h = kappa * mu_h + (math.exp(min(var_eta_h, 4.0)) - 1.0) * (mu_h**2)
            ensembles.append(_stratified_negbin_or_poisson_draws(mu_h, max(var_h, 1e-4)))

        return ensembles


class LinearTrendGLM:
    """Zero-lookahead Gaussian linear trend + harmonic seasonal model with exact Student-t
    out-of-sample predictive intervals.
    """

    def __init__(
        self,
        *,
        seasonal_period: int = 1,
        dispersion_scale: float = 1.0,
    ) -> None:
        self.seasonal_period = max(1, seasonal_period)
        self.dispersion_scale = max(dispersion_scale, 1e-3)

    def fit_predict(
        self,
        train_y: NDArray[np.float64],
        horizon: int,
    ) -> list[NDArray[np.float64]]:
        n = len(train_y)
        non_neg = bool(np.all(train_y >= 0.0))
        t_idx = np.arange(n, dtype=np.float64)

        cols = [np.ones(n, dtype=np.float64), t_idx]
        m = self.seasonal_period
        if m >= 2 and n >= 2 * m:
            omega = 2.0 * math.pi / m
            cols.append(np.sin(omega * t_idx))
            cols.append(np.cos(omega * t_idx))

        x_mat = np.column_stack(cols)
        k_p = x_mat.shape[1]
        xtx_inv = np.linalg.inv(x_mat.T @ x_mat + 1e-6 * np.eye(k_p))
        beta = xtx_inv @ (x_mat.T @ train_y)
        resid = train_y - (x_mat @ beta)
        dof = max(2, n - k_p)
        s2 = max(float(np.sum(resid**2)) / dof, 1e-8)

        probs = (np.arange(1, 400, dtype=np.float64) - 0.5) / 399.0
        t_quants = stats.t.ppf(probs, df=dof)

        ensembles: list[NDArray[np.float64]] = []
        for h in range(1, horizon + 1):
            t_fut = float((n - 1) + h)
            xh_list = [1.0, t_fut]
            if m >= 2 and n >= 2 * m:
                omega = 2.0 * math.pi / m
                xh_list.append(math.sin(omega * t_fut))
                xh_list.append(math.cos(omega * t_fut))
            xh = np.asarray(xh_list, dtype=np.float64)
            mean_h = float(np.dot(xh, beta))
            pred_sd = math.sqrt(s2 * (1.0 + float(xh.T @ xtx_inv @ xh))) * math.sqrt(
                self.dispersion_scale
            )
            draws = mean_h + pred_sd * t_quants
            if non_neg:
                draws = np.maximum(0.0, draws)
            ensembles.append(np.asarray(draws, dtype=np.float64))
        return ensembles


# ---------------------------------------------------------------------------
# 3. 5-Stage ForecastEligibilityGate
# ---------------------------------------------------------------------------


_SUB_COUNTY_STIGMA_GRANULARITY_RE = re.compile(
    r"\b(neighborhood|ward|precinct|census[_\s-]*tract|tract|block|street|parcel|"
    r"intersection|hotspot|hot[_\s-]*spot|camp[_\s-]*sector)\b",
    re.IGNORECASE,
)

_PUNITIVE_OR_STIGMA_TARGET_RE = re.compile(
    r"\b(patrol|policing|police[_\s-]*deployment|enforcement[_\s-]*allocation|"
    r"demographic[_\s-]*risk|dangerousness|recidivism|redlining|credit[_\s-]*risk|"
    r"neighborhood[_\s-]*(?:conflict|crime|stigma|violence)[_\s-]*risk)\b",
    re.IGNORECASE,
)

_UNANCHORED_SINGLE_SOURCE_MODALITIES = frozenset(
    {
        "ADMINISTRATIVE_POLICE",
        "ARCHIVAL_EXTRACTION",
        "COMMUNITY_SELF_REPORT",
    }
)


class ForecastQuantileInterval(FrozenForecastModel):
    """Calibrated predictive quantile interval at step h (emitted ONLY when all 5 gates pass)."""

    horizon_step: int
    q025: float
    q10: float
    q25: float
    q50: float
    q75: float
    q90: float
    q975: float


class ManskiForecastFallbackBound(FrozenForecastModel):
    """Partial-identification Manski bound bracket [lower, upper] without central point prediction."""

    horizon_or_period: str
    gamma_lower: float
    gamma_upper: float
    bound_lower: float
    bound_upper: float
    forbid_central_point_line: bool = True


class RollingOriginScorecard(FrozenForecastModel):
    """Out-of-sample rolling-origin cross-validation metrics."""

    n_origins: int
    n_evaluations: int
    candidate_crps: float
    seasonal_naive_crps: float
    drift_crps: float
    winkler_80: float
    winkler_95: float
    empirical_coverage_80: float
    empirical_coverage_95: float


class ForecastGateDecision(FrozenForecastModel):
    """Result of the 5-Stage ForecastEligibilityGate."""

    eligibility_gate_passed: bool
    output_mode: ForecastOutputMode
    failed_gate_code: FailedForecastGateCode | None
    abstention_rationale: str | None
    scorecard: RollingOriginScorecard | None
    forecast_intervals: tuple[ForecastQuantileInterval, ...]
    manski_bounds_fallback: tuple[ManskiForecastFallbackBound, ...]
    invalidation_conditions: tuple[str, ...]
    limitations: tuple[str, ...]


def _run_rolling_origin_cv(
    y: NDArray[np.float64],
    *,
    horizon: int,
    model_family: Literal["damped_poisson_state", "linear_trend_glm"],
    seasonal_period: int,
    dispersion_scale: float,
) -> RollingOriginScorecard:
    n = len(y)
    min_train = max(12, 2 * seasonal_period, n - max(8, min(14, n // 2)))
    if min_train > n - horizon:
        min_train = max(8, n - horizon - 3)

    origins = list(range(min_train, n - horizon + 1))
    if not origins:
        origins = [max(4, n - horizon)]

    cand_crps_vals: list[float] = []
    sn_crps_vals: list[float] = []
    dr_crps_vals: list[float] = []
    wink80_vals: list[float] = []
    wink95_vals: list[float] = []
    cov80_hits: list[float] = []
    cov95_hits: list[float] = []

    cand_model: DampedPoissonStateModel | LinearTrendGLM = (
        DampedPoissonStateModel(
            seasonal_period=seasonal_period, dispersion_scale=dispersion_scale
        )
        if model_family == "damped_poisson_state"
        else LinearTrendGLM(
            seasonal_period=seasonal_period, dispersion_scale=dispersion_scale
        )
    )

    for orig in origins:
        # STRICT CAUSAL PREFIX SLICE: zero future data beyond `orig` touches any estimator!
        train_slice = y[:orig].copy()
        cand_ens = cand_model.fit_predict(train_slice, horizon)
        sn_ens = forecast_seasonal_naive(train_slice, horizon, seasonal_period=seasonal_period)
        dr_ens = forecast_drift_baseline(train_slice, horizon)

        for step_idx in range(horizon):
            y_real = float(y[orig + step_idx])
            c_draws = cand_ens[step_idx]
            cand_crps_vals.append(crps_ensemble(c_draws, y_real))
            sn_crps_vals.append(crps_ensemble(sn_ens[step_idx], y_real))
            dr_crps_vals.append(crps_ensemble(dr_ens[step_idx], y_real))

            l80, u80 = float(np.quantile(c_draws, 0.10)), float(np.quantile(c_draws, 0.90))
            l95, u95 = float(np.quantile(c_draws, 0.025)), float(np.quantile(c_draws, 0.975))

            wink80_vals.append(winkler_interval_score(l80, u80, y_real, alpha=0.20))
            wink95_vals.append(winkler_interval_score(l95, u95, y_real, alpha=0.05))
            cov80_hits.append(1.0 if (l80 <= y_real <= u80) else 0.0)
            cov95_hits.append(1.0 if (l95 <= y_real <= u95) else 0.0)

    return RollingOriginScorecard(
        n_origins=len(origins),
        n_evaluations=len(cand_crps_vals),
        candidate_crps=float(np.mean(cand_crps_vals)),
        seasonal_naive_crps=float(np.mean(sn_crps_vals)),
        drift_crps=float(np.mean(dr_crps_vals)),
        winkler_80=float(np.mean(wink80_vals)),
        winkler_95=float(np.mean(wink95_vals)),
        empirical_coverage_80=float(np.mean(cov80_hits)),
        empirical_coverage_95=float(np.mean(cov95_hits)),
    )


def _build_manski_fallback_from_recent(
    y: NDArray[np.float64],
    gamma_grid: Sequence[float] = (0.15, 0.25, 0.50, 0.75, 1.0),
) -> tuple[ManskiForecastFallbackBound, ...]:
    recent_val = max(0.0, float(np.mean(y[-min(4, len(y)) :])))
    mb = manski_missing_data_bounds(
        mean_observed=1.0,
        p_observed=1.0,
        y_min=0.0,
        y_max=1.0,
        observed_incidence=recent_val,
        gamma_grid=gamma_grid,
    )
    return tuple(
        ManskiForecastFallbackBound(
            horizon_or_period=f"trailing_baseline_gamma_{pt.gamma:.2f}",
            gamma_lower=pt.gamma,
            gamma_upper=1.0,
            bound_lower=pt.lower_incidence,
            bound_upper=pt.upper_incidence,
            forbid_central_point_line=True,
        )
        for pt in mb.reporting_sensitivity_grid
    )


def evaluate_forecast_eligibility(
    values: Sequence[float] | NDArray[Any],
    *,
    target_quantity: str,
    geographic_scope: str,
    source_modality: str = "PROBABILITY_SURVEY",
    ascertainment_audited: bool = False,
    reporting_rate_bounds: tuple[float, float] | None = None,
    agency_coverage_series: Sequence[float] | NDArray[Any] | None = None,
    periods: Sequence[int | str] | None = None,
    horizon_periods: int = 4,
    seasonal_period: int = 1,
    model_family: Literal["damped_poisson_state", "linear_trend_glm"] = "damped_poisson_state",
    dispersion_scale: float = 1.0,
    has_unbridged_regime_break: bool = False,
) -> ForecastGateDecision:
    """Sequentially evaluate all 5 stages of the Sonderance ForecastEligibilityGate.

    Abstains with zero forecasted point/fan numbers whenever reporting dynamics are
    unidentified (Gate 1), performative/stigmatizing harm risks apply (Gate 2), sample
    length/sparsity/regime stability fails (Gate 3), or rolling-origin out-of-sample
    CRPS/coverage fails against SeasonalNaive and Drift baselines (Gate 4).
    """
    if horizon_periods < 1:
        raise ValueError("horizon_periods must be >= 1.")

    y = np.asarray(values, dtype=np.float64)
    if y.ndim != 1 or len(y) == 0 or np.any(~np.isfinite(y)):
        raise ValueError("values must be a non-empty finite 1D sequence.")

    cov_arr: NDArray[np.float64] | None = None
    if agency_coverage_series is not None:
        cov_arr = np.asarray(agency_coverage_series, dtype=np.float64)
        if cov_arr.ndim != 1 or len(cov_arr) != len(y) or np.any(cov_arr <= 0.0):
            raise ValueError("agency_coverage_series must be strictly positive and match values.")

    default_invalidation = (
        "Statutory redefinition of offense/construct taxonomy.",
        "Agency reporting participation drop > 10% within target jurisdiction.",
        "Upstream source or dataset revision triggering STALE_DEPENDENCY in Lineage DAG.",
    )

    # ------------------------------------------------------------------
    # GATE 2 & ETHICAL SCREEN FIRST OR GATE 1 FIRST?
    # Follow exact 5-Stage sequential order (Gate 1 -> Gate 2 -> Gate 3 -> Gate 4 -> Gate 5),
    # checking Gate 2 immediately after Gate 1!
    # ------------------------------------------------------------------

    # GATE 1: Ascertainment & Reporting Completeness
    modality_upper = source_modality.strip().upper()
    has_variable_unanchored_coverage = False
    if cov_arr is not None and not ascertainment_audited and reporting_rate_bounds is None:
        cov_span = float(np.max(cov_arr) - np.min(cov_arr))
        if cov_span > 0.10 or float(np.min(cov_arr)) < 0.85:
            has_variable_unanchored_coverage = True

    is_unanchored_modality = (
        modality_upper in _UNANCHORED_SINGLE_SOURCE_MODALITIES
        and not ascertainment_audited
        and reporting_rate_bounds is None
    )

    if is_unanchored_modality or has_variable_unanchored_coverage:
        fallback = _build_manski_fallback_from_recent(y)
        return ForecastGateDecision(
            eligibility_gate_passed=False,
            output_mode=ForecastOutputMode.ABSTAINED,
            failed_gate_code=FailedForecastGateCode.GATE_1_UNIDENTIFIED_REPORTING_DYNAMICS,
            abstention_rationale=(
                f"ABSTAIN [GATE 1]: Observed series ({modality_upper}) conflates latent societal "
                f"prevalence Y* with unanchored reporting/agency participation p_t "
                f"(Stoner et al. 2019; Knox, Lowe, & Mummolo 2020). Returning nonparametric "
                f"Manski underreporting sensitivity bounds instead of parametric forecasts."
            ),
            scorecard=None,
            forecast_intervals=(),
            manski_bounds_fallback=fallback,
            invalidation_conditions=default_invalidation,
            limitations=(
                "Point/fan forecasting blocked due to likelihood non-identifiability of Y* vs p_t.",
            ),
        )

    # GATE 2: Performativity & Stigmatization Screen (Lum & Isaac 2016)
    combined_scope_target = f"{geographic_scope} || {target_quantity}"
    if _SUB_COUNTY_STIGMA_GRANULARITY_RE.search(geographic_scope) or _PUNITIVE_OR_STIGMA_TARGET_RE.search(
        combined_scope_target
    ):
        return ForecastGateDecision(
            eligibility_gate_passed=False,
            output_mode=ForecastOutputMode.ABSTAINED,
            failed_gate_code=FailedForecastGateCode.GATE_2_ETHICAL_PERFORMATIVITY_AND_STIGMA_RISK,
            abstention_rationale=(
                f"ABSTAIN [GATE 2]: Sub-county spatial granularity ({geographic_scope!r}) or "
                f"punitive/stigmatizing target ({target_quantity!r}) creates runaway enforcement "
                f"and neighborhood redlining feedback loops (Lum & Isaac 2016)."
            ),
            scorecard=None,
            forecast_intervals=(),
            manski_bounds_fallback=(),
            invalidation_conditions=default_invalidation,
            limitations=("Forecast refused under Gate 2 ethical performativity & harm screen.",),
        )

    # GATE 3: Regime Stability & Sample Adequacy (T >= 24, <80% zeros, no trailing break)
    n_obs = len(y)
    zero_share = float(np.mean(np.abs(y) < 1e-12))
    trailing_window = max(6, 2 * seasonal_period)

    trailing_cov_jump = False
    if cov_arr is not None and n_obs >= 6:
        tail_cov = cov_arr[-min(n_obs, trailing_window) :]
        rel_cov_drop = (float(np.max(tail_cov)) - float(np.min(tail_cov))) / max(
            float(np.max(tail_cov)), 1e-9
        )
        if rel_cov_drop > 0.10:
            trailing_cov_jump = True

    trailing_pelt_measurement_break = False
    if n_obs >= 8 and not has_unbridged_regime_break and not trailing_cov_jump:
        cost_m: Literal["poisson_deviance", "l2"] = (
            "poisson_deviance" if np.all(y >= 0.0) else "l2"
        )
        sb = detect_and_attribute_structural_breaks(
            y,
            periods=periods,
            coverage_series=cov_arr,
            cost_model=cost_m,
            min_segment_size=2,
        )
        for brk in sb.attributed_breaks:
            if (n_obs - brk.break_index) <= trailing_window and brk.classification in {
                BreakClassification.MEASUREMENT_COVERAGE_BREAK,
                BreakClassification.AMBIGUOUS_CONFOUNDED_BREAK,
            }:
                trailing_pelt_measurement_break = True
                break

    if (
        n_obs < 24
        or zero_share >= 0.80
        or has_unbridged_regime_break
        or trailing_cov_jump
        or trailing_pelt_measurement_break
    ):
        reasons: list[str] = []
        if n_obs < 24:
            reasons.append(f"insufficient sample length T={n_obs} < 24")
        if zero_share >= 0.80:
            reasons.append(f"extreme zero-sparsity ({zero_share:.1%} >= 80%)")
        if has_unbridged_regime_break or trailing_cov_jump or trailing_pelt_measurement_break:
            reasons.append("unbridged structural/measurement break in trailing window")
        return ForecastGateDecision(
            eligibility_gate_passed=False,
            output_mode=ForecastOutputMode.ABSTAINED,
            failed_gate_code=FailedForecastGateCode.GATE_3_STRUCTURAL_REGIME_OR_TAXONOMY_BREAK,
            abstention_rationale=(
                f"ABSTAIN [GATE 3]: Series failed regime stability / sample adequacy check: "
                f"{'; '.join(reasons)}."
            ),
            scorecard=None,
            forecast_intervals=(),
            manski_bounds_fallback=(),
            invalidation_conditions=default_invalidation,
            limitations=("Historical variance lacks out-of-regime predictive validity.",),
        )

    # GATE 4: Rolling-Origin Time-Series Cross-Validation Benchmark
    scorecard = _run_rolling_origin_cv(
        y,
        horizon=horizon_periods,
        model_family=model_family,
        seasonal_period=seasonal_period,
        dispersion_scale=dispersion_scale,
    )
    best_naive_crps = min(scorecard.seasonal_naive_crps, scorecard.drift_crps)
    beats_naive = scorecard.candidate_crps <= best_naive_crps
    calibrated_80 = 0.65 <= scorecard.empirical_coverage_80 <= 0.99
    calibrated_95 = 0.80 <= scorecard.empirical_coverage_95 <= 1.00

    if not (beats_naive and calibrated_80 and calibrated_95):
        fail_notes: list[str] = []
        if not beats_naive:
            fail_notes.append(
                f"candidate CRPS ({scorecard.candidate_crps:.4f}) worse than naive baseline "
                f"({best_naive_crps:.4f})"
            )
        if not calibrated_80:
            fail_notes.append(
                f"empirical 80% coverage ({scorecard.empirical_coverage_80:.1%}) outside [65%, 99%]"
            )
        if not calibrated_95:
            fail_notes.append(
                f"empirical 95% coverage ({scorecard.empirical_coverage_95:.1%}) outside [80%, 100%]"
            )
        return ForecastGateDecision(
            eligibility_gate_passed=False,
            output_mode=ForecastOutputMode.ABSTAINED,
            failed_gate_code=FailedForecastGateCode.GATE_4_FAILED_OUT_OF_SAMPLE_CALIBRATION,
            abstention_rationale=(
                f"ABSTAIN [GATE 4]: Candidate model ({model_family}) failed expanding rolling-"
                f"origin backtest: {'; '.join(fail_notes)}."
            ),
            scorecard=scorecard,
            forecast_intervals=(),
            manski_bounds_fallback=(),
            invalidation_conditions=default_invalidation,
            limitations=(
                "Transparent rolling-origin scorecard exposed; uncalibrated forecasts suppressed.",
            ),
        )

    # Fit final full-sample predictive ensembles for h = 1..horizon_periods
    final_model: DampedPoissonStateModel | LinearTrendGLM = (
        DampedPoissonStateModel(
            seasonal_period=seasonal_period, dispersion_scale=dispersion_scale
        )
        if model_family == "damped_poisson_state"
        else LinearTrendGLM(
            seasonal_period=seasonal_period, dispersion_scale=dispersion_scale
        )
    )
    final_ensembles = final_model.fit_predict(y, horizon_periods)

    # GATE 5: Point Identification vs Partial Identification (Manski Bounds)
    if reporting_rate_bounds is not None:
        g_low, g_high = float(reporting_rate_bounds[0]), float(reporting_rate_bounds[1])
        if not (0.0 < g_low <= g_high <= 1.0):
            raise ValueError(
                f"reporting_rate_bounds must satisfy 0 < gamma_low <= gamma_high <= 1, got {reporting_rate_bounds}."
            )
        if g_low < g_high:
            partial_bounds: list[ManskiForecastFallbackBound] = []
            for h_idx, draws in enumerate(final_ensembles, start=1):
                obs_lo = float(np.quantile(draws, 0.025))
                obs_hi = float(np.quantile(draws, 0.975))
                partial_bounds.append(
                    ManskiForecastFallbackBound(
                        horizon_or_period=f"h+{h_idx}",
                        gamma_lower=g_low,
                        gamma_upper=g_high,
                        bound_lower=obs_lo / g_high,
                        bound_upper=obs_hi / g_low,
                        forbid_central_point_line=True,
                    )
                )
            return ForecastGateDecision(
                eligibility_gate_passed=True,
                output_mode=ForecastOutputMode.PARTIAL_ID_MANSKI_BOUNDS,
                failed_gate_code=None,
                abstention_rationale=None,
                scorecard=scorecard,
                forecast_intervals=(),
                manski_bounds_fallback=tuple(partial_bounds),
                invalidation_conditions=default_invalidation,
                limitations=(
                    f"DGP is partially identified over reporting propensity gamma in "
                    f"[{g_low:.2f}, {g_high:.2f}]; central point trend line is prohibited.",
                ),
            )

    quantile_intervals = tuple(
        ForecastQuantileInterval(
            horizon_step=h_idx,
            q025=float(np.quantile(draws, 0.025)),
            q10=float(np.quantile(draws, 0.10)),
            q25=float(np.quantile(draws, 0.25)),
            q50=float(np.quantile(draws, 0.50)),
            q75=float(np.quantile(draws, 0.75)),
            q90=float(np.quantile(draws, 0.90)),
            q975=float(np.quantile(draws, 0.975)),
        )
        for h_idx, draws in enumerate(final_ensembles, start=1)
    )

    return ForecastGateDecision(
        eligibility_gate_passed=True,
        output_mode=ForecastOutputMode.CALIBRATED_QUANTILE_FORECAST,
        failed_gate_code=None,
        abstention_rationale=None,
        scorecard=scorecard,
        forecast_intervals=quantile_intervals,
        manski_bounds_fallback=(),
        invalidation_conditions=default_invalidation,
        limitations=(
            "Predictive intervals assume regime continuity and audited observation completeness.",
        ),
    )


# ---------------------------------------------------------------------------
# 4. Immutable Pre-Registration Ledger & Realized Outcome Evaluation
# ---------------------------------------------------------------------------


def register_forecast_request(
    session: Session,
    cas: ContentAddressedStore,
    *,
    dataset_id: uuid.UUID,
    target_quantity: str,
    geographic_scope: str,
    training_period: str,
    horizon_periods: int,
    value_col: str = "count",
    time_col: str = "period",
    coverage_col: str | None = None,
    ascertainment_audited: bool = False,
    reporting_rate_bounds: tuple[float, float] | None = None,
    seasonal_period: int = 1,
    model_family: Literal["damped_poisson_state", "linear_trend_glm"] = "damped_poisson_state",
    dispersion_scale: float = 1.0,
    has_unbridged_regime_break: bool = False,
) -> ForecastRegistration:
    """Evaluate a forecast request through the 5-Stage Gate, persist an immutable
    `ForecastRegistration` with cryptographic `preregistration_sha256`, and record its
    `DATASET -> FORECAST` lineage edge.
    """
    dataset = session.get(StatisticalDataset, dataset_id)
    if dataset is None:
        raise ValueError(f"StatisticalDataset {dataset_id} not found.")

    table = cas.read_parquet_table(dataset.parquet_sha256)
    rows = table.to_pylist()
    if not rows:
        raise ValueError("Dataset Parquet frame is empty.")

    sorted_rows = sorted(rows, key=lambda r: r[time_col]) if time_col in rows[0] else rows
    y_vals = [float(r[value_col]) for r in sorted_rows]
    periods = [r[time_col] for r in sorted_rows] if time_col in sorted_rows[0] else None
    cov_vals = (
        [float(r[coverage_col]) for r in sorted_rows]
        if coverage_col and coverage_col in sorted_rows[0]
        else None
    )

    decision = evaluate_forecast_eligibility(
        y_vals,
        target_quantity=target_quantity,
        geographic_scope=geographic_scope,
        source_modality=dataset.source_modality,
        ascertainment_audited=ascertainment_audited,
        reporting_rate_bounds=reporting_rate_bounds,
        agency_coverage_series=cov_vals,
        periods=periods,
        horizon_periods=horizon_periods,
        seasonal_period=seasonal_period,
        model_family=model_family,
        dispersion_scale=dispersion_scale,
        has_unbridged_regime_break=has_unbridged_regime_break,
    )

    reg_id = new_uuid7()
    settings = get_settings()
    reg_ark = mint_ark(
        ArkObjectKind.FORECAST,
        reg_id,
        naan=settings.ark_naan,
        shoulder=settings.ark_shoulder,
    )

    model_spec: dict[str, Any] = {
        "model_family": model_family,
        "seasonal_period": seasonal_period,
        "dispersion_scale": dispersion_scale,
        "value_col": value_col,
        "ascertainment_audited": ascertainment_audited,
        "reporting_rate_bounds": list(reporting_rate_bounds) if reporting_rate_bounds else None,
        "output_mode": decision.output_mode.value,
    }
    baseline_comp: dict[str, Any] = (
        {
            "candidate_crps": decision.scorecard.candidate_crps,
            "seasonal_naive_crps": decision.scorecard.seasonal_naive_crps,
            "drift_crps": decision.scorecard.drift_crps,
        }
        if decision.scorecard is not None
        else {}
    )
    backtest_metrics: dict[str, Any] = (
        decision.scorecard.model_dump(mode="json") if decision.scorecard is not None else {}
    )
    fc_intervals = [iv.model_dump(mode="json") for iv in decision.forecast_intervals]
    manski_fb = [mb.model_dump(mode="json") for mb in decision.manski_bounds_fallback]

    prereg_payload = {
        "forecast_id": str(reg_id),
        "dataset_id": str(dataset.id),
        "dataset_parquet_sha256": dataset.parquet_sha256,
        "target_quantity": target_quantity,
        "geographic_scope": geographic_scope,
        "training_period": training_period,
        "horizon_periods": horizon_periods,
        "eligibility_gate_passed": decision.eligibility_gate_passed,
        "failed_gate_code": decision.failed_gate_code.value if decision.failed_gate_code else None,
        "model_spec": model_spec,
        "forecast_intervals": fc_intervals,
        "manski_bounds_fallback": manski_fb,
    }
    prereg_hash = canonical_sha256(prereg_payload)

    record = ForecastRegistration(
        id=reg_id,
        ark_id=reg_ark,
        dataset_id=dataset.id,
        target_quantity=target_quantity,
        geographic_scope=geographic_scope,
        training_period=training_period,
        horizon_periods=horizon_periods,
        eligibility_gate_passed=decision.eligibility_gate_passed,
        failed_gate_code=decision.failed_gate_code.value if decision.failed_gate_code else None,
        abstention_rationale=decision.abstention_rationale,
        model_spec_json=model_spec,
        baseline_comparison_json=baseline_comp,
        backtest_metrics_json=backtest_metrics,
        forecast_intervals_json=fc_intervals,
        manski_bounds_fallback_json=manski_fb,
        invalidation_conditions_json=list(decision.invalidation_conditions),
        limitations_json=list(decision.limitations),
        preregistration_sha256=prereg_hash,
        freshness_status="FRESH",
    )
    session.add(record)
    session.flush()

    ds_node = register_lineage_node(
        session,
        node_kind="DATASET",
        object_id=dataset.id,
        ark_id=dataset.ark_id,
        content_sha256=dataset.parquet_sha256,
    )
    fc_node = register_lineage_node(
        session,
        node_kind="FORECAST",
        object_id=record.id,
        ark_id=record.ark_id,
        content_sha256=prereg_hash,
    )
    add_lineage_dependency(
        session,
        upstream_node_id=ds_node.id,
        downstream_node_id=fc_node.id,
        derivation_role="FORECAST_TRAINING_FRAME",
    )
    return record


def score_realized_forecast(
    session: Session,
    *,
    forecast_id: uuid.UUID,
    realized_values: Sequence[float],
) -> ForecastRegistration:
    """Evaluate realized out-of-sample outcomes against an immutable pre-registered
    `ForecastRegistration` using strictly proper CRPS and Winkler interval scores.
    """
    record = session.get(ForecastRegistration, forecast_id)
    if record is None:
        raise ValueError(f"ForecastRegistration {forecast_id} not found.")

    dataset = session.get(StatisticalDataset, record.dataset_id)
    if dataset is None:
        raise ValueError(f"Upstream dataset {record.dataset_id} missing.")

    # Verify cryptographic pre-registration integrity prior to scoring
    expected_payload = {
        "forecast_id": str(record.id),
        "dataset_id": str(dataset.id),
        "dataset_parquet_sha256": dataset.parquet_sha256,
        "target_quantity": record.target_quantity,
        "geographic_scope": record.geographic_scope,
        "training_period": record.training_period,
        "horizon_periods": record.horizon_periods,
        "eligibility_gate_passed": record.eligibility_gate_passed,
        "failed_gate_code": record.failed_gate_code,
        "model_spec": record.model_spec_json,
        "forecast_intervals": record.forecast_intervals_json,
        "manski_bounds_fallback": record.manski_bounds_fallback_json,
    }
    recomputed_sha = canonical_sha256(expected_payload)
    if recomputed_sha != record.preregistration_sha256:
        raise RuntimeError(
            f"Pre-registration ledger integrity violation: expected {record.preregistration_sha256}, "
            f"computed {recomputed_sha}."
        )

    real_arr = [float(v) for v in realized_values]
    if len(real_arr) != record.horizon_periods:
        raise ValueError(
            f"Expected {record.horizon_periods} realized values, got {len(real_arr)}."
        )

    if not record.eligibility_gate_passed:
        record.realized_evaluation_json = {
            "status": "ABSTAINED_NO_POINT_FORECAST_SCORED",
            "failed_gate_code": record.failed_gate_code,
        }
        session.flush()
        return record

    if record.forecast_intervals_json:
        q_levels = np.array([0.025, 0.10, 0.25, 0.50, 0.75, 0.90, 0.975], dtype=np.float64)
        u_grid = (np.arange(1, 200, dtype=np.float64) - 0.5) / 199.0

        crps_list: list[float] = []
        w80_list: list[float] = []
        w95_list: list[float] = []
        c80_list: list[float] = []
        c95_list: list[float] = []

        for step_idx, iv in enumerate(record.forecast_intervals_json):
            y_true = real_arr[step_idx]
            q_vals = np.array(
                [
                    float(iv["q025"]),
                    float(iv["q10"]),
                    float(iv["q25"]),
                    float(iv["q50"]),
                    float(iv["q75"]),
                    float(iv["q90"]),
                    float(iv["q975"]),
                ],
                dtype=np.float64,
            )
            interp_draws = np.interp(u_grid, q_levels, q_vals)
            crps_list.append(crps_ensemble(interp_draws, y_true))
            w80_list.append(
                winkler_interval_score(float(iv["q10"]), float(iv["q90"]), y_true, alpha=0.20)
            )
            w95_list.append(
                winkler_interval_score(float(iv["q025"]), float(iv["q975"]), y_true, alpha=0.05)
            )
            c80_list.append(1.0 if float(iv["q10"]) <= y_true <= float(iv["q90"]) else 0.0)
            c95_list.append(1.0 if float(iv["q025"]) <= y_true <= float(iv["q975"]) else 0.0)

        record.realized_evaluation_json = {
            "status": "SCORED_CALIBRATED_FORECAST",
            "mean_crps": float(np.mean(crps_list)),
            "mean_winkler_80": float(np.mean(w80_list)),
            "mean_winkler_95": float(np.mean(w95_list)),
            "realized_coverage_80": float(np.mean(c80_list)),
            "realized_coverage_95": float(np.mean(c95_list)),
        }
    else:
        # Partial-ID Manski bounds inclusion check
        hits = [
            1.0
            if float(b["bound_lower"]) <= real_arr[idx] <= float(b["bound_upper"])
            else 0.0
            for idx, b in enumerate(record.manski_bounds_fallback_json)
        ]
        record.realized_evaluation_json = {
            "status": "SCORED_PARTIAL_ID_MANSKI_BOUNDS",
            "bounds_inclusion_rate": float(np.mean(hits)) if hits else 0.0,
        }

    session.flush()
    return record
