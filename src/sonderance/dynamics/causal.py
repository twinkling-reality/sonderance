"""Credibility-Revolution Causal Inference (Callaway-Sant'Anna Doubly-Robust Staggered DiD,
Arkhangelsky et al. Synthetic DiD), Formal Sensitivity Bounds (Cinelli-Hazlett OVB,
VanderWeele-Ding E-Values, Rosenbaum Gamma), and Unified Reproducible Analytical Runner.
"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping, Sequence
from typing import Any, Literal

import numpy as np
from numpy.typing import NDArray
from pydantic import BaseModel, ConfigDict
from scipy import optimize, stats
from sqlalchemy.orm import Session

import sonderance
from sonderance.config import get_settings
from sonderance.dynamics.honest_did import (
    HonestDidSensitivityResult,
    honest_did_sensitivity,
)
from sonderance.dynamics.longitudinal import (
    detect_and_attribute_structural_breaks,
    empirical_bayes_rate_shrinkage,
    fit_hawkes_contagion_process,
)
from sonderance.dynamics.measurement import (
    duncan_davis_ecological_bounds,
    estimate_mse_dark_figure,
    manski_missing_data_bounds,
    manski_treatment_bounds,
)
from sonderance.dynamics.spatial_diagnostics import (
    audit_denominator_consistency,
    build_spatial_weights,
    spatial_autocorrelation_diagnostics,
    spatial_bym2_eb_shrinkage,
)
from sonderance.dynamics.specs import (
    AnalyticalSpec,
    Bym2SpatialEbConfig,
    CallawaySantAnnaDidConfig,
    DuncanDavisBoundsConfig,
    EBShrinkageConfig,
    HawkesContagionConfig,
    ManskiBoundsConfig,
    MSECaptureRecaptureConfig,
    PeltBreaksConfig,
    SourceModality,
    SpatialMoranConfig,
    SyntheticDidConfig,
    validate_analytical_spec,
)
from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.ids import ArkObjectKind, canonical_sha256, mint_ark, new_uuid7
from sonderance.kernel.lineage import add_lineage_dependency, register_lineage_node
from sonderance.kernel.models import AnalyticalRun, StatisticalDataset


class FrozenCausalModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


# ---------------------------------------------------------------------------
# 1. Callaway & Sant'Anna (2021) Doubly-Robust Staggered DiD + TWFE Audit
# ---------------------------------------------------------------------------


class CohortTimeATT(FrozenCausalModel):
    """Disaggregated group-time average treatment effect ATT(g, t)."""

    cohort: int
    period: int
    relative_time: int
    att: float
    analytic_se: float
    bootstrap_se: float
    ci_lower: float
    ci_upper: float
    n_treated_cohort: int
    n_controls: int


class DynamicEventStudyPoint(FrozenCausalModel):
    """Aggregated dynamic treatment effect theta_es(e) at relative exposure time e = t - g."""

    relative_time: int
    att: float
    bootstrap_se: float
    pointwise_ci_lower: float
    pointwise_ci_upper: float
    simultaneous_ci_lower: float
    simultaneous_ci_upper: float


class CallawaySantAnnaResult(FrozenCausalModel):
    """Complete Callaway & Sant'Anna (2021) DR staggered DiD & TWFE negative-weight diagnostic."""

    overall_att: float
    overall_se: float
    overall_t_stat: float
    overall_ci_lower: float
    overall_ci_upper: float
    simultaneous_crit_value: float
    pretrend_wald_stat: float
    pretrend_wald_df: int
    pretrend_wald_pvalue: float
    twfe_estimate: float
    twfe_cluster_se: float
    twfe_negative_weight_share: float
    twfe_negative_weight_sum: float
    n_units: int
    n_periods: int
    control_group: Literal["never_treated", "not_yet_treated"]
    group_time_effects: tuple[CohortTimeATT, ...]
    event_study: tuple[DynamicEventStudyPoint, ...]
    warnings: tuple[str, ...]
    event_study_nonref_times: tuple[int, ...] = ()
    event_study_vcov: tuple[tuple[float, ...], ...] = ()
    honest_did: HonestDidSensitivityResult | None = None


def _parse_cohort_value(raw_val: Any, max_period: int) -> int | None:
    if raw_val is None or isinstance(raw_val, bool):
        return None
    if isinstance(raw_val, str):
        s = raw_val.strip().lower()
        if s in ("", "none", "never", "inf", "infinity", "na", "null"):
            return None
        fval = float(s)
    else:
        fval = float(raw_val)
    if not math.isfinite(fval) or fval <= 0.0 or fval > max_period:
        return None
    return int(round(fval))


def _fit_propensity_logit(
    x_design: NDArray[np.float64],
    y_binary: NDArray[np.float64],
    l2_penalty: float = 1e-4,
) -> NDArray[np.float64]:
    """Fit L2-stabilized logistic regression returning clipped probabilities p in [1e-4, 1-1e-4]."""
    k = x_design.shape[1]

    def loss_and_grad(beta: NDArray[np.float64]) -> tuple[float, NDArray[np.float64]]:
        logits = np.clip(x_design @ beta, -30.0, 30.0)
        probs = 1.0 / (1.0 + np.exp(-logits))
        nll = -float(
            np.sum(
                y_binary * np.log(np.maximum(probs, 1e-15))
                + (1.0 - y_binary) * np.log(np.maximum(1.0 - probs, 1e-15))
            )
        )
        reg_beta = beta.copy()
        reg_beta[0] = 0.0
        loss = nll + 0.5 * l2_penalty * float(np.dot(reg_beta, reg_beta))
        grad = x_design.T @ (probs - y_binary) + l2_penalty * reg_beta
        return loss, grad

    beta0 = np.zeros(k, dtype=np.float64)
    p_bar = min(max(float(np.mean(y_binary)), 1e-3), 1.0 - 1e-3)
    beta0[0] = math.log(p_bar / (1.0 - p_bar))
    res = optimize.minimize(loss_and_grad, beta0, jac=True, method="BFGS")
    beta_hat = np.asarray(res.x, dtype=np.float64)
    return beta_hat


def _compute_twfe_and_weights(
    y_mat: NDArray[np.float64],
    d_mat: NDArray[np.float64],
) -> tuple[float, float, float, float]:
    """Fit classic two-way fixed effects OLS + unit-clustered SE + de Chaisemartin negative weights."""
    n_units, n_periods = y_mat.shape
    y_ddot = (
        y_mat
        - np.mean(y_mat, axis=1, keepdims=True)
        - np.mean(y_mat, axis=0, keepdims=True)
        + float(np.mean(y_mat))
    )
    d_ddot = (
        d_mat
        - np.mean(d_mat, axis=1, keepdims=True)
        - np.mean(d_mat, axis=0, keepdims=True)
        + float(np.mean(d_mat))
    )
    denom = float(np.sum(d_ddot**2))
    if denom <= 1e-15:
        return 0.0, 0.0, 0.0, 0.0

    beta_twfe = float(np.sum(d_ddot * y_ddot) / denom)
    resid = y_ddot - beta_twfe * d_ddot

    # Unit-clustered Liang-Zeger sandwich variance with finite-sample adjustment
    unit_scores = np.sum(d_ddot * resid, axis=1)
    dof_total = max(1, n_units * n_periods - n_units - n_periods)
    dfc = (n_units / max(1, n_units - 1)) * ((n_units * n_periods - 1) / dof_total)
    var_cluster = dfc * float(np.sum(unit_scores**2)) / (denom**2)
    se_cluster = math.sqrt(max(0.0, var_cluster))

    treated_mask = d_mat > 0.5
    treated_weights = d_ddot[treated_mask] / denom
    if len(treated_weights) == 0:
        return beta_twfe, se_cluster, 0.0, 0.0

    neg_mask = treated_weights < -1e-12
    neg_share = float(np.mean(neg_mask))
    neg_sum = float(np.sum(treated_weights[neg_mask]))
    return beta_twfe, se_cluster, neg_share, neg_sum


