"""Test wrapper executing the Sonderance-Eval scientific, mathematical, and security benchmark suite."""

from __future__ import annotations

import ast
from pathlib import Path

from sonderance.evaluation import run_sonderance_eval_suite


def test_sonderance_eval_suite_meets_all_scientific_gates() -> None:
    report = run_sonderance_eval_suite()

    assert report["suite_version"] == "sonderance-eval.v1"

    hist = report["historical_intelligence"]
    assert hist["exclusion_era_entity_link_recovered"] is True
    assert hist["homonym_cannot_link_preserved"] is True
    assert hist["wire_reprint_deduplication_detected"] is True
    assert hist["factual_contradiction_detected"] is True
    assert hist["edtf_allen_algebra_accuracy"] == 1.0
    assert hist["camel_prompt_injection_recall"] == "3/3"
    assert hist["camel_benign_false_positives"] == 0
    assert hist["zero_trust_plan_tamper_rejected"] is True
    # Multi-community corpus & adapter hygiene
    assert hist["multi_community_all_five_covered"] is True
    for community_key in (
        "asian_american",
        "black_african_american",
        "indigenous_native_american",
        "latino_hispanic",
        "jewish_and_cross_community_solidarity",
    ):
        assert hist["multi_community_marker_hits"][community_key] >= 2
    assert hist["skos_reparative_concept_count"] >= 7
    assert hist["courtlistener_recap_trial_docket_rejected"] is True
    assert hist["census_racial_taxonomy_break_count"] >= 8
    assert hist["census_racial_taxonomy_catalog_complete"] is True
    # Multimodal layout/OCR & dual-channel CaMeL quarantine
    assert hist["alto_iiif_xywh_alignment_exact"] is True
    assert hist["ocr_degradation_calibration_verified"] is True
    assert hist["ocr_clean_legibility_score"] >= 0.85
    assert hist["ocr_degraded_legibility_score"] < 0.65
    assert hist["multimodal_camel_quarantine_enforced"] is True
    assert hist["multimodal_published_injection_leaks"] == 0
    assert hist["bundled_batch_manifests_idempotent_verified"] is True
    assert hist["ring2_llm_hallucination_blocked"] is True
    assert hist["ring2_llm_deterministic_fallback_verified"] is True
    assert hist["case_stratification_and_catalog_verified"] is True
    assert report["case_stratification_and_catalog_verified"] is True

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
    # Rambachan & Roth (2023) HonestDiD, Global Moran's I + Anselin LISA, & denominator guards
    assert math_dyn["honest_did_breakdown_m_star"] > 0.0
    assert math_dyn["honest_did_ci_monotonic_widening"] is True
    assert math_dyn["honest_did_forbid_central_point_line"] is True
    assert math_dyn["spatial_global_morans_i"] > 0.0
    assert math_dyn["spatial_global_morans_p_value"] < 0.05
    assert math_dyn["spatial_lisa_significant_clusters"] >= 2
    assert math_dyn["denominator_guard_ct_2022_fips_caught"] is True
    assert math_dyn["denominator_guard_omb_2000_multirace_caught"] is True
    assert math_dyn["ct_2022_spatial_crosswalk_mass_conserved"] is True

    ci_pres = report["collective_intelligence_and_preservation"]
    assert ci_pres["self_review_blocked"] is True
    assert ci_pres["r2_single_reviewer_quorum_blocked"] is True
    assert ci_pres["r2_two_reviewer_incorporated"] is True
    assert ci_pres["merkle_post_tombstone_intact"] is True
    assert ci_pres["fair_signposting_and_zotero_ark_verified"] is True
    assert ci_pres["ed25519_attestation_and_audit_chain_verified"] is True
    assert ci_pres["archival_edition_verified"] is True
    assert ci_pres["archival_synthetic_leak_count"] == 0
    # 30-year static Pet-Rock viewer verification
    assert ci_pres["static_viewer_files_exported"] is True
    assert ci_pres["static_viewer_manifest_and_rocrate_verified"] is True
    assert ci_pres["static_viewer_canary_leak_count"] == 0
    assert ci_pres["static_viewer_external_cdn_count"] == 0
    # Production RBAC/security headers and verified backup/restore gates
    assert ci_pres["production_rbac_and_security_headers_verified"] is True
    assert ci_pres["verified_backup_and_restore_roundtrip_ok"] is True


def test_ring0_kernel_ast_zero_outer_module_imports() -> None:
    """Verify Ring 0 kernel modules (`src/sonderance/kernel/*.py`) import zero outer rings."""
    repo_root = Path(__file__).resolve().parents[2]
    kernel_dir = repo_root / "src" / "sonderance" / "kernel"
    py_files = sorted(kernel_dir.glob("*.py"))
    assert len(py_files) >= 6

    forbidden_sonderance_rings = {
        "api",
        "cli",
        "community",
        "discovery",
        "dynamics",
        "evaluation",
        "ingestion",
        "ops",
        "understanding",
        "worker",
    }
    forbidden_top_packages = {"fastapi", "httpx", "uvicorn", "starlette"}

    for py_file in py_files:
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    parts = alias.name.split(".")
                    assert parts[0] not in forbidden_top_packages, (
                        f"Ring 0 file {py_file.name} imported forbidden package {alias.name!r}"
                    )
                    if parts[0] == "sonderance" and len(parts) >= 2:
                        assert parts[1] == "kernel", (
                            f"Ring 0 file {py_file.name} imported outer module {alias.name!r}"
                        )
                        assert parts[1] not in forbidden_sonderance_rings
            elif isinstance(node, ast.ImportFrom):
                assert node.level <= 1, (
                    f"Ring 0 file {py_file.name} used parent relative import level={node.level}"
                )
                if node.module:
                    parts = node.module.split(".")
                    if node.level == 0:
                        assert parts[0] not in forbidden_top_packages, (
                            f"Ring 0 file {py_file.name} imported from forbidden package {node.module!r}"
                        )
                        if parts[0] == "sonderance" and len(parts) >= 2:
                            assert parts[1] == "kernel", (
                                f"Ring 0 file {py_file.name} imported outer module {node.module!r}"
                            )
                            assert parts[1] not in forbidden_sonderance_rings
                            if len(parts) == 2:
                                for alias in node.names:
                                    assert alias.name not in forbidden_sonderance_rings

