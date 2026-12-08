"""Test wrapper executing the Sonderance-Eval scientific and mathematical benchmark suite."""

from __future__ import annotations

from sonderance.evaluation import run_sonderance_eval_suite


def test_sonderance_eval_suite_meets_all_scientific_gates() -> None:
    report = run_sonderance_eval_suite()

    hist = report["historical_intelligence"]
    assert hist["exclusion_era_entity_link_recovered"] is True
    assert hist["homonym_cannot_link_preserved"] is True
    assert hist["wire_reprint_deduplication_detected"] is True
    assert hist["factual_contradiction_detected"] is True
    assert hist["edtf_allen_algebra_accuracy"] == 1.0
    assert hist["camel_prompt_injection_recall"] == "3/3"
    assert hist["camel_benign_false_positives"] == 0
    assert hist["zero_trust_plan_tamper_rejected"] is True

    math_dyn = report["mathematical_dynamics"]
    assert math_dyn["mse_relative_error"] < math_dyn["naive_single_list_relative_error"]
    assert math_dyn["mse_95_ci_covered_truth"] is True
    assert math_dyn["empirical_bayes_shrunk_rmse"] < math_dyn["crude_small_area_rmse"]
    assert math_dyn["eb_rmse_reduction_pct"] > 30.0
    assert math_dyn["nibrs_2021_coverage_break_attributed"] is True
    assert abs(math_dyn["callaway_santanna_2018_att"] - 1.0) < 0.35
    assert math_dyn["cinelli_hazlett_darfur_abs_error"] < 1e-4
    assert math_dyn["unanchored_admin_forecast_abstained"] is True
    assert math_dyn["audited_stationary_forecast_passed"] is True

    ci_pres = report["collective_intelligence_and_preservation"]
    assert ci_pres["self_review_blocked"] is True
    assert ci_pres["r2_single_reviewer_quorum_blocked"] is True
    assert ci_pres["r2_two_reviewer_incorporated"] is True
    assert ci_pres["merkle_post_tombstone_intact"] is True
    assert ci_pres["archival_edition_verified"] is True
    assert ci_pres["archival_synthetic_leak_count"] == 0