def callaway_santanna_staggered_did(
    rows: Sequence[Mapping[str, Any]],
    *,
    unit_col: str = "unit_id",
    time_col: str = "year",
    outcome_col: str = "outcome",
    cohort_col: str = "first_treat",
    covariate_cols: Sequence[str] = (),
    control_group: Literal["never_treated", "not_yet_treated"] = "never_treated",
    anticipation_periods: int = 0,
    bootstrap_iterations: int = 299,
    confidence_level: float = 0.95,
    random_seed: int = 42,
    honest_did_restriction: Literal["relative_magnitudes", "smoothness"] = "relative_magnitudes",
    honest_did_m_grid: Sequence[float] = (0.0, 0.25, 0.5, 1.0, 1.5, 2.0),
) -> CallawaySantAnnaResult:
    """Estimate cohort-time ATT(g,t) and dynamic event-study effects via Callaway & Sant'Anna
    (2021) / Sant'Anna & Zhao (2020) Doubly-Robust DiD with Mammen multiplier wild bootstrap,
    joint pre-trend Wald test, Rambachan & Roth (2023) HonestDiD sensitivity bounds, and
    classic TWFE negative-weight diagnostic comparison.
    """
    if not rows:
        raise ValueError("Panel rows cannot be empty.")
    if not (0.0 < confidence_level < 1.0):
        raise ValueError("confidence_level must lie in (0, 1).")

    units_sorted = sorted({str(r[unit_col]) for r in rows})
    periods_sorted = sorted({int(r[time_col]) for r in rows})
    n_units = len(units_sorted)
    n_periods = len(periods_sorted)
    if n_units < 4 or n_periods < 3:
        raise ValueError("Staggered DiD requires at least 4 units and 3 time periods.")

    unit_to_idx = {u: idx for idx, u in enumerate(units_sorted)}
    period_to_idx = {p: idx for idx, p in enumerate(periods_sorted)}
    max_period = periods_sorted[-1]

    y_mat = np.full((n_units, n_periods), np.nan, dtype=np.float64)
    cohort_raw_by_unit: dict[int, int | None] = {}
    cov_by_unit: NDArray[np.float64] = np.zeros((n_units, len(covariate_cols)), dtype=np.float64)
    cov_assigned = np.zeros(n_units, dtype=bool)

    for r in rows:
        u_idx = unit_to_idx[str(r[unit_col])]
        t_val = int(r[time_col])
        t_idx = period_to_idx[t_val]
        y_mat[u_idx, t_idx] = float(r[outcome_col])

        parsed_g = _parse_cohort_value(r.get(cohort_col), max_period)
        if u_idx not in cohort_raw_by_unit:
            cohort_raw_by_unit[u_idx] = parsed_g
        elif cohort_raw_by_unit[u_idx] != parsed_g:
            raise ValueError(f"Unit {units_sorted[u_idx]!r} has time-varying cohort {cohort_col!r}.")

        if covariate_cols and (t_idx == 0 or not cov_assigned[u_idx]):
            cov_by_unit[u_idx] = np.array([float(r[c]) for c in covariate_cols], dtype=np.float64)
            cov_assigned[u_idx] = True

    if np.any(~np.isfinite(y_mat)):
        raise ValueError("Balanced panel with finite outcomes required across all unit-periods.")

    warnings_list: list[str] = []
    cohort_idx = np.full(n_units, -1, dtype=int)
    always_treated_mask = np.zeros(n_units, dtype=bool)

    for u_idx in range(n_units):
        g_val = cohort_raw_by_unit.get(u_idx)
        if g_val is None:
            cohort_idx[u_idx] = -1
        else:
            # Map cohort value to first period >= g_val
            matching = [idx for idx, p in enumerate(periods_sorted) if p >= g_val]
            if not matching:
                cohort_idx[u_idx] = -1
            elif matching[0] == 0:
                always_treated_mask[u_idx] = True
            else:
                cohort_idx[u_idx] = matching[0]

    if np.any(always_treated_mask):
        keep = ~always_treated_mask
        warnings_list.append(
            f"EXCLUDED_ALWAYS_TREATED: Dropped {int(np.sum(always_treated_mask))} units already "
            f"treated in period {periods_sorted[0]} (no untreated baseline period)."
        )
        y_mat = y_mat[keep]
        cohort_idx = cohort_idx[keep]
        cov_by_unit = cov_by_unit[keep]
        n_units = int(y_mat.shape[0])

    # Build treatment indicator matrix D_{it} = 1{cohort_idx[i] != -1 and t >= cohort_idx[i]}
    d_mat = np.zeros((n_units, n_periods), dtype=np.float64)
    for i in range(n_units):
        if cohort_idx[i] >= 0:
            d_mat[i, cohort_idx[i] :] = 1.0

    twfe_est, twfe_se, twfe_neg_share, twfe_neg_sum = _compute_twfe_and_weights(y_mat, d_mat)
    if twfe_neg_share > 0.0:
        warnings_list.append(
            f"TWFE_NEGATIVE_WEIGHTS_DETECTED: Classic TWFE assigns negative weights to "
            f"{twfe_neg_share:.1%} of treated unit-periods (sum={twfe_neg_sum:.4f}; "
            f"Goodman-Bacon 2021 / de Chaisemartin & D'Haultfoeuille 2020)."
        )

    valid_cohorts = sorted(
        {int(g) for g in cohort_idx if g >= 1 + anticipation_periods}
    )
    if not valid_cohorts:
        raise ValueError("No valid post-baseline treatment cohorts found in dataset.")

    k_cov = len(covariate_cols)
    gt_meta: list[tuple[int, int, int, float, int, int]] = []
    psi_cols: list[NDArray[np.float64]] = []

    for g_idx in valid_cohorts:
        base_idx = g_idx - 1 - anticipation_periods
        g_mask = (cohort_idx == g_idx).astype(np.float64)
        n_g = int(np.sum(g_mask))

        for t_idx in range(n_periods):
            rel_e = t_idx - g_idx
            if t_idx == base_idx:
                continue

            if control_group == "never_treated":
                c_mask = (cohort_idx == -1).astype(np.float64)
            else:
                cutoff = max(g_idx, t_idx) + anticipation_periods
                c_mask = ((cohort_idx == -1) | (cohort_idx > cutoff)).astype(np.float64)

            n_c = int(np.sum(c_mask))
            if n_g == 0 or n_c == 0:
                continue

            dy = y_mat[:, t_idx] - y_mat[:, base_idx]

            if k_cov == 0:
                m1 = float(np.sum(g_mask * dy) / n_g)
                m0 = float(np.sum(c_mask * dy) / n_c)
                att_gt = m1 - m0
                pg_bar = n_g / n_units
                pc_bar = n_c / n_units
                psi = (g_mask / pg_bar) * (dy - m1) - (c_mask / pc_bar) * (dy - m0)
            else:
                active = (g_mask + c_mask) > 0.5
                x_raw = cov_by_unit
                mu_x = np.mean(x_raw[active], axis=0)
                sd_x = np.where(np.std(x_raw[active], axis=0) > 1e-8, np.std(x_raw[active], axis=0), 1.0)
                x_std = (x_raw - mu_x) / sd_x
                x_des = np.column_stack((np.ones(n_units, dtype=np.float64), x_std))

                # Outcome regression on controls
                c_bool = c_mask > 0.5
                xc = x_des[c_bool]
                yc = dy[c_bool]
                h_or = (xc.T @ xc) / n_units + 1e-8 * np.eye(k_cov + 1)
                pi_hat = np.linalg.solve(xc.T @ xc + 1e-6 * np.eye(k_cov + 1), xc.T @ yc)
                m_hat = x_des @ pi_hat

                # Propensity score on active (cohort g vs control)
                xa = x_des[active]
                ga = g_mask[active]
                gamma_hat = _fit_propensity_logit(xa, ga)
                p_all = 1.0 / (1.0 + np.exp(-np.clip(x_des @ gamma_hat, -30.0, 30.0)))
                if np.any(p_all[c_bool] > 0.99):
                    warnings_list.append(
                        f"PROPENSITY_OVERLAP_TRIM: Extreme propensity score (>0.99) clipped "
                        f"for cohort={periods_sorted[g_idx]}, period={periods_sorted[t_idx]}."
                    )
                p_all = np.clip(p_all, 1e-4, 1.0 - 1e-4)

                w1 = g_mask
                w0 = c_mask * (p_all / (1.0 - p_all))
                w1_bar = float(np.mean(w1))
                w0_bar = max(float(np.mean(w0)), 1e-12)
                tw1 = w1 / w1_bar
                tw0 = w0 / w0_bar

                resid = dy - m_hat
                eta1 = float(np.mean(tw1 * resid))
                eta0 = float(np.mean(tw0 * resid))
                att_gt = eta1 - eta0

                psi1 = tw1 * (resid - eta1) - tw0 * (resid - eta0)
                b_or = np.mean(((tw1 - tw0)[:, None]) * x_des, axis=0)
                psi2 = -c_mask * resid * (x_des @ np.linalg.solve(h_or, b_or))

                b_ps = np.mean(
                    ((c_mask * (p_all / ((1.0 - p_all) * w0_bar)) * (resid - eta0))[:, None])
                    * x_des,
                    axis=0,
                )
                act_f = active.astype(np.float64)
                h_ps = (
                    (x_des.T * (act_f * p_all * (1.0 - p_all))) @ x_des
                ) / n_units + 1e-6 * np.eye(k_cov + 1)
                psi3 = -act_f * (g_mask - p_all) * (x_des @ np.linalg.solve(h_ps, b_ps))
                psi = psi1 + psi2 + psi3

            gt_meta.append((g_idx, t_idx, rel_e, att_gt, n_g, n_c))
            psi_cols.append(psi)

    if not gt_meta:
        raise ValueError("No identifiable (cohort, period) cells with non-empty control support.")

    psi_mat = np.column_stack(psi_cols)  # shape (n_units, M_cells)
    m_cells = len(gt_meta)

    # Mammen (1993) two-point multiplier wild bootstrap preserving E[xi]=0, E[xi^2]=1, E[xi^3]=1
    rng = np.random.default_rng(random_seed)
    sqrt5 = math.sqrt(5.0)
    val_a = -(sqrt5 - 1.0) / 2.0
    val_b = (sqrt5 + 1.0) / 2.0
    prob_a = (sqrt5 + 1.0) / (2.0 * sqrt5)
    draws_u = rng.uniform(0.0, 1.0, size=(bootstrap_iterations, n_units))
    xi = np.where(draws_u < prob_a, val_a, val_b)

    boot_gt = (xi @ psi_mat) / n_units  # shape (B, M_cells)
    iqr_norm = float(stats.norm.ppf(0.75) - stats.norm.ppf(0.25))
    z_pointwise = float(stats.norm.ppf(1.0 - (1.0 - confidence_level) / 2.0))

    analytic_ses = np.sqrt(np.sum(psi_mat**2, axis=0)) / n_units
    iqr_gt = np.percentile(boot_gt, 75.0, axis=0) - np.percentile(boot_gt, 25.0, axis=0)
    boot_ses_gt = np.where(iqr_gt > 1e-14, iqr_gt / iqr_norm, analytic_ses)

    gt_results: list[CohortTimeATT] = []
    for idx in range(m_cells):
        g_idx, t_idx, rel_e, att_val, n_g, n_c = gt_meta[idx]
        b_se = float(boot_ses_gt[idx])
        gt_results.append(
            CohortTimeATT(
                cohort=periods_sorted[g_idx],
                period=periods_sorted[t_idx],
                relative_time=rel_e,
                att=att_val,
                analytic_se=float(analytic_ses[idx]),
                bootstrap_se=b_se,
                ci_lower=att_val - z_pointwise * b_se,
                ci_upper=att_val + z_pointwise * b_se,
                n_treated_cohort=n_g,
                n_controls=n_c,
            )
        )

    # Dynamic Event-Study Aggregation theta_es(e)
    rel_times_unique = sorted({item[2] for item in gt_meta})
    es_atts: list[float] = []
    es_psi_cols: list[NDArray[np.float64]] = []

    for rel_e in rel_times_unique:
        matching_indices = [idx for idx, item in enumerate(gt_meta) if item[2] == rel_e]
        cohort_sizes = np.array([float(gt_meta[idx][4]) for idx in matching_indices])
        weights = cohort_sizes / float(np.sum(cohort_sizes))
        theta_e = sum(float(weights[k]) * gt_meta[matching_indices[k]][3] for k in range(len(matching_indices)))
        psi_e = psi_mat[:, matching_indices] @ weights
        es_atts.append(theta_e)
        es_psi_cols.append(psi_e)

    es_psi_mat = np.column_stack(es_psi_cols)
    boot_es = (xi @ es_psi_mat) / n_units
    es_analytic_ses = np.sqrt(np.sum(es_psi_mat**2, axis=0)) / n_units
    iqr_es = np.percentile(boot_es, 75.0, axis=0) - np.percentile(boot_es, 25.0, axis=0)
    es_ses = np.where(iqr_es > 1e-14, iqr_es / iqr_norm, es_analytic_ses)

    # Simultaneous uniform sup-t critical value across event-study leads/lags
    non_zero_se_mask = es_ses > 1e-12
    if np.any(non_zero_se_mask):
        sup_t = np.max(
            np.abs(boot_es[:, non_zero_se_mask]) / es_ses[None, non_zero_se_mask], axis=1
        )
        crit_sim = max(z_pointwise, float(np.quantile(sup_t, confidence_level)))
    else:
        crit_sim = z_pointwise

    es_points: list[DynamicEventStudyPoint] = []
    for idx, rel_e in enumerate(rel_times_unique):
        att_e = es_atts[idx]
        se_e = float(es_ses[idx])
        es_points.append(
            DynamicEventStudyPoint(
                relative_time=rel_e,
                att=att_e,
                bootstrap_se=se_e,
                pointwise_ci_lower=att_e - z_pointwise * se_e,
                pointwise_ci_upper=att_e + z_pointwise * se_e,
                simultaneous_ci_lower=att_e - crit_sim * se_e,
                simultaneous_ci_upper=att_e + crit_sim * se_e,
            )
        )

    # Insert exact reference period e = -1 - anticipation_periods with 0.0
    ref_e = -1 - anticipation_periods
    if ref_e not in rel_times_unique:
        es_points.append(
            DynamicEventStudyPoint(
                relative_time=ref_e,
                att=0.0,
                bootstrap_se=0.0,
                pointwise_ci_lower=0.0,
                pointwise_ci_upper=0.0,
                simultaneous_ci_lower=0.0,
                simultaneous_ci_upper=0.0,
            )
        )
        es_points.sort(key=lambda p: p.relative_time)

    # Overall post-treatment ATT (cohort-weighted across post-treatment cells e >= 0)
    post_indices = [idx for idx, item in enumerate(gt_meta) if item[2] >= 0]
    if not post_indices:
        raise ValueError("No post-treatment (t >= g) cells found in staggered panel.")
    post_weights = np.array([float(gt_meta[idx][4]) for idx in post_indices])
    post_weights = post_weights / float(np.sum(post_weights))
    overall_att = sum(
        float(post_weights[k]) * gt_meta[post_indices[k]][3] for k in range(len(post_indices))
    )
    psi_overall = psi_mat[:, post_indices] @ post_weights
    boot_overall = (xi @ psi_overall) / n_units
    iqr_ov = float(np.percentile(boot_overall, 75.0) - np.percentile(boot_overall, 25.0))
    analytic_ov_se = float(math.sqrt(float(np.sum(psi_overall**2))) / n_units)
    overall_se = iqr_ov / iqr_norm if iqr_ov > 1e-14 else analytic_ov_se
    overall_t = overall_att / overall_se if overall_se > 1e-14 else (
        math.copysign(1e6, overall_att) if abs(overall_att) > 1e-12 else 0.0
    )

    # Joint Pre-Trend Wald Test over pre-treatment cells (e < 0)
    pre_indices = [idx for idx, item in enumerate(gt_meta) if item[2] < 0]
    if pre_indices:
        att_pre = np.array([gt_meta[idx][3] for idx in pre_indices], dtype=np.float64)
        psi_pre = psi_mat[:, pre_indices]
        cov_pre = (psi_pre.T @ psi_pre) / (n_units**2)
        eigvals = np.linalg.eigvalsh(cov_pre)
        rank_pre = int(np.sum(eigvals > 1e-12 * max(float(np.max(eigvals)), 1e-15)))
        if rank_pre > 0 and float(np.linalg.norm(att_pre)) > 1e-12:
            pinv_cov = np.linalg.pinv(cov_pre, rcond=1e-10)
            wald_stat = max(0.0, float(att_pre.T @ pinv_cov @ att_pre))
            wald_pval = float(1.0 - stats.chi2.cdf(wald_stat, df=rank_pre))
        else:
            wald_stat = 0.0
            rank_pre = len(pre_indices)
            wald_pval = 1.0
    else:
        wald_stat = 0.0
        rank_pre = 0
        wald_pval = 1.0

    # Rambachan & Roth (2023) HonestDiD pre-trend sensitivity via influence-function joint VCOV
    es_cov_mat = (es_psi_mat.T @ es_psi_mat) / (n_units**2)
    es_vcov_tuples = tuple(tuple(float(v) for v in row) for row in es_cov_mat)
    pre_es_pos = [idx for idx, rel_e in enumerate(rel_times_unique) if rel_e < ref_e]
    post_es_pos = [idx for idx, rel_e in enumerate(rel_times_unique) if rel_e >= 0]

    honest_did_res: HonestDidSensitivityResult | None = None
    if pre_es_pos and post_es_pos:
        ordered_es_pos = [*pre_es_pos, *post_es_pos]
        b_pre_es = [es_atts[idx] for idx in pre_es_pos]
        b_post_es = [es_atts[idx] for idx in post_es_pos]
        sig_es_sub = es_cov_mat[np.ix_(ordered_es_pos, ordered_es_pos)]
        honest_did_res = honest_did_sensitivity(
            b_pre_es,
            b_post_es,
            sig_es_sub,
            restriction=honest_did_restriction,
            m_grid=honest_did_m_grid,
            alpha=1.0 - confidence_level,
        )

    return CallawaySantAnnaResult(
        overall_att=overall_att,
        overall_se=overall_se,
        overall_t_stat=overall_t,
        overall_ci_lower=overall_att - z_pointwise * overall_se,
        overall_ci_upper=overall_att + z_pointwise * overall_se,
        simultaneous_crit_value=crit_sim,
        pretrend_wald_stat=wald_stat,
        pretrend_wald_df=rank_pre,
        pretrend_wald_pvalue=wald_pval,
        twfe_estimate=twfe_est,
        twfe_cluster_se=twfe_se,
        twfe_negative_weight_share=twfe_neg_share,
        twfe_negative_weight_sum=twfe_neg_sum,
        n_units=n_units,
        n_periods=n_periods,
        control_group=control_group,
        group_time_effects=tuple(gt_results),
        event_study=tuple(es_points),
        warnings=tuple(dict.fromkeys(warnings_list)),
        event_study_nonref_times=tuple(rel_times_unique),
        event_study_vcov=es_vcov_tuples,
        honest_did=honest_did_res,
    )


