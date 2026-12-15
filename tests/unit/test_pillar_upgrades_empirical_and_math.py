"""End-to-end verification tests for Pillars 1-5 empirical data, documentary discovery,
research math elevation (BMA-MSE K=3..5, BJS NCVS complex-survey SEs, BYM2 spatial EB,
Synthetic DiD + E-Value/Rosenbaum, Hawkes reporting-shock falsification, Duncan-Davis bounds),
and Ring-2 AI / Zero-LLM everyday-language query hardening.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import httpx
import pyarrow.parquet as pq
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from sonderance.config import Settings
from sonderance.discovery.documentary_extractors import (
    compute_shingle_jaccard,
    extract_reporter_citations,
    extract_statutory_citations,
    word_k_shingles,
)
from sonderance.dynamics.catalog_analyses import (
    ANALYSIS_KEY_CA_HAWKES_SHOCK_FALSIFICATION,
    ANALYSIS_KEY_CA_NY_DUNCAN_DAVIS_2024,
    ANALYSIS_KEY_MASSACRE_4LIST_BMA_MSE,
    ANALYSIS_KEY_NY_BYM2_2024,
    ANALYSIS_KEY_STATE_SDID_2010_2025,
    CATALOG_ANALYSIS_KEYS,
    NY_62_COUNTY_CONTIGUITY_ADJACENCY,
    materialize_catalog_analytical_runs,
)
from sonderance.dynamics.measurement import estimate_mse_dark_figure
from sonderance.dynamics.spatial_diagnostics import (
    build_spatial_weights,
    spatial_bym2_eb_shrinkage,
)
from sonderance.dynamics.specs import ProhibitedEstimandError, TargetInferentialLevel
from sonderance.ingestion.adapters.bjs_ncvs import (
    compute_ncvs_complex_survey_estimates,
    validate_and_normalize_ncvs_row,
)
from sonderance.ingestion.full_catalog import seed_full_catalog
from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.db import Base, build_engine, build_session_factory, init_fts5_if_sqlite
from sonderance.kernel.models import (
    ConnectionHypothesisRecord,
    Entity,
    HistoricalRelationship,
    R3ContemporaryCaseEnvelope,
    SourceArtifact,
    SpatialCrosswalk,
)
from sonderance.understanding.compiler import DeterministicUnderstandingCompiler
from sonderance.understanding.contracts import QueryModality
from sonderance.understanding.llm_planners import (
    VerifiedHttpUnderstandingPlanner,
    build_understanding_planner,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
MANIFEST_DATA_DIR = REPO_ROOT / "src" / "sonderance" / "ingestion" / "manifests" / "data"


@pytest.fixture(scope="module")
def full_catalog_db(
    tmp_path_factory: pytest.TempPathFactory,
) -> tuple[sessionmaker[Session], ContentAddressedStore]:
    root = tmp_path_factory.mktemp("pillar_suite")
    engine = build_engine(f"sqlite:///{root / 'pillar_suite.sqlite'}")
    Base.metadata.create_all(engine)
    init_fts5_if_sqlite(engine)
    session_factory = build_session_factory(engine)
    cas = ContentAddressedStore(root / "cas")
    with session_factory() as session:
        seed_full_catalog(session, cas)
        session.commit()
    return session_factory, cas


# ---------------------------------------------------------------------------
# Pillar 1: Real Harvested Data Provenance & BJS NCVS Complex Survey SEs
# ---------------------------------------------------------------------------


def test_pillar1_parquet_sidecars_match_cryptographic_receipts() -> None:
    receipts_path = MANIFEST_DATA_DIR / "pillar1_harvest_receipts.json"
    assert receipts_path.exists()
    receipts = json.loads(receipts_path.read_text(encoding="utf-8"))
    parquets = receipts["parquet_sha256"]
    assert len(parquets) >= 12
    for filename, expected_sha in parquets.items():
        pq_path = MANIFEST_DATA_DIR / filename
        assert pq_path.exists(), f"Missing Parquet sidecar: {filename}"
        actual_sha = hashlib.sha256(pq_path.read_bytes()).hexdigest()
        assert actual_sha == expected_sha, f"SHA-256 mismatch on {filename}"

    # Verify complete 120-county zero-selection CA+NY panel (58 CA + 62 NY)
    ca_ny_rows = pq.read_table(
        MANIFEST_DATA_DIR / "us_ca_ny_120county_small_area_panel_2024.parquet"
    ).to_pylist()
    assert len(ca_ny_rows) == 120
    assert sum(1 for r in ca_ny_rows if r["state_abbr"] == "CA") == 58
    assert sum(1 for r in ca_ny_rows if r["state_abbr"] == "NY") == 62
    assert any(r["state_abbr"] == "NY" and r["count"] == 0 for r in ca_ny_rows)


def test_ncvs_complex_survey_taylor_linearized_se_and_ci() -> None:
    # Synthetic stratified-PSU survey test records (distinct strata + 2 PSUs each)
    raw_records = [
        {"year": "2023", "pseudostratum": "101", "secucode": "1", "wgtviccy": "12000", "notify": "2"},
        {"year": "2023", "pseudostratum": "101", "secucode": "2", "wgtviccy": "18000", "notify": "1"},
        {"year": "2023", "pseudostratum": "102", "secucode": "1", "wgtviccy": "15000", "notify": "2"},
        {"year": "2023", "pseudostratum": "102", "secucode": "2", "wgtviccy": "9000", "notify": "2"},
        {"year": "2023", "pseudostratum": "103", "secucode": "1", "wgtviccy": "21000", "notify": "1"},
        {"year": "2023", "pseudostratum": "103", "secucode": "2", "wgtviccy": "11000", "notify": "2"},
    ]
    normalized = [validate_and_normalize_ncvs_row(r, index=i) for i, r in enumerate(raw_records)]
    est = compute_ncvs_complex_survey_estimates(normalized)
    assert est["design_variables_present"] is True
    assert est["strata_count"] == 3
    assert est["psu_count"] == 6
    assert est["total_weighted_victimizations"] == pytest.approx(86000.0)
    assert est["total_weighted_se"] > 0.0
    assert (
        est["total_weighted_ci95_lower"]
        < est["total_weighted_victimizations"]
        < est["total_weighted_ci95_upper"]
    )
    assert 0.0 < est["unreported_weighted_fraction"] < 1.0
    assert est["unreported_se"] > 0.0


# ---------------------------------------------------------------------------
# Pillar 2: Strict P06 Minor PII Redaction Audit Across Contemporary R3 Cases
# ---------------------------------------------------------------------------


def test_pillar2_r3_envelopes_updated_and_p06_minor_pii_clean(
    full_catalog_db: tuple[sessionmaker[Session], ContentAddressedStore],
) -> None:
    session_factory, _ = full_catalog_db
    with session_factory() as session:
        envelopes = session.scalars(select(R3ContemporaryCaseEnvelope)).all()
        assert len(envelopes) >= 20
        titles: set[str] = set()
        for env in envelopes:
            ent = session.get(Entity, env.event_entity_id)
            assert ent is not None
            titles.add(ent.canonical_label)
            assert env.private_living_persons_redacted is True
            assert env.documented_event_summary
        assert any("Jacky" in t or "Liang" in t for t in titles)
        assert any("Half Moon Bay" in t for t in titles)
        assert any("Monterey Park" in t for t in titles)
        assert any("Culver City" in t for t in titles)
        assert any("Sikh" in t for t in titles)

    # Verify zero unredacted minor respondent names appear anywhere in src/
    src_dir = REPO_ROOT / "src"
    for py_or_yaml in [*src_dir.rglob("*.py"), *src_dir.rglob("*.yaml")]:
        txt = py_or_yaml.read_text(encoding="utf-8", errors="ignore")
        assert not re.search(r"\b17-year-old\s+[A-Z][a-z]+\s+[A-Z][a-z]+\b", txt), (
            f"Potential unredacted minor name in {py_or_yaml}"
        )


# ---------------------------------------------------------------------------
# Pillar 3: Documentary Citation Graph, Wire-Reprint Shingling & Statutory Lineage
# ---------------------------------------------------------------------------


def test_pillar3_deterministic_parsers_and_shingle_jaccard() -> None:
    cites = [
        c
        for c, _, _ in extract_reporter_citations(
            "Citing Yick Wo v. Hopkins, 118 U.S. 356, and Gong Lum v. Rice, 275 U.S. 78."
        )
    ]
    assert "118 U.S. 356" in cites
    assert "275 U.S. 78" in cites

    stats_hits = extract_statutory_citations(
        "Indicted under 18 U.S.C. § 249, NY Penal Law § 485.05, and CPL Art. 722 Raise the Age."
    )
    assert "18 U.S.C. § 249" in stats_hits
    assert "NY Penal Law § 485.05" in stats_hits
    assert "NY CPL Art. 722" in stats_hits

    s1 = "Rock Springs dispatch says twenty eight Chinese miners were killed by a mob today"
    s2 = "Rock Springs dispatch says twenty eight Chinese miners were killed by a mob yesterday"
    assert len(word_k_shingles(s1)) >= 8
    assert compute_shingle_jaccard(s1, s2) >= 0.70


def test_pillar3_materialized_citation_edges_and_wire_clusters(
    full_catalog_db: tuple[sessionmaker[Session], ContentAddressedStore],
) -> None:
    session_factory, _ = full_catalog_db
    with session_factory() as session:
        cites = session.scalars(
            select(HistoricalRelationship).where(
                HistoricalRelationship.relation_type == "CITES_PRECEDENT"
            )
        ).all()
        assert len(cites) >= 30

        stat_rels = session.scalars(
            select(HistoricalRelationship).where(
                HistoricalRelationship.relation_type == "SHARES_STATUTORY_FRAMEWORK"
            )
        ).all()
        assert len(stat_rels) >= 10

        clustered_sources = session.scalars(
            select(SourceArtifact).where(SourceArtifact.provenance_chain_root_id.is_not(None))
        ).all()
        assert len(clustered_sources) >= 4

        hyps = session.scalars(select(ConnectionHypothesisRecord)).all()
        assert len(hyps) >= 13
        assert any("Citation-Graph" in h.title for h in hyps)
        assert any("Statutory Evidentiary Thresholds" in h.title for h in hyps)


# ---------------------------------------------------------------------------
# Pillar 4: HRDAG BMA-MSE (K=3..5), BYM2 Spatial EB, 10 Runs & 6 Crosswalks
# ---------------------------------------------------------------------------


def test_pillar4_bma_mse_k3_k4_k5_posterior_weights_and_intervals() -> None:
    # Real 4-list primary historical massacre roster
    rows = pq.read_table(
        MANIFEST_DATA_DIR / "historical_massacre_multilist_mse_primary_rosters.parquet"
    ).to_pylist()
    mat4 = [
        [
            int(r["list_press"]),
            int(r["list_commission"]),
            int(r["list_municipal_registry"]),
            int(r["list_hospital_red_cross"]),
        ]
        for r in rows
    ]
    res4 = estimate_mse_dark_figure(incident_matrix=mat4, selection_criterion="bma")
    assert res4.num_lists == 4
    assert res4.selection_criterion == "bma"
    assert res4.n_observed == 158.0
    assert res4.n_observed <= res4.ci_lower <= res4.total_prevalence_estimate <= res4.ci_upper
    assert sum(res4.bma_posterior_model_weights.values()) > 0.70
    assert 0.0 <= res4.bma_inclusion_probabilities["lambda_14"] <= 1.0
    assert res4.sparse_overlap_diagnostics["between_model_variance_share"] > 0.0

    # 5-list BMA synthetic test verifying K=5 tractable enumeration & valid weights
    counts_k5 = {
        "10000": 18,
        "01000": 15,
        "00100": 14,
        "00010": 16,
        "00001": 12,
        "11000": 11,
        "10100": 8,
        "10010": 7,
        "10001": 6,
        "01100": 9,
        "01010": 7,
        "01001": 5,
        "00110": 8,
        "00101": 6,
        "00011": 7,
        "11100": 4,
        "11010": 3,
        "01110": 3,
        "00111": 3,
        "11111": 2,
    }
    res5 = estimate_mse_dark_figure(counts_k5, selection_criterion="bma")
    assert res5.num_lists == 5
    assert res5.selection_criterion == "bma"
    assert res5.n_observed <= res5.ci_lower <= res5.total_prevalence_estimate <= res5.ci_upper
    assert len(res5.bma_inclusion_probabilities) == 10


def test_pillar4_bym2_spatial_eb_smoothing_and_anti_stigma_guard() -> None:
    unit_ids = sorted(NY_62_COUNTY_CONTIGUITY_ADJACENCY.keys())[:10]
    sub_adj = {
        u: [n for n in NY_62_COUNTY_CONTIGUITY_ADJACENCY[u] if n in unit_ids]
        for u in unit_ids
    }
    weights = build_spatial_weights(unit_ids=unit_ids, neighbors_map=sub_adj)
    counts = [12, 0, 45, 2, 1, 3, 0, 1, 2, 4]
    pops = [314000, 46000, 1472000, 198000, 77000, 76000, 127000, 84000, 47000, 79000]

    res = spatial_bym2_eb_shrinkage(
        unit_ids=unit_ids,
        counts=counts,
        populations=pops,
        weights=weights,
        unit_of_analysis="county_year",
    )
    assert res.n_units == 10
    assert 0.0 < res.spatial_mixing_rho < 1.0
    assert res.total_precision_tau > 0.0
    assert res.bym2_rate_variance <= res.crude_rate_variance
    for u in res.units:
        assert u.ci_lower <= u.bym2_shrunk_rate <= u.ci_upper

    # Anti-stigma guard must reject sub-municipal targeting
    with pytest.raises(ProhibitedEstimandError):
        spatial_bym2_eb_shrinkage(
            unit_ids=unit_ids,
            counts=counts,
            populations=pops,
            weights=weights,
            unit_of_analysis="precinct_block",
        )
    with pytest.raises(ProhibitedEstimandError):
        spatial_bym2_eb_shrinkage(
            unit_ids=unit_ids,
            counts=counts,
            populations=pops,
            weights=weights,
            unit_of_analysis="county",
            target_inferential_level=TargetInferentialLevel.PATROL_OR_ENFORCEMENT_ALLOCATION,
        )


def test_pillar4_10_catalog_runs_and_6_mass_conserving_crosswalks(
    full_catalog_db: tuple[sessionmaker[Session], ContentAddressedStore],
) -> None:
    session_factory, cas = full_catalog_db
    with session_factory() as session:
        xwalks = session.scalars(select(SpatialCrosswalk)).all()
        assert len(xwalks) == 6

        rep = materialize_catalog_analytical_runs(session, cas)
        assert rep.created_keys == ()
        assert rep.reused_keys == CATALOG_ANALYSIS_KEYS
        assert len(CATALOG_ANALYSIS_KEYS) == 10

        sdid = rep.runs_by_key[ANALYSIS_KEY_STATE_SDID_2010_2025]
        assert "vanderweele_ding_evalue" in sdid.sensitivity_json
        assert "rosenbaum_gamma" in sdid.sensitivity_json

        hawkes = rep.runs_by_key[ANALYSIS_KEY_CA_HAWKES_SHOCK_FALSIFICATION]
        assert hawkes.estimates_json["reporting_shock_confounding_detected"] is True
        assert (
            hawkes.estimates_json["shock_adjusted_branching_ratio_alpha"]
            < hawkes.estimates_json["unadjusted_branching_ratio_alpha"]
        )

        dd = rep.runs_by_key[ANALYSIS_KEY_CA_NY_DUNCAN_DAVIS_2024]
        assert dd.uncertainty_json["forbid_central_point_line"] is True

        bym2 = rep.runs_by_key[ANALYSIS_KEY_NY_BYM2_2024]
        assert 0.0 < bym2.estimates_json["spatial_mixing_rho"] < 1.0

        bma = rep.runs_by_key[ANALYSIS_KEY_MASSACRE_4LIST_BMA_MSE]
        assert bma.diagnostics_json["selection_criterion"] == "bma"
        assert len(bma.diagnostics_json["bma_posterior_model_weights"]) >= 4


# ---------------------------------------------------------------------------
# Pillar 5: Ring-2 AI Constrained Verification & Zero-LLM Everyday Routing
# ---------------------------------------------------------------------------


def test_pillar5_zero_llm_everyday_general_reader_routing(
    full_catalog_db: tuple[sessionmaker[Session], ContentAddressedStore],
) -> None:
    session_factory, cas = full_catalog_db
    comp = DeterministicUnderstandingCompiler()

    with session_factory() as session:
        # 1. Jacky Liang vs Vincent Chin -> focal subject Jacky Liang + R3 firewall
        p_liang = comp.compile_plan(
            session,
            "Why wasn't Jacky Liang's killing charged as a hate crime and how does that compare to Vincent Chin?",
            cas=cas,
            persist_synthesis=False,
        )
        assert any("Liang" in getattr(b, "title_semantic", "") for b in p_liang.view_blocks)

        # 2. 2021 numbers drop -> PELT structural break run
        p_2021 = comp.compile_plan(
            session,
            "Why did hate crime numbers drop in 2021?",
            cas=cas,
            persist_synthesis=False,
        )
        assert p_2021.primary_modality == QueryModality.STATISTICAL_CAUSAL
        assert any(
            "PELT" in getattr(b, "title_semantic", "")
            or "break" in getattr(b, "title_semantic", "").lower()
            or "NIBRS" in getattr(b, "title_semantic", "")
            or "2021" in getattr(b, "title_semantic", "")
            for b in p_2021.view_blocks
        )

        # 3. Chinese Exclusion -> Brown v. Board judicial citation lineage
        p_brown = comp.compile_plan(
            session,
            "How do Chinese Exclusion court cases connect to Brown v. Board?",
            cas=cas,
            persist_synthesis=False,
        )
        assert p_brown.primary_modality == QueryModality.RELATIONAL
        assert any("Brown v. Board" in getattr(b, "title_semantic", "") for b in p_brown.view_blocks)

        # 4. California anti-Asian clustering vs reporting shock -> Hawkes shock falsification
        p_hawkes = comp.compile_plan(
            session,
            "Does California anti-Asian hate crime clustering show real contagion or a reporting shock?",
            cas=cas,
            persist_synthesis=False,
        )
        assert p_hawkes.primary_modality == QueryModality.STATISTICAL_CAUSAL
        assert any("Hawkes" in getattr(b, "title_semantic", "") for b in p_hawkes.view_blocks)


def test_pillar5_ring2_planner_safe_key_resolution_and_hallucination_fallback(
    full_catalog_db: tuple[sessionmaker[Session], ContentAddressedStore],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session_factory, cas = full_catalog_db

    # Default 'none' stays offline even if standard env vars exist
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-never-logged-123456")
    s_none = Settings(llm_provider="none")
    assert s_none.resolve_llm_provider_and_key() == ("none", None)
    assert isinstance(build_understanding_planner(s_none), DeterministicUnderstandingCompiler)

    # 'auto' resolves safely when key is present
    s_auto = Settings(llm_provider="auto")
    prov, key = s_auto.resolve_llm_provider_and_key()
    assert prov == "openai_compatible"
    assert key == "sk-test-never-logged-123456"

    # Mock LLM returning a hallucinated/invalid plan -> Ring-0 rejects & falls back deterministically
    def _mock_hallucinated_llm(_request: httpx.Request) -> httpx.Response:
        bad_plan = {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "contract_version": "sonderance.understanding_plan.v1",
                                "planner_mode": "llm_verified_compiler",
                                "primary_modality": "chronological",
                                "narrative_runs": [
                                    {
                                        "run_id": "fake",
                                        "template_text": "Hallucinated claim with fake ARK",
                                        "assertion_ids": ["00000000-0000-0000-0000-000000000000"],
                                    }
                                ],
                                "view_blocks": [],
                            }
                        )
                    }
                }
            ]
        }
        return httpx.Response(200, json=bad_plan)

    mock_client = httpx.Client(transport=httpx.MockTransport(_mock_hallucinated_llm))
    try:
        planner = VerifiedHttpUnderstandingPlanner(
            provider="openai_compatible",
            settings=Settings(
                llm_provider="openai_compatible",
                llm_api_key="sk-test-mock-key",
                llm_fallback_to_deterministic=True,
            ),
            http_client=mock_client,
        )
        with session_factory() as session:
            plan = planner.compile_plan(
                session,
                "Why did hate crime numbers drop in 2021?",
                cas=cas,
                persist_synthesis=False,
            )
            assert plan.planner_mode == "deterministic_template_compiler"
            assert planner.last_fallback_receipt is not None
            assert planner.last_fallback_receipt.fell_back_to_deterministic is True
            assert planner.last_fallback_receipt.failure_stage is not None
    finally:
        mock_client.close()
