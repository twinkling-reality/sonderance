"""Measurement Science, HRDAG Multiple Systems Estimation (MSE), Charles Manski Nonparametric
Partial-Identification Bounds, and Duncan-Davis (1953) Ecological Bounds.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Mapping, Sequence
from typing import Any, Literal

import numpy as np
from numpy.typing import NDArray
from pydantic import BaseModel, ConfigDict, Field
from scipy import optimize, special, stats


class MSEUnidentifiableSparsityError(ValueError):
    """Raised when capture-recapture overlap cells are zero or create contingency-polytope
    boundary separation causing Poisson log-linear MLE divergence (Fienberg & Rinaldo 2012;
    Lum, Price, & Banks 2013).
    """


class FrozenMeasurementModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


# ---------------------------------------------------------------------------
# 1. HRDAG Multiple Systems Estimation (Chapman K=2 & Log-Linear / BMA K=3..5)
# ---------------------------------------------------------------------------


class MSEResult(FrozenMeasurementModel):
    """Structured result of Multiple Systems Estimation for undocumented dark-figure prevalence."""

    num_lists: Literal[2, 3, 4, 5]
    estimator_name: str
    selected_model: str
    selection_criterion: Literal["aicc", "bic", "bma", "fixed"]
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
    bma_posterior_model_weights: dict[str, float] = Field(default_factory=dict)
    bma_inclusion_probabilities: dict[str, float] = Field(default_factory=dict)
    sparse_overlap_diagnostics: dict[str, Any] = Field(default_factory=dict)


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
        if mat.ndim != 2 or mat.shape[1] not in (2, 3, 4, 5):
            raise ValueError("incident_matrix must have shape (N_obs, K) with K in {2, 3, 4, 5}.")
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

    if inferred_k not in (2, 3, 4, 5):
        raise ValueError(
            f"estimate_mse_dark_figure supports K in {{2, 3, 4, 5}} lists; got K={inferred_k}."
        )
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
                "posterior_weight": 1.0,
            },
        ),
        warnings=tuple(warnings_list),
        bma_posterior_model_weights={"chapman_independent": 1.0},
        bma_inclusion_probabilities={},
        sparse_overlap_diagnostics={
            "list_marginals": {"list_1": float(n1_plus), "list_2": float(n_plus_1)},
            "pairwise_overlaps": {"pair_12": float(n11)},
            "zero_cell_count": int(sum(1 for v in (n10, n01, n11) if v <= 0.0)),
            "total_observable_cells": 3,
        },
    )


def _build_k_histories(k: int) -> tuple[tuple[int, ...], ...]:
    if k == 3:
        return _K3_HISTORIES
    histories = [
        tuple(int(bit) for bit in bits)
        for bits in itertools.product((0, 1), repeat=k)
        if any(bits)
    ]
    histories.sort(key=lambda h: (sum(h), tuple(-v for v in h)))
    return tuple(histories)


def _format_interaction_model_name(
    k: int,
    interactions: tuple[tuple[int, int], ...],
) -> str:
    if not interactions:
        return "independent"
    total_pairs = k * (k - 1) // 2
    if len(interactions) == total_pairs:
        return "all_pairwise"
    if len(interactions) == 1:
        i, j = interactions[0]
        return f"interaction_{i + 1}{j + 1}"
    suffix = "_".join(f"{i + 1}{j + 1}" for i, j in interactions)
    return f"interactions_{suffix}"


def _build_k_candidate_models(
    k: int,
    *,
    eligible_pairs: tuple[tuple[int, int], ...],
) -> list[tuple[str, tuple[tuple[int, int], ...]]]:
    if k == 3:
        return list(_K3_CANDIDATE_MODELS)

    all_pairs = tuple(itertools.combinations(range(k), 2))
    candidates: list[tuple[str, tuple[tuple[int, int], ...]]] = [("independent", ())]
    if k == 4:
        # Exhaustive 2^|eligible_pairs| <= 64 hierarchical pairwise log-linear graphs
        for r in range(1, len(eligible_pairs) + 1):
            for comb in itertools.combinations(eligible_pairs, r):
                candidates.append((_format_interaction_model_name(k, comb), comb))
    else:
        # K=5: parsimonious hierarchical/decomposable pairwise graphs up to 3 interactions
        # plus full-eligible-pairwise graph (up to 177 models) for tractable exact BMA
        max_r = min(3, len(eligible_pairs))
        for r in range(1, max_r + 1):
            for comb in itertools.combinations(eligible_pairs, r):
                candidates.append((_format_interaction_model_name(k, comb), comb))
        if len(eligible_pairs) > max_r:
            full_name = (
                "all_pairwise"
                if len(eligible_pairs) == len(all_pairs)
                else _format_interaction_model_name(k, eligible_pairs)
            )
            candidates.append((full_name, eligible_pairs))
    return candidates


def _build_k_design_matrix(
    histories: tuple[tuple[int, ...], ...],
    k: int,
    interactions: tuple[tuple[int, int], ...],
) -> NDArray[np.float64]:
    rows: list[list[float]] = []
    for w in histories:
        feat = [1.0, *(float(w[idx]) for idx in range(k))]
        for i, j in interactions:
            feat.append(float(w[i] * w[j]))
        rows.append(feat)
    return np.asarray(rows, dtype=np.float64)


def _poisson_loglike_exact(y: NDArray[np.float64], mu: NDArray[np.float64]) -> float:
    safe_mu = np.maximum(mu, 1e-300)
    return float(np.sum(y * np.log(safe_mu) - safe_mu - special.gammaln(y + 1.0)))


def _fit_poisson_loglinear_glm(
    x_mat: NDArray[np.float64],
    y: NDArray[np.float64],
) -> tuple[NDArray[np.float64], NDArray[np.float64], float, bool]:
    """Exact damped Fisher-scoring / Newton-Raphson MLE for canonical log-link Poisson GLM."""
    n_cells, k_params = x_mat.shape
    if k_params == n_cells:
        if np.any(y <= 0.0):
            return np.zeros(k_params), np.full((k_params, k_params), np.nan), -np.inf, False
        params = np.linalg.solve(x_mat, np.log(y))
        fisher = (x_mat.T * y) @ x_mat
        if np.linalg.cond(fisher) > 1e11:
            return params, np.full((k_params, k_params), np.nan), -np.inf, False
        cov = np.linalg.inv(fisher)
        return params, cov, _poisson_loglike_exact(y, y), True

    beta = np.zeros(k_params, dtype=np.float64)
    beta[0] = math.log(max(float(np.mean(y)), 0.25))
    eta = x_mat @ beta
    mu = np.exp(np.clip(eta, -25.0, 25.0))
    ll_curr = _poisson_loglike_exact(y, mu)

    converged = False
    for _ in range(120):
        fisher = (x_mat.T * mu) @ x_mat
        grad = x_mat.T @ (y - mu)
        if not (np.all(np.isfinite(fisher)) and np.all(np.isfinite(grad))):
            return beta, np.full((k_params, k_params), np.nan), -np.inf, False
        try:
            cond = float(np.linalg.cond(fisher))
            if not math.isfinite(cond) or cond > 1e11:
                return beta, np.full((k_params, k_params), np.nan), -np.inf, False
            step = np.linalg.solve(fisher, grad)
        except np.linalg.LinAlgError:
            return beta, np.full((k_params, k_params), np.nan), -np.inf, False

        if not np.all(np.isfinite(step)):
            return beta, np.full((k_params, k_params), np.nan), -np.inf, False

        # Damped step-halving line search guaranteeing monotone log-likelihood ascent
        step_scale = 1.0
        accepted = False
        while step_scale >= 1e-8:
            cand_beta = beta + step_scale * step
            cand_eta = x_mat @ cand_beta
            if float(np.max(np.abs(cand_eta))) <= 30.0:
                cand_mu = np.exp(cand_eta)
                cand_ll = _poisson_loglike_exact(y, cand_mu)
                if math.isfinite(cand_ll) and cand_ll >= ll_curr - 1e-12:
                    beta = cand_beta
                    mu = cand_mu
                    ll_curr = cand_ll
                    accepted = True
                    break
            step_scale *= 0.5

        if not accepted:
            break
        if float(np.max(np.abs(step_scale * step))) < 1e-11 and float(np.max(np.abs(grad))) < 1e-8:
            converged = True
            break
        if float(np.max(np.abs(beta))) > 16.0:
            return beta, np.full((k_params, k_params), np.nan), -np.inf, False

    fisher_final = (x_mat.T * mu) @ x_mat
    if not np.all(np.isfinite(fisher_final)) or float(np.linalg.cond(fisher_final)) > 1e11:
        return beta, np.full((k_params, k_params), np.nan), ll_curr, False
    try:
        cov = np.linalg.inv(fisher_final)
    except np.linalg.LinAlgError:
        return beta, np.full((k_params, k_params), np.nan), ll_curr, False
    return beta, cov, ll_curr, converged


def _overlap_graph_is_connected(k: int, pairwise_overlaps: dict[tuple[int, int], float]) -> bool:
    visited: set[int] = {0}
    frontier = [0]
    while frontier:
        cur = frontier.pop()
        for nxt in range(k):
            if nxt in visited or nxt == cur:
                continue
            edge = (min(cur, nxt), max(cur, nxt))
            if pairwise_overlaps.get(edge, 0.0) > 0.0:
                visited.add(nxt)
                frontier.append(nxt)
    return len(visited) == k


def _bma_lognormal_mixture_quantile(
    weights: Sequence[float],
    log_means: Sequence[float],
    log_stds: Sequence[float],
    prob: float,
) -> float:
    """Invert exact log-normal mixture CDF sum_m w_m Phi((u - mu_m)/sigma_m) = prob."""
    w_arr = np.asarray(weights, dtype=np.float64)
    mu_arr = np.asarray(log_means, dtype=np.float64)
    sd_arr = np.maximum(np.asarray(log_stds, dtype=np.float64), 1e-9)

    def cdf_diff(u: float) -> float:
        return float(np.dot(w_arr, stats.norm.cdf((u - mu_arr) / sd_arr))) - prob

    lo = float(np.min(mu_arr - 7.0 * sd_arr))
    hi = float(np.max(mu_arr + 7.0 * sd_arr))
    while cdf_diff(lo) > 0.0:
        lo -= 5.0
    while cdf_diff(hi) < 0.0:
        hi += 5.0
    u_star = float(optimize.brentq(cdf_diff, lo, hi, xtol=1e-10, maxiter=200))
    return math.exp(u_star)


def _estimate_k_loglinear_glm(
    k: int,
    counts: dict[tuple[int, ...], float],
    *,
    selection_criterion: Literal["aicc", "bic", "bma"],
    confidence_level: float,
    fixed_model: str | None,
    suspected_referral_dependence: bool,
) -> MSEResult:
    histories = _build_k_histories(k)
    y = np.asarray([counts.get(h, 0.0) for h in histories], dtype=np.float64)
    n_obs = float(np.sum(y))

    # Marginal list totals & pairwise overlaps across all K lists
    marginals: list[float] = [
        float(np.sum(y[[idx for idx, h in enumerate(histories) if h[j] == 1]]))
        for j in range(k)
    ]
    if any(m <= 0.0 for m in marginals):
        raise MSEUnidentifiableSparsityError(
            f"{k}-list MSE is unidentifiable: at least one list has zero observed captures."
        )

    all_pairs = tuple(itertools.combinations(range(k), 2))
    pairwise_overlaps: dict[tuple[int, int], float] = {}
    for i, j in all_pairs:
        ov = float(
            np.sum(y[[idx for idx, h in enumerate(histories) if h[i] == 1 and h[j] == 1]])
        )
        pairwise_overlaps[(i, j)] = ov

    if k == 3 and any(ov <= 0.0 for ov in pairwise_overlaps.values()):
        raise MSEUnidentifiableSparsityError(
            f"Three-list MSE unidentifiable due to zero pairwise list overlap "
            f"(O_12={pairwise_overlaps[(0, 1)]}, O_13={pairwise_overlaps[(0, 2)]}, "
            f"O_23={pairwise_overlaps[(1, 2)]}); contingency polytope MLE diverges."
        )
    if k > 3 and not _overlap_graph_is_connected(k, pairwise_overlaps):
        raise MSEUnidentifiableSparsityError(
            f"{k}-list MSE unidentifiable: pairwise list overlap graph is disconnected."
        )

    eligible_pairs = tuple(p for p in all_pairs if pairwise_overlaps[p] > 0.0)
    zero_overlap_pairs = [f"pair_{i + 1}{j + 1}" for (i, j) in all_pairs if pairwise_overlaps[(i, j)] <= 0.0]

    all_candidates = _build_k_candidate_models(k, eligible_pairs=eligible_pairs)
    candidates = (
        [(name, inter) for name, inter in all_candidates if name == fixed_model]
        if fixed_model is not None
        else all_candidates
    )
    if not candidates:
        raise ValueError(f"Unknown K={k} MSE model name: {fixed_model!r}")

    warnings_list: list[str] = []
    excluded_models: list[dict[str, str]] = []
    fitted_records: list[dict[str, Any]] = []
    has_zero_cell = bool(np.any(y <= 0.0))

    if zero_overlap_pairs:
        warnings_list.append(
            f"SPARSE_PAIRWISE_OVERLAP: Zero overlap observed on {zero_overlap_pairs}; "
            "corresponding pairwise interactions were excluded from candidate model space."
        )

    for model_name, interactions in candidates:
        x_mat = _build_k_design_matrix(histories, k, interactions)
        k_params = int(x_mat.shape[1])

        # Saturated model requires strictly positive observable cells
        if k_params >= len(y) and has_zero_cell:
            if fixed_model is not None:
                raise MSEUnidentifiableSparsityError(
                    f"Saturated K={k} MSE model ({model_name!r}) diverges when any "
                    "capture-history cell count is zero."
                )
            excluded_models.append({"model": model_name, "reason": "zero_cell_saturated"})
            if k == 3 and model_name == "all_pairwise":
                warnings_list.append(
                    "ZERO_CELL_BOUNDARY_EXCLUSION: Excluded 'all_pairwise' model due to zero count "
                    "in at least one 3-list capture cell (Fienberg & Rinaldo 2012)."
                )
            continue

        if n_obs <= k_params + 1:
            if fixed_model is not None:
                raise MSEUnidentifiableSparsityError(
                    f"Insufficient observed sample size (n_obs={n_obs}) for k={k_params} parameters."
                )
            excluded_models.append({"model": model_name, "reason": "insufficient_n_obs"})
            continue

        params, cov, llf, converged = _fit_poisson_loglinear_glm(x_mat, y)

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
            excluded_models.append({"model": model_name, "reason": "mle_boundary_divergence"})
            if k == 3:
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
        n0_hat = math.exp(lambda_0)

        if not math.isfinite(n0_hat) or n0_hat > 1e5 * n_obs:
            if fixed_model is not None:
                raise MSEUnidentifiableSparsityError(
                    f"Unbounded dark-figure explosion in {model_name!r} (n0_hat={n0_hat})."
                )
            excluded_models.append({"model": model_name, "reason": "unbounded_dark_figure"})
            continue

        inter_dict: dict[str, float] = {}
        inter_z: dict[str, float] = {}
        for idx, (i, j) in enumerate(interactions):
            col_idx = (1 + k) + idx
            key = f"lambda_{i + 1}{j + 1}"
            val = float(params[col_idx])
            se_ij = math.sqrt(max(float(cov[col_idx, col_idx]), 1e-18))
            inter_dict[key] = val
            inter_z[key] = val / se_ij

        var_lam0 = float(cov[0, 0])
        var_n_model = (n0_hat**2) * var_lam0 + n0_hat
        sigma_log_n0 = math.sqrt(var_lam0 + (1.0 / max(n0_hat, 1e-9)))

        fitted_records.append(
            {
                "model": model_name,
                "k_params": k_params,
                "llf": llf,
                "aicc": aicc,
                "bic": bic,
                "lambda_0": lambda_0,
                "var_lambda_0": var_lam0,
                "sigma_log_n0": sigma_log_n0,
                "var_n_model": var_n_model,
                "n0_hat": n0_hat,
                "n_hat": n_obs + n0_hat,
                "interactions": inter_dict,
                "interaction_z": inter_z,
            }
        )

    if not fitted_records:
        raise MSEUnidentifiableSparsityError(
            f"All candidate K={k} Poisson log-linear capture-recapture models failed identifiability "
            "or diverged due to cell sparsity."
        )

    # Always compute BIC-Laplace BMA posterior model weights across all identifiable models
    min_bic = min(float(r["bic"]) for r in fitted_records)
    raw_weights = [math.exp(-0.5 * (float(r["bic"]) - min_bic)) for r in fitted_records]
    sum_w = sum(raw_weights)
    for rec, rw in zip(fitted_records, raw_weights, strict=True):
        rec["posterior_weight"] = rw / sum_w if sum_w > 0.0 else (1.0 / len(fitted_records))

    bma_weights_all = {str(r["model"]): float(r["posterior_weight"]) for r in fitted_records}
    bma_pip: dict[str, float] = {}
    for i, j in all_pairs:
        key = f"lambda_{i + 1}{j + 1}"
        bma_pip[key] = float(
            sum(
                float(r["posterior_weight"])
                for r in fitted_records
                if key in r["interactions"]
            )
        )

    sparse_diag: dict[str, Any] = {
        "num_lists": k,
        "list_marginals": {f"list_{j + 1}": marginals[j] for j in range(k)},
        "pairwise_overlaps": {
            f"pair_{i + 1}{j + 1}": pairwise_overlaps[(i, j)] for (i, j) in all_pairs
        },
        "zero_overlap_pairs": zero_overlap_pairs,
        "zero_cell_count": int(np.sum(y <= 0.0)),
        "total_observable_cells": int(len(y)),
        "identifiable_models_count": len(fitted_records),
        "excluded_models_count": len(excluded_models),
        "excluded_models_sample": excluded_models[:12],
    }

    alpha_tail = (1.0 - confidence_level) / 2.0
    z_crit = float(stats.norm.ppf(1.0 - alpha_tail))
    num_lists_lit: Literal[2, 3, 4, 5] = 3 if k == 3 else (4 if k == 4 else 5)

    if fixed_model is None and selection_criterion == "bma":
        # HRDAG Bayesian Model Averaging across identifiable decomposable/log-linear graphs
        fitted_records.sort(key=lambda r: (-float(r["posterior_weight"]), int(r["k_params"])))
        weights_vec = [float(r["posterior_weight"]) for r in fitted_records]
        n0_vec = [float(r["n0_hat"]) for r in fitted_records]
        var_vec = [float(r["var_n_model"]) for r in fitted_records]
        log_mu_vec = [math.log(max(v, 1e-12)) for v in n0_vec]
        log_sd_vec = [float(r["sigma_log_n0"]) for r in fitted_records]

        n0_bma = float(sum(w * n0 for w, n0 in zip(weights_vec, n0_vec, strict=True)))
        n_bma = n_obs + n0_bma
        # Law of Total Variance: E[Var(N|M)] + Var(E[N|M])
        within_var = float(sum(w * vm for w, vm in zip(weights_vec, var_vec, strict=True)))
        between_var = float(
            sum(w * ((n0 - n0_bma) ** 2) for w, n0 in zip(weights_vec, n0_vec, strict=True))
        )
        total_var = max(0.0, within_var + between_var)
        se_bma = math.sqrt(total_var)

        ci_low = n_obs + _bma_lognormal_mixture_quantile(
            weights_vec, log_mu_vec, log_sd_vec, alpha_tail
        )
        ci_high = n_obs + _bma_lognormal_mixture_quantile(
            weights_vec, log_mu_vec, log_sd_vec, 1.0 - alpha_tail
        )

        # Posterior-averaged interaction terms across models
        bma_interactions: dict[str, float] = {}
        for i, j in all_pairs:
            key = f"lambda_{i + 1}{j + 1}"
            avg_val = float(
                sum(
                    float(r["posterior_weight"]) * float(r["interactions"].get(key, 0.0))
                    for r in fitted_records
                )
            )
            if abs(avg_val) > 1e-9 or bma_pip.get(key, 0.0) >= 0.05:
                bma_interactions[key] = avg_val

        for key, pip in sorted(bma_pip.items()):
            if pip >= 0.50:
                val = bma_interactions.get(key, 0.0)
                direction = (
                    "positive referral/wire dependence"
                    if val >= 0.0
                    else "negative list repulsion/substitution"
                )
                warnings_list.append(
                    f"LIST_DEPENDENCE_DETECTED: {key}={val:.4f} (PIP={pip:.2f}, {direction}) "
                    "receives >=50% posterior inclusion weight under BMA."
                )

        if len(excluded_models) > 0:
            warnings_list.append(
                f"BMA_BOUNDARY_EXCLUSION: Excluded {len(excluded_models)} sparse/divergent "
                f"candidate graph(s) out of {len(candidates)} prior to BIC-Laplace averaging "
                "(Fienberg & Rinaldo 2012)."
            )
        sparse_diag["between_model_variance_share"] = (
            between_var / total_var if total_var > 0.0 else 0.0
        )

        top_model = fitted_records[0]
        warnings_list.append(
            f"BMA_MODEL_AVERAGING_SCOPE: K={k} HRDAG Bayesian Model Averaging combines "
            f"{len(fitted_records)} identifiable pairwise log-linear graphs (top MAP model "
            f"{top_model['model']!r} weight={float(top_model['posterior_weight']):.3f}; "
            "higher-order >=3-way interactions fixed to 0)."
        )
        if suspected_referral_dependence:
            warnings_list.append(
                f"SUSPECTED_MULTIWAY_REFERRAL_RISK: Caller flagged shared referral channels; "
                f"K={k} pairwise BMA accounts for pairwise dependence but cannot identify "
                "unobserved >=3-way referral cliques."
            )

        summary_list: list[dict[str, float | int | str]] = [
            {
                "model": str(r["model"]),
                "k_params": int(r["k_params"]),
                "aicc": float(r["aicc"]),
                "bic": float(r["bic"]),
                "posterior_weight": float(r["posterior_weight"]),
                "n_hat": float(r["n_hat"]),
                "n0_hat": float(r["n0_hat"]),
            }
            for r in fitted_records[:20]
        ]
        top_weights = {
            str(r["model"]): float(r["posterior_weight"]) for r in fitted_records[:20]
        }

        return MSEResult(
            num_lists=num_lists_lit,
            estimator_name=f"hrdag_bma_poisson_loglinear_k{k}",
            selected_model=f"bma_ensemble({len(fitted_records)}_models;map={top_model['model']})",
            selection_criterion="bma",
            n_observed=n_obs,
            dark_figure_estimate=n0_bma,
            total_prevalence_estimate=n_bma,
            std_error=se_bma,
            ci_lower=ci_low,
            ci_upper=ci_high,
            confidence_level=confidence_level,
            completeness_estimate=n_obs / n_bma if n_bma > 0.0 else 1.0,
            interaction_terms=bma_interactions,
            candidate_models_summary=tuple(summary_list),
            warnings=tuple(warnings_list),
            bma_posterior_model_weights=top_weights,
            bma_inclusion_probabilities=bma_pip,
            sparse_overlap_diagnostics=sparse_diag,
        )

    # Single-model selection (AICc, BIC, or fixed_model)
    sort_key = "aicc" if selection_criterion == "aicc" else "bic"
    fitted_records.sort(key=lambda r: (float(r[sort_key]), int(r["k_params"])))
    best = fitted_records[0]

    n0_hat = float(best["n0_hat"])
    n_hat = float(best["n_hat"])
    var_lam0 = float(best["var_lambda_0"])

    # Cormack (1992) superpopulation variance: Var(N_hat - N) = n0^2 * Var(lambda_0) + n0
    var_n = float(best["var_n_model"])
    se_n = math.sqrt(max(0.0, var_n))
    sigma_log_n0 = float(best["sigma_log_n0"])
    ci_low = n_obs + n0_hat * math.exp(-z_crit * sigma_log_n0)
    ci_high = n_obs + n0_hat * math.exp(z_crit * sigma_log_n0)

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
            f"SUSPECTED_THREE_WAY_REFERRAL_RISK: Caller flagged shared referral channels; note "
            f"K={k} log-linear MSE requires zero >=3-way interaction and only estimates the "
            "catchable subpopulation (theta_k > 0)."
        )
    else:
        warnings_list.append(
            f"IDENTIFIABILITY_SCOPE_NOTE: K={k} MSE assumes zero >=3-way interaction and "
            "estimates prevalence strictly within the catchable universe."
        )

    summary_list = [
        {
            "model": str(r["model"]),
            "k_params": int(r["k_params"]),
            "aicc": float(r["aicc"]),
            "bic": float(r["bic"]),
            "posterior_weight": float(r["posterior_weight"]),
            "n_hat": float(r["n_hat"]),
            "n0_hat": float(r["n0_hat"]),
        }
        for r in fitted_records[:20]
    ]

    return MSEResult(
        num_lists=num_lists_lit,
        estimator_name=f"fienberg_cormack_poisson_glm_k{k}",
        selected_model=str(best["model"]),
        selection_criterion="fixed" if fixed_model is not None else selection_criterion,
        n_observed=n_obs,
        dark_figure_estimate=n0_hat,
        total_prevalence_estimate=n_hat,
        std_error=se_n,
        ci_lower=ci_low,
        ci_upper=ci_high,
        confidence_level=confidence_level,
        completeness_estimate=n_obs / n_hat if n_hat > 0.0 else 1.0,
        interaction_terms=best_interactions,
        candidate_models_summary=tuple(summary_list),
        warnings=tuple(warnings_list),
        bma_posterior_model_weights={
            k_m: v_m for k_m, v_m in list(bma_weights_all.items())[:20]
        },
        bma_inclusion_probabilities=bma_pip,
        sparse_overlap_diagnostics=sparse_diag,
    )


def estimate_mse_dark_figure(
    capture_counts: CaptureCountsMap | None = None,
    *,
    incident_matrix: Sequence[Sequence[int]] | NDArray[Any] | None = None,
    selection_criterion: Literal["aicc", "bic", "bma"] = "aicc",
    confidence_level: float = 0.95,
    fixed_model: str | None = None,
    suspected_referral_dependence: bool = False,
) -> MSEResult:
    """Estimate undocumented dark-figure incidence via Chapman (1951) 2-list estimator or
    K=3..5 hierarchical Poisson log-linear / HRDAG Bayesian Model Averaging (BMA) capture-recapture.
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
    return _estimate_k_loglinear_glm(
        k,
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