# ---------------------------------------------------------------------------
# 2. Synthetic Difference-in-Differences (Arkhangelsky et al. 2021, AER)
# ---------------------------------------------------------------------------


class SyntheticDidResult(FrozenCausalModel):
    """Arkhangelsky et al. (2021) Synthetic Difference-in-Differences result."""

    att: float
    std_error: float
    t_stat: float
    ci_lower: float
    ci_upper: float
    se_method_used: Literal["placebo", "jackknife"]
    simple_did_estimate: float
    pre_treatment_alignment_rmse: float
    zeta_unit_reg: float
    zeta_time_reg: float
    n_control_units: int
    n_treated_units: int
    n_pre_periods: int
    n_post_periods: int
    unit_weights: dict[str, float]
    time_weights: dict[str, float]


def _solve_simplex_ridge_qp(
    design_mat: NDArray[np.float64],
    target_vec: NDArray[np.float64],
    ridge_coeff: float,
) -> NDArray[np.float64]:
    """Solve min_{w in Delta^M} ||A w - b||_2^2 + ridge_coeff * ||w||_2^2 via SLSQP."""
    m = design_mat.shape[1]
    if m == 1:
        return np.ones(1, dtype=np.float64)

    ata = design_mat.T @ design_mat + ridge_coeff * np.eye(m, dtype=np.float64)
    atb = design_mat.T @ target_vec

    def obj_and_grad(w: NDArray[np.float64]) -> tuple[float, NDArray[np.float64]]:
        resid = design_mat @ w - target_vec
        val = float(np.dot(resid, resid)) + ridge_coeff * float(np.dot(w, w))
        grad = 2.0 * (ata @ w - atb)
        return val, grad

    w0 = np.full(m, 1.0 / m, dtype=np.float64)
    constraints = ({"type": "eq", "fun": lambda w: float(np.sum(w) - 1.0), "jac": lambda w: np.ones_like(w)},)
    bounds = [(0.0, 1.0) for _ in range(m)]
    res = optimize.minimize(
        obj_and_grad,
        w0,
        jac=True,
        method="SLSQP",
        bounds=bounds,
        constraints=constraints,
        options={"ftol": 1e-12, "maxiter": 500},
    )
    w_hat = np.clip(np.asarray(res.x, dtype=np.float64), 0.0, 1.0)
    w_sum = float(np.sum(w_hat))
    return w_hat / w_sum if w_sum > 0.0 else w0


