"""End-to-End Vertical Slice 2: Versioned Dataset Validation -> Reproducible Empirical Bayes,
PELT 4-Gate Measurement Break Attribution & Callaway-Sant'Anna Staggered DiD ->
5-Stage ForecastEligibilityGate (Abstention + Manski Partial-ID Bounds vs Calibrated Rolling-Origin
Forecast) -> UnderstandingPlan v1 Resolution.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient

from sonderance.api import create_app
from sonderance.config import Settings


def test_vertical_slice_2_societal_dynamics_and_forecasting(tmp_path: Path) -> None:
    settings = Settings(
        env="testing",
        database_url=f"sqlite:///{tmp_path / 'slice2.sqlite'}",
        cas_dir=tmp_path / "cas",
        allow_synthetic_records=True,
    )
    app = create_app(settings)
    client = TestClient(app)

    # 1. Invalid denominator dataset (population <= 0) MUST be rejected with 422 DATASET_VALIDATION_ERROR
    bad_ds = client.post(
        "/api/v1/dynamics/datasets",
        json={
            "slug": "invalid-denom",
            "version": "1.0.0",
            "title": "Invalid Zero Denominator Test",
            "unit_of_analysis": "county-year",
            "universe_definition": "Test counties",
            "denominator_methodology": "Broken zero population",
            "temporal_coverage_edtf": "2020/2022",
            "geographic_scope": "SYNTHETIC_FIPS_99999",
            "source_modality": "SYNTHETIC_BENCHMARK",
            "missingness_regime": "MNAR",
            "license_uri": "SYNTHETIC://license/test",
            "is_synthetic": True,
            "source_uri": "SYNTHETIC://dataset/invalid-denom",
            "rows": [{"unit_id": "c1", "year": 2020, "count": 3, "population": 0}],
        },
    )
    assert bad_ds.status_code == 422
    assert bad_ds.json()["error"]["code"] == "DATASET_VALIDATION_ERROR"

    # 2. Register versioned Administrative Hate-Crime Panel exhibiting the 2021 NIBRS coverage break
    admin_rows = []
    for yr in range(2012, 2025):
        cov = 0.648 if yr == 2021 else 0.915
        admin_rows.append(
            {
                "unit_id": "us_nat",
                "year": yr,
                "count": int(round(10800 * cov)),
                "population": 330_000_000,
                "agency_coverage": cov,
                "property_neg_ctrl": int(round(950_000 * cov)),
            }
        )

    ds_admin_resp = client.post(
        "/api/v1/dynamics/datasets",
        json={
            "slug": "admin-nibrs-transition-panel",
            "version": "1.0.0",
            "title": "Administrative Bias-Crime Reporting Panel with 2021 NIBRS Transition",
            "unit_of_analysis": "national-year",
            "universe_definition": "Voluntary LEA submissions",
            "denominator_methodology": "US Census resident population + LEA coverage share",
            "temporal_coverage_edtf": "2012/2024",
            "geographic_scope": "United States",
            "source_modality": "ADMINISTRATIVE_POLICE",
            "missingness_regime": "MNAR",
            "license_uri": "SYNTHETIC://fixture/nibrs-benchmark",
            "is_synthetic": True,
            "source_uri": "SYNTHETIC://dataset/admin-nibrs-transition",
            "rows": admin_rows,
        },
    )
    assert ds_admin_resp.status_code == 201
    ds_admin = ds_admin_resp.json()

    # 3. Execute PELT + 4-Gate Measurement Break Attribution & verify exact reproducibility
    pelt_spec = {
        "dataset_id": ds_admin["id"],
        "research_question": "Is the 2021 drop in reported incidents a measurement artifact or societal shift?",
        "epistemic_rung": "RUNG_1_DESCRIPTIVE_OBSERVED",
        "unit_of_analysis": "national-year",
        "target_inferential_level": "AGGREGATE_ECOLOGICAL",
        "estimand_label": "Poisson deviance structural break segmentation with coverage-ratio attribution",
        "method_config": {
            "method": "pelt_breaks",
            "time_col": "year",
            "value_col": "count",
            "exposure_col": "population",
            "coverage_col": "agency_coverage",
            "negative_control_col": "property_neg_ctrl",
            "cost_model": "poisson_deviance",
            "penalty_scale": 0.5,
            "min_segment_size": 1,
        },
        "random_seed": 42,
    }
    run1 = client.post("/api/v1/dynamics/runs", json=pelt_spec)
    run2 = client.post("/api/v1/dynamics/runs", json=pelt_spec)
    assert run1.status_code == 201
    assert run2.status_code == 201
    # Deterministic bit-level reproducibility check!
    assert run1.json()["spec_sha256"] == run2.json()["spec_sha256"]
    assert run1.json()["estimates"] == run2.json()["estimates"]
    classifications = {
        b["classification"] for b in run1.json()["estimates"]["attributed_breaks"]
    }
    assert "MEASUREMENT_COVERAGE_BREAK" in classifications

    # 4A. Unanchored naive forecast request -> Gate 1 ABSTENTION + Manski Bounds!
    fc_abstain_resp = client.post(
        "/api/v1/dynamics/forecasts",
        json={
            "dataset_id": ds_admin["id"],
            "target_quantity": "Administrative reported hate-crime counts",
            "geographic_scope": "United States",
            "training_period": "2012-2024",
            "horizon_periods": 3,
            "value_col": "count",
            "time_col": "year",
            "coverage_col": "agency_coverage",
            "ascertainment_audited": False,
        },
    )
    assert fc_abstain_resp.status_code == 201
    fc_abstain = fc_abstain_resp.json()
    assert fc_abstain["eligibility_gate_passed"] is False
    assert fc_abstain["failed_gate_code"] == "GATE_1_UNIDENTIFIED_REPORTING_DYNAMICS"
    assert len(fc_abstain["manski_bounds_fallback"]) > 0
    assert all(b["forbid_central_point_line"] is True for b in fc_abstain["manski_bounds_fallback"])

    # 4B. Even if reporting bounds [0.25, 0.55] are supplied, Gate 3 catches the 2021 regime break / short panel!
    fc_gate3_resp = client.post(
        "/api/v1/dynamics/forecasts",
        json={
            "dataset_id": ds_admin["id"],
            "target_quantity": "Administrative reported hate-crime counts",
            "geographic_scope": "United States",
            "training_period": "2012-2024",
            "horizon_periods": 3,
            "value_col": "count",
            "time_col": "year",
            "coverage_col": "agency_coverage",
            "ascertainment_audited": False,
            "reporting_rate_bounds": [0.25, 0.55],
        },
    )
    assert fc_gate3_resp.status_code == 201
    assert fc_gate3_resp.json()["eligibility_gate_passed"] is False
    assert fc_gate3_resp.json()["failed_gate_code"] == "GATE_3_STRUCTURAL_REGIME_OR_TAXONOMY_BREAK"

    # Expose abstention + Manski bounds via UnderstandingPlan v1 (`POST /api/v1/understand`)
    u_abstain = client.post(
        "/api/v1/understand",
        json={
            "query_text": "Forecast administrative hate crime counts 2025-2027",
            "modality_hint": "forecast_or_abstention",
            "disclosure_depth": "scholarly",
            "focal_forecast_id": fc_abstain["id"],
        },
    )
    assert u_abstain.status_code == 200
    u_json = u_abstain.json()
    assert u_json["plan"]["epistemic_headline_badge"] == "methodological_abstention"
    block_types = {b["block_type"] for b in u_json["visible_view_blocks"]}
    assert "abstention_diagnostic" in block_types
    assert "grammar_visual" in block_types

    # 5. Audited probability victimization survey series -> Passes all 5 Forecast Gates & scores realized outcomes!
    rng = np.random.default_rng(12345)
    survey_rows = []
    for q_idx in range(1, 37):
        mu = float(np.exp(4.3 + 0.012 * q_idx + 0.22 * np.sin(2.0 * np.pi * q_idx / 4.0)))
        survey_rows.append(
            {
                "quarter_idx": q_idx,
                "count": int(rng.poisson(mu)),
                "population": 280_000_000,
            }
        )
    ds_survey = client.post(
        "/api/v1/dynamics/datasets",
        json={
            "slug": "audited-victimization-quarterly",
            "version": "1.0.0",
            "title": "Synthetic Audited Quarterly Victimization Benchmark",
            "unit_of_analysis": "national-quarter",
            "universe_definition": "Household probability sample age >= 12",
            "denominator_methodology": "Stratified probability weights",
            "temporal_coverage_edtf": "2016/2024",
            "geographic_scope": "United States National Sample",
            "source_modality": "VICTIMIZATION_SURVEY",
            "missingness_regime": "MAR",
            "license_uri": "SYNTHETIC://fixture/survey-benchmark",
            "is_synthetic": True,
            "source_uri": "SYNTHETIC://dataset/audited-survey-quarterly",
            "rows": survey_rows,
        },
    ).json()

    fc_pass = client.post(
        "/api/v1/dynamics/forecasts",
        json={
            "dataset_id": ds_survey["id"],
            "target_quantity": "National quarterly survey victimization index",
            "geographic_scope": "United States National Sample",
            "training_period": "Q1..Q36",
            "horizon_periods": 4,
            "value_col": "count",
            "time_col": "quarter_idx",
            "ascertainment_audited": True,
            "seasonal_period": 4,
            "model_family": "damped_poisson_state",
        },
    )
    assert fc_pass.status_code == 201
    fc_pass_json = fc_pass.json()
    assert fc_pass_json["eligibility_gate_passed"] is True
    assert len(fc_pass_json["forecast_intervals"]) == 4

    # Score pre-registered forecast once realized out-of-sample outcomes arrive
    scored = client.post(
        f"/api/v1/dynamics/forecasts/{fc_pass_json['id']}/score",
        json={"realized_values": [112.0, 125.0, 108.0, 96.0]},
    )
    assert scored.status_code == 200
    assert scored.json()["realized_evaluation"]["status"] == "SCORED_CALIBRATED_FORECAST"
    assert "mean_crps" in scored.json()["realized_evaluation"]
