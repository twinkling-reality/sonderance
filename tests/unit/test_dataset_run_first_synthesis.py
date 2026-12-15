"""Tests for dataset-first and run-first UnderstandingPlan synthesis across all quantitative modalities.

Verifies that quantitative/spatial inquiries with `focal_entity_id=None` and
`focal_dataset_id` / `focal_analytical_run_id` compile verified run- and dataset-grounded
narrative segments with real `{{metric:...}}` tokens and dataset/run ARK citations —
with zero fallback leakage to chronological archival entities (Rock Springs / Vincent Chin).
"""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select

from sonderance.api.app import create_app
from sonderance.config import Settings
from sonderance.dynamics.specs import (
    MissingnessRegime,
    SourceModality,
    register_statistical_dataset,
)
from sonderance.ingestion.adapters.curated_corpus import load_foundational_public_domain_corpus
from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.db import Base, build_engine, build_session_factory, init_fts5_if_sqlite
from sonderance.kernel.lineage import propagate_stale_dependency
from sonderance.kernel.models import AnalyticalRun, LineageNode, StatisticalDataset
from sonderance.understanding import (
    DisclosureDepth,
    EpistemicBadge,
    FreshnessStatus,
    GrammarVisualBlock,
    QueryModality,
    UnderstandingQuery,
    resolve_understanding_plan,
    verify_understanding_plan,
)
from sonderance.understanding.compiler import compile_understanding_plan


def _all_rendered_text(resolved_segments: tuple[object, ...]) -> str:
    return "\n".join(getattr(seg, "rendered_text", "") for seg in resolved_segments)