def _sdid_core_estimator(
    y_co: NDArray[np.float64],
    y_tr: NDArray[np.float64],
    t_pre: int,
) -> tuple[float, NDArray[np.float64], NDArray[np.float64], float, float, float]:
    n_co = y_co.shape[0]
    n_tr = y_tr.shape[0]
    t_total = y_co.shape[1]
    t_post = t_total - t_pre

    y_co_pre = y_co[:, :t_pre]
    y_co_post = y_co[:, t_pre:]
    y_tr_pre = y_tr[:, :t_pre]
    y_tr_post = y_tr[:, t_pre:]

    diffs_co = np.diff(y_co_pre, axis=1)
    sigma_hat = max(float(np.std(diffs_co, ddof=1)) if diffs_co.size > 1 else 1e-4, 1e-4)
    zeta_omega = ((n_tr * t_post) ** 0.25) * sigma_hat
    zeta_lambda = 1e-6 * sigma_hat

    # 1. Unit weights omega in Delta^{N_co} with intercept omega_0 eliminated via centering
    target_tr_pre = np.mean(y_tr_pre, axis=0)  # (T_pre,)
    a_unit = y_co_pre.T - np.mean(y_co_pre.T, axis=0, keepdims=True)  # (T_pre, N_co)
    b_unit = target_tr_pre - float(np.mean(target_tr_pre))
    omega = _solve_simplex_ridge_qp(a_unit, b_unit, ridge_coeff=(zeta_omega**2) * t_pre)

    # 2. Time weights lambda in Delta^{T_pre} with intercept lambda_0 eliminated via centering
    target_co_post = np.mean(y_co_post, axis=1)  # (N_co,)
    a_time = y_co_pre - np.mean(y_co_pre, axis=0, keepdims=True)  # (N_co, T_pre)
    b_time = target_co_post - float(np.mean(target_co_post))
    lam = _solve_simplex_ridge_qp(a_time, b_time, ridge_coeff=(zeta_lambda**2) * n_co)

    # 3. Weighted DiD estimate (Arkhangelsky et al. 2021 eq. 1)
    tr_diff = float(np.mean(y_tr_post) - np.dot(target_tr_pre, lam))
    co_diff = float(np.dot(omega, target_co_post - y_co_pre @ lam))
    tau_sdid = tr_diff - co_diff

    # Pre-treatment intercept-adjusted alignment RMSE
    centered_resid = a_unit @ omega - b_unit
    pre_rmse = math.sqrt(float(np.mean(centered_resid**2)))

    return tau_sdid, omega, lam, pre_rmse, zeta_omega, zeta_lambda


def synthetic_did(
    rows: Sequence[Mapping[str, Any]],
    *,
    unit_col: str = "unit_id",
    time_col: str = "year",
    outcome_col: str = "outcome",
    treatment_col: str = "treated",
    se_method: Literal["placebo", "jackknife"] = "placebo",
    max_placebo_draws: int = 200,
    confidence_level: float = 0.95,
    random_seed: int = 42,
) -> SyntheticDidResult:
    """Estimate block-adoption causal effects via Synthetic Difference-in-Differences
    (Arkhangelsky, Athey, Hirshberg, Imbens, & Wager 2021, AER) with placebo or jackknife SEs.
    """
    if not rows:
        raise ValueError("Panel rows cannot be empty.")

    units_sorted = sorted({str(r[unit_col]) for r in rows})
    periods_sorted = sorted({int(r[time_col]) for r in rows})
    n_units = len(units_sorted)
    n_periods = len(periods_sorted)
    if n_units < 3 or n_periods < 3:
        raise ValueError("Synthetic DiD requires at least 3 units and 3 time periods.")

    u_map = {u: i for i, u in enumerate(units_sorted)}
    t_map = {p: j for j, p in enumerate(periods_sorted)}

    y_mat = np.full((n_units, n_periods), np.nan, dtype=np.float64)
    w_mat = np.zeros((n_units, n_periods), dtype=int)

    for r in rows:
        i = u_map[str(r[unit_col])]
        j = t_map[int(r[time_col])]
        y_mat[i, j] = float(r[outcome_col])
        w_val = int(bool(r[treatment_col])) if isinstance(r[treatment_col], bool) else int(r[treatment_col])
        if w_val not in (0, 1):
            raise ValueError(f"{treatment_col!r} must be binary in {{0, 1}}.")
        w_mat[i, j] = w_val

    if np.any(~np.isfinite(y_mat)):
        raise ValueError("Synthetic DiD requires a balanced panel with finite outcomes.")

    co_indices: list[int] = []
    tr_indices: list[int] = []
    onset_idx: int | None = None

    for i in range(n_units):
        row_w = w_mat[i]
        if np.all(row_w == 0):
            co_indices.append(i)
        else:
            first_one = int(np.argmax(row_w == 1))
            if first_one < 2 or not np.all(row_w[first_one:] == 1):
                raise ValueError(
                    "Synthetic DiD requires absorbing block treatment starting at period index >= 2."
                )
            if onset_idx is None:
                onset_idx = first_one
            elif onset_idx != first_one:
                raise ValueError(
                    "Staggered adoption detected in synthetic_did; use callaway_santanna_staggered_did."
                )
            tr_indices.append(i)

    if onset_idx is None or not tr_indices or len(co_indices) < 2:
        raise ValueError("Synthetic DiD requires >= 1 treated unit and >= 2 untreated donor units.")

    y_co = y_mat[co_indices]
    y_tr = y_mat[tr_indices]
    n_co = len(co_indices)
    n_tr = len(tr_indices)
    t_pre = onset_idx
    t_post = n_periods - t_pre

    tau_hat, omega_hat, lam_hat, pre_rmse, zeta_om, zeta_lam = _sdid_core_estimator(
        y_co, y_tr, t_pre
    )

    simple_did = float(
        (np.mean(y_tr[:, t_pre:]) - np.mean(y_tr[:, :t_pre]))
        - (np.mean(y_co[:, t_pre:]) - np.mean(y_co[:, :t_pre]))
    )

    # Standard error estimation: Arkhangelsky Algorithm 3 (jackknife) or Algorithm 4 (placebo)
    effective_se_method: Literal["placebo", "jackknife"] = (
        "placebo" if (se_method == "jackknife" and n_tr < 2) else se_method
    )

    if effective_se_method == "jackknife":
        # Fixed-weights leave-one-unit-out jackknife (Algorithm 3)
        jk_ests: list[float] = []
        co_post_bar = np.mean(y_co[:, t_pre:], axis=1)
        co_pre_lam = y_co[:, :t_pre] @ lam_hat
        co_deltas = co_post_bar - co_pre_lam

        tr_post_bar = np.mean(y_tr[:, t_pre:], axis=1)
        tr_pre_lam = y_tr[:, :t_pre] @ lam_hat
        tr_deltas = tr_post_bar - tr_pre_lam

        tr_mean = float(np.mean(tr_deltas))
        for idx_c in range(n_co):
            rem_mask = np.ones(n_co, dtype=bool)
            rem_mask[idx_c] = False
            rem_w = omega_hat[rem_mask]
            w_sum = float(np.sum(rem_w))
            if w_sum <= 1e-12:
                continue
            co_jk = float(np.dot(rem_w / w_sum, co_deltas[rem_mask]))
            jk_ests.append(tr_mean - co_jk)

        co_weighted = float(np.dot(omega_hat, co_deltas))
        for idx_t in range(n_tr):
            rem_t = np.delete(tr_deltas, idx_t)
            jk_ests.append(float(np.mean(rem_t)) - co_weighted)

        n_jk = len(jk_ests)
        se_hat = (
            math.sqrt(((n_jk - 1.0) / n_jk) * float(np.sum((np.asarray(jk_ests) - tau_hat) ** 2)))
            if n_jk > 1
            else 0.0
        )
    else:
        if n_co <= n_tr:
            raise ValueError("Placebo variance estimation requires N_control > N_treated.")
        placebo_taus: list[float] = []
        if n_tr == 1 and n_co <= max_placebo_draws:
            # Exact exhaustive donor-pool placebos when N_tr == 1
            for p_idx in range(n_co):
                rem_mask = np.ones(n_co, dtype=bool)
                rem_mask[p_idx] = False
                p_tau, _, _, _, _, _ = _sdid_core_estimator(
                    y_co[rem_mask], y_co[p_idx : p_idx + 1], t_pre
                )
                placebo_taus.append(p_tau)
        else:
            rng = np.random.default_rng(random_seed)
            for _ in range(max_placebo_draws):
                perm = rng.permutation(n_co)
                p_tr_idx = perm[:n_tr]
                p_co_idx = perm[n_tr:]
                p_tau, _, _, _, _, _ = _sdid_core_estimator(
                    y_co[p_co_idx], y_co[p_tr_idx], t_pre
                )
                placebo_taus.append(p_tau)

        b_cnt = len(placebo_taus)
        se_hat = (
            math.sqrt(((b_cnt - 1.0) / b_cnt) * float(np.var(placebo_taus, ddof=1)))
            if b_cnt > 1
            else 0.0
        )

    z_crit = float(stats.norm.ppf(1.0 - (1.0 - confidence_level) / 2.0))
    t_stat = tau_hat / se_hat if se_hat > 1e-14 else (
        math.copysign(1e6, tau_hat) if abs(tau_hat) > 1e-12 else 0.0
    )

    unit_w_dict = {units_sorted[co_indices[i]]: float(omega_hat[i]) for i in range(n_co)}
    time_w_dict = {str(periods_sorted[t]): float(lam_hat[t]) for t in range(t_pre)}

    return SyntheticDidResult(
        att=tau_hat,
        std_error=se_hat,
        t_stat=t_stat,
        ci_lower=tau_hat - z_crit * se_hat,
        ci_upper=tau_hat + z_crit * se_hat,
        se_method_used=effective_se_method,
        simple_did_estimate=simple_did,
        pre_treatment_alignment_rmse=pre_rmse,
        zeta_unit_reg=zeta_om,
        zeta_time_reg=zeta_lam,
        n_control_units=n_co,
        n_treated_units=n_tr,
        n_pre_periods=t_pre,
        n_post_periods=t_post,
        unit_weights=unit_w_dict,
        time_weights=time_w_dict,
    )


