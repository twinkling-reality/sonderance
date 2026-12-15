"""Integration tests for Multi-Factor Case Taxonomy, Corpus Stratification & MSE API,
Full-Catalog Batch Manifest Ingestion (`bundled_manifest="all"`), R3 Quadripartite Firewall,
FAIR Signposting ARK Resolution, and `sonderance-harvest` CLI.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from sonderance.api.app import create_app
from sonderance.cli import run_api, run_harvest, run_ingest
from sonderance.config import Settings, get_settings
from sonderance.dynamics import CATALOG_ANALYSIS_KEYS
from sonderance.ingestion import list_bundled_manifests
from sonderance.ingestion.harvester import HarvestReceipt


def _build_test_settings(tmp_path: Path) -> Settings:
    return Settings(
        env="testing",
        database_url=f"sqlite:///{tmp_path / 'catalog_api.sqlite'}",
        cas_dir=tmp_path / "cas",
        allow_synthetic_records=True,
        public_base_url="https://archive.sonderance.org",
    )


def test_full_catalog_seed_stratification_mse_r3_firewall_and_ark_signposting(
    tmp_path: Path,
) -> None:
    expected_manifest_count = len(list_bundled_manifests())
    expected_run_count = len(CATALOG_ANALYSIS_KEYS)
    assert expected_manifest_count == 14
    assert expected_run_count == 10
    settings = _build_test_settings(tmp_path)
    app = create_app(settings=settings)
    client = TestClient(app)

    # 1. Inspect bundled manifest catalog counts
    manifest_list_res = client.get("/api/v1/ingestion/manifests")
    assert manifest_list_res.status_code == 200
    manifest_list_body = manifest_list_res.json()
    assert manifest_list_body["count"] == expected_manifest_count
    for item in manifest_list_body["items"]:
        assert "case_profiles" in item["counts"]
        assert "r3_case_envelopes" in item["counts"]
        assert "statistical_datasets" in item["counts"]

    # 2. Seed foundational corpus + execute all bundled manifests via bundled_manifest="all"
    seed_res = client.post("/api/v1/sources/seed-curated")
    assert seed_res.status_code == 200
    assert seed_res.json()["sources_loaded"] >= 35

    exec_all_res = client.post(
        "/api/v1/ingestion/manifests/execute",
        json={"bundled_manifest": "all"},
    )
    assert exec_all_res.status_code == 200
    exec_all_body = exec_all_res.json()
    assert exec_all_body["mode"] == "all_bundled"
    assert exec_all_body["executed_count"] == expected_manifest_count
    assert exec_all_body["ingested_count"] > 0
    assert exec_all_body["quarantined_count"] == 0
    assert len(exec_all_body["executed_manifests"]) == expected_manifest_count

    # Second call with bundled_manifest="all" is 100% idempotent (ingested_count == 0)
    exec_idem_res = client.post(
        "/api/v1/ingestion/manifests/execute",
        json={"bundled_manifest": "ALL", "resume": True},
    )
    assert exec_idem_res.status_code == 200
    exec_idem_body = exec_idem_res.json()
    assert exec_idem_body["mode"] == "all_bundled"
    assert exec_idem_body["executed_count"] == expected_manifest_count
    assert exec_idem_body["ingested_count"] == 0
    assert exec_idem_body["skipped_idempotent_count"] == exec_idem_body["total_items"]
    assert exec_idem_body["quarantined_count"] == 0

    # 2b. Materialize real-world catalog econometric/spatial runs, Gate 1 forecasts & cross-community hypotheses via API
    mat_runs_res = client.post("/api/v1/dynamics/materialize-catalog-analyses")
    assert mat_runs_res.status_code == 200
    mat_runs = mat_runs_res.json()
    assert len(mat_runs["created_keys"]) == expected_run_count
    assert mat_runs["count"] == expected_run_count
    assert len(mat_runs["created_forecast_keys"]) == 2
    assert mat_runs["forecast_count"] == 2

    mat_runs_idem = client.post("/api/v1/dynamics/materialize-catalog-analyses")
    assert mat_runs_idem.status_code == 200
    assert len(mat_runs_idem.json()["created_keys"]) == 0
    assert len(mat_runs_idem.json()["reused_keys"]) == expected_run_count
    assert len(mat_runs_idem.json()["created_forecast_keys"]) == 0
    assert len(mat_runs_idem.json()["reused_forecast_keys"]) == 2

    mat_hyp_res = client.post("/api/v1/connections/materialize-catalog-hypotheses")
    assert mat_hyp_res.status_code == 200
    mat_hyp = mat_hyp_res.json()
    assert mat_hyp["created_count"] == 7
    assert mat_hyp["skipped_missing_grounding_count"] == 0

    mat_hyp_idem = client.post("/api/v1/connections/materialize-catalog-hypotheses")
    assert mat_hyp_idem.status_code == 200
    assert mat_hyp_idem.json()["created_count"] == 0
    assert mat_hyp_idem.json()["reused_count"] == 7

    # 2c. Verify cross-modal Jacky Liang briefing & NYC Gate 1 forecast abstention via POST /api/v1/understand
    liang_brief_res = client.post(
        "/api/v1/understand",
        json={
            "query_text": "Jacky Liang Brooklyn D-train homicide",
            "disclosure_depth": "scholarly",
        },
    )
    assert liang_brief_res.status_code == 200
    liang_brief = liang_brief_res.json()
    assert liang_brief["plan"]["epistemic_headline_badge"] == "corroborated"
    liang_seg_ids = {s["segment_id"] for s in liang_brief["visible_narrative_segments"]}
    assert {
        "seg_r3_legal_scope",
        "seg_case_classification_profile",
        "seg_case_connections",
        "seg_case_statistical_context",
        "seg_case_forecast_abstention",
    }.issubset(liang_seg_ids)

    liang_fc_res = client.post(
        "/api/v1/understand",
        json={
            "query_text": "Forecast NYC hate crimes after Jacky Liang",
            "disclosure_depth": "scholarly",
        },
    )
    assert liang_fc_res.status_code == 200
    liang_fc = liang_fc_res.json()
    assert liang_fc["plan"]["epistemic_headline_badge"] == "methodological_abstention"
    assert any(
        b.get("block_type") == "abstention_diagnostic"
        and b.get("failed_gate") == "GATE_1_UNIDENTIFIED_REPORTING_DYNAMICS"
        for b in liang_fc["visible_view_blocks"]
    )
    assert any(
        s["segment_id"] == "seg_r3_legal_scope"
        for s in liang_fc["visible_narrative_segments"]
    )

    # 3. Verify GET /api/v1/edition/summary full-catalog counts
    summary_res = client.get("/api/v1/edition/summary")
    assert summary_res.status_code == 200
    counts = summary_res.json()["counts"]
    assert counts["sources"] >= 134
    assert counts["entities"] >= 121
    assert counts["case_profiles"] >= 85
    assert counts["r3_case_envelopes"] >= 17
    assert counts["statistical_datasets"] >= 9
    assert counts["analytical_runs"] >= 9
    assert counts["connection_hypotheses"] >= 10

    # Verify newly bundled nationwide county Census + NY/NYC + multi-region Parquet sidecars via API
    datasets_res = client.get("/api/v1/dynamics/datasets")
    assert datasets_res.status_code == 200
    ds_map = {item["slug"]: item["row_count"] for item in datasets_res.json()["items"]}
    assert ds_map["us_county_decennial_denominators_2010_2020"] == 6442
    assert ds_map["ny_state_dcjs_hate_crimes_by_county_2010_2024"] == 957
    assert ds_map["nyc_nypd_hate_crimes_borough_panel_2019_2026"] == 420
    assert ds_map["us_multi_region_municipal_bias_panels_2016_2026"] == 179

    # 4. Verify GET /api/v1/cases/profiles multi-factor faceting filters
    # 4a. media_salience_tier=S0_ARCHIVAL_TRACE_ONLY -> finds 1887 Hells Canyon
    s0_res = client.get(
        "/api/v1/cases/profiles",
        params={"media_salience_tier": "S0_ARCHIVAL_TRACE_ONLY"},
    )
    assert s0_res.status_code == 200
    s0_items = s0_res.json()["items"]
    assert s0_res.json()["total_matching"] >= 1
    assert any("Hells Canyon" in item["event_label"] for item in s0_items)

    # 4b. harm_mechanism=NON_LETHAL_BODILY_ASSAULT_OR_BATTERY -> Vilma Kari, Xiao Zhen Xie, Rong Xin Liao
    non_lethal_res = client.get(
        "/api/v1/cases/profiles",
        params={"harm_mechanism": "NON_LETHAL_BODILY_ASSAULT_OR_BATTERY"},
    )
    assert non_lethal_res.status_code == 200
    non_lethal_labels = [item["event_label"] for item in non_lethal_res.json()["items"]]
    assert any("Vilma Kari" in lbl for lbl in non_lethal_labels)
    assert any("Xiao Zhen Xie" in lbl for lbl in non_lethal_labels)
    assert any("Rong Xin Liao" in lbl for lbl in non_lethal_labels)

    # 4c. missingness_regime=STATUTORY_JUVENILE_OR_LIVING_PERSON_REDACTION -> 2026 Jie Cai "Jacky" Liang
    redacted_res = client.get(
        "/api/v1/cases/profiles",
        params={"missingness_regime": "STATUTORY_JUVENILE_OR_LIVING_PERSON_REDACTION"},
    )
    assert redacted_res.status_code == 200
    redacted_items = redacted_res.json()["items"]
    liang_matches = [
        item for item in redacted_items if "Jie Cai" in item["event_label"] and "Liang" in item["event_label"]
    ]
    assert len(liang_matches) == 1
    liang_summary_item = liang_matches[0]
    assert liang_summary_item["has_r3_envelope"] is True
    assert liang_summary_item["bias_motive_established_in_law"] is False
    assert liang_summary_item["redacted_dimension_count"] >= 1

    # 4d. max_observed_ratio=0.60 -> returns sparse-trace cases
    sparse_res = client.get(
        "/api/v1/cases/profiles",
        params={"max_observed_ratio": 0.60},
    )
    assert sparse_res.status_code == 200
    sparse_items = sparse_res.json()["items"]
    assert len(sparse_items) >= 2
    assert all(item["observed_dimension_ratio"] <= 0.60 for item in sparse_items)
    assert any("Hells Canyon" in item["event_label"] for item in sparse_items)

    # 5. Verify GET /api/v1/cases/profiles/{entity_id} on 2026 Jie Cai "Jacky" Liang entity
    liang_entity_id = liang_summary_item["event_entity_id"]
    liang_detail_res = client.get(f"/api/v1/cases/profiles/{liang_entity_id}")
    assert liang_detail_res.status_code == 200
    liang_detail = liang_detail_res.json()
    assert liang_detail["field_observability"]["actor_profile"] == "REDACTED_BY_LAW_OR_ETHICS"
    assert liang_detail["bias_motive_established_in_law"] is False

    r3_env = liang_detail["r3_case_envelope"]
    assert r3_env is not None
    assert r3_env["bias_motive_established_in_law"] is False
    assert r3_env["private_living_persons_redacted"] is True
    assert len(r3_env["documented_event_summary"]) > 20
    assert len(r3_env["alleged_motives"]) >= 2
    assert len(r3_env["adjudicated_findings"]) >= 1

    charges = r3_env["official_charges"]
    assert len(charges) == 3
    forbidden_minor_pii_keys = {"full_legal_name", "suspect_name", "minor_name", "minor_initials"}
    for track in charges:
        assert track["is_minor_respondent"] is True
        assert forbidden_minor_pii_keys.isdisjoint({k.lower() for k in track})

    # 6. Verify GET /api/v1/cases/stratification & live 3-list HRDAG MSE dark-figure projection
    strat_res = client.get("/api/v1/cases/stratification")
    assert strat_res.status_code == 200
    strat_body = strat_res.json()
    assert strat_body["total_cases"] >= 55
    assert strat_body["headline_bias_warning"] is False
    assert strat_body["non_lethal_case_share"] >= 0.30
    assert strat_body["scale_stratum_shannon_evenness"] >= 0.80
    assert strat_body["min_observed_dimension_ratio"] < 0.60
    assert strat_body["max_observed_dimension_ratio"] >= 0.95

    mse_proj = strat_body["mse_dark_figure_projection"]
    assert mse_proj is not None
    assert mse_proj["identifiable"] is True
    assert len(mse_proj["channels"]) == 3
    mse_result = mse_proj["result"]
    assert mse_result["total_prevalence_estimate"] > mse_result["n_observed"]
    assert mse_result["dark_figure_estimate"] > 0.0

    # Malformed mse_channels or invalid channel count returns HTTP 422
    bad_chan_res = client.get(
        "/api/v1/cases/stratification",
        params={"mse_channels": "NOT_A_VALID_CHANNEL,JUDICIAL_OR_COURT_RECORD"},
    )
    assert bad_chan_res.status_code == 422

    bad_count_res = client.get(
        "/api/v1/cases/stratification",
        params={"mse_channels": "JUDICIAL_OR_COURT_RECORD"},
    )
    assert bad_count_res.status_code == 422

    # 7. Verify /ark:/... FAIR Signposting resolution on a CaseClassificationProfile.ark_id
    profile_ark = liang_detail["ark_id"]
    assert profile_ark.startswith("ark:/")
    ark_res = client.get(
        f"/{profile_ark}",
        headers={"Accept": "application/vnd.citationstyles.csl+json"},
    )
    assert ark_res.status_code == 200
    assert "application/vnd.citationstyles.csl+json" in ark_res.headers["content-type"]
    assert 'rel="cite-as"' in ark_res.headers.get("Link", "")
    csl_payload = ark_res.json()
    assert profile_ark in csl_payload["id"]
    assert "Jie Cai" in csl_payload["title"]


def test_upsert_case_profile_endpoint_and_cli_harvest_and_ingest_catalog(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    settings = _build_test_settings(tmp_path)
    app = create_app(settings=settings)
    client = TestClient(app)

    # 1. Create an event Entity and POST /api/v1/cases/profiles
    ent_res = client.post(
        "/api/v1/entities",
        json={
            "entity_type": "HISTORICAL_EVENT",
            "canonical_label": "1892 Municipal Laundry Ordinance Challenge (Test Fixture)",
            "description": "Municipal licensing exclusion test case.",
            "is_synthetic": True,
        },
    )
    assert ent_res.status_code == 201
    ent_id = ent_res.json()["id"]

    upsert_res = client.post(
        "/api/v1/cases/profiles",
        json={
            "event_entity_id": ent_id,
            "scale_stratum": "WORKPLACE_OR_COMMERCIAL_SITE",
            "harm_mechanisms": ["MUNICIPAL_LICENSING_ZONING_OR_HOUSING_EXCLUSION"],
            "primary_setting_domain": "SMALL_BUSINESS_OR_SERVICE_WORKPLACE",
            "actor_categories": ["MUNICIPAL_COUNCIL_OR_LICENSING_BOARD"],
            "legal_track_posture": "CIVIL_CONSTITUTIONAL_OR_ADMINISTRATIVE_ADJUDICATION",
            "media_salience_tier": "S1_LOCAL_OR_ETHNIC_PRESS_ONLY",
            "missingness_regime": "SPARSE_SURVIVING_ARCHIVAL_TRACE",
            "capture_channels": [
                "JUDICIAL_OR_COURT_RECORD",
                "POLICE_OR_ADMINISTRATIVE_LEDGER",
            ],
            "field_observability": {
                "temporal_anchor": "OBSERVED_VERIFIED",
                "spatial_anchor": "OBSERVED_VERIFIED",
                "harm_mechanism": "OBSERVED_VERIFIED",
                "setting_domain": "OBSERVED_VERIFIED",
                "legal_disposition": "OBSERVED_VERIFIED",
                "actor_profile": "OBSERVED_PARTIAL_OR_UNCERTAIN",
            },
            "affected_persons_lower": 1,
            "affected_persons_upper": 12,
            "scope_and_completeness_note": "Municipal ordinance ledger survives; fee receipts lost.",
            "is_synthetic": True,
        },
    )
    assert upsert_res.status_code == 201
    created_prof = upsert_res.json()
    assert created_prof["event_entity_id"] == ent_id
    assert created_prof["capture_signature"] == "110000"
    assert created_prof["unobserved_dimension_count"] == 6

    # 2. Verify sonderance-ingest --list-bundled includes all 14 bundled manifests & new catalog count keys
    monkeypatch.setattr(sys, "argv", ["sonderance-ingest", "--list-bundled"])
    run_ingest()
    ingest_catalog = json.loads(capsys.readouterr().out)
    assert ingest_catalog["count"] == len(list_bundled_manifests())
    for entry in ingest_catalog["bundled_manifests"]:
        assert "case_profiles_count" in entry
        assert "r3_case_envelopes_count" in entry
        assert "statistical_datasets_count" in entry

    # 3. Verify sonderance-harvest CLI writes JSON + Zstd Parquet sidecar with SHA-256 receipts
    def _fake_wikidata_harvest(*, qids: Any) -> tuple[list[dict[str, Any]], HarvestReceipt]:
        return (
            [
                {
                    "wikidata_qid": list(qids)[0],
                    "uri": f"https://www.wikidata.org/entity/{list(qids)[0]}",
                    "canonical_label": "Wong Kim Ark",
                    "description": "Chinese-American birthright citizenship litigant",
                    "aliases": [],
                }
            ],
            HarvestReceipt(
                source_system="wikidata_wbgetentities",
                request_uri="https://www.wikidata.org/w/api.php?action=wbgetentities&ids=Q8031850",
                fetched_at_iso="2026-12-08T00:00:00Z",
                http_status=200,
                response_sha256="a" * 64,
                record_count=1,
            ),
        )

    monkeypatch.setattr("sonderance.cli.harvest_wikidata_entities", _fake_wikidata_harvest)
    out_json_path = tmp_path / "harvested_wikidata.json"
    out_parquet_path = tmp_path / "harvested_wikidata.parquet"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "sonderance-harvest",
            "--source",
            "wikidata",
            "--qids",
            "Q8031850",
            "--output-json",
            str(out_json_path),
            "--output-parquet",
            str(out_parquet_path),
        ],
    )
    run_harvest()
    stdout_payload = json.loads(capsys.readouterr().out)
    file_payload = json.loads(out_json_path.read_text(encoding="utf-8"))
    assert stdout_payload == file_payload
    assert stdout_payload["source"] == "wikidata"
    assert stdout_payload["count"] == 1
    assert stdout_payload["receipts"][0]["response_sha256"] == "a" * 64
    assert out_parquet_path.is_file()
    assert len(stdout_payload["parquet_sidecar"]["sha256"]) == 64

    # 4. Verify run_api --seed-bundled-manifests standalone startup seeding
    api_db_path = tmp_path / "run_api_bundled.sqlite"
    api_cas_path = tmp_path / "run_api_cas"
    monkeypatch.setenv("SONDERANCE_DATABASE_URL", f"sqlite:///{api_db_path}")
    monkeypatch.setenv("SONDERANCE_CAS_DIR", str(api_cas_path))
    uvicorn_calls: list[dict[str, Any]] = []
    monkeypatch.setattr(
        "sonderance.cli.uvicorn.run",
        lambda app_target, **kwargs: uvicorn_calls.append({"target": app_target, **kwargs}),
    )
    get_settings.cache_clear()
    try:
        monkeypatch.setattr(sys, "argv", ["sonderance-api", "--seed-bundled-manifests"])
        run_api()
    finally:
        get_settings.cache_clear()

    assert len(uvicorn_calls) == 1
    seeded_client = TestClient(
        create_app(
            settings=Settings(
                env="testing",
                database_url=f"sqlite:///{api_db_path}",
                cas_dir=api_cas_path,
            ),
            auto_create_schema=False,
        )
    )
    seeded_counts = seeded_client.get("/api/v1/edition/summary").json()["counts"]
    assert seeded_counts["case_profiles"] >= 68
    assert seeded_counts["r3_case_envelopes"] >= 20
    assert seeded_counts["statistical_datasets"] >= 11
    assert seeded_counts["analytical_runs"] == 7

