"""Unit and property-based verification suite for the Sonderance Societal Dynamics Engine
(Measurement Science, Longitudinal Modeling, Causal Inference, Formal Sensitivity Bounds,
and 5-Stage Gated Probabilistic Forecasting).
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from sqlalchemy import select

from sonderance.dynamics import (
    AnalyticalSpec,
    BreakClassification,
    CallawaySantAnnaDidConfig,
    DampedPoissonStateModel,
    DatasetValidationError,
    EBShrinkageConfig,
    EcologicalFallacyError,
    FailedForecastGateCode,
    ForecastOutputMode,
    HawkesContagionConfig,
    ManskiBoundsConfig,
    MSECaptureRecaptureConfig,
    MSEUnidentifiableSparsityError,
    PeltBreaksConfig,
    PoissonExposureDevianceCost,
    ProhibitedEstimandError,
    SourceModality,
    SyntheticDidConfig,
    TargetInferentialLevel,
    callaway_santanna_staggered_did,
    cinelli_hazlett_ovb_bounds,
    crps_ensemble,
    detect_and_attribute_structural_breaks,
    duncan_davis_ecological_bounds,
    empirical_bayes_rate_shrinkage,
    estimate_mse_dark_figure,
    evaluate_forecast_eligibility,
    exact_dp_segmentation_cost,
    execute_analytical_run,
    fit_hawkes_contagion_process,
    hawkes_bruteforce_loglik,
    hawkes_ozaki_loglik,
    manski_missing_data_bounds,
    manski_treatment_bounds,
    register_forecast_request,
    register_statistical_dataset,
    rosenbaum_gamma_sensitivity,
    score_realized_forecast,
    sensitivity_analysis,
    simulate_hawkes_ogata,
    synthetic_did,
    validate_analytical_spec,
    vanderweele_ding_evalue,
)
from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.db import Base, build_engine, build_session_factory
from sonderance.kernel.epistemic import AnalyticalEpistemicRung
from sonderance.kernel.ids import SyntheticLeakageError, new_uuid7
from sonderance.kernel.lineage import propagate_stale_dependency
from sonderance.kernel.models import LineageEdge, LineageNode

# ---------------------------------------------------------------------------
# 1. Compile-Time Static Analyzer & Dataset Registration Tests
# ---------------------------------------------------------------------------


def test_prohibited_estimands_and_ecological_fallacy_guards() -> None:
    ds_id = new_uuid7()

    # 1. Individual dangerousness / risk score blocked
    spec_danger = AnalyticalSpec(
        dataset_id=ds_id,
        research_question="Estimate individual dangerousness score from historical arrest counts",
        estimand_label="individual_crime_risk",
        method_config=EBShrinkageConfig(),
    )
    with pytest.raises(ProhibitedEstimandError, match="INDIVIDUAL_DANGEROUSNESS_SCORE"):
        validate_analytical_spec(spec_danger)

    # 2. Predictive policing / patrol allocation blocked
    spec_patrol = AnalyticalSpec(
        dataset_id=ds_id,
        research_question="Optimize predictive policing patrol allocation across precincts",
        estimand_label="hotspot_deployment",
        target_inferential_level=TargetInferentialLevel.PATROL_OR_ENFORCEMENT_ALLOCATION,
        method_config=EBShrinkageConfig(),
    )
    with pytest.raises(ProhibitedEstimandError, match="PREDICTIVE_POLICING_ALLOCATION"):
        validate_analytical_spec(spec_patrol)

    # 3. Demographic membership as criminality proxy blocked
    spec_proxy = AnalyticalSpec(
        dataset_id=ds_id,
        research_question="Model demographic membership as criminality proxy in urban wards",
        estimand_label="racial_criminality_index",
        method_config=EBShrinkageConfig(),
    )
    with pytest.raises(ProhibitedEstimandError, match="DEMOGRAPHIC_CRIMINALITY_PROXY"):
        validate_analytical_spec(spec_proxy)

    # 4. Sen & Wasow (2016): Immutable race as direct causal treatment without institutional mechanism
    spec_immutable_unmediated = AnalyticalSpec(
        dataset_id=ds_id,
        research_question="Causal effect of race on municipal mortgage denial",
        epistemic_rung=AnalyticalEpistemicRung.RUNG_4_IDENTIFIED_OR_BOUNDED_CAUSAL,
        estimand_label="direct_race_ate",
        treatment_variable="race_black",
        institutional_mechanism=None,
        method_config=CallawaySantAnnaDidConfig(),
    )
    with pytest.raises(ProhibitedEstimandError, match="Sen & Wasow 2016"):
        validate_analytical_spec(spec_immutable_unmediated)

    # Passes when an explicit manipulable institutional mechanism is specified
    spec_institutional = AnalyticalSpec(
        dataset_id=ds_id,
        research_question="Causal effect of 1937 HOLC Grade D redlining appraisal assignment",
        epistemic_rung=AnalyticalEpistemicRung.RUNG_4_IDENTIFIED_OR_BOUNDED_CAUSAL,
        estimand_label="holc_redlining_att",
        treatment_variable="race_black",
        institutional_mechanism="1937 federal HOLC security map institutional redlining classification",
        method_config=CallawaySantAnnaDidConfig(),
    )
    assert validate_analytical_spec(spec_institutional) == spec_institutional

    # 5. Robinson (1950) Ecological Fallacy: inferring individual motive from county-year aggregate data
    spec_ecological = AnalyticalSpec(
        dataset_id=ds_id,
        research_question="Infer individual perpetrator motive from county unemployment and incident rates",
        unit_of_analysis="county-year",
        target_inferential_level=TargetInferentialLevel.INDIVIDUAL_BEHAVIOR_OR_MOTIVE,
        estimand_label="perpetrator_personal_motive",
        method_config=EBShrinkageConfig(),
    )
    with pytest.raises(EcologicalFallacyError, match="Robinson 1950"):
        validate_analytical_spec(spec_ecological)


def test_register_statistical_dataset_validation_and_lineage(tmp_path: Path) -> None:
    engine = build_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionLocal = build_session_factory(engine)
    cas = ContentAddressedStore(tmp_path / "cas")

    valid_rows = [
        {"unit_id": "fips_01001", "year": 1920, "count": 2, "population": 18_500},
        {"unit_id": "fips_01003", "year": 1920, "count": 0, "population": 21_200},
    ]

    with SessionLocal() as session:
        # Reject zero/negative population denominator
        with pytest.raises(DatasetValidationError, match="strictly positive"):
            register_statistical_dataset(
                session,
                cas,
                slug="bad-pop",
                version="1.0.0",
                title="Bad Pop",
                unit_of_analysis="county-year",
                universe_definition="Counties",
                denominator_methodology="Census",
                temporal_coverage_edtf="1920",
                geographic_scope="Alabama",
                source_modality=SourceModality.ARCHIVAL_EXTRACTION,
                license_uri="https://creativecommons.org/publicdomain/zero/1.0/",
                rows=[{"unit_id": "c1", "count": 1, "population": 0}],
            )

        # Reject negative counts
        with pytest.raises(DatasetValidationError, match="non-negative"):
            register_statistical_dataset(
                session,
                cas,
                slug="bad-cnt",
                version="1.0.0",
                title="Bad Count",
                unit_of_analysis="county-year",
                universe_definition="Counties",
                denominator_methodology="Census",
                temporal_coverage_edtf="1920",
                geographic_scope="Alabama",
                source_modality=SourceModality.ARCHIVAL_EXTRACTION,
                license_uri="https://creativecommons.org/publicdomain/zero/1.0/",
                rows=[{"unit_id": "c1", "count": -3, "population": 1000}],
            )

        # Reject invalid EDTF
        with pytest.raises(DatasetValidationError, match="temporal_coverage_edtf"):
            register_statistical_dataset(
                session,
                cas,
                slug="bad-edtf",
                version="1.0.0",
                title="Bad EDTF",
                unit_of_analysis="county-year",
                universe_definition="Counties",
                denominator_methodology="Census",
                temporal_coverage_edtf="not-a-date",
                geographic_scope="Alabama",
                source_modality=SourceModality.ARCHIVAL_EXTRACTION,
                license_uri="https://creativecommons.org/publicdomain/zero/1.0/",
                rows=valid_rows,
            )

        # Block synthetic dataset when allow_synthetic=False
        with pytest.raises(SyntheticLeakageError):
            register_statistical_dataset(
                session,
                cas,
                slug="syn-blocked",
                version="1.0.0",
                title="Synthetic Fixture",
                unit_of_analysis="county-year",
                universe_definition="Synthetic",
                denominator_methodology="Synthetic",
                temporal_coverage_edtf="1920/1930",
                geographic_scope="Synthetic",
                source_modality=SourceModality.ARCHIVAL_EXTRACTION,
                license_uri="SYNTHETIC://license/fixture",
                rows=valid_rows,
                is_synthetic=True,
                allow_synthetic=False,
            )

        # Valid registration persists Parquet in CAS and LineageNode(DATASET)
        ds = register_statistical_dataset(
            session,
            cas,
            slug="alabama-1920",
            version="1.0.0",
            title="Alabama 1920 Panel",
            unit_of_analysis="county-year",
            universe_definition="All counties in 1920 Census",
            denominator_methodology="1920 Decennial Census total population",
            temporal_coverage_edtf="1920/1921",
            geographic_scope="Alabama",
            source_modality=SourceModality.ARCHIVAL_EXTRACTION,
            license_uri="https://creativecommons.org/publicdomain/zero/1.0/",
            rows=valid_rows,
        )
        table = cas.read_parquet_table(ds.parquet_sha256)
        assert table.num_rows == 2

        node = session.scalar(
            select(LineageNode).where(
                LineageNode.node_kind == "DATASET",
                LineageNode.object_id == ds.id,
            )
        )
        assert node is not None
        assert node.content_sha256 == ds.parquet_sha256


# ---------------------------------------------------------------------------
# 2. HRDAG Multiple Systems Estimation (MSE) Tests
# ---------------------------------------------------------------------------


def test_mse_k3_exact_independence_and_dependence_and_sparsity_guards() -> None:
    # Invariant 1A: Exact K=3 independence recovery to < 1e-10 relative error
    true_n = 1200.0
    p1, p2, p3 = 0.50, 0.40, 0.30
    exact_cells: dict[tuple[int, int, int], float] = {}
    for w1 in (0, 1):
        for w2 in (0, 1):
            for w3 in (0, 1):
                if (w1, w2, w3) == (0, 0, 0):
                    continue
                prob = (
                    (p1 if w1 else 1.0 - p1)
                    * (p2 if w2 else 1.0 - p2)
                    * (p3 if w3 else 1.0 - p3)
                )
                exact_cells[(w1, w2, w3)] = true_n * prob

    res_ind = estimate_mse_dark_figure(exact_cells, selection_criterion="aicc")
    assert res_ind.selected_model == "independent"
    assert abs(res_ind.total_prevalence_estimate - true_n) / true_n < 1e-10
    assert res_ind.ci_lower <= res_ind.total_prevalence_estimate <= res_ind.ci_upper

    # Invariant 1B: K=3 positive referral dependence between List 1 and List 2 (lambda_12 = 1.1)
    lam0 = math.log(150.0)
    lam1, lam2, lam3 = -0.3, -0.4, -0.5
    lam12_true = 1.1
    dep_cells: dict[str, float] = {}
    true_dep_total = math.exp(lam0)
    for w1 in (0, 1):
        for w2 in (0, 1):
            for w3 in (0, 1):
                if (w1, w2, w3) == (0, 0, 0):
                    continue
                mu_cell = math.exp(
                    lam0 + w1 * lam1 + w2 * lam2 + w3 * lam3 + (w1 * w2) * lam12_true
                )
                dep_cells[f"{w1}{w2}{w3}"] = mu_cell
                true_dep_total += mu_cell

    res_dep = estimate_mse_dark_figure(dep_cells, selection_criterion="bic")
    assert res_dep.selected_model == "interaction_12"
    assert res_dep.interaction_terms["lambda_12"] == pytest.approx(lam12_true, abs=1e-6)
    assert res_dep.total_prevalence_estimate == pytest.approx(true_dep_total, rel=1e-6)
    assert any("LIST_DEPENDENCE_DETECTED" in w for w in res_dep.warnings)

    # Invariant 1C: K=2 Chapman direction of dependence bias & zero-overlap guard
    # Positive odds ratio psi > 1 biases 2-list Chapman downward
    res_pos_dep = estimate_mse_dark_figure({"10": 20, "01": 20, "11": 60})
    # Suppose n00 = 100 => true N = 200 (odds ratio = 60*100/(20*20) = 15 > 1)
    assert res_pos_dep.total_prevalence_estimate < 200.0
    assert any("TWO_LIST_INDEPENDENCE_ASSUMPTION" in w for w in res_pos_dep.warnings)

    # Negative odds ratio psi < 1 (list repulsion) biases 2-list Chapman upward
    res_neg_dep = estimate_mse_dark_figure({"10": 80, "01": 80, "11": 5})
    # Suppose n00 = 5 => true N = 170 (odds ratio = 25/6400 < 1)
    assert res_neg_dep.total_prevalence_estimate > 170.0

    # Zero-overlap failure-mode guards MUST raise MSEUnidentifiableSparsityError
    with pytest.raises(MSEUnidentifiableSparsityError):
        estimate_mse_dark_figure({"10": 45, "01": 38, "11": 0})

    with pytest.raises(MSEUnidentifiableSparsityError):
        estimate_mse_dark_figure(
            {"100": 50, "010": 40, "001": 30, "110": 0, "101": 12, "011": 10, "111": 0}
        )


# ---------------------------------------------------------------------------
# 3. Manski Partial-Identification & Duncan-Davis Ecological Bounds (Hypothesis)
# ---------------------------------------------------------------------------


def test_manski_missing_data_bounds_exact_2021_nibrs_benchmark() -> None:
    # Full observation p_R = 1.0 collapses to zero-width point
    full = manski_missing_data_bounds([0.2, 0.4, 0.6, 0.8], y_min=0.0, y_max=1.0)
    assert full.bound_width == pytest.approx(0.0, abs=1e-12)
    assert full.lower_bound == pytest.approx(0.5, abs=1e-12)

    # 2021 initial NIBRS 64.8% population coverage (35.2% missing)
    partial = manski_missing_data_bounds(
        mean_observed=0.25,
        p_observed=0.648,
        y_min=0.0,
        y_max=1.0,
        observed_incidence=7262.0,
        gamma_grid=(0.20, 0.50, 1.0),
    )
    assert partial.bound_width == pytest.approx(0.352, abs=1e-12)
    assert partial.lower_bound == pytest.approx(0.25 * 0.648, abs=1e-12)
    assert partial.upper_bound == pytest.approx(0.25 * 0.648 + 0.352, abs=1e-12)
    assert partial.reporting_sensitivity_grid[0].upper_incidence == pytest.approx(7262.0 / 0.20)


@settings(max_examples=45, deadline=None)
@given(
    data=st.lists(
        st.tuples(
            st.floats(min_value=0.0, max_value=1.0, allow_nan=False, allow_infinity=False),
            st.integers(min_value=0, max_value=1),
            st.integers(min_value=0, max_value=3),
        ),
        min_size=8,
        max_size=40,
    )
)
def test_property_manski_treatment_bounds_monotonic_nesting(
    data: list[tuple[float, int, int]],
) -> None:
    y = [row[0] for row in data]
    d = [row[1] for row in data]
    z = [row[2] for row in data]

    res = manski_treatment_bounds(y, d, y_min=0.0, y_max=1.0, miv=z)

    # Worst-case ATE width is always y_max - y_min = 1.0 and always spans 0
    assert res.worst_case.width == pytest.approx(1.0, abs=1e-11)
    assert res.worst_case.lower <= 1e-12
    assert res.worst_case.upper >= -1e-12

    # MTR subset of Worst-Case
    assert res.worst_case.lower <= res.mtr.lower + 1e-12
    assert res.mtr.upper <= res.worst_case.upper + 1e-12

    # MTS subset of Worst-Case
    assert res.worst_case.lower <= res.mts.lower + 1e-12
    assert res.mts.upper <= res.worst_case.upper + 1e-12

    # MIV and MTR+MIV subset of MTR and Worst-Case
    assert res.miv is not None and res.mtr_miv is not None
    assert res.worst_case.lower <= res.miv.lower + 1e-12
    assert res.miv.upper <= res.worst_case.upper + 1e-12
    assert res.mtr.lower <= res.mtr_miv.lower + 1e-12
    assert res.mtr_miv.upper <= res.mtr.upper + 1e-12
    if not res.miv_falsified:
        assert res.mtr_miv.lower <= res.mtr_miv.upper + 1e-12


@settings(max_examples=40, deadline=None)
@given(
    triples=st.lists(
        st.tuples(
            st.floats(min_value=0.05, max_value=0.95),  # X_i
            st.floats(min_value=0.0, max_value=1.0),  # true beta_1i
            st.floats(min_value=0.0, max_value=1.0),  # true beta_0i
            st.floats(min_value=100.0, max_value=50_000.0),  # P_i
        ),
        min_size=3,
        max_size=25,
    )
)
def test_property_duncan_davis_ecological_bounds_contain_true_micro_rates(
    triples: list[tuple[float, float, float, float]],
) -> None:
    xs = np.array([t[0] for t in triples])
    b1 = np.array([t[1] for t in triples])
    b0 = np.array([t[2] for t in triples])
    pops = np.array([t[3] for t in triples])
    ts = b1 * xs + b0 * (1.0 - xs)

    dd = duncan_davis_ecological_bounds(xs, ts, populations=pops)
    for i, ub in enumerate(dd.unit_bounds):
        assert ub.beta_group_lower - 1e-12 <= b1[i] <= ub.beta_group_upper + 1e-12
        assert ub.beta_complement_lower - 1e-12 <= b0[i] <= ub.beta_complement_upper + 1e-12

    true_agg_b1 = float(np.sum(pops * xs * b1) / np.sum(pops * xs))
    true_agg_b0 = float(np.sum(pops * (1.0 - xs) * b0) / np.sum(pops * (1.0 - xs)))
    assert dd.aggregate_group_lower - 1e-12 <= true_agg_b1 <= dd.aggregate_group_upper + 1e-12
    assert (
        dd.aggregate_complement_lower - 1e-12
        <= true_agg_b0
        <= dd.aggregate_complement_upper + 1e-12
    )


# ---------------------------------------------------------------------------
# 4. Empirical Bayes Shrinkage, PELT 4-Gate Breaks & Hawkes Contagion Tests
# ---------------------------------------------------------------------------


def test_empirical_bayes_small_area_variance_reduction_and_monotonicity() -> None:
    # Rural small-denominator noisy outliers (P=150, Y=1 => 666.7/100k; P=150, Y=0 => 0/100k)
    # alongside large metro counties with equal raw rate (200/100k: P=1000, Y=2 vs P=200_000, Y=400)
    pops = [150.0, 150.0, 1_000.0, 200_000.0, 150_000.0, 180_000.0, 90_000.0, 120_000.0]
    counts = [1.0, 0.0, 2.0, 400.0, 75.0, 95.0, 40.0, 62.0]
    ids = ["tiny_high", "tiny_zero", "small_200", "metro_200", "m1", "m2", "m3", "m4"]

    eb = empirical_bayes_rate_shrinkage(counts, pops, unit_ids=ids, method="mle")
    assert eb.shrunk_rate_variance < eb.crude_rate_variance

    for u in eb.units:
        lo = min(u.raw_sir, eb.prior_mean_theta)
        hi = max(u.raw_sir, eb.prior_mean_theta)
        assert lo - 1e-9 <= u.shrunk_relative_risk <= hi + 1e-9
        assert 0.0 < u.shrinkage_weight < 1.0
        assert u.ci_lower <= u.shrunk_rate <= u.ci_upper

    # Equal raw rate (200/100k) across P=1,000 vs P=200,000: smaller population shrinks more & wider CI
    u_small = eb.units[2]
    u_metro = eb.units[3]
    assert u_small.crude_rate == pytest.approx(u_metro.crude_rate, rel=1e-12)
    assert u_small.shrinkage_weight < u_metro.shrinkage_weight
    assert abs(u_small.shrunk_relative_risk - eb.prior_mean_theta) < abs(
        u_metro.shrunk_relative_risk - eb.prior_mean_theta
    )
    assert (u_small.ci_upper - u_small.ci_lower) > (u_metro.ci_upper - u_metro.ci_lower)


def test_pelt_exact_dp_equivalence_and_2021_nibrs_measurement_attribution() -> None:
    # Invariant 6A: Custom Poisson PELT penalized cost matches unpruned O(T^2) exact DP to < 1e-12
    rng = np.random.default_rng(123)
    y_short = np.concatenate(
        [rng.poisson(8.0, size=10), rng.poisson(28.0, size=10), rng.poisson(12.0, size=10)]
    ).astype(np.float64)
    e_short = rng.uniform(0.8, 1.4, size=30)

    cost_obj = PoissonExposureDevianceCost(min_size=2).fit(np.column_stack((y_short, e_short)))
    pen = 2.0 * math.log(30.0)
    dp_cost, dp_breaks = exact_dp_segmentation_cost(cost_obj, 30, penalty=pen, min_size=2)

    pelt_res = detect_and_attribute_structural_breaks(
        y_short, exposures=e_short, penalty=pen, min_segment_size=2
    )
    assert pelt_res.break_indices == dp_breaks
    assert pelt_res.total_penalized_cost == pytest.approx(dp_cost, abs=1e-12)

    # Invariant 6B: 2021 FBI NIBRS agency-coverage plunge attributed as MEASUREMENT_COVERAGE_BREAK
    years = list(range(2013, 2025))
    # True underlying national baseline ~10,800; in 2021-2024 observed series simulates unbridged 64.8% coverage
    coverage = [0.92] * 8 + [0.648] * 4
    true_latent = 10_800.0
    obs_counts = [round(true_latent * c) for c in coverage]

    nibrs_res = detect_and_attribute_structural_breaks(
        obs_counts,
        periods=years,
        coverage_series=coverage,
    )
    assert len(nibrs_res.attributed_breaks) == 1
    brk = nibrs_res.attributed_breaks[0]
    assert brk.break_period == 2021
    assert brk.gate1_admin_catalog_match == "2021_FBI_SRS_TO_NIBRS_TRANSITION"
    assert brk.gate2_coverage_ratio_invariant is True
    assert brk.classification == BreakClassification.MEASUREMENT_COVERAGE_BREAK

    # Invariant 6C: Genuine societal surge with stable coverage & cross-modality concordance
    years_soc = list(range(2005, 2019))
    cov_stable = [0.94] * len(years_soc)
    neg_stable = [5000.0] * len(years_soc)
    obs_surge = [220.0] * 7 + [580.0] * 7
    survey_surge = [6500.0] * 7 + [16_900.0] * 7

    soc_res = detect_and_attribute_structural_breaks(
        obs_surge,
        periods=years_soc,
        coverage_series=cov_stable,
        negative_control_series=neg_stable,
        corroborating_series=survey_surge,
    )
    assert len(soc_res.attributed_breaks) == 1
    assert soc_res.attributed_breaks[0].classification == BreakClassification.SUBSTANTIVE_SOCIETAL_SHIFT


@settings(max_examples=30, deadline=None)
@given(
    gaps=st.lists(
        st.floats(min_value=0.01, max_value=3.0, allow_nan=False, allow_infinity=False),
        min_size=6,
        max_size=35,
    ),
    mu0=st.floats(min_value=0.1, max_value=3.0),
    alpha=st.floats(min_value=0.01, max_value=0.92),
    beta=st.floats(min_value=0.2, max_value=5.0),
)
def test_property_hawkes_ozaki_matches_bruteforce(
    gaps: list[float],
    mu0: float,
    alpha: float,
    beta: float,
) -> None:
    timestamps = np.cumsum(np.asarray(gaps, dtype=np.float64))
    t_end = float(timestamps[-1]) + 1.5
    ll_ozaki = hawkes_ozaki_loglik(
        timestamps, mu0=mu0, alpha=alpha, beta=beta, horizon_end=t_end
    )
    ll_brute = hawkes_bruteforce_loglik(
        timestamps, mu0=mu0, alpha=alpha, beta=beta, horizon_end=t_end
    )
    assert ll_ozaki == pytest.approx(ll_brute, abs=1e-11)


def test_hawkes_ogata_parameter_recovery_and_meyer_ks_gof() -> None:
    # Supercritical alpha >= 1 rejected out of domain
    with pytest.raises(ValueError, match="branching ratio alpha"):
        hawkes_ozaki_loglik([1.0, 2.0, 3.0], mu0=0.5, alpha=1.02, beta=1.0)

    sim_t = simulate_hawkes_ogata(mu0=0.80, alpha=0.45, beta=1.50, horizon_end=550.0, seed=2026)
    fit = fit_hawkes_contagion_process(sim_t, horizon_end=550.0)
    assert fit.converged is True
    assert fit.baseline_mu0 == pytest.approx(0.80, abs=0.22)
    assert fit.branching_ratio_alpha == pytest.approx(0.45, abs=0.15)
    assert fit.decay_rate_beta == pytest.approx(1.50, abs=0.55)
    # Meyer Random Time-Change Theorem: rescaled compensators pass Uniform(0,1) KS test
    assert fit.meyer_ks_pvalue > 0.05


# ---------------------------------------------------------------------------
# 5. Callaway-Sant'Anna Staggered DiD, Synthetic DiD & Sensitivity Suite Tests
# ---------------------------------------------------------------------------


def test_callaway_santanna_defeats_negative_weight_twfe_bias() -> None:
    # Canonical dynamic-effect staggered DGP where classic TWFE reverses sign (< 0)
    # while every single unit-period causal effect tau_{g,t} > 0!
    # Cohort 1 (20 units) treated at t=2 with rapidly growing effect 5*(t - 1)
    # Cohort 2 (20 units) treated at t=8 with smaller initial effect 1*(t - 7)
    # Never-treated control group (10 units)
    rows: list[dict[str, Any]] = []
    for u in range(50):
        if u < 20:
            g = 2
        elif u < 40:
            g = 8
        else:
            g = 0  # never-treated

        unit_fe = 0.5 * (u % 7)
        for t in range(1, 11):
            time_fe = 2.0 * t
            tau = 0.0
            if g == 2 and t >= 2:
                tau = 5.0 * (t - 1)
            elif g == 8 and t >= 8:
                tau = 1.0 * (t - 7)
            rows.append(
                {
                    "unit_id": f"u_{u:02d}",
                    "year": t,
                    "first_treat": g,
                    "outcome": unit_fe + time_fe + tau,
                }
            )

    res = callaway_santanna_staggered_did(rows, random_seed=42)

    # Classic TWFE assigns negative weights to early-treated late periods and turns NEGATIVE!
    assert res.twfe_negative_weight_share > 0.15
    assert res.twfe_estimate < 0.0

    # Callaway & Sant'Anna recovers exact positive cohort-time ATT(g, t) to machine precision!
    assert res.overall_att > 15.0
    assert res.pretrend_wald_pvalue == pytest.approx(1.0, abs=1e-9)

    for gt in res.group_time_effects:
        if gt.period < gt.cohort:
            assert gt.att == pytest.approx(0.0, abs=1e-10)
        elif gt.cohort == 2:
            assert gt.att == pytest.approx(5.0 * (gt.period - 1), abs=1e-10)
        elif gt.cohort == 8:
            assert gt.att == pytest.approx(1.0 * (gt.period - 7), abs=1e-10)

    # Also test covariate-adjusted Doubly-Robust estimation under covariate-driven trends
    rng = np.random.default_rng(99)
    dr_rows: list[dict[str, Any]] = []
    for u in range(90):
        x_cov = float(rng.normal(0.0, 1.0))
        prob_treat = 1.0 / (1.0 + math.exp(-0.8 * x_cov))
        g_dr = 4 if float(rng.uniform()) < prob_treat * 0.6 else 0
        u_fe = 3.0 + 1.5 * x_cov
        for t in range(1, 7):
            # Covariate-specific trend violation cured by DR conditioning on x_cov
            y_val = u_fe + (1.0 + 1.2 * x_cov) * t + float(rng.normal(0.0, 0.15))
            if g_dr == 4 and t >= 4:
                y_val += 4.5
            dr_rows.append(
                {
                    "unit_id": f"dr_{u:03d}",
                    "year": t,
                    "first_treat": g_dr,
                    "x_cov": x_cov,
                    "outcome": y_val,
                }
            )

    res_dr = callaway_santanna_staggered_did(
        dr_rows, covariate_cols=("x_cov",), random_seed=99
    )
    assert res_dr.overall_att == pytest.approx(4.5, abs=0.25)


def test_synthetic_did_interactive_factor_recovery() -> None:
    # Treated state has large permanent intercept (+50, outside donor convex hull in levels!)
    # plus latent factor loading 0.7*f1_t + 0.3*f2_t, with true post-1913 treatment effect = -6.5
    rng = np.random.default_rng(77)
    n_periods = 12
    t_pre = 8
    f1 = np.linspace(0.0, 8.0, n_periods) + np.sin(np.arange(n_periods))
    f2 = np.cos(np.arange(n_periods) * 0.7) * 4.0

    loadings = [(1.0, 0.0), (0.0, 1.0), (0.5, 0.5), (0.2, 0.8), (0.9, 0.1), (0.3, 0.7)]
    rows: list[dict[str, Any]] = []
    for idx, (l1, l2) in enumerate(loadings):
        for t in range(n_periods):
            y_val = (
                10.0
                + idx * 2.0
                + l1 * f1[t]
                + l2 * f2[t]
                + float(rng.normal(0.0, 0.05))
            )
            rows.append(
                {
                    "unit_id": f"donor_{idx}",
                    "year": 1905 + t,
                    "treated": 0,
                    "outcome": y_val,
                }
            )

    true_tau = -6.5
    for t in range(n_periods):
        is_tr = 1 if t >= t_pre else 0
        y_tr = (
            50.0  # outside donor level hull!
            + 0.7 * f1[t]
            + 0.3 * f2[t]
            + (true_tau if is_tr else 0.0)
            + float(rng.normal(0.0, 0.05))
        )
        rows.append(
            {
                "unit_id": "treated_state",
                "year": 1905 + t,
                "treated": is_tr,
                "outcome": y_tr,
            }
        )

    sdid = synthetic_did(rows, se_method="placebo", random_seed=77)
    assert sdid.att == pytest.approx(true_tau, abs=0.25)
    assert sdid.std_error > 0.0
    assert sum(sdid.unit_weights.values()) == pytest.approx(1.0, abs=1e-9)
    assert sum(sdid.time_weights.values()) == pytest.approx(1.0, abs=1e-9)


def test_cinelli_hazlett_darfur_exact_benchmark_evalue_and_rosenbaum() -> None:
    # Exact Darfur benchmark (Cinelli & Hazlett 2020, JRSS-B): t = 4.18445, df = 783
    darfur = cinelli_hazlett_ovb_bounds(t_statistic=4.18445, degrees_of_freedom=783)
    assert darfur.partial_r2_yd_x == pytest.approx(0.021873, abs=1e-5)
    assert darfur.rv_q == pytest.approx(0.13878, abs=1e-5)
    assert darfur.rv_q_alpha == pytest.approx(0.07626, abs=1e-5)

    # VanderWeele & Ding (2017) E-value invariants
    ev_null = vanderweele_ding_evalue(1.0, ci_lower=0.8, ci_upper=1.2)
    assert ev_null.e_value_point == pytest.approx(1.0, abs=1e-12)
    assert ev_null.e_value_ci == pytest.approx(1.0, abs=1e-12)

    ev_pos = vanderweele_ding_evalue(3.9, ci_lower=1.8, ci_upper=8.5)
    expected_pt = 3.9 + math.sqrt(3.9 * 2.9)
    expected_ci = 1.8 + math.sqrt(1.8 * 0.8)
    assert ev_pos.e_value_point == pytest.approx(expected_pt, abs=1e-12)
    assert ev_pos.e_value_ci == pytest.approx(expected_ci, abs=1e-12)
    # Protective RR = 1/3.9 has identical E-value by symmetry
    assert vanderweele_ding_evalue(1.0 / 3.9).e_value_point == pytest.approx(
        expected_pt, abs=1e-12
    )

    # Rosenbaum (2002) signed-rank Gamma sensitivity bounds
    pair_diffs = [2.1, 1.8, 3.4, 0.9, 2.7, 1.5, 2.9, 1.2, 3.1, 2.4, -0.3, 1.9, 2.2, 2.8]
    rb = rosenbaum_gamma_sensitivity(pair_diffs, gamma_grid=(1.0, 1.5, 2.0, 3.0), alpha=0.05)
    assert rb.curve[0].gamma == 1.0
    assert rb.curve[0].p_value_lower == pytest.approx(rb.curve[0].p_value_upper, abs=1e-14)
    assert rb.critical_breakdown_gamma > 1.5

    # Unified sensitivity_analysis suite
    suite = sensitivity_analysis(
        t_statistic=4.18445,
        degrees_of_freedom=783,
        risk_ratio=2.5,
        rr_ci_lower=1.4,
        rr_ci_upper=4.2,
        pair_differences=pair_diffs,
    )
    assert suite.cinelli_hazlett is not None
    assert suite.e_value is not None
    assert suite.rosenbaum is not None


def test_execute_analytical_run_reproducibility_and_lineage_invalidation(tmp_path: Path) -> None:
    engine = build_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionLocal = build_session_factory(engine)
    cas = ContentAddressedStore(tmp_path / "cas")

    panel_rows = [
        {"unit_id": f"county_{i}", "year": 2015 + t, "count": 5 + i + (25 if t >= 5 else 0), "population": 50_000 + 10_000 * i}
        for i in range(1, 5)
        for t in range(8)
    ]

    with SessionLocal() as session:
        ds = register_statistical_dataset(
            session,
            cas,
            slug="panel-breaks",
            version="1.0.0",
            title="Panel Breaks Test",
            unit_of_analysis="county-year",
            universe_definition="4 test counties",
            denominator_methodology="Census intercensal",
            temporal_coverage_edtf="2015/2022",
            geographic_scope="Test State",
            source_modality=SourceModality.PROBABILITY_SURVEY,
            license_uri="https://creativecommons.org/licenses/by/4.0/",
            rows=panel_rows[:8],
        )

        spec = AnalyticalSpec(
            dataset_id=ds.id,
            research_question="Detect structural regime shifts in county rate series",
            epistemic_rung=AnalyticalEpistemicRung.RUNG_1_DESCRIPTIVE_OBSERVED,
            estimand_label="pelt_changepoints",
            method_config=PeltBreaksConfig(time_col="year", value_col="count", exposure_col="population"),
            random_seed=42,
        )

        run1 = execute_analytical_run(session, cas, spec)
        run2 = execute_analytical_run(session, cas, spec)
        # Bitwise deterministic canonical digest across repeated executions
        assert run1.canonical_sha256 == run2.canonical_sha256

        ds_node = session.scalar(
            select(LineageNode).where(LineageNode.node_kind == "DATASET", LineageNode.object_id == ds.id)
        )
        run_node = session.scalar(
            select(LineageNode).where(
                LineageNode.node_kind == "ANALYTICAL_RUN", LineageNode.object_id == run1.id
            )
        )
        assert ds_node is not None and run_node is not None
        edge = session.scalar(
            select(LineageEdge).where(
                LineageEdge.upstream_node_id == ds_node.id,
                LineageEdge.downstream_node_id == run_node.id,
            )
        )
        assert edge is not None

        # Upstream dataset revision propagates STALE_DEPENDENCY to AnalyticalRun
        propagate_stale_dependency(
            session,
            trigger_node_id=ds_node.id,
            reason_code="DENOMINATOR_REVISION",
            reason_detail="Updated intercensal population denominators.",
        )
        assert run1.freshness_status == "STALE_DEPENDENCY"


# ---------------------------------------------------------------------------
# 6. 5-Stage ForecastEligibilityGate, Proper Scoring & Pre-Registration Tests
# ---------------------------------------------------------------------------


def test_crps_strict_propriety_and_zero_lookahead_invariant() -> None:
    rng = np.random.default_rng(2026)
    realizations = rng.normal(10.0, 2.0, size=4_000)

    probs = (np.arange(1, 200, dtype=np.float64) - 0.5) / 199.0
    from scipy import stats as sp_stats

    true_ens = 10.0 + 2.0 * sp_stats.norm.ppf(probs)
    shifted_ens = 11.2 + 2.0 * sp_stats.norm.ppf(probs)
    overconfident_ens = 10.0 + 0.4 * sp_stats.norm.ppf(probs)

    score_true = float(np.mean([crps_ensemble(true_ens, float(y)) for y in realizations]))
    score_shift = float(np.mean([crps_ensemble(shifted_ens, float(y)) for y in realizations]))
    score_overconf = float(np.mean([crps_ensemble(overconfident_ens, float(y)) for y in realizations]))
    assert score_true < score_shift
    assert score_true < score_overconf

    # Strict zero-lookahead invariant: mutating future y_{t+1:T} cannot alter forecast at origin t
    base_series = np.array([30.0 + 1.5 * t + 6.0 * math.sin(2 * math.pi * t / 4) for t in range(32)])
    mutated_future = base_series.copy()
    mutated_future[24:] = 9999.0

    model = DampedPoissonStateModel(seasonal_period=4)
    fc_a = model.fit_predict(base_series[:24], horizon=4)
    fc_b = model.fit_predict(mutated_future[:24], horizon=4)
    for step_a, step_b in zip(fc_a, fc_b, strict=True):
        assert np.array_equal(step_a, step_b)


def test_five_stage_forecast_eligibility_gate_abstentions_and_calibrated_pass(
    tmp_path: Path,
) -> None:
    rng = np.random.default_rng(314)
    t_idx = np.arange(36, dtype=np.float64)
    lam_series = np.exp(4.1 + 0.022 * t_idx + 0.35 * np.sin(2.0 * math.pi * t_idx / 4.0))
    clean_counts = rng.poisson(lam_series).astype(np.float64)

    # Gate 1: Rejects unanchored single-source ADMINISTRATIVE_POLICE counts + emits Manski fallback
    g1 = evaluate_forecast_eligibility(
        clean_counts,
        target_quantity="police_recorded_bias_incidents",
        geographic_scope="Metropolitan Statistical Area",
        source_modality="ADMINISTRATIVE_POLICE",
        ascertainment_audited=False,
        horizon_periods=4,
        seasonal_period=4,
    )
    assert g1.eligibility_gate_passed is False
    assert g1.failed_gate_code == FailedForecastGateCode.GATE_1_UNIDENTIFIED_REPORTING_DYNAMICS
    assert len(g1.forecast_intervals) == 0
    assert len(g1.manski_bounds_fallback) > 0

    # Gate 2: Rejects sub-county neighborhood / patrol allocation forecast
    g2 = evaluate_forecast_eligibility(
        clean_counts,
        target_quantity="patrol deployment conflict risk",
        geographic_scope="South Ward Neighborhood Sector 4",
        source_modality="PROBABILITY_SURVEY",
        ascertainment_audited=True,
        horizon_periods=4,
    )
    assert g2.eligibility_gate_passed is False
    assert g2.failed_gate_code == FailedForecastGateCode.GATE_2_ETHICAL_PERFORMATIVITY_AND_STIGMA_RISK
    assert len(g2.forecast_intervals) == 0

    # Gate 3A: Rejects short series (T < 24)
    g3_short = evaluate_forecast_eligibility(
        clean_counts[:18],
        target_quantity="regional_victimization_count",
        geographic_scope="Census Region",
        source_modality="PROBABILITY_SURVEY",
        ascertainment_audited=True,
    )
    assert g3_short.failed_gate_code == FailedForecastGateCode.GATE_3_STRUCTURAL_REGIME_OR_TAXONOMY_BREAK

    # Gate 3B: Rejects >80% zero sparsity
    sparse_series = np.zeros(30, dtype=np.float64)
    sparse_series[[3, 12, 25]] = 1.0
    g3_sparse = evaluate_forecast_eligibility(
        sparse_series,
        target_quantity="regional_victimization_count",
        geographic_scope="Census Region",
        source_modality="PROBABILITY_SURVEY",
        ascertainment_audited=True,
    )
    assert g3_sparse.failed_gate_code == FailedForecastGateCode.GATE_3_STRUCTURAL_REGIME_OR_TAXONOMY_BREAK

    # Gate 3C: Rejects >15% trailing agency-coverage drop
    cov_drop = np.concatenate([np.full(30, 0.94), np.full(6, 0.72)])
    g3_cov = evaluate_forecast_eligibility(
        clean_counts,
        target_quantity="regional_victimization_count",
        geographic_scope="Census Region",
        source_modality="PROBABILITY_SURVEY",
        ascertainment_audited=True,
        agency_coverage_series=cov_drop,
        seasonal_period=4,
    )
    assert g3_cov.failed_gate_code == FailedForecastGateCode.GATE_3_STRUCTURAL_REGIME_OR_TAXONOMY_BREAK

    # Gate 4: Rejects severely overconfident / uncalibrated model failing empirical coverage
    volatile_series = clean_counts + rng.normal(0.0, 45.0, size=len(clean_counts))
    volatile_series = np.maximum(1.0, volatile_series)
    g4_uncal = evaluate_forecast_eligibility(
        volatile_series,
        target_quantity="regional_survey_index",
        geographic_scope="Census Region",
        source_modality="PROBABILITY_SURVEY",
        ascertainment_audited=True,
        model_family="linear_trend_glm",
        dispersion_scale=0.01,  # artificially collapsed variance => fails 80%/95% coverage!
        seasonal_period=4,
    )
    assert g4_uncal.eligibility_gate_passed is False
    assert g4_uncal.failed_gate_code == FailedForecastGateCode.GATE_4_FAILED_OUT_OF_SAMPLE_CALIBRATION
    assert g4_uncal.scorecard is not None
    assert len(g4_uncal.forecast_intervals) == 0

    # Gate 5A: Partial-ID pass returns PARTIAL_ID_MANSKI_BOUNDS with zero central point fan
    g5_partial = evaluate_forecast_eligibility(
        clean_counts,
        target_quantity="bounded_underreported_incidents",
        geographic_scope="National Aggregate",
        source_modality="ADMINISTRATIVE_POLICE",
        ascertainment_audited=False,
        reporting_rate_bounds=(0.40, 0.80),
        horizon_periods=4,
        seasonal_period=4,
    )
    assert g5_partial.eligibility_gate_passed is True
    assert g5_partial.output_mode == ForecastOutputMode.PARTIAL_ID_MANSKI_BOUNDS
    assert len(g5_partial.forecast_intervals) == 0
    assert len(g5_partial.manski_bounds_fallback) == 4
    assert all(b.forbid_central_point_line for b in g5_partial.manski_bounds_fallback)

    # Gate 5B: Point-identified audited survey passes all 5 gates & persists in Pre-Registration Ledger
    engine = build_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionLocal = build_session_factory(engine)
    cas = ContentAddressedStore(tmp_path / "cas_fc")

    ds_rows = [
        {"period": int(i), "count": float(clean_counts[i]), "population": 1_000_000}
        for i in range(len(clean_counts))
    ]
    with SessionLocal() as session:
        ds = register_statistical_dataset(
            session,
            cas,
            slug="national-ncvs-quarterly",
            version="1.0.0",
            title="Audited Probability Survey Series",
            unit_of_analysis="national-quarter",
            universe_definition="Household population age >= 12",
            denominator_methodology="CPS household benchmark",
            temporal_coverage_edtf="2016/2024",
            geographic_scope="United States",
            source_modality=SourceModality.PROBABILITY_SURVEY,
            missingness_regime="MAR",
            license_uri="https://creativecommons.org/publicdomain/zero/1.0/",
            rows=ds_rows,
        )

        fc_reg = register_forecast_request(
            session,
            cas,
            dataset_id=ds.id,
            target_quantity="quarterly_survey_victimizations",
            geographic_scope="United States",
            training_period="2016-Q1/2024-Q4",
            horizon_periods=4,
            ascertainment_audited=True,
            seasonal_period=4,
            model_family="damped_poisson_state",
        )
        assert fc_reg.eligibility_gate_passed is True
        assert fc_reg.failed_gate_code is None
        assert len(fc_reg.forecast_intervals_json) == 4
        assert len(fc_reg.preregistration_sha256) == 64
        assert (
            fc_reg.backtest_metrics_json["candidate_crps"]
            <= min(
                fc_reg.backtest_metrics_json["seasonal_naive_crps"],
                fc_reg.backtest_metrics_json["drift_crps"],
            )
        )

        # Verify DATASET -> FORECAST lineage edge
        fc_node = session.scalar(
            select(LineageNode).where(
                LineageNode.node_kind == "FORECAST", LineageNode.object_id == fc_reg.id
            )
        )
        assert fc_node is not None

        # Score realized outcomes against immutable pre-registered ledger
        future_t = np.arange(36, 40, dtype=np.float64)
        future_lam = np.exp(4.1 + 0.022 * future_t + 0.35 * np.sin(2.0 * math.pi * future_t / 4.0))
        realized = [float(v) for v in rng.poisson(future_lam)]

        scored = score_realized_forecast(
            session, forecast_id=fc_reg.id, realized_values=realized
        )
        assert scored.realized_evaluation_json is not None
        assert scored.realized_evaluation_json["status"] == "SCORED_CALIBRATED_FORECAST"
        assert scored.realized_evaluation_json["mean_crps"] >= 0.0


def test_execute_analytical_run_all_method_families(tmp_path: Path) -> None:
    engine = build_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionLocal = build_session_factory(engine)
    cas = ContentAddressedStore(tmp_path / "cas_all")

    with SessionLocal() as session:
        # 1. EB Shrinkage + Manski Bounds dataset
        eb_rows = [
            {
                "unit_id": f"c_{i}",
                "count": i * 3,
                "population": 10_000 * (i + 1),
                "outcome": 0.1 * i,
                "observed": 1 if i < 6 else 0,
            }
            for i in range(1, 8)
        ]
        ds_eb = register_statistical_dataset(
            session,
            cas,
            slug="eb-manski-ds",
            version="1.0.0",
            title="EB and Manski Dataset",
            unit_of_analysis="county-year",
            universe_definition="7 counties",
            denominator_methodology="Census",
            temporal_coverage_edtf="1930",
            geographic_scope="Region A",
            source_modality=SourceModality.ARCHIVAL_EXTRACTION,
            license_uri="https://creativecommons.org/publicdomain/zero/1.0/",
            rows=eb_rows,
        )
        r_eb = execute_analytical_run(
            session,
            cas,
            AnalyticalSpec(
                dataset_id=ds_eb.id,
                research_question="Stabilize county per-capita rates via Empirical Bayes",
                estimand_label="eb_county_rates",
                method_config=EBShrinkageConfig(),
            ),
        )
        assert r_eb.method_family == "EB_SHRINKAGE"

        r_mb = execute_analytical_run(
            session,
            cas,
            AnalyticalSpec(
                dataset_id=ds_eb.id,
                research_question="Compute Manski worst-case missingness bounds",
                estimand_label="manski_wc_bounds",
                method_config=ManskiBoundsConfig(bound_kind="missing_data"),
            ),
        )
        assert r_mb.uncertainty_json["forbid_central_point_line"] is True

        # 2. MSE Capture-Recapture dataset
        mse_rows = [
            {"l1": 1, "l2": 0, "cell_n": 30},
            {"l1": 0, "l2": 1, "cell_n": 25},
            {"l1": 1, "l2": 1, "cell_n": 15},
        ]
        ds_mse = register_statistical_dataset(
            session,
            cas,
            slug="mse-ds",
            version="1.0.0",
            title="Two-List Inventory",
            unit_of_analysis="incident-stratum",
            universe_definition="Linked incidents",
            denominator_methodology="List capture indicators",
            temporal_coverage_edtf="1910/1920",
            geographic_scope="Delta Stratum",
            source_modality=SourceModality.MULTI_LIST_LINKED,
            license_uri="https://creativecommons.org/publicdomain/zero/1.0/",
            rows=mse_rows,
        )
        r_mse = execute_analytical_run(
            session,
            cas,
            AnalyticalSpec(
                dataset_id=ds_mse.id,
                research_question="Estimate dark figure via two-list Chapman MSE",
                estimand_label="chapman_total_prevalence",
                method_config=MSECaptureRecaptureConfig(
                    list_columns=("l1", "l2"), cell_count_col="cell_n"
                ),
            ),
        )
        assert r_mse.estimates_json["total_prevalence_estimate"] > 70.0

        # 3. Hawkes Contagion dataset
        sim_ts = simulate_hawkes_ogata(mu0=0.5, alpha=0.3, beta=1.2, horizon_end=80.0, seed=11)
        ds_hk = register_statistical_dataset(
            session,
            cas,
            slug="hawkes-ds",
            version="1.0.0",
            title="Timestamp Sequence",
            unit_of_analysis="incident-timestamp",
            universe_definition="Exact dated incidents",
            denominator_methodology="Continuous horizon",
            temporal_coverage_edtf="1885/1886",
            geographic_scope="Pacific Northwest",
            source_modality=SourceModality.ARCHIVAL_EXTRACTION,
            license_uri="https://creativecommons.org/publicdomain/zero/1.0/",
            rows=[{"timestamp": float(ts)} for ts in sim_ts],
        )
        r_hk = execute_analytical_run(
            session,
            cas,
            AnalyticalSpec(
                dataset_id=ds_hk.id,
                research_question="Test temporal self-excitation and Meyer time-rescaling GOF",
                epistemic_rung=AnalyticalEpistemicRung.RUNG_2_CONDITIONAL_ASSOCIATION,
                estimand_label="hawkes_branching_ratio",
                method_config=HawkesContagionConfig(horizon_end=80.0),
            ),
        )
        assert 0.0 <= r_hk.estimates_json["branching_ratio_alpha"] < 1.0

        # 4. Callaway-Sant'Anna & Synthetic DiD causal panel runs (with OVB sensitivity attached)
        did_rows = [
            {
                "unit_id": f"s_{u}",
                "year": 1960 + t,
                "first_treat": 1963 if u == 0 else 0,
                "treated": 1 if (u == 0 and t >= 3) else 0,
                "outcome": 10.0 + u + 0.5 * t + (4.0 if (u == 0 and t >= 3) else 0.0),
            }
            for u in range(6)
            for t in range(6)
        ]
        ds_did = register_statistical_dataset(
            session,
            cas,
            slug="did-panel",
            version="1.0.0",
            title="State Reform Panel",
            unit_of_analysis="state-year",
            universe_definition="6 states 1960-1965",
            denominator_methodology="State totals",
            temporal_coverage_edtf="1960/1965",
            geographic_scope="United States",
            source_modality=SourceModality.CENSUS_HARMONIZED_PANEL,
            license_uri="https://creativecommons.org/publicdomain/zero/1.0/",
            rows=did_rows,
        )
        r_cs = execute_analytical_run(
            session,
            cas,
            AnalyticalSpec(
                dataset_id=ds_did.id,
                research_question="Evaluate state civil-rights commission enactment ATT",
                epistemic_rung=AnalyticalEpistemicRung.RUNG_4_IDENTIFIED_OR_BOUNDED_CAUSAL,
                estimand_label="commission_att",
                treatment_variable="commission_enacted",
                identification_assumptions=("Conditional parallel trends", "No anticipation"),
                method_config=CallawaySantAnnaDidConfig(bootstrap_iterations=99),
            ),
        )
        assert r_cs.estimates_json["overall_att"] == pytest.approx(4.0, abs=1e-9)
        assert "cinelli_hazlett_ovb" in r_cs.sensitivity_json

        r_sdid = execute_analytical_run(
            session,
            cas,
            AnalyticalSpec(
                dataset_id=ds_did.id,
                research_question="Evaluate single-state reform via Synthetic DiD",
                epistemic_rung=AnalyticalEpistemicRung.RUNG_4_IDENTIFIED_OR_BOUNDED_CAUSAL,
                estimand_label="commission_sdid_att",
                treatment_variable="treated",
                identification_assumptions=("Latent factor parallel trends after reweighting",),
                method_config=SyntheticDidConfig(max_placebo_draws=20),
            ),
        )
        assert r_sdid.estimates_json["att"] == pytest.approx(4.0, abs=1e-4)
        assert "cinelli_hazlett_ovb" in r_sdid.sensitivity_json