# ---------------------------------------------------------------------------
# 3. Mandatory Formal Sensitivity Analysis Suite
# ---------------------------------------------------------------------------


class CinelliHazlettResult(FrozenCausalModel):
    """Cinelli & Hazlett (2020, JRSS-B) omitted-variable bias partial-R^2 sensitivity bounds."""

    t_statistic: float
    degrees_of_freedom: int
    q_fraction: float
    alpha: float
    partial_r2_yd_x: float
    partial_f_yd_x: float
    rv_q: float
    rv_q_alpha: float
    benchmark_adjusted_t: float | None = None
    benchmark_bias_bound: float | None = None


def cinelli_hazlett_ovb_bounds(
    t_statistic: float,
    degrees_of_freedom: int,
    *,
    q: float = 1.0,
    alpha: float = 0.05,
    std_error: float | None = None,
    benchmark_r2_dx: float | None = None,
    benchmark_r2_yx: float | None = None,
    kd: float = 1.0,
    ky: float = 1.0,
) -> CinelliHazlettResult:
    """Compute exact Cinelli & Hazlett (2020) Robustness Values RV_q and RV_{q, alpha}.

    Verified against Darfur benchmark (t=4.18445, df=783 => R^2=0.021873, RV_{q=1}=0.13878,
    RV_{q=1, alpha=0.05}=0.07626).
    """
    if degrees_of_freedom < 2:
        raise ValueError(f"degrees_of_freedom must be >= 2, got {degrees_of_freedom}.")
    if not (0.0 < q <= 2.0):
        raise ValueError(f"q must lie in (0, 2], got {q}.")
    if not (0.0 < alpha < 1.0):
        raise ValueError(f"alpha must lie in (0, 1), got {alpha}.")

    t_abs = abs(float(t_statistic))
    df_f = float(degrees_of_freedom)

    r2_yd = (t_abs**2) / (t_abs**2 + df_f)
    f_yd = t_abs / math.sqrt(df_f)
    fq = q * f_yd
    rv_q = 0.5 * (math.sqrt(fq**4 + 4.0 * (fq**2)) - fq**2)

    t_crit = float(stats.t.ppf(1.0 - alpha / 2.0, df=degrees_of_freedom - 1))
    f_crit = t_crit / math.sqrt(df_f - 1.0)
    f_qa = fq - f_crit

    if f_qa <= 0.0:
        rv_q_alpha = 0.0
    elif fq > 0.0 and f_crit >= (1.0 / fq):
        # Small-df extreme variance-reduction regime (Cinelli & Hazlett Appendix B)
        rv_q_alpha = ((fq**2) - (f_crit**2)) / (1.0 + fq**2)
    else:
        rv_q_alpha = 0.5 * (math.sqrt(f_qa**4 + 4.0 * (f_qa**2)) - f_qa**2)

    adj_t: float | None = None
    bias_bound: float | None = None
    if benchmark_r2_dx is not None and benchmark_r2_yx is not None:
        if not (0.0 <= benchmark_r2_dx < 1.0 and 0.0 <= benchmark_r2_yx < 1.0):
            raise ValueError("benchmark partial R^2 values must lie in [0, 1).")
        r2_dz = min(0.9999, kd * benchmark_r2_dx / max(1.0 - kd * benchmark_r2_dx, 1e-6))
        # Cinelli-Hazlett eq. 24 bounded multiple of observed covariate
        r2_dz = min(0.9999, kd * benchmark_r2_dx)
        r2_yz = min(0.9999, ky * benchmark_r2_yx)
        bf = math.sqrt((r2_yz * r2_dz) / (1.0 - r2_dz))
        se_mult = math.sqrt((1.0 - r2_yz) / (1.0 - r2_dz) * (df_f / (df_f - 1.0)))
        adj_f = max(0.0, f_yd - bf)
        adj_t = math.copysign((adj_f * math.sqrt(df_f)) / max(se_mult, 1e-12), t_statistic)
        if std_error is not None:
            bias_bound = float(std_error) * bf * math.sqrt(df_f)

    return CinelliHazlettResult(
        t_statistic=float(t_statistic),
        degrees_of_freedom=degrees_of_freedom,
        q_fraction=q,
        alpha=alpha,
        partial_r2_yd_x=r2_yd,
        partial_f_yd_x=f_yd,
        rv_q=rv_q,
        rv_q_alpha=rv_q_alpha,
        benchmark_adjusted_t=adj_t,
        benchmark_bias_bound=bias_bound,
    )


class EValueResult(FrozenCausalModel):
    """VanderWeele & Ding (2017) nonparametric risk-ratio E-value sensitivity result."""

    risk_ratio: float
    e_value_point: float
    ci_lower: float | None
    ci_upper: float | None
    e_value_ci: float | None


def _scalar_evalue(rr: float) -> float:
    if rr <= 0.0 or not math.isfinite(rr):
        raise ValueError(f"Risk ratio must be strictly positive and finite, got {rr}.")
    rr_star = rr if rr >= 1.0 else (1.0 / rr)
    return rr_star + math.sqrt(rr_star * (rr_star - 1.0))


def vanderweele_ding_evalue(
    risk_ratio: float,
    *,
    ci_lower: float | None = None,
    ci_upper: float | None = None,
) -> EValueResult:
    """Compute exact VanderWeele & Ding (2017) E-values for point RR and confidence interval."""
    e_pt = _scalar_evalue(risk_ratio)
    e_ci: float | None = None

    if ci_lower is not None and ci_upper is not None:
        if ci_lower <= 0.0 or ci_upper < ci_lower:
            raise ValueError(f"Invalid risk-ratio CI [{ci_lower}, {ci_upper}].")
        if ci_lower <= 1.0 <= ci_upper:
            e_ci = 1.0
        elif risk_ratio >= 1.0:
            e_ci = _scalar_evalue(ci_lower) if ci_lower > 1.0 else 1.0
        else:
            e_ci = _scalar_evalue(ci_upper) if ci_upper < 1.0 else 1.0
    elif ci_lower is not None and risk_ratio >= 1.0:
        e_ci = 1.0 if ci_lower <= 1.0 else _scalar_evalue(ci_lower)
    elif ci_upper is not None and risk_ratio < 1.0:
        e_ci = 1.0 if ci_upper >= 1.0 else _scalar_evalue(ci_upper)

    return EValueResult(
        risk_ratio=risk_ratio,
        e_value_point=e_pt,
        ci_lower=ci_lower,
        ci_upper=ci_upper,
        e_value_ci=e_ci,
    )


class RosenbaumGammaPoint(FrozenCausalModel):
    """Lower and upper Wilcoxon signed-rank p-value bounds at odds-ratio bias Gamma >= 1."""

    gamma: float
    p_value_lower: float
    p_value_upper: float


class RosenbaumSensitivityResult(FrozenCausalModel):
    """Rosenbaum (2002) matched-pair Wilcoxon signed-rank hidden-bias sensitivity curve."""

    n_nonzero_pairs: int
    signed_rank_statistic: float
    alpha: float
    critical_breakdown_gamma: float
    curve: tuple[RosenbaumGammaPoint, ...]


def rosenbaum_gamma_sensitivity(
    pair_differences: Sequence[float] | NDArray[Any] | None = None,
    *,
    treated_outcomes: Sequence[float] | NDArray[Any] | None = None,
    control_outcomes: Sequence[float] | NDArray[Any] | None = None,
    gamma_grid: Sequence[float] = (1.0, 1.25, 1.5, 2.0, 2.5, 3.0, 4.0),
    alpha: float = 0.05,
) -> RosenbaumSensitivityResult:
    """Compute Rosenbaum (2002) Wilcoxon signed-rank sensitivity bounds and critical Gamma*."""
    if pair_differences is not None:
        diffs = np.asarray(pair_differences, dtype=np.float64)
    elif treated_outcomes is not None and control_outcomes is not None:
        diffs = np.asarray(treated_outcomes, dtype=np.float64) - np.asarray(
            control_outcomes, dtype=np.float64
        )
    else:
        raise ValueError(
            "Provide either `pair_differences` or both `treated_outcomes` and `control_outcomes`."
        )

    if diffs.ndim != 1 or len(diffs) < 2 or np.any(~np.isfinite(diffs)):
        raise ValueError("Matched pair differences must be a finite 1D sequence with length >= 2.")
    if any(g < 1.0 for g in gamma_grid):
        raise ValueError("All Rosenbaum Gamma values must satisfy Gamma >= 1.0.")

    nz_diffs = diffs[np.abs(diffs) > 0.0]
    if len(nz_diffs) == 0:
        pts = tuple(
            RosenbaumGammaPoint(gamma=float(g), p_value_lower=1.0, p_value_upper=1.0)
            for g in sorted(gamma_grid)
        )
        return RosenbaumSensitivityResult(
            n_nonzero_pairs=0,
            signed_rank_statistic=0.0,
            alpha=alpha,
            critical_breakdown_gamma=1.0,
            curve=pts,
        )

    # Orient positive so test evaluates dominant effect direction against sharp null
    ranks = stats.rankdata(np.abs(nz_diffs), method="average")
    s1 = float(np.sum(ranks))
    s2 = float(np.sum(ranks**2))
    t_pos = float(np.sum(ranks[nz_diffs > 0.0]))
    t_neg = float(np.sum(ranks[nz_diffs < 0.0]))
    t_stat = max(t_pos, t_neg)

    def p_bounds_at_gamma(g: float) -> tuple[float, float]:
        p_plus = g / (1.0 + g)
        p_minus = 1.0 / (1.0 + g)
        var_g = max(p_plus * (1.0 - p_plus) * s2, 1e-18)
        sd_g = math.sqrt(var_g)
        z_upper = (t_stat - p_plus * s1) / sd_g
        z_lower = (t_stat - p_minus * s1) / sd_g
        p_up = float(1.0 - stats.norm.cdf(z_upper))
        p_lo = float(1.0 - stats.norm.cdf(z_lower))
        return p_lo, p_up

    curve_pts = tuple(
        RosenbaumGammaPoint(
            gamma=float(g),
            p_value_lower=p_bounds_at_gamma(float(g))[0],
            p_value_upper=p_bounds_at_gamma(float(g))[1],
        )
        for g in sorted(gamma_grid)
    )

    _, p_at_one = p_bounds_at_gamma(1.0)
    if p_at_one >= alpha:
        crit_gamma = 1.0
    else:
        hi = 2.0
        while p_bounds_at_gamma(hi)[1] < alpha and hi < 1e6:
            hi *= 2.0
        if p_bounds_at_gamma(hi)[1] < alpha:
            crit_gamma = hi
        else:
            crit_gamma = float(
                optimize.brentq(lambda g: p_bounds_at_gamma(g)[1] - alpha, 1.0, hi, xtol=1e-8)
            )

    return RosenbaumSensitivityResult(
        n_nonzero_pairs=int(len(nz_diffs)),
        signed_rank_statistic=t_stat,
        alpha=alpha,
        critical_breakdown_gamma=crit_gamma,
        curve=curve_pts,
    )


