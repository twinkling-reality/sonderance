"""Rambachan & Roth (2023) HonestDiD Pre-Trend Sensitivity Analysis for Event-Study and
Staggered Difference-in-Differences Designs.

Implements partial-identification bounds, worst-case bias linear programs, folded-normal and
Imbens-Manski critical values, robust confidence intervals, and parallel-trends breakdown
thresholds (M_bar*) under Relative Magnitudes (Delta^RM) and Smoothness / Bounded
Second-Differences (Delta^SD) restrictions.

References
----------
- Rambachan, A., & Roth, J. (2023). A more credible approach to parallel trends.
  Review of Economic Studies, 90(5), 2555-2591.
- Armstrong, T. B., & Kolesar, M. (2018). Optimal inference in a class of regression models.
  Econometrica, 86(2), 655-683.
- Imbens, G. W., & Manski, C. F. (2004). Confidence intervals for partially identified
  parameters. Econometrica, 72(6), 1845-1857.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from enum import StrEnum
from typing import Any, Literal

import numpy as np
from numpy.typing import NDArray
from pydantic import BaseModel, ConfigDict
from scipy import optimize, stats


class FrozenHonestDidModel(BaseModel):
    """Immutable HonestDiD sensitivity result node."""

    model_config = ConfigDict(frozen=True, extra="forbid")


class HonestDidRestrictionKind(StrEnum):
    """Parallel-trends violation set taxonomy (Rambachan & Roth 2023, Section 2.2)."""

    RELATIVE_MAGNITUDES = "relative_magnitudes"
    SMOOTHNESS = "smoothness"


class HonestDidGridPoint(FrozenHonestDidModel):
    """Identified-set bounds and (1 - alpha) robust confidence interval at sensitivity parameter M."""

    m_bar: float
    identified_set_lower: float
    identified_set_upper: float
    ci_lower: float
    ci_upper: float
    ci_width: float
    worst_case_bias: float
    includes_zero: bool


class HonestDidSensitivityResult(FrozenHonestDidModel):
    """Complete Rambachan & Roth (2023) HonestDiD sensitivity curve and breakdown value M*."""

    restriction: Literal["relative_magnitudes", "smoothness"]
    alpha: float
    confidence_level: float
    target_estimate: float
    baseline_se: float
    baseline_ci_lower: float
    baseline_ci_upper: float
    max_pretrend_violation: float
    max_pretrend_second_diff: float
    n_pre_periods: int
    n_post_periods: int
    l_weights: tuple[float, ...]
    breakdown_m_star: float | None
    breakdown_is_unbounded: bool
    forbid_central_point_line: bool = True
    grid: tuple[HonestDidGridPoint, ...]


def folded_normal_critical_value(bias_se_ratio: float, alpha: float = 0.05) -> float:
    """Compute the (1 - alpha) quantile cv_{1-alpha}(r) of |N(r, 1)| for bias-to-SE ratio r >= 0.

    Solves Phi(c - r) + Phi(c + r) - 1 = 1 - alpha via the overflow-immune parameterization
    u = c - r in [z_{1-alpha}, z_{1-alpha/2}] where sf(u) + sf(u + 2r) = alpha.
    """
    if bias_se_ratio < 0.0 or not math.isfinite(bias_se_ratio):
        raise ValueError(f"bias_se_ratio must be finite and >= 0, got {bias_se_ratio}.")
    if not (0.0 < alpha < 1.0):
        raise ValueError(f"alpha must lie in (0, 1), got {alpha}.")

    z_two_sided = float(stats.norm.ppf(1.0 - alpha / 2.0))
    if bias_se_ratio <= 1e-15:
        return z_two_sided

    z_one_sided = float(stats.norm.ppf(1.0 - alpha))
    if bias_se_ratio > 20.0:
        return bias_se_ratio + z_one_sided

    def tail_eq(u: float) -> float:
        return float(stats.norm.sf(u) + stats.norm.sf(u + 2.0 * bias_se_ratio) - alpha)

    if tail_eq(z_one_sided) <= 0.0:
        return bias_se_ratio + z_one_sided
    if tail_eq(z_two_sided) >= 0.0:
        return bias_se_ratio + z_two_sided

    u_star = float(optimize.brentq(tail_eq, z_one_sided, z_two_sided, xtol=1e-14))
    return bias_se_ratio + u_star


def imbens_manski_critical_value(normalized_id_width: float, alpha: float = 0.05) -> float:
    """Compute Imbens & Manski (2004) critical value c_IM solving Phi(c + delta) - Phi(-c) = 1 - alpha."""
    if normalized_id_width < 0.0 or not math.isfinite(normalized_id_width):
        raise ValueError(
            f"normalized_id_width must be finite and >= 0, got {normalized_id_width}."
        )
    if not (0.0 < alpha < 1.0):
        raise ValueError(f"alpha must lie in (0, 1), got {alpha}.")

    z_two_sided = float(stats.norm.ppf(1.0 - alpha / 2.0))
    if normalized_id_width <= 1e-15:
        return z_two_sided

    z_one_sided = float(stats.norm.ppf(1.0 - alpha))
    if normalized_id_width > 40.0:
        return z_one_sided

    def im_eq(c: float) -> float:
        return float(stats.norm.sf(c) + stats.norm.sf(c + normalized_id_width) - alpha)

    if im_eq(z_one_sided) <= 0.0:
        return z_one_sided
    if im_eq(z_two_sided) >= 0.0:
        return z_two_sided
    return float(optimize.brentq(im_eq, z_one_sided, z_two_sided, xtol=1e-14))


def _build_pre_first_diff_matrix(t_pre: int) -> NDArray[np.float64]:
    """Construct T_pre x T_pre pre-treatment first-difference operator D_pre with delta_0 = 0.

    Given pre-treatment vector delta_pre = (delta_{-T_pre}, ..., delta_{-1})^T, rows encode
    delta_{s+1} - delta_s for s = -T_pre, ..., -1 (with final row delta_0 - delta_{-1} = -delta_{-1}).
    """
    d_pre = np.zeros((t_pre, t_pre), dtype=np.float64)
    for j in range(t_pre - 1):
        d_pre[j, j] = -1.0
        d_pre[j, j + 1] = 1.0
    d_pre[t_pre - 1, t_pre - 1] = -1.0
    return d_pre


def _build_post_first_diff_matrix(t_post: int) -> NDArray[np.float64]:
    """Construct T_post x T_post post-treatment first-difference operator D_post with delta_0 = 0."""
    d_post = np.zeros((t_post, t_post), dtype=np.float64)
    d_post[0, 0] = 1.0
    for k in range(1, t_post):
        d_post[k, k - 1] = -1.0
        d_post[k, k] = 1.0
    return d_post


def _build_second_diff_matrix(t_pre: int, t_post: int) -> NDArray[np.float64]:
    """Construct (T_pre + T_post - 1) x (T_pre + T_post) second-difference matrix A_SD (delta_0 = 0).

    Rows correspond to interior periods t in {-T_pre + 1, ..., T_post - 1}, computing
    (delta_{t+1} - delta_t) - (delta_t - delta_{t-1}) = delta_{t+1} - 2*delta_t + delta_{t-1}.
    """
    total_nonref = t_pre + t_post
    full_times = [*range(-t_pre, 0), 0, *range(1, t_post + 1)]
    time_to_col: dict[int, int] = {}
    col = 0
    for tm in full_times:
        if tm != 0:
            time_to_col[tm] = col
            col += 1

    rows: list[NDArray[np.float64]] = []
    for idx in range(1, len(full_times) - 1):
        t_prev = full_times[idx - 1]
        t_curr = full_times[idx]
        t_next = full_times[idx + 1]
        row = np.zeros(total_nonref, dtype=np.float64)
        if t_prev != 0:
            row[time_to_col[t_prev]] += 1.0
        if t_curr != 0:
            row[time_to_col[t_curr]] -= 2.0
        if t_next != 0:
            row[time_to_col[t_next]] += 1.0
        rows.append(row)

    return np.vstack(rows)


def _solve_rm_unit_post_bias_lp(l_arr: NDArray[np.float64]) -> float:
    """Solve max_{delta_post} l^T delta_post s.t. |D_post delta_post|_inf <= 1 via HiGHS LP."""
    t_post = len(l_arr)
    d_post = _build_post_first_diff_matrix(t_post)
    a_ub = np.vstack((d_post, -d_post))
    b_ub = np.ones(2 * t_post, dtype=np.float64)
    bounds = [(None, None) for _ in range(t_post)]

    res = optimize.linprog(
        c=-l_arr,
        A_ub=a_ub,
        b_ub=b_ub,
        bounds=bounds,
        method="highs",
    )
    suffix_closed_form = float(np.sum(np.abs(np.cumsum(l_arr[::-1])[::-1])))
    if not res.success or res.fun is None:
        return suffix_closed_form
    return max(0.0, float(-res.fun))


def _solve_sd_unit_bias_lp(
    a_sd: NDArray[np.float64],
    v_weights: NDArray[np.float64],
) -> float:
    """Solve sup_{|A_SD delta|_inf <= 1} v^T delta via HiGHS linear programming."""
    n_sd, n_vars = a_sd.shape
    a_ub = np.vstack((a_sd, -a_sd))
    b_ub = np.ones(2 * n_sd, dtype=np.float64)
    bounds = [(None, None) for _ in range(n_vars)]

    res = optimize.linprog(
        c=-v_weights,
        A_ub=a_ub,
        b_ub=b_ub,
        bounds=bounds,
        method="highs",
    )
    if res.success and res.fun is not None:
        return max(0.0, float(-res.fun))

    # Exact full-row-rank LP dual fallback: min ||eta||_1 s.t. A_SD^T eta = v_weights
    eta = np.linalg.lstsq(a_sd.T, v_weights, rcond=None)[0]
    return float(np.sum(np.abs(eta)))


def _solve_sd_identified_set_lp(
    a_sd: NDArray[np.float64],
    beta_pre: NDArray[np.float64],
    beta_post: NDArray[np.float64],
    l_arr: NDArray[np.float64],
    m_val: float,
) -> tuple[float, float]:
    """Compute plug-in identified-set bounds [theta_lb, theta_ub] under Delta^SD(M) via HiGHS LP."""
    t_pre = len(beta_pre)
    t_post = len(beta_post)
    n_sd = a_sd.shape[0]
    a_pre = a_sd[:, :t_pre]
    a_post = a_sd[:, t_pre:]

    # First check if delta_pre = beta_pre is feasible on pre-only rows; if sample noise violates M,
    # project delta_pre to the closest L1-feasible pre-trend in Delta^SD(M) so bounds remain non-empty.
    effective_delta_pre = beta_pre.copy()
    pre_only_mask = np.all(np.abs(a_post) <= 1e-15, axis=1)
    if np.any(pre_only_mask):
        max_pre_viol = float(np.max(np.abs(a_pre[pre_only_mask] @ beta_pre)))
        if max_pre_viol > m_val + 1e-12:
            # L1 projection LP: min sum(u_i) s.t. -u <= delta_pre - beta_pre <= u and |A_SD delta| <= M
            # Variables: [delta_pre (t_pre), delta_post (t_post), slack_u (t_pre)]
            n_total = t_pre + t_post + t_pre
            c_proj = np.zeros(n_total, dtype=np.float64)
            c_proj[t_pre + t_post :] = 1.0

            rows_ub: list[NDArray[np.float64]] = []
            rhs_ub: list[float] = []
            for r_idx in range(n_sd):
                r_pos = np.zeros(n_total, dtype=np.float64)
                r_pos[: t_pre + t_post] = a_sd[r_idx]
                rows_ub.append(r_pos)
                rhs_ub.append(m_val)

                r_neg = np.zeros(n_total, dtype=np.float64)
                r_neg[: t_pre + t_post] = -a_sd[r_idx]
                rows_ub.append(r_neg)
                rhs_ub.append(m_val)

            for i in range(t_pre):
                r1 = np.zeros(n_total, dtype=np.float64)
                r1[i] = 1.0
                r1[t_pre + t_post + i] = -1.0
                rows_ub.append(r1)
                rhs_ub.append(float(beta_pre[i]))

                r2 = np.zeros(n_total, dtype=np.float64)
                r2[i] = -1.0
                r2[t_pre + t_post + i] = -1.0
                rows_ub.append(r2)
                rhs_ub.append(-float(beta_pre[i]))

            bounds_proj: list[tuple[float | None, float | None]] = [
                *((None, None) for _ in range(t_pre + t_post)),
                *((0.0, None) for _ in range(t_pre)),
            ]
            proj_res = optimize.linprog(
                c=c_proj,
                A_ub=np.vstack(rows_ub),
                b_ub=np.asarray(rhs_ub, dtype=np.float64),
                bounds=bounds_proj,
                method="highs",
            )
            if proj_res.success and proj_res.x is not None:
                effective_delta_pre = np.asarray(proj_res.x[:t_pre], dtype=np.float64)

    offset = a_pre @ effective_delta_pre
    a_ub_post = np.vstack((a_post, -a_post))
    b_ub_post = np.concatenate((m_val - offset, m_val + offset))
    bounds_post = [(None, None) for _ in range(t_post)]

    res_max = optimize.linprog(
        c=-l_arr,
        A_ub=a_ub_post,
        b_ub=b_ub_post,
        bounds=bounds_post,
        method="highs",
    )
    res_min = optimize.linprog(
        c=l_arr,
        A_ub=a_ub_post,
        b_ub=b_ub_post,
        bounds=bounds_post,
        method="highs",
    )

    target_raw = float(np.dot(l_arr, beta_post))
    if res_max.success and res_min.success and res_max.fun is not None and res_min.fun is not None:
        max_bias = float(-res_max.fun)
        min_bias = float(res_min.fun)
        id_lb = target_raw - max_bias
        id_ub = target_raw - min_bias
        return (min(id_lb, id_ub), max(id_lb, id_ub))

    return (target_raw, target_raw)


def _compute_gauss_markov_linear_trend_weights(
    sigma: NDArray[np.float64],
    l_arr: NDArray[np.float64],
    t_pre: int,
    t_post: int,
) -> NDArray[np.float64]:
    """Compute minimum-variance pre-period weights w satisfying t_pre^T w = t_post^T l.

    Under exact linear trend delta_t = c * t (M = 0 in Delta^SD(M)), theta_hat(w) = l^T beta_post - w^T beta_pre
    is unbiased for l^T tau_post and minimizes Var(l^T beta_post - w^T beta_pre).
    """
    t_pre_vec = np.arange(-t_pre, 0, dtype=np.float64)
    t_post_vec = np.arange(1, t_post + 1, dtype=np.float64)
    tau_l = float(np.dot(t_post_vec, l_arr))

    if t_pre == 1:
        # t_pre_vec = [-1.0], so -1.0 * w_0 = tau_l => w_0 = -tau_l
        return np.array([-tau_l], dtype=np.float64)

    sig_pre = sigma[:t_pre, :t_pre]
    sig_pre_post = sigma[:t_pre, t_pre:]
    cov_pre_target = sig_pre_post @ l_arr

    # Minimize w^T sig_pre w - 2 w^T cov_pre_target s.t. t_pre_vec^T w = tau_l via KKT system.
    # Add tiny ridge 1e-10 * trace/t_pre when sig_pre is singular so singular/noiseless panels
    # cleanly select the minimum-norm unbiased trend weights.
    ridge = max(1e-12, 1e-10 * float(np.trace(sig_pre)) / t_pre)
    kkt = np.zeros((t_pre + 1, t_pre + 1), dtype=np.float64)
    kkt[:t_pre, :t_pre] = sig_pre + ridge * np.eye(t_pre, dtype=np.float64)
    kkt[:t_pre, t_pre] = t_pre_vec
    kkt[t_pre, :t_pre] = t_pre_vec
    rhs = np.zeros(t_pre + 1, dtype=np.float64)
    rhs[:t_pre] = cov_pre_target
    rhs[t_pre] = tau_l

    sol = np.linalg.solve(kkt, rhs)
    return np.asarray(sol[:t_pre], dtype=np.float64)


def _validate_and_symmetrize_vcov(
    sigma_raw: Sequence[Sequence[float]] | NDArray[Any],
    expected_dim: int,
) -> NDArray[np.float64]:
    sigma = np.asarray(sigma_raw, dtype=np.float64)
    if sigma.ndim != 2 or sigma.shape != (expected_dim, expected_dim):
        raise ValueError(
            f"sigma must have shape ({expected_dim}, {expected_dim}), got {sigma.shape}."
        )
    if np.any(~np.isfinite(sigma)):
        raise ValueError("sigma variance-covariance matrix entries must be finite.")

    sym = 0.5 * (sigma + sigma.T)
    eigvals, eigvecs = np.linalg.eigh(sym)
    max_eig = max(float(np.max(eigvals)), 1.0)
    if float(np.min(eigvals)) < -1e-6 * max_eig:
        raise ValueError(
            f"sigma must be positive semidefinite; minimum eigenvalue is {float(np.min(eigvals)):.4e}."
        )
    clipped_eigs = np.maximum(eigvals, 0.0)
    return (eigvecs * clipped_eigs) @ eigvecs.T


def honest_did_sensitivity(
    beta_pre: Sequence[float] | NDArray[Any],
    beta_post: Sequence[float] | NDArray[Any],
    sigma: Sequence[Sequence[float]] | NDArray[Any],
    *,
    l_vec: Sequence[float] | NDArray[Any] | None = None,
    restriction: Literal["relative_magnitudes", "smoothness"]
    | HonestDidRestrictionKind = "relative_magnitudes",
    m_grid: Sequence[float] = (0.0, 0.25, 0.5, 1.0, 1.5, 2.0),
    alpha: float = 0.05,
) -> HonestDidSensitivityResult:
    """Execute Rambachan & Roth (2023) HonestDiD parallel-trends sensitivity analysis.

    Parameters
    ----------
    beta_pre:
        Pre-treatment event-study coefficients ordered from earliest lead (-T_pre) to (-1),
        relative to normalized reference period t = 0 (delta_0 = 0).
    beta_post:
        Post-treatment event-study coefficients ordered from (+1) to (+T_post).
    sigma:
        Joint (T_pre + T_post) x (T_pre + T_post) variance-covariance matrix of (beta_pre, beta_post).
    l_vec:
        Target linear combination weights over post-treatment effects (l^T tau_post). Defaults
        to the average post-treatment effect (1/T_post, ..., 1/T_post).
    restriction:
        Either ``"relative_magnitudes"`` (Delta^RM(M_bar)) or ``"smoothness"`` (Delta^SD(M)).
    m_grid:
        Non-negative sensitivity multipliers M_bar (for Delta^RM) or slope-change bounds M (for Delta^SD).
    alpha:
        Significance level in (0, 1); robust confidence sets have asymptotic coverage >= 1 - alpha.
    """
    b_pre = np.asarray(beta_pre, dtype=np.float64)
    b_post = np.asarray(beta_post, dtype=np.float64)
    if b_pre.ndim != 1 or len(b_pre) < 1 or np.any(~np.isfinite(b_pre)):
        raise ValueError("beta_pre must be a finite 1D sequence with T_pre >= 1.")
    if b_post.ndim != 1 or len(b_post) < 1 or np.any(~np.isfinite(b_post)):
        raise ValueError("beta_post must be a finite 1D sequence with T_post >= 1.")
    if not (0.0 < alpha < 1.0):
        raise ValueError(f"alpha must lie in (0, 1), got {alpha}.")

    t_pre = len(b_pre)
    t_post = len(b_post)
    sig_mat = _validate_and_symmetrize_vcov(sigma, t_pre + t_post)

    if l_vec is None:
        l_arr = np.full(t_post, 1.0 / t_post, dtype=np.float64)
    else:
        l_arr = np.asarray(l_vec, dtype=np.float64)
        if l_arr.ndim != 1 or len(l_arr) != t_post or np.any(~np.isfinite(l_arr)):
            raise ValueError(f"l_vec must be a finite 1D sequence of length T_post={t_post}.")
        if float(np.linalg.norm(l_arr)) <= 1e-15:
            raise ValueError("l_vec cannot be identically zero.")

    sorted_m = sorted({float(m) for m in m_grid})
    if not sorted_m or any(not math.isfinite(m) or m < 0.0 for m in sorted_m):
        raise ValueError("m_grid must be non-empty with finite sensitivity values >= 0.")

    rest_str: Literal["relative_magnitudes", "smoothness"]
    if isinstance(restriction, HonestDidRestrictionKind):
        rest_str = (
            "relative_magnitudes"
            if restriction == HonestDidRestrictionKind.RELATIVE_MAGNITUDES
            else "smoothness"
        )
    elif restriction in ("relative_magnitudes", "smoothness"):
        rest_str = restriction
    else:
        raise ValueError(
            f"restriction must be 'relative_magnitudes' or 'smoothness', got {restriction!r}."
        )

    b_joint = np.concatenate((b_pre, b_post))
    d_pre = _build_pre_first_diff_matrix(t_pre)
    pre_diffs = d_pre @ b_pre
    max_pre_viol = float(np.max(np.abs(pre_diffs)))

    if t_pre >= 2:
        a_sd_full = _build_second_diff_matrix(t_pre, t_post)
        pre_only_rows = np.all(np.abs(a_sd_full[:, t_pre:]) <= 1e-15, axis=1)
        max_pre_sd = float(np.max(np.abs(a_sd_full[pre_only_rows, :t_pre] @ b_pre)))
    else:
        max_pre_sd = 0.0

    z_crit = float(stats.norm.ppf(1.0 - alpha / 2.0))

    if rest_str == "relative_magnitudes":
        kappa_l = _solve_rm_unit_post_bias_lp(l_arr)
        target_est = float(np.dot(l_arr, b_post))
        sig_post = sig_mat[t_pre:, t_pre:]
        base_se = math.sqrt(max(0.0, float(l_arr.T @ sig_post @ l_arr)))
        base_ci_lo = target_est - z_crit * base_se
        base_ci_hi = target_est + z_crit * base_se

        def eval_rm_bounds(m_val: float) -> HonestDidGridPoint:
            wc_bias = m_val * kappa_l * max_pre_viol
            id_lo = target_est - wc_bias
            id_hi = target_est + wc_bias

            if m_val <= 0.0:
                ci_lo = base_ci_lo
                ci_hi = base_ci_hi
            else:
                cand_lows: list[float] = [base_ci_lo]
                cand_highs: list[float] = [base_ci_hi]
                for j in range(t_pre):
                    g_j = d_pre[j, :]
                    for xi in (-1.0, 1.0):
                        v_ub = np.concatenate((m_val * kappa_l * xi * g_j, l_arr))
                        mu_ub = float(np.dot(v_ub, b_joint))
                        se_ub = math.sqrt(max(0.0, float(v_ub.T @ sig_mat @ v_ub)))
                        cand_highs.append(mu_ub + z_crit * se_ub)

                        v_lb = np.concatenate((-m_val * kappa_l * xi * g_j, l_arr))
                        mu_lb = float(np.dot(v_lb, b_joint))
                        se_lb = math.sqrt(max(0.0, float(v_lb.T @ sig_mat @ v_lb)))
                        cand_lows.append(mu_lb - z_crit * se_lb)

                ci_lo = min(cand_lows)
                ci_hi = max(cand_highs)

            inc_zero = bool(ci_lo <= 0.0 <= ci_hi)
            return HonestDidGridPoint(
                m_bar=m_val,
                identified_set_lower=id_lo,
                identified_set_upper=id_hi,
                ci_lower=ci_lo,
                ci_upper=ci_hi,
                ci_width=ci_hi - ci_lo,
                worst_case_bias=wc_bias,
                includes_zero=inc_zero,
            )

        grid_pts = tuple(eval_rm_bounds(m) for m in sorted_m)
        m_star, unbounded = _solve_breakdown_root(
            eval_fn=eval_rm_bounds,
            base_lo=base_ci_lo,
            base_hi=base_ci_hi,
        )

    else:
        a_sd = _build_second_diff_matrix(t_pre, t_post)
        w_gm = _compute_gauss_markov_linear_trend_weights(sig_mat, l_arr, t_pre, t_post)
        v_gm = np.concatenate((-w_gm, l_arr))
        target_est = float(np.dot(v_gm, b_joint))
        base_se = math.sqrt(max(0.0, float(v_gm.T @ sig_mat @ v_gm)))
        base_ci_lo = target_est - z_crit * base_se
        base_ci_hi = target_est + z_crit * base_se
        unit_sd_bias = _solve_sd_unit_bias_lp(a_sd, v_gm)

        def eval_sd_bounds(m_val: float) -> HonestDidGridPoint:
            wc_bias = m_val * unit_sd_bias
            id_lo, id_ub = _solve_sd_identified_set_lp(a_sd, b_pre, b_post, l_arr, m_val)
            if base_se <= 1e-15:
                half_len = wc_bias
            else:
                cv = folded_normal_critical_value(wc_bias / base_se, alpha=alpha)
                half_len = base_se * cv
            ci_lo = target_est - half_len
            ci_hi = target_est + half_len
            inc_zero = bool(ci_lo <= 0.0 <= ci_hi)
            return HonestDidGridPoint(
                m_bar=m_val,
                identified_set_lower=id_lo,
                identified_set_upper=id_ub,
                ci_lower=ci_lo,
                ci_upper=ci_hi,
                ci_width=ci_hi - ci_lo,
                worst_case_bias=wc_bias,
                includes_zero=inc_zero,
            )

        grid_pts = tuple(eval_sd_bounds(m) for m in sorted_m)
        m_star, unbounded = _solve_breakdown_root(
            eval_fn=eval_sd_bounds,
            base_lo=base_ci_lo,
            base_hi=base_ci_hi,
        )

    return HonestDidSensitivityResult(
        restriction=rest_str,
        alpha=alpha,
        confidence_level=1.0 - alpha,
        target_estimate=target_est,
        baseline_se=base_se,
        baseline_ci_lower=base_ci_lo,
        baseline_ci_upper=base_ci_hi,
        max_pretrend_violation=max_pre_viol,
        max_pretrend_second_diff=max_pre_sd,
        n_pre_periods=t_pre,
        n_post_periods=t_post,
        l_weights=tuple(float(w) for w in l_arr),
        breakdown_m_star=m_star,
        breakdown_is_unbounded=unbounded,
        forbid_central_point_line=True,
        grid=grid_pts,
    )


def _solve_breakdown_root(
    *,
    eval_fn: Any,
    base_lo: float,
    base_hi: float,
) -> tuple[float | None, bool]:
    """Solve for the smallest M* >= 0 at which 0 enters [ci_lower(M), ci_upper(M)]."""
    pt0: HonestDidGridPoint = eval_fn(0.0)
    if pt0.ci_lower <= 0.0 <= pt0.ci_upper:
        return 0.0, False

    if base_lo > 0.0:
        # Target monotone decreasing ci_lower(M) crossing 0.0
        def boundary_fn(m: float) -> float:
            return float(eval_fn(m).ci_lower)

        hi = 1.0
        val_hi = boundary_fn(hi)
        if abs(val_hi - base_lo) <= 1e-15:
            # Zero pre-trend violation and zero pre-trend variance: interval never widens
            return None, True
        while val_hi > 0.0 and hi < 1e7:
            hi *= 2.0
            val_hi = boundary_fn(hi)
        if val_hi > 0.0:
            return None, True
        root = float(optimize.brentq(boundary_fn, 0.0, hi, xtol=1e-11))
        return max(0.0, root), False

    # Negative baseline effect (base_hi < 0.0): target monotone increasing ci_upper(M) crossing 0.0
    def upper_boundary_fn(m: float) -> float:
        return float(eval_fn(m).ci_upper)

    hi = 1.0
    val_hi = upper_boundary_fn(hi)
    if abs(val_hi - base_hi) <= 1e-15:
        return None, True
    while val_hi < 0.0 and hi < 1e7:
        hi *= 2.0
        val_hi = upper_boundary_fn(hi)
    if val_hi < 0.0:
        return None, True
    root = float(optimize.brentq(upper_boundary_fn, 0.0, hi, xtol=1e-11))
    return max(0.0, root), False