def test_all_six_quantitative_modalities_compile_run_grounded_prose_without_entity_fallback(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "quant_synth.db"
    cas_dir = tmp_path / "cas"
    settings = Settings(
        env="testing",
        database_url=f"sqlite:///{db_path}",
        cas_dir=cas_dir,
        allow_synthetic_records=False,
    )
    engine = build_engine(settings.database_url)
    Base.metadata.create_all(engine)
    init_fts5_if_sqlite(engine)
    session_factory = build_session_factory(engine)
    cas = ContentAddressedStore(cas_dir)

    with session_factory() as session:
        load_foundational_public_domain_corpus(session, cas)
        session.commit()

        runs_by_method = {
            r.method_family: r for r in session.scalars(select(AnalyticalRun)).all()
        }
        datasets_by_slug = {
            d.slug: d for d in session.scalars(select(StatisticalDataset)).all()
        }

        # 1. SPATIAL_MORAN (50-State + D.C. Albers Moran's I & BH-FDR LISA)
        run_moran = runs_by_method["SPATIAL_MORAN"]
        ds_spatial = datasets_by_slug["us-50state-nibrs-coverage-and-spatial-panel"]
        p_spatial = compile_understanding_plan(
            session,
            UnderstandingQuery(
                query_text="Evaluate Cliff-Ord Global Moran's I, BH-FDR Anselin LISA clusters, and 2021 NIBRS coverage across all 50 states and D.C.",
                modality_hint=QueryModality.SPATIAL,
                disclosure_depth=DisclosureDepth.SCHOLARLY,
                focal_entity_id=None,
                focal_dataset_id=ds_spatial.id,
                focal_analytical_run_id=run_moran.id,
            ),
            cas=cas,
            settings=settings,
        )
        verify_understanding_plan(session, p_spatial, cas=cas, allow_synthetic=False)
        r_spatial = resolve_understanding_plan(
            session,
            p_spatial,
            cas=cas,
            requested_depth=DisclosureDepth.SCHOLARLY,
            allow_synthetic=False,
        )
        txt_spatial = _all_rendered_text(r_spatial.visible_narrative_segments)
        assert "Rock Springs" not in txt_spatial
        assert "Vincent Chin" not in txt_spatial
        assert "Moran's I" in txt_spatial
        assert "spatial_analytical_run" in r_spatial.resolved_data_slices
        seg0_spatial = r_spatial.visible_narrative_segments[0]
        assert "morans_i" in seg0_spatial.resolved_metrics
        assert "expected_i" in seg0_spatial.resolved_metrics
        assert run_moran.ark_id in seg0_spatial.artifact_arks
        assert ds_spatial.ark_id in seg0_spatial.artifact_arks
        all_spatial_metrics = {
            k: v
            for seg in r_spatial.visible_narrative_segments
            for k, v in seg.resolved_metrics.items()
        }
        assert "lisa_sig_clusters" in all_spatial_metrics
        assert "min_nibrs_2021_pct" in all_spatial_metrics

        # 2. PELT_BREAKS / Dual-Modality BJS NCVS vs. FBI (~30x gap + 64.8% 2021 NIBRS drop)
        run_pelt = runs_by_method["PELT_BREAKS"]
        ds_dual = datasets_by_slug["dual-modality-fbi-cde-bjs-ncvs-national"]
        p_pelt = compile_understanding_plan(
            session,
            UnderstandingQuery(
                query_text="Why is there a ~30x gap between BJS NCVS household surveys and FBI police-recorded counts?",
                modality_hint=QueryModality.STATISTICAL_CAUSAL,
                disclosure_depth=DisclosureDepth.SCHOLARLY,
                focal_entity_id=None,
                focal_dataset_id=ds_dual.id,
                focal_analytical_run_id=run_pelt.id,
            ),
            cas=cas,
            settings=settings,
        )
        r_pelt = resolve_understanding_plan(
            session,
            p_pelt,
            cas=cas,
            requested_depth=DisclosureDepth.SCHOLARLY,
            allow_synthetic=False,
        )
        txt_pelt = _all_rendered_text(r_pelt.visible_narrative_segments)
        assert "Rock Springs" not in txt_pelt
        assert "Vincent Chin" not in txt_pelt
        assert "64.8%" in txt_pelt
        all_pelt_metrics = {
            k: v
            for seg in r_pelt.visible_narrative_segments
            for k, v in seg.resolved_metrics.items()
        }
        assert all_pelt_metrics["nibrs_2021_coverage_pct"] == 64.8
        assert 20.0 <= float(all_pelt_metrics["mean_ncvs_fbi_ratio"]) <= 45.0
        assert ds_dual.ark_id in r_pelt.visible_narrative_segments[0].artifact_arks
        assert run_pelt.ark_id in r_pelt.visible_narrative_segments[0].artifact_arks

        # 3. CALLAWAY_SANTANNA_DID + HONEST_DID
        run_did = runs_by_method["CALLAWAY_SANTANNA_DID"]
        ds_policy = datasets_by_slug["state-civil-rights-reporting-policy-panel"]
        p_did = compile_understanding_plan(
            session,
            UnderstandingQuery(
                query_text="Evaluate staggered causal effects via Callaway-Sant'Anna DiD and HonestDiD breakdown bounds.",
                modality_hint=QueryModality.STATISTICAL_CAUSAL,
                disclosure_depth=DisclosureDepth.SCHOLARLY,
                focal_entity_id=None,
                focal_dataset_id=ds_policy.id,
                focal_analytical_run_id=run_did.id,
            ),
            cas=cas,
            settings=settings,
        )
        r_did = resolve_understanding_plan(
            session,
            p_did,
            cas=cas,
            requested_depth=DisclosureDepth.SCHOLARLY,
            allow_synthetic=False,
        )
        txt_did = _all_rendered_text(r_did.visible_narrative_segments)
        assert "Rock Springs" not in txt_did
        assert "Callaway-Sant'Anna" in txt_did
        assert "HonestDiD" in txt_did
        all_did_metrics = {
            k: v
            for seg in r_did.visible_narrative_segments
            for k, v in seg.resolved_metrics.items()
        }
        assert "overall_att" in all_did_metrics
        assert (
            "breakdown_m_star" in all_did_metrics
            or "honest_did_m_grid_max" in all_did_metrics
        )
        assert "cinelli_hazlett_rv_q" in all_did_metrics

        # 4. MSE_CAPTURE_RECAPTURE (with focal_entity_id=None, even under CHRONOLOGICAL hint)
        run_mse = runs_by_method["MSE_CAPTURE_RECAPTURE"]
        ds_mse = datasets_by_slug["historical-massacre-multilist-mse-panel"]
        p_mse = compile_understanding_plan(
            session,
            UnderstandingQuery(
                query_text="Estimate HRDAG K=3 capture-recapture dark-figure prevalence intervals.",
                modality_hint=QueryModality.CHRONOLOGICAL,
                disclosure_depth=DisclosureDepth.SCHOLARLY,
                focal_entity_id=None,
                focal_dataset_id=ds_mse.id,
                focal_analytical_run_id=run_mse.id,
            ),
            cas=cas,
            settings=settings,
        )
        r_mse = resolve_understanding_plan(
            session,
            p_mse,
            cas=cas,
            requested_depth=DisclosureDepth.SCHOLARLY,
            allow_synthetic=False,
        )
        txt_mse = _all_rendered_text(r_mse.visible_narrative_segments)
        assert "Rock Springs Massacre" not in txt_mse
        assert "HRDAG" in txt_mse
        all_mse_metrics = {
            k: v
            for seg in r_mse.visible_narrative_segments
            for k, v in seg.resolved_metrics.items()
        }
        assert "ci_lower" in all_mse_metrics
        assert "ci_upper" in all_mse_metrics
        assert "dark_figure" in all_mse_metrics
        assert float(all_mse_metrics["ci_lower"]) <= float(all_mse_metrics["ci_upper"])

        # 5. EB_SHRINKAGE
        run_eb = runs_by_method["EB_SHRINKAGE"]
        ds_county = datasets_by_slug["multi-decade-county-census-denominator-panel"]
        p_eb = compile_understanding_plan(
            session,
            UnderstandingQuery(
                query_text="Stabilize noisy small-county rates via Clayton-Kaldor Empirical Bayes shrinkage.",
                modality_hint=QueryModality.STATISTICAL_CAUSAL,
                disclosure_depth=DisclosureDepth.SCHOLARLY,
                focal_entity_id=None,
                focal_dataset_id=ds_county.id,
                focal_analytical_run_id=run_eb.id,
            ),
            cas=cas,
            settings=settings,
        )
        r_eb = resolve_understanding_plan(
            session,
            p_eb,
            cas=cas,
            requested_depth=DisclosureDepth.SCHOLARLY,
            allow_synthetic=False,
        )
        txt_eb = _all_rendered_text(r_eb.visible_narrative_segments)
        assert "Rock Springs" not in txt_eb
        assert "Empirical Bayes" in txt_eb
        all_eb_metrics = {
            k: v
            for seg in r_eb.visible_narrative_segments
            for k, v in seg.resolved_metrics.items()
        }
        assert "variance_reduction_pct" in all_eb_metrics

        # 6. MANSKI_BOUNDS (strict forbid_central_point_line=True)
        run_manski = runs_by_method["MANSKI_BOUNDS"]
        p_manski = compile_understanding_plan(
            session,
            UnderstandingQuery(
                query_text="Compute Manski partial-identification missing-data bounds on national reporting incidence.",
                modality_hint=QueryModality.STATISTICAL_CAUSAL,
                disclosure_depth=DisclosureDepth.SCHOLARLY,
                focal_entity_id=None,
                focal_dataset_id=ds_dual.id,
                focal_analytical_run_id=run_manski.id,
            ),
            cas=cas,
            settings=settings,
        )
        r_manski = resolve_understanding_plan(
            session,
            p_manski,
            cas=cas,
            requested_depth=DisclosureDepth.SCHOLARLY,
            allow_synthetic=False,
        )
        txt_manski = _all_rendered_text(r_manski.visible_narrative_segments)
        assert "Rock Springs" not in txt_manski
        assert "Manski" in txt_manski
        assert r_manski.plan.epistemic_headline_badge == EpistemicBadge.PARTIALLY_IDENTIFIED_BOUNDS
        manski_blocks = [
            b
            for b in r_manski.visible_view_blocks
            if isinstance(b, GrammarVisualBlock) and b.mark_intent == "manski_bounds_bracket"
        ]
        assert manski_blocks and all(b.forbid_central_point_line is True for b in manski_blocks)

        # 7. Dataset-only synthesis (no AnalyticalRun exists on this dataset)
        ds_only = register_statistical_dataset(
            session,
            cas,
            slug="standalone-county-denominator-audit",
            version="2026.12",
            title="Standalone County Population Denominator Audit (2020-2024)",
            unit_of_analysis="county-year",
            universe_definition="Test county denominator panel with zero runs attached.",
            denominator_methodology="U.S. Census resident population",
            temporal_coverage_edtf="2020/2024",
            geographic_scope="United States",
            source_modality=SourceModality.CENSUS_HARMONIZED_PANEL,
            license_uri="http://rightsstatements.org/vocab/NoC-US/1.0/",
            rows=[
                {"year": 2020, "unit_id": "01001", "population": 58805.0, "count": 2},
                {"year": 2024, "unit_id": "01001", "population": 60342.0, "count": 3},
            ],
            missingness_regime=MissingnessRegime.MAR,
            population_cols=("population",),
            count_cols=("count",),
            is_synthetic=False,
        )
        session.commit()

        p_ds_only = compile_understanding_plan(
            session,
            UnderstandingQuery(
                query_text="Inspect this standalone longitudinal denominator audit dataset.",
                focal_entity_id=None,
                focal_dataset_id=ds_only.id,
            ),
            cas=cas,
            settings=settings,
        )
        assert p_ds_only.primary_modality == QueryModality.STATISTICAL_CAUSAL
        r_ds_only = resolve_understanding_plan(
            session,
            p_ds_only,
            cas=cas,
            requested_depth=DisclosureDepth.CONTEXTUAL,
            allow_synthetic=False,
        )
        txt_ds_only = _all_rendered_text(r_ds_only.visible_narrative_segments)
        assert "Rock Springs" not in txt_ds_only
        assert "Standalone County Population Denominator Audit" in txt_ds_only
        assert ds_only.ark_id in r_ds_only.visible_narrative_segments[0].artifact_arks

        # 8. Universal Lineage staleness propagation on run-first plan
        moran_node = session.scalar(
            select(LineageNode).where(
                LineageNode.node_kind == "ANALYTICAL_RUN",
                LineageNode.object_id == run_moran.id,
            )
        )
        assert moran_node is not None
        affected = propagate_stale_dependency(
            session,
            trigger_node_id=moran_node.id,
            reason_code="TEST_SPATIAL_REESTIMATION",
            reason_detail="Upstream spatial run re-estimated",
        )
        session.flush()
        assert len(affected) >= 1
        r_spatial_stale = resolve_understanding_plan(
            session,
            p_spatial,
            cas=cas,
            requested_depth=DisclosureDepth.SUMMARY,
            allow_synthetic=False,
        )
        assert r_spatial_stale.freshness_banner.warning_active is True
        assert r_spatial_stale.freshness_banner.status == FreshnessStatus.STALE_DEPENDENCY


def test_http_understand_dataset_first_and_monotonic_disclosure(tmp_path: Path) -> None:
    db_path = tmp_path / "http_quant.db"
    cas_dir = tmp_path / "cas"
    settings = Settings(
        env="testing",
        database_url=f"sqlite:///{db_path}",
        cas_dir=cas_dir,
        allow_synthetic_records=False,
    )
    app = create_app(settings=settings)
    with TestClient(app) as client:
        seed_res = client.post("/api/v1/sources/seed-curated")
        assert seed_res.status_code == 200

        ds_list = client.get("/api/v1/dynamics/datasets").json()["items"]
        run_list = client.get("/api/v1/dynamics/runs").json()["items"]
        ds_dual = next(d for d in ds_list if d["slug"] == "dual-modality-fbi-cde-bjs-ncvs-national")
        run_pelt = next(r for r in run_list if r["method_family"] == "PELT_BREAKS")

        resp = client.post(
            "/api/v1/understand",
            json={
                "query_text": "Explain the ~30x NCVS vs FBI reporting gap and 2021 NIBRS transition.",
                "modality_hint": "statistical_causal",
                "disclosure_depth": "summary",
                "focal_entity_id": None,
                "focal_dataset_id": ds_dual["id"],
                "focal_analytical_run_id": run_pelt["id"],
            },
        )
        assert resp.status_code == 200
        assert resp.headers.get("cache-control") == "no-store"
        body_l0 = resp.json()
        plan_id = body_l0["plan"]["plan_id"]
        assert len(body_l0["visible_narrative_segments"]) == 1
        assert "Rock Springs" not in body_l0["visible_narrative_segments"][0]["rendered_text"]
        assert "64.8%" in body_l0["visible_narrative_segments"][0]["rendered_text"]
        assert ds_dual["ark_id"] in body_l0["visible_narrative_segments"][0]["artifact_arks"]

        resp_l2 = client.get(f"/api/v1/understand/{plan_id}?depth=scholarly")
        assert resp_l2.status_code == 200
        body_l2 = resp_l2.json()
        assert len(body_l2["visible_narrative_segments"]) >= 3
        assert (
            body_l0["visible_narrative_segments"][0]["segment_id"]
            == body_l2["visible_narrative_segments"][0]["segment_id"]
        )