class SensitivitySuiteResult(FrozenCausalModel):
    """Unified formal unmeasured-confounding and parallel-trends sensitivity report."""

    cinelli_hazlett: CinelliHazlettResult | None = None
    e_value: EValueResult | None = None
    rosenbaum: RosenbaumSensitivityResult | None = None
    honest_did: HonestDidSensitivityResult | None = None


def sensitivity_analysis(
    *,
    t_statistic: float | None = None,
    degrees_of_freedom: int | None = None,
    q: float = 1.0,
    alpha: float = 0.05,
    risk_ratio: float | None = None,
    rr_ci_lower: float | None = None,
    rr_ci_upper: float | None = None,
    pair_differences: Sequence[float] | NDArray[Any] | None = None,
    gamma_grid: Sequence[float] = (1.0, 1.25, 1.5, 2.0, 2.5, 3.0, 4.0),
    beta_pre: Sequence[float] | NDArray[Any] | None = None,
    beta_post: Sequence[float] | NDArray[Any] | None = None,
    event_study_vcov: Sequence[Sequence[float]] | NDArray[Any] | None = None,
    honest_did_l_vec: Sequence[float] | NDArray[Any] | None = None,
    honest_did_restriction: Literal["relative_magnitudes", "smoothness"] = "relative_magnitudes",
    honest_did_m_grid: Sequence[float] = (0.0, 0.25, 0.5, 1.0, 1.5, 2.0),
) -> SensitivitySuiteResult:
    """Execute applicable formal sensitivity analyses (Cinelli-Hazlett RV, VanderWeele-Ding
    E-values, Rosenbaum matched-pair Gamma bounds, and Rambachan-Roth HonestDiD bounds).
    """
    ch_res: CinelliHazlettResult | None = None
    ev_res: EValueResult | None = None
    rb_res: RosenbaumSensitivityResult | None = None
    hd_res: HonestDidSensitivityResult | None = None

    if t_statistic is not None and degrees_of_freedom is not None:
        ch_res = cinelli_hazlett_ovb_bounds(
            t_statistic, degrees_of_freedom, q=q, alpha=alpha
        )
    if risk_ratio is not None:
        ev_res = vanderweele_ding_evalue(
            risk_ratio, ci_lower=rr_ci_lower, ci_upper=rr_ci_upper
        )
    if pair_differences is not None:
        rb_res = rosenbaum_gamma_sensitivity(
            pair_differences, gamma_grid=gamma_grid, alpha=alpha
        )
    if beta_pre is not None and beta_post is not None and event_study_vcov is not None:
        hd_res = honest_did_sensitivity(
            beta_pre,
            beta_post,
            event_study_vcov,
            l_vec=honest_did_l_vec,
            restriction=honest_did_restriction,
            m_grid=honest_did_m_grid,
            alpha=alpha,
        )

    if ch_res is None and ev_res is None and rb_res is None and hd_res is None:
        raise ValueError(
            "sensitivity_analysis requires at least one of (t_statistic, degrees_of_freedom), "
            "risk_ratio, pair_differences, or (beta_pre, beta_post, event_study_vcov)."
        )

    return SensitivitySuiteResult(
        cinelli_hazlett=ch_res,
        e_value=ev_res,
        rosenbaum=rb_res,
        honest_did=hd_res,
    )


# ---------------------------------------------------------------------------
# 4. Unified Reproducible Analytical Runner (`execute_analytical_run`)
# ---------------------------------------------------------------------------


def _sanitize_jcs(obj: Any) -> Any:
    """Convert numpy scalars/tuples into RFC 8785 JCS-safe pure Python JSON primitives."""
    if obj is None or isinstance(obj, (bool, str)):
        return obj
    if isinstance(obj, (int, np.integer)):
        return int(obj)
    if isinstance(obj, (float, np.floating)):
        fval = float(obj)
        return fval if math.isfinite(fval) else None
    if isinstance(obj, (list, tuple)):
        return [_sanitize_jcs(v) for v in obj]
    if isinstance(obj, dict):
        return {str(k): _sanitize_jcs(v) for k, v in obj.items()}
    if isinstance(obj, BaseModel):
        return _sanitize_jcs(obj.model_dump(mode="json"))
    return str(obj)


def execute_analytical_run(
    session: Session,
    cas: ContentAddressedStore,
    spec: AnalyticalSpec,
) -> AnalyticalRun:
    """Deterministically execute a validated `AnalyticalSpec` over CAS-verified Parquet data,
    persist an immutable `AnalyticalRun` with RFC 8785 `canonical_sha256`, and link its
    `DATASET -> ANALYTICAL_RUN` edge in the Universal Lineage DAG.
    """
    dataset = session.get(StatisticalDataset, spec.dataset_id)
    if dataset is None:
        raise ValueError(f"StatisticalDataset {spec.dataset_id} not found.")

    validate_analytical_spec(spec, dataset_unit_of_analysis=dataset.unit_of_analysis)

    # Verify cryptographic SHA-256 of Parquet frame in CAS before reading rows
    arrow_table = cas.read_parquet_table(dataset.parquet_sha256)
    rows = arrow_table.to_pylist()

    # Audit Census boundary/FIPS and racial-taxonomy denominator consistency
    is_harm_modality = dataset.source_modality == SourceModality.CENSUS_HARMONIZED_PANEL.value
    denom_audit = audit_denominator_consistency(
        rows,
        denominator_methodology=dataset.denominator_methodology,
        temporal_coverage_edtf=dataset.temporal_coverage_edtf,
        known_measurement_breaks=dataset.known_measurement_breaks_json,
        boundary_harmonized=spec.boundary_harmonized or is_harm_modality,
        denominator_harmonized=spec.denominator_harmonized or is_harm_modality,
        strict=spec.strict_denominator_guard,
    )

    cfg = spec.method_config
    estimates: dict[str, Any]
    uncertainty: dict[str, Any]
    sensitivity: dict[str, Any] = {}
    diagnostics: dict[str, Any] = {}
    limitations: list[str] = [
        f"Missingness regime declared on input dataset: {dataset.missingness_regime}.",
        f"Source modality: {dataset.source_modality}.",
    ]

    if isinstance(cfg, EBShrinkageConfig):
        eb = empirical_bayes_rate_shrinkage(
            counts=[float(r[cfg.count_col]) for r in rows],
            populations=[float(r[cfg.population_col]) for r in rows],
            unit_ids=[str(r[cfg.unit_col]) for r in rows],
            rate_multiplier=cfg.rate_multiplier,
            credible_level=cfg.credible_level,
            method=cfg.estimation_method,
        )
        estimates = {
            "global_reference_rate": eb.global_reference_rate,
            "prior_shape_nu": eb.prior_shape_nu,
            "prior_rate_alpha": eb.prior_rate_alpha,
            "units": [u.model_dump(mode="json") for u in eb.units],
        }
        uncertainty = {
            "credible_level": eb.credible_level,
            "uncertainty_semantics": "BAYESIAN_CREDIBLE_DISTRIBUTION",
        }
        diagnostics = {
            "crude_rate_variance": eb.crude_rate_variance,
            "shrunk_rate_variance": eb.shrunk_rate_variance,
        }

    elif isinstance(cfg, MSECaptureRecaptureConfig):
        if cfg.cell_count_col is not None:
            cap_table: dict[tuple[int, ...], float] = {}
            for r in rows:
                key = tuple(int(r[col]) for col in cfg.list_columns)
                cap_table[key] = cap_table.get(key, 0.0) + float(r[cfg.cell_count_col])
            mse = estimate_mse_dark_figure(
                cap_table,
                selection_criterion=cfg.selection_criterion,
                confidence_level=cfg.confidence_level,
            )
        else:
            inc_mat = [[int(r[col]) for col in cfg.list_columns] for r in rows]
            mse = estimate_mse_dark_figure(
                incident_matrix=inc_mat,
                selection_criterion=cfg.selection_criterion,
                confidence_level=cfg.confidence_level,
            )
        estimates = {
            "n_observed": mse.n_observed,
            "dark_figure_estimate": mse.dark_figure_estimate,
            "total_prevalence_estimate": mse.total_prevalence_estimate,
            "completeness_estimate": mse.completeness_estimate,
            "interaction_terms": mse.interaction_terms,
        }
        uncertainty = {
            "std_error": mse.std_error,
            "ci_lower": mse.ci_lower,
            "ci_upper": mse.ci_upper,
            "confidence_level": mse.confidence_level,
        }
        diagnostics = {
            "selected_model": mse.selected_model,
            "selection_criterion": mse.selection_criterion,
            "num_lists": mse.num_lists,
            "candidate_models": list(mse.candidate_models_summary),
            "bma_posterior_model_weights": dict(mse.bma_posterior_model_weights),
            "bma_inclusion_probabilities": dict(mse.bma_inclusion_probabilities),
            "sparse_overlap_diagnostics": dict(mse.sparse_overlap_diagnostics),
        }
        limitations.extend(mse.warnings)

    elif isinstance(cfg, ManskiBoundsConfig):
        if cfg.bound_kind == "missing_data":
            obs_mask = (
                [bool(r[cfg.observed_col]) for r in rows]
                if cfg.observed_col and cfg.observed_col in rows[0]
                else None
            )
            mb = manski_missing_data_bounds(
                outcomes=[
                    float(r[cfg.outcome_col]) if r.get(cfg.outcome_col) is not None else None
                    for r in rows
                ],
                observed_mask=obs_mask,
                y_min=cfg.y_min,
                y_max=cfg.y_max,
                gamma_grid=cfg.gamma_grid,
            )
            estimates = {
                "lower_bound": mb.lower_bound,
                "upper_bound": mb.upper_bound,
                "bound_width": mb.bound_width,
                "mean_observed": mb.mean_observed,
                "p_observed": mb.p_observed,
            }
            uncertainty = {
                "uncertainty_semantics": "PARTIAL_IDENTIFICATION_MANSKI_BOUNDS",
                "forbid_central_point_line": True,
                "underreporting_envelope": list(mb.underreporting_envelope),
            }
            sensitivity = {
                "reporting_sensitivity_grid": [
                    pt.model_dump(mode="json") for pt in mb.reporting_sensitivity_grid
                ]
            }
        else:
            assert cfg.treatment_col is not None
            miv_vals = [float(r[cfg.miv_col]) for r in rows] if cfg.miv_col else None
            tb = manski_treatment_bounds(
                outcomes=[float(r[cfg.outcome_col]) for r in rows],
                treatments=[int(r[cfg.treatment_col]) for r in rows],
                y_min=cfg.y_min,
                y_max=cfg.y_max,
                miv=miv_vals,
                mtr_direction=cfg.mtr_direction,
            )
            estimates = {
                "worst_case": tb.worst_case.model_dump(mode="json"),
                "mtr": tb.mtr.model_dump(mode="json"),
                "mts": tb.mts.model_dump(mode="json"),
                "miv": tb.miv.model_dump(mode="json") if tb.miv else None,
                "mtr_miv": tb.mtr_miv.model_dump(mode="json") if tb.mtr_miv else None,
            }
            uncertainty = {
                "uncertainty_semantics": "PARTIAL_IDENTIFICATION_MANSKI_BOUNDS",
                "forbid_central_point_line": True,
            }
            diagnostics = {"miv_falsified": tb.miv_falsified}

    elif isinstance(cfg, PeltBreaksConfig):
        sorted_rows = sorted(rows, key=lambda r: r[cfg.time_col])
        exps = (
            [float(r[cfg.exposure_col]) for r in sorted_rows]
            if cfg.exposure_col and cfg.exposure_col in sorted_rows[0]
            else None
        )
        covs = (
            [float(r[cfg.coverage_col]) for r in sorted_rows]
            if cfg.coverage_col and cfg.coverage_col in sorted_rows[0]
            else None
        )
        negs = (
            [float(r[cfg.negative_control_col]) for r in sorted_rows]
            if cfg.negative_control_col and cfg.negative_control_col in sorted_rows[0]
            else None
        )
        corrs = (
            [float(r[cfg.corroborating_modality_col]) for r in sorted_rows]
            if cfg.corroborating_modality_col and cfg.corroborating_modality_col in sorted_rows[0]
            else None
        )
        sb = detect_and_attribute_structural_breaks(
            values=[float(r[cfg.value_col]) for r in sorted_rows],
            periods=[r[cfg.time_col] for r in sorted_rows],
            exposures=exps,
            coverage_series=covs,
            negative_control_series=negs,
            corroborating_series=corrs,
            known_admin_breaks=dataset.known_measurement_breaks_json,
            cost_model=cfg.cost_model,
            penalty_scale=cfg.penalty_scale,
            min_segment_size=cfg.min_segment_size,
        )
        estimates = {
            "break_indices": list(sb.break_indices),
            "attributed_breaks": [b.model_dump(mode="json") for b in sb.attributed_breaks],
        }
        uncertainty = {"penalty_value": sb.penalty_value}
        diagnostics = {"total_penalized_cost": sb.total_penalized_cost}

    elif isinstance(cfg, HawkesContagionConfig):
        sorted_rows = sorted(rows, key=lambda r: float(r[cfg.timestamp_col]))
        z_events = (
            [[float(r[c]) for c in cfg.covariate_cols] for r in sorted_rows]
            if cfg.covariate_cols
            else None
        )
        hk = fit_hawkes_contagion_process(
            timestamps=[float(r[cfg.timestamp_col]) for r in sorted_rows],
            horizon_start=cfg.horizon_start,
            horizon_end=cfg.horizon_end,
            covariates_at_events=z_events,
        )
        estimates = {
            "baseline_mu0": hk.baseline_mu0,
            "exogenous_weights_eta": list(hk.exogenous_weights_eta),
            "branching_ratio_alpha": hk.branching_ratio_alpha,
            "decay_rate_beta": hk.decay_rate_beta,
            "cluster_size_multiplier": hk.cluster_size_multiplier,
        }
        uncertainty = {"aic": hk.aic, "log_likelihood": hk.log_likelihood}
        diagnostics = {
            "meyer_ks_statistic": hk.meyer_ks_statistic,
            "meyer_ks_pvalue": hk.meyer_ks_pvalue,
            "converged": hk.converged,
        }
        limitations.append(
            "Self-excitation alpha reflects conditional temporal clustering only after adjusting "
            "for included exogenous covariates; unobserved common shocks can inflate alpha."
        )

    elif isinstance(cfg, CallawaySantAnnaDidConfig):
        cs = callaway_santanna_staggered_did(
            rows,
            unit_col=cfg.unit_col,
            time_col=cfg.time_col,
            outcome_col=cfg.outcome_col,
            cohort_col=cfg.cohort_col,
            covariate_cols=cfg.covariate_cols,
            control_group=cfg.control_group,
            anticipation_periods=cfg.anticipation_periods,
            bootstrap_iterations=cfg.bootstrap_iterations,
            random_seed=spec.random_seed,
            honest_did_restriction=cfg.honest_did_restriction,
            honest_did_m_grid=cfg.honest_did_m_grid,
        )
        df_approx = max(2, cs.n_units - 2)
        ovb = cinelli_hazlett_ovb_bounds(cs.overall_t_stat, df_approx)
        estimates = {
            "overall_att": cs.overall_att,
            "twfe_comparison_estimate": cs.twfe_estimate,
            "event_study": [pt.model_dump(mode="json") for pt in cs.event_study],
            "group_time_effects": [gt.model_dump(mode="json") for gt in cs.group_time_effects],
        }
        uncertainty = {
            "overall_se": cs.overall_se,
            "overall_ci_lower": cs.overall_ci_lower,
            "overall_ci_upper": cs.overall_ci_upper,
            "simultaneous_crit_value": cs.simultaneous_crit_value,
        }
        sensitivity = {"cinelli_hazlett_ovb": ovb.model_dump(mode="json")}
        if cs.honest_did is not None:
            sensitivity["honest_did"] = cs.honest_did.model_dump(mode="json")
        diagnostics = {
            "pretrend_wald_stat": cs.pretrend_wald_stat,
            "pretrend_wald_df": cs.pretrend_wald_df,
            "pretrend_wald_pvalue": cs.pretrend_wald_pvalue,
            "twfe_negative_weight_share": cs.twfe_negative_weight_share,
            "twfe_negative_weight_sum": cs.twfe_negative_weight_sum,
        }
        limitations.extend(cs.warnings)

    elif isinstance(cfg, SyntheticDidConfig):
        sd = synthetic_did(
            rows,
            unit_col=cfg.unit_col,
            time_col=cfg.time_col,
            outcome_col=cfg.outcome_col,
            treatment_col=cfg.treatment_col,
            se_method=cfg.se_method,
            max_placebo_draws=cfg.max_placebo_draws,
            random_seed=spec.random_seed,
        )
        df_sd = max(2, sd.n_control_units + sd.n_treated_units - 2)
        ovb = cinelli_hazlett_ovb_bounds(sd.t_stat, df_sd)
        estimates = {
            "att": sd.att,
            "simple_did_estimate": sd.simple_did_estimate,
            "unit_weights": sd.unit_weights,
            "time_weights": sd.time_weights,
        }
        uncertainty = {
            "std_error": sd.std_error,
            "ci_lower": sd.ci_lower,
            "ci_upper": sd.ci_upper,
            "se_method_used": sd.se_method_used,
        }
        sensitivity = {"cinelli_hazlett_ovb": ovb.model_dump(mode="json")}
        diagnostics = {
            "pre_treatment_alignment_rmse": sd.pre_treatment_alignment_rmse,
            "zeta_unit_reg": sd.zeta_unit_reg,
            "zeta_time_reg": sd.zeta_time_reg,
        }

    elif isinstance(cfg, SpatialMoranConfig):
        sorted_rows = sorted(rows, key=lambda r: str(r[cfg.unit_col]))
        sp_unit_ids = [str(r[cfg.unit_col]) for r in sorted_rows]
        sp_vals = [float(r[cfg.value_col]) for r in sorted_rows]

        if cfg.weight_scheme in ("geojson_queen", "geojson_rook"):
            polys: list[Mapping[str, Any]] = []
            for r in sorted_rows:
                raw_geom = r[cfg.geojson_col]
                parsed_geom = (
                    json.loads(raw_geom) if isinstance(raw_geom, str) else raw_geom
                )
                if not isinstance(parsed_geom, Mapping):
                    raise ValueError(
                        f"Column {cfg.geojson_col!r} must contain GeoJSON objects or JSON strings."
                    )
                polys.append(parsed_geom)
            contiguity_mode: Literal["queen", "rook"] = (
                "queen" if cfg.weight_scheme == "geojson_queen" else "rook"
            )
            sp_weights = build_spatial_weights(
                unit_ids=sp_unit_ids,
                polygons_geojson=polys,
                contiguity=contiguity_mode,
            )
        elif cfg.weight_scheme == "neighbors_col":
            nbr_map: dict[str, list[str]] = {}
            for uid, r in zip(sp_unit_ids, sorted_rows, strict=True):
                raw_nbrs = r.get(cfg.neighbors_col)
                if raw_nbrs is None:
                    nbr_map[uid] = []
                elif isinstance(raw_nbrs, str):
                    stripped_nb = raw_nbrs.strip()
                    if stripped_nb.startswith("["):
                        nbr_map[uid] = [str(x) for x in json.loads(stripped_nb)]
                    else:
                        nbr_map[uid] = [
                            tok.strip() for tok in stripped_nb.split(",") if tok.strip()
                        ]
                elif isinstance(raw_nbrs, Sequence):
                    nbr_map[uid] = [str(x) for x in raw_nbrs]
                else:
                    raise ValueError(
                        f"Column {cfg.neighbors_col!r} must contain neighbor lists or strings."
                    )
            sp_weights = build_spatial_weights(
                unit_ids=sp_unit_ids,
                neighbors_map=nbr_map,
            )
        else:
            centroid_scheme: Literal["knn", "inverse_distance", "distance_band"] = (
                "knn"
                if cfg.weight_scheme == "knn"
                else (
                    "inverse_distance"
                    if cfg.weight_scheme == "inverse_distance"
                    else "distance_band"
                )
            )
            sp_weights = build_spatial_weights(
                unit_ids=sp_unit_ids,
                latitudes=[float(r[cfg.latitude_col]) for r in sorted_rows],
                longitudes=[float(r[cfg.longitude_col]) for r in sorted_rows],
                weight_scheme=centroid_scheme,
                k_neighbors=cfg.k_neighbors,
                max_distance_km=cfg.max_distance_km,
                inverse_distance_power=cfg.inverse_distance_power,
            )

        sp_res = spatial_autocorrelation_diagnostics(
            sp_vals,
            sp_weights,
            unit_ids=sp_unit_ids,
            unit_of_analysis=dataset.unit_of_analysis or spec.unit_of_analysis,
            target_inferential_level=spec.target_inferential_level,
            fdr_alpha=cfg.fdr_alpha,
            permutations=cfg.permutations,
            random_seed=spec.random_seed,
        )
        estimates = {
            "morans_i": sp_res.global_moran.morans_i,
            "expected_i": sp_res.global_moran.expected_i,
            "cluster_counts": sp_res.cluster_counts,
            "lisa_units": [u.model_dump(mode="json") for u in sp_res.lisa_units],
        }
        uncertainty = {
            "var_randomization": sp_res.global_moran.var_randomization,
            "std_error": sp_res.global_moran.std_error,
            "z_score": sp_res.global_moran.z_score,
            "p_value_normal": sp_res.global_moran.p_value_normal,
            "p_value_permutation": sp_res.global_moran.p_value_permutation,
            "fdr_alpha": sp_res.fdr_alpha,
        }
        diagnostics = {
            "weight_scheme_used": sp_weights.scheme_used,
            "s0": sp_weights.s0,
            "island_units": list(sp_res.island_units),
            "permutations": sp_res.global_moran.permutations,
        }
        limitations.extend(sp_res.warnings)

    elif isinstance(cfg, Bym2SpatialEbConfig):
        sorted_rows = sorted(rows, key=lambda r: str(r[cfg.unit_col]))
        bym_ids = [str(r[cfg.unit_col]) for r in sorted_rows]
        nbr_map_bym: dict[str, list[str]] = {}
        for uid, r in zip(bym_ids, sorted_rows, strict=True):
            raw_nbrs = r.get(cfg.neighbors_col)
            if raw_nbrs is None:
                nbr_map_bym[uid] = []
            elif isinstance(raw_nbrs, str):
                stripped_nb = raw_nbrs.strip()
                if stripped_nb.startswith("["):
                    nbr_map_bym[uid] = [str(x) for x in json.loads(stripped_nb)]
                else:
                    nbr_map_bym[uid] = [
                        tok.strip() for tok in stripped_nb.split(",") if tok.strip()
                    ]
            elif isinstance(raw_nbrs, Sequence):
                nbr_map_bym[uid] = [str(x) for x in raw_nbrs]
            else:
                raise ValueError(f"Column {cfg.neighbors_col!r} must contain neighbor lists.")
        bym_weights = build_spatial_weights(unit_ids=bym_ids, neighbors_map=nbr_map_bym)
        bym_res = spatial_bym2_eb_shrinkage(
            unit_ids=bym_ids,
            counts=[float(r[cfg.count_col]) for r in sorted_rows],
            populations=[float(r[cfg.population_col]) for r in sorted_rows],
            weights=bym_weights,
            rate_multiplier=cfg.rate_multiplier,
            credible_level=cfg.credible_level,
            unit_of_analysis=dataset.unit_of_analysis or spec.unit_of_analysis,
            target_inferential_level=spec.target_inferential_level,
        )
        estimates = {
            "global_reference_rate": bym_res.global_reference_rate,
            "spatial_mixing_rho": bym_res.spatial_mixing_rho,
            "total_precision_tau": bym_res.total_precision_tau,
            "units": [u.model_dump(mode="json") for u in bym_res.units],
        }
        uncertainty = {
            "credible_level": bym_res.credible_level,
            "uncertainty_semantics": "BAYESIAN_CREDIBLE_DISTRIBUTION",
        }
        diagnostics = {
            "marginal_log_likelihood": bym_res.marginal_log_likelihood,
            "crude_rate_variance": bym_res.crude_rate_variance,
            "unstructured_eb_rate_variance": bym_res.unstructured_eb_rate_variance,
            "bym2_rate_variance": bym_res.bym2_rate_variance,
            "max_abs_rate_diff_vs_unstructured": bym_res.max_abs_rate_diff_vs_unstructured,
            "island_units": list(bym_res.island_units),
        }
        limitations.extend(bym_res.warnings)

    elif isinstance(cfg, DuncanDavisBoundsConfig):
        pop_vals = (
            [float(r[cfg.population_col]) for r in rows]
            if cfg.population_col and cfg.population_col in rows[0]
            else None
        )
        dd = duncan_davis_ecological_bounds(
            group_shares=[float(r[cfg.group_share_col]) for r in rows],
            outcome_rates=[float(r[cfg.outcome_rate_col]) for r in rows],
            populations=pop_vals,
        )
        estimates = {
            "aggregate_group_lower": dd.aggregate_group_lower,
            "aggregate_group_upper": dd.aggregate_group_upper,
            "aggregate_complement_lower": dd.aggregate_complement_lower,
            "aggregate_complement_upper": dd.aggregate_complement_upper,
            "unit_bounds_count": len(dd.unit_bounds),
        }
        uncertainty = {
            "uncertainty_semantics": "PARTIAL_IDENTIFICATION_MANSKI_BOUNDS",
            "forbid_central_point_line": True,
        }
        diagnostics = {
            "n_units": len(dd.unit_bounds),
            "aggregate_group_bound_width": dd.aggregate_group_upper - dd.aggregate_group_lower,
        }
        limitations.append(
            "ECOLOGICAL_FALLACY_GUARD (Robinson 1950; Duncan & Davis 1953): Deterministic 2x2 "
            "accounting bounds strictly bracket aggregate subgroup rates without parametric "
            "ecological-inference extrapolation or individual-level attribution."
        )

    else:
        raise ValueError(f"Unsupported method configuration: {type(cfg)!r}")

    diagnostics["denominator_audit"] = denom_audit.model_dump(mode="json")
    limitations.extend(denom_audit.warnings)

    clean_spec = _sanitize_jcs(spec.model_dump(mode="json"))
    clean_estimates = _sanitize_jcs(estimates)
    clean_uncertainty = _sanitize_jcs(uncertainty)
    clean_sensitivity = _sanitize_jcs(sensitivity)
    clean_diagnostics = _sanitize_jcs(diagnostics)
    spec_digest = canonical_sha256(clean_spec)
    code_ver = sonderance.__version__

    canonical_manifest = {
        "dataset_id": str(dataset.id),
        "dataset_parquet_sha256": dataset.parquet_sha256,
        "spec_sha256": spec_digest,
        "code_version": code_ver,
        "random_seed": spec.random_seed,
        "estimates": clean_estimates,
        "uncertainty": clean_uncertainty,
        "sensitivity": clean_sensitivity,
        "diagnostics": clean_diagnostics,
    }
    run_sha256 = canonical_sha256(canonical_manifest)

    settings = get_settings()
    run_id = new_uuid7()
    run_ark = mint_ark(
        ArkObjectKind.ANALYTICAL_RUN,
        run_id,
        naan=settings.ark_naan,
        shoulder=settings.ark_shoulder,
    )

    run = AnalyticalRun(
        id=run_id,
        ark_id=run_ark,
        dataset_id=dataset.id,
        research_question=spec.research_question,
        method_family=cfg.method.upper(),
        epistemic_rung=spec.epistemic_rung.value,
        spec_ast_json=clean_spec,
        spec_sha256=spec_digest,
        code_version=code_ver,
        random_seed=spec.random_seed,
        estimates_json=clean_estimates,
        uncertainty_json=clean_uncertainty,
        sensitivity_json=clean_sensitivity,
        diagnostics_json=clean_diagnostics,
        limitations_json=limitations,
        freshness_status="FRESH",
        canonical_sha256=run_sha256,
    )
    session.add(run)
    session.flush()

    ds_node = register_lineage_node(
        session,
        node_kind="DATASET",
        object_id=dataset.id,
        ark_id=dataset.ark_id,
        content_sha256=dataset.parquet_sha256,
    )
    run_node = register_lineage_node(
        session,
        node_kind="ANALYTICAL_RUN",
        object_id=run.id,
        ark_id=run.ark_id,
        content_sha256=run_sha256,
    )
    add_lineage_dependency(
        session,
        upstream_node_id=ds_node.id,
        downstream_node_id=run_node.id,
        derivation_role="PRIMARY_INPUT_DATASET",
    )
    return run
