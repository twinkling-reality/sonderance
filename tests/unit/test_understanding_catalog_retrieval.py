"""Unit tests for Ring 1 deterministic catalog retrieval, multilingual alias matching,
AnalyticalRun routing (STATISTICAL_CAUSAL & SPATIAL), and automatic CaseClassificationProfile
+ R3ContemporaryCaseEnvelope grounding in `UnderstandingPlan` v1.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from sonderance.config import Settings
from sonderance.ingestion import (
    execute_batch_manifest,
    list_bundled_manifests,
    load_foundational_public_domain_corpus,
    load_manifest_file,
)
from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.db import Base, build_engine, build_session_factory, init_fts5_if_sqlite
from sonderance.kernel.epistemic import AnalyticalEpistemicRung
from sonderance.kernel.ids import ArkObjectKind, canonical_sha256, mint_ark, new_uuid7
from sonderance.kernel.models import (
    AnalyticalRun,
    CaseClassificationProfile,
    Entity,
    R3ContemporaryCaseEnvelope,
    StatisticalDataset,
)
from sonderance.understanding.compiler import (
    DeterministicUnderstandingCompiler,
    UnderstandingQuery,
    compile_understanding_plan,
    resolve_understanding_plan,
    verify_understanding_plan,
)
from sonderance.understanding.contracts import DisclosureDepth, QueryModality


@pytest.fixture(scope="module")
def full_catalog_db_and_cas(
    tmp_path_factory: pytest.TempPathFactory,
) -> tuple[sessionmaker[Session], ContentAddressedStore, Settings]:
    """Seed foundational corpus + all bundled manifests once in a temp SQLite DB + CAS."""
    root = tmp_path_factory.mktemp("catalog_retrieval")
    db_file = root / "catalog.sqlite"
    cas = ContentAddressedStore(root / "cas")
    settings = Settings(
        env="development",
        database_url=f"sqlite:///{db_file}",
        cas_dir=root / "cas",
        llm_provider="none",
        allow_synthetic_records=False,
    )

    engine = build_engine(settings.database_url)
    Base.metadata.create_all(engine)
    init_fts5_if_sqlite(engine)
    session_factory = build_session_factory(engine)

    with session_factory() as session:
        load_foundational_public_domain_corpus(session, cas)
        for manifest_path in list_bundled_manifests():
            execute_batch_manifest(
                session,
                cas,
                load_manifest_file(manifest_path),
                resume=True,
                allow_synthetic=False,
            )
        session.commit()

    return session_factory, cas, settings


def _anchor_entity_id_from_plan(plan: Any) -> Any:
    for binding in plan.data_bindings:
        if binding.source_kind in {
            "temporal_assertion_query",
            "spatial_assertion_query",
            "entity_lineage_subgraph",
        }:
            return binding.target_artifact_id
    raise AssertionError("Plan did not bind to an anchor Entity.")


def test_jacky_liang_2026_r3_quadripartite_firewall_and_case_profile(
    full_catalog_db_and_cas: tuple[sessionmaker[Session], ContentAddressedStore, Settings],
) -> None:
    session_factory, cas, settings = full_catalog_db_and_cas
    with session_factory() as session:
        liang_ent = session.scalar(
            select(Entity).where(Entity.canonical_label.like("%Jie Cai%Liang%"))
        )
        assert liang_ent is not None
        liang_r3 = session.scalar(
            select(R3ContemporaryCaseEnvelope).where(
                R3ContemporaryCaseEnvelope.event_entity_id == liang_ent.id
            )
        )
        liang_profile = session.scalar(
            select(CaseClassificationProfile).where(
                CaseClassificationProfile.event_entity_id == liang_ent.id
            )
        )
        assert liang_r3 is not None and liang_profile is not None

        plan = compile_understanding_plan(
            session,
            "What is the current legal status of the 2026 Jacky Liang case in Brooklyn?",
            cas=cas,
            settings=settings,
        )
        verified = verify_understanding_plan(session, plan, cas=cas, allow_synthetic=False)
        resolved = resolve_understanding_plan(
            session,
            verified,
            cas=cas,
            requested_depth=DisclosureDepth.CONTEXTUAL,
            allow_synthetic=False,
        )

        assert verified.primary_modality == QueryModality.CHRONOLOGICAL
        assert _anchor_entity_id_from_plan(verified) == liang_ent.id

        segments_by_id = {seg.segment_id: seg for seg in resolved.visible_narrative_segments}
        assert "seg_r3_legal_scope" in segments_by_id
        assert "seg_case_classification_profile" in segments_by_id

        r3_seg = segments_by_id["seg_r3_legal_scope"]
        assert "Statutory bias motive NOT established in law" in r3_seg.rendered_text
        assert "bias_motive_established_in_law=False" in r3_seg.rendered_text
        assert "private_living_persons_redacted=True" in r3_seg.rendered_text
        assert "presumption of innocence" in r3_seg.rendered_text.lower()
        assert f"{len(liang_r3.official_charges_json)} official charge track(s)" in r3_seg.rendered_text
        assert (
            f"{len(liang_r3.alleged_motives_json)} attributed alleged motive statement(s)"
            in r3_seg.rendered_text
        )
        assert "{{metric:" not in r3_seg.rendered_text
        assert len(r3_seg.evidence_span_arks) >= 1
        assert len(r3_seg.assertion_arks) >= 1

        # Verify R3 summary also surfaces at SUMMARY (headline) depth
        resolved_summary = resolve_understanding_plan(
            session,
            verified,
            cas=cas,
            requested_depth=DisclosureDepth.SUMMARY,
            allow_synthetic=False,
        )
        assert any(
            seg.segment_id == "seg_r3_legal_scope"
            for seg in resolved_summary.visible_narrative_segments
        )

        profile_seg = segments_by_id["seg_case_classification_profile"]
        assert f"scale_stratum={liang_profile.scale_stratum}" in profile_seg.rendered_text
        assert (
            f"media_salience_tier={liang_profile.media_salience_tier}" in profile_seg.rendered_text
        )
        assert (
            f"legal_track_posture={liang_profile.legal_track_posture}" in profile_seg.rendered_text
        )
        assert (
            f"redacted_dimension_count={liang_profile.redacted_dimension_count}"
            in profile_seg.rendered_text
        )
        assert "{{metric:" not in profile_seg.rendered_text
        assert len(profile_seg.evidence_span_arks) >= 1


def test_yao_pan_ma_adjudicated_r3_bias_motive_established_in_law_true(
    full_catalog_db_and_cas: tuple[sessionmaker[Session], ContentAddressedStore, Settings],
) -> None:
    session_factory, cas, settings = full_catalog_db_and_cas
    with session_factory() as session:
        ma_ent = session.scalar(select(Entity).where(Entity.canonical_label.like("%Yao Pan Ma%")))
        assert ma_ent is not None

        plan = compile_understanding_plan(
            session,
            "What happened in the Yao Pan Ma East Harlem case?",
            cas=cas,
            settings=settings,
        )
        verified = verify_understanding_plan(session, plan, cas=cas, allow_synthetic=False)
        resolved = resolve_understanding_plan(
            session,
            verified,
            cas=cas,
            requested_depth=DisclosureDepth.CONTEXTUAL,
            allow_synthetic=False,
        )

        assert _anchor_entity_id_from_plan(verified) == ma_ent.id
        r3_seg = next(
            seg
            for seg in resolved.visible_narrative_segments
            if seg.segment_id == "seg_r3_legal_scope"
        )
        assert "Statutory bias motive established by verified adjudication" in r3_seg.rendered_text
        assert "bias_motive_established_in_law=True" in r3_seg.rendered_text
        assert "private_living_persons_redacted=True" in r3_seg.rendered_text


def test_hells_canyon_1887_sparse_s0_archival_trace_completeness_disclosure(
    full_catalog_db_and_cas: tuple[sessionmaker[Session], ContentAddressedStore, Settings],
) -> None:
    session_factory, cas, settings = full_catalog_db_and_cas
    with session_factory() as session:
        hc_ent = session.scalar(
            select(Entity).where(Entity.canonical_label.like("%Hells Canyon%"))
        )
        assert hc_ent is not None

        plan = compile_understanding_plan(
            session,
            "1887 Hells Canyon Chinese miners safe court records",
            cas=cas,
            settings=settings,
        )
        verified = verify_understanding_plan(session, plan, cas=cas, allow_synthetic=False)
        resolved = resolve_understanding_plan(
            session,
            verified,
            cas=cas,
            requested_depth=DisclosureDepth.CONTEXTUAL,
            allow_synthetic=False,
        )

        assert _anchor_entity_id_from_plan(verified) == hc_ent.id
        profile_seg = next(
            seg
            for seg in resolved.visible_narrative_segments
            if seg.segment_id == "seg_case_classification_profile"
        )
        assert "S0_ARCHIVAL_TRACE_ONLY" in profile_seg.rendered_text
        ratio_match = re.search(r"observed_dimension_ratio=([0-9]+\.[0-9]+)", profile_seg.rendered_text)
        assert ratio_match is not None
        assert float(ratio_match.group(1)) < 0.60
        assert "unobserved_dimension_count=" in profile_seg.rendered_text

        # Alias query "Chinese Massacre Cove" also anchors deterministically on Hells Canyon
        alias_plan = compile_understanding_plan(
            session,
            "Chinese Massacre Cove",
            cas=cas,
            settings=settings,
        )
        verify_understanding_plan(session, alias_plan, cas=cas, allow_synthetic=False)
        assert _anchor_entity_id_from_plan(alias_plan) == hc_ent.id


def test_perez_v_sharp_and_omb_2024_directive_15_live_harvested_entities(
    full_catalog_db_and_cas: tuple[sessionmaker[Session], ContentAddressedStore, Settings],
) -> None:
    session_factory, cas, settings = full_catalog_db_and_cas
    with session_factory() as session:
        perez_ent = session.scalar(
            select(Entity).where(Entity.canonical_label.like("%Perez v. Sharp%"))
        )
        omb_ent = session.scalar(
            select(Entity).where(Entity.canonical_label.like("%OMB 2024%Directive No. 15%"))
        )
        assert perez_ent is not None
        assert omb_ent is not None

        # 3. CAP live-harvested Perez v. Sharp (1948)
        perez_plan = compile_understanding_plan(
            session,
            "Perez v. Sharp California marriage equality",
            cas=cas,
            settings=settings,
        )
        verify_understanding_plan(session, perez_plan, cas=cas, allow_synthetic=False)
        perez_resolved = resolve_understanding_plan(
            session, perez_plan, cas=cas, requested_depth=DisclosureDepth.CONTEXTUAL, allow_synthetic=False
        )
        assert _anchor_entity_id_from_plan(perez_plan) == perez_ent.id
        assert any("Perez v. Sharp" in seg.rendered_text for seg in perez_resolved.visible_narrative_segments)

        # 4. Federal Register 2024-06469 (89 FR 22182) OMB Directive 15 MENA entity
        omb_plan = compile_understanding_plan(
            session,
            "2024 OMB Directive 15 MENA statistical category",
            cas=cas,
            settings=settings,
        )
        verify_understanding_plan(session, omb_plan, cas=cas, allow_synthetic=False)
        omb_resolved = resolve_understanding_plan(
            session, omb_plan, cas=cas, requested_depth=DisclosureDepth.CONTEXTUAL, allow_synthetic=False
        )
        assert omb_plan.primary_modality == QueryModality.CHRONOLOGICAL
        assert _anchor_entity_id_from_plan(omb_plan) == omb_ent.id
        assert any("MENA" in seg.rendered_text for seg in omb_resolved.visible_narrative_segments)


def test_multilingual_aliases_and_exact_entity_resolution(
    full_catalog_db_and_cas: tuple[sessionmaker[Session], ContentAddressedStore, Settings],
) -> None:
    session_factory, cas, settings = full_catalog_db_and_cas
    with session_factory() as session:
        michelle_ent = session.scalar(
            select(Entity).where(Entity.canonical_label.like("%Michelle Alyssa Go%"))
        )
        vicha_ent = session.scalar(
            select(Entity).where(Entity.canonical_label.like("%Vicha Ratanapakdee%"))
        )
        dotbusters_ent = session.scalar(
            select(Entity).where(Entity.canonical_label.like("%Dotbusters%"))
        )
        eo9066_ent = session.scalar(
            select(Entity).where(Entity.canonical_label == "Executive Order 9066")
        )
        rock_springs_ent = session.scalar(
            select(Entity).where(Entity.canonical_label.like("%Rock Springs Massacre%"))
        )
        assert michelle_ent is not None
        assert vicha_ent is not None
        assert dotbusters_ent is not None
        assert eo9066_ent is not None
        assert rock_springs_ent is not None

        # Multilingual CJK alias query: 高慧民 -> 2022 Michelle Alyssa Go
        go_plan = compile_understanding_plan(session, "高慧民", cas=cas, settings=settings)
        verify_understanding_plan(session, go_plan, cas=cas, allow_synthetic=False)
        go_resolved = resolve_understanding_plan(
            session, go_plan, cas=cas, requested_depth=DisclosureDepth.CONTEXTUAL, allow_synthetic=False
        )
        assert _anchor_entity_id_from_plan(go_plan) == michelle_ent.id
        assert any(
            seg.segment_id == "seg_r3_legal_scope" for seg in go_resolved.visible_narrative_segments
        )

        # Colloquial honorific query: Grandpa Vicha -> Vicha Ratanapakdee
        vicha_plan = compile_understanding_plan(
            session, "Grandpa Vicha", cas=cas, settings=settings
        )
        verify_understanding_plan(session, vicha_plan, cas=cas, allow_synthetic=False)
        vicha_resolved = resolve_understanding_plan(
            session,
            vicha_plan,
            cas=cas,
            requested_depth=DisclosureDepth.CONTEXTUAL,
            allow_synthetic=False,
        )
        assert _anchor_entity_id_from_plan(vicha_plan) == vicha_ent.id
        assert any(
            seg.segment_id == "seg_r3_legal_scope"
            for seg in vicha_resolved.visible_narrative_segments
        )

        # Exact/alias queries preserving backward compatibility
        dot_plan = compile_understanding_plan(session, "Dotbusters", cas=cas, settings=settings)
        verify_understanding_plan(session, dot_plan, cas=cas, allow_synthetic=False)
        assert _anchor_entity_id_from_plan(dot_plan) == dotbusters_ent.id

        eo_plan = compile_understanding_plan(
            session, "History of Executive Order 9066", cas=cas, settings=settings
        )
        verify_understanding_plan(session, eo_plan, cas=cas, allow_synthetic=False)
        assert _anchor_entity_id_from_plan(eo_plan) == eo9066_ent.id

        rs_plan = compile_understanding_plan(
            session, "Chronological timeline of Rock Springs", cas=cas, settings=settings
        )
        verify_understanding_plan(session, rs_plan, cas=cas, allow_synthetic=False)
        assert _anchor_entity_id_from_plan(rs_plan) == rock_springs_ent.id


def test_statistical_and_spatial_analytical_run_routing(
    full_catalog_db_and_cas: tuple[sessionmaker[Session], ContentAddressedStore, Settings],
) -> None:
    session_factory, cas, settings = full_catalog_db_and_cas
    with session_factory() as session:
        runs_by_method = {
            r.method_family: r for r in session.scalars(select(AnalyticalRun)).all()
        }
        assert "MANSKI_BOUNDS" in runs_by_method
        assert "CALLAWAY_SANTANNA_DID" in runs_by_method
        assert "EB_SHRINKAGE" in runs_by_method
        assert "PELT_BREAKS" in runs_by_method

        # 6a. Manski partial-identification bounds query -> binds to MANSKI_BOUNDS AnalyticalRun
        manski_plan = compile_understanding_plan(
            session,
            "Compare Manski partial identification bounds",
            cas=cas,
            settings=settings,
        )
        verify_understanding_plan(session, manski_plan, cas=cas, allow_synthetic=False)
        manski_resolved = resolve_understanding_plan(
            session,
            manski_plan,
            cas=cas,
            requested_depth=DisclosureDepth.SCHOLARLY,
            allow_synthetic=False,
        )
        assert manski_plan.primary_modality == QueryModality.STATISTICAL_CAUSAL
        manski_binding = next(
            b for b in manski_plan.data_bindings if b.source_kind == "analytical_run_table"
        )
        assert manski_binding.target_artifact_id == runs_by_method["MANSKI_BOUNDS"].id
        assert "analytical_run_estimates" in manski_resolved.resolved_data_slices

        # 6b. Callaway-Sant'Anna staggered DiD -> binds to CALLAWAY_SANTANNA_DID AnalyticalRun
        did_plan = compile_understanding_plan(
            session,
            "Callaway Sant'Anna staggered DiD",
            cas=cas,
            settings=settings,
        )
        verify_understanding_plan(session, did_plan, cas=cas, allow_synthetic=False)
        did_resolved = resolve_understanding_plan(
            session,
            did_plan,
            cas=cas,
            requested_depth=DisclosureDepth.SCHOLARLY,
            allow_synthetic=False,
        )
        assert did_plan.primary_modality == QueryModality.STATISTICAL_CAUSAL
        did_binding = next(
            b for b in did_plan.data_bindings if b.source_kind == "analytical_run_table"
        )
        assert did_binding.target_artifact_id == runs_by_method["CALLAWAY_SANTANNA_DID"].id
        assert "analytical_run_estimates" in did_resolved.resolved_data_slices

        # 6c. Empirical Bayes shrinkage -> binds to EB_SHRINKAGE AnalyticalRun
        eb_plan = compile_understanding_plan(
            session,
            "Empirical Bayes shrinkage for small-county rates",
            cas=cas,
            settings=settings,
        )
        verify_understanding_plan(session, eb_plan, cas=cas, allow_synthetic=False)
        eb_binding = next(
            b for b in eb_plan.data_bindings if b.source_kind == "analytical_run_table"
        )
        assert eb_binding.target_artifact_id == runs_by_method["EB_SHRINKAGE"].id

        # 6d. PELT structural break -> binds to PELT_BREAKS AnalyticalRun
        pelt_plan = compile_understanding_plan(
            session,
            "Inspect PELT measurement break attribution in 2021",
            cas=cas,
            settings=settings,
        )
        verify_understanding_plan(session, pelt_plan, cas=cas, allow_synthetic=False)
        pelt_binding = next(
            b for b in pelt_plan.data_bindings if b.source_kind == "analytical_run_table"
        )
        assert pelt_binding.target_artifact_id == runs_by_method["PELT_BREAKS"].id


def test_multi_run_disambiguation_across_ny_62_county_spatial_nypd_and_hrdag_mse(
    tmp_path: Path,
) -> None:
    """Verify deterministic disambiguation across NY 62-county EB, Moran's I/LISA SPATIAL,
    NYPD PELT, NYPD-vs-DCJS Manski, and HRDAG MSE AnalyticalRuns with explicit analysis_key specs.
    """
    cas = ContentAddressedStore(tmp_path / "cas")
    settings = Settings(
        env="development",
        database_url=f"sqlite:///{tmp_path / 'multi_runs.sqlite'}",
        cas_dir=tmp_path / "cas",
        llm_provider="none",
        allow_synthetic_records=False,
    )
    engine = build_engine(settings.database_url)
    Base.metadata.create_all(engine)
    init_fts5_if_sqlite(engine)
    session_factory = build_session_factory(engine)

    with session_factory() as session:
        load_foundational_public_domain_corpus(session, cas)
        base_ds = session.scalars(select(StatisticalDataset)).first()
        assert base_ds is not None

        def _register_run(
            *,
            analysis_key: str,
            slug: str,
            title: str,
            geo: str,
            method_family: str,
            question: str,
            estimates: dict[str, Any],
            uncertainty: dict[str, Any] | None = None,
        ) -> AnalyticalRun:
            pq_sha, pq_rel, pq_schema = cas.put_parquet_rows(
                [{"unit_id": "36047", "year": 2024, "rate": 4.2}]
            )
            ds_id = new_uuid7()
            ds = StatisticalDataset(
                id=ds_id,
                ark_id=mint_ark(ArkObjectKind.DATASET, ds_id),
                slug=slug,
                version="1.0.0",
                title=title,
                unit_of_analysis="county-year",
                universe_definition=title,
                denominator_methodology="Decennial Census population per 100,000",
                temporal_coverage_edtf="2019/2025",
                geographic_scope=geo,
                source_modality="ADMINISTRATIVE_POLICE",
                missingness_regime="MNAR",
                license_uri="https://creativecommons.org/publicdomain/zero/1.0/",
                parquet_sha256=pq_sha,
                parquet_cas_relpath=pq_rel,
                row_count=1,
                schema_json=pq_schema,
            )
            session.add(ds)
            session.flush()

            spec_ast = {
                "analysis_key": analysis_key,
                "estimand_label": title,
                "method_config": {"method": method_family.lower()},
            }
            run_id = new_uuid7()
            run = AnalyticalRun(
                id=run_id,
                ark_id=mint_ark(ArkObjectKind.ANALYTICAL_RUN, run_id),
                dataset_id=ds.id,
                research_question=question,
                method_family=method_family,
                epistemic_rung=AnalyticalEpistemicRung.RUNG_1_DESCRIPTIVE_OBSERVED.value,
                spec_ast_json=spec_ast,
                spec_sha256=canonical_sha256(spec_ast),
                code_version="0.1.0",
                random_seed=42,
                estimates_json=estimates,
                uncertainty_json=uncertainty or {"ci_95": [1.0, 5.0]},
                canonical_sha256=canonical_sha256({"id": run_id, "estimates": estimates}),
            )
            session.add(run)
            session.flush()
            return run

        run_ny_eb = _register_run(
            analysis_key="ny_62_county_clayton_kaldor_eb_shrinkage_2024",
            slug="ny_state_dcjs_hate_crimes_by_county_2010_2024",
            title="New York 62-County DCJS Clayton-Kaldor Empirical Bayes Shrinkage (2024)",
            geo="New York State (62 Counties)",
            method_family="EB_SHRINKAGE",
            question="Empirical Bayes shrinkage of 2024 hate crime rates across 62 New York counties",
            estimates={"global_reference_rate": 3.45},
        )
        run_ny_moran = _register_run(
            analysis_key="ny_62_county_morans_i_spatial_clustering_2024",
            slug="ny_state_dcjs_spatial_clustering_2024",
            title="New York 62-County Global Moran's I & LISA Spatial Clustering (2024)",
            geo="New York State (62 Counties)",
            method_family="SPATIAL_AUTOCORRELATION",
            question="Global Moran's I and LISA spatial clustering across 62 New York counties",
            estimates={"morans_i": 0.412, "expected_i": -0.0164},
        )
        run_nypd_pelt = _register_run(
            analysis_key="nyc_nypd_borough_pelt_breaks_2019_2025",
            slug="nyc_nypd_hate_crimes_borough_panel_2019_2026",
            title="NYC NYPD Borough PELT Structural Breaks (2019-2025)",
            geo="New York City (5 Boroughs)",
            method_family="PELT_BREAKS",
            question="PELT changepoint breaks in NYC NYPD borough hate crime reports 2019-2025",
            estimates={"detected_break_count": 2},
        )
        run_nypd_manski = _register_run(
            analysis_key="nyc_nypd_vs_ny_dcjs_manski_partial_id_2019_2024",
            slug="nyc_nypd_vs_ny_dcjs_reconciliation_2019_2024",
            title="NYC NYPD vs NY DCJS Manski Partial-Identification Bounds (2019-2024)",
            geo="New York City / New York State",
            method_family="MANSKI_BOUNDS",
            question="Manski partial identification bounds comparing NYC NYPD and NY DCJS counts",
            estimates={"lower_bound": 0.31, "upper_bound": 0.68},
            uncertainty={"manski_bounds": [0.31, 0.68]},
        )
        run_hrdag_mse = _register_run(
            analysis_key="catalog_multi_scale_hrdag_mse_completeness",
            slug="catalog_multi_scale_capture_matrix",
            title="Catalog Multi-Scale HRDAG MSE Capture-Recapture Dark Figure Completeness",
            geo="United States Multi-Scale Catalog",
            method_family="MSE_DARK_FIGURE",
            question="HRDAG multiple-systems estimation capture-recapture dark figure completeness",
            estimates={"total_prevalence_estimate": 148.5},
        )
        session.commit()

        # 1. NY 62-county Empirical Bayes shrinkage beats generic EB run
        p_eb = compile_understanding_plan(
            session,
            "New York 62 county Empirical Bayes shrinkage",
            cas=cas,
            settings=settings,
        )
        verify_understanding_plan(session, p_eb, cas=cas, allow_synthetic=False)
        assert p_eb.primary_modality == QueryModality.STATISTICAL_CAUSAL
        b_eb = next(b for b in p_eb.data_bindings if b.source_kind == "analytical_run_table")
        assert b_eb.target_artifact_id == run_ny_eb.id

        # 2. Moran's I / LISA spatial clustering routes to SPATIAL and binds Moran's I AnalyticalRun
        p_moran = compile_understanding_plan(
            session,
            "Moran's I LISA spatial clustering in 62 New York counties",
            cas=cas,
            settings=settings,
        )
        verify_understanding_plan(session, p_moran, cas=cas, allow_synthetic=False)
        r_moran = resolve_understanding_plan(
            session, p_moran, cas=cas, requested_depth=DisclosureDepth.CONTEXTUAL, allow_synthetic=False
        )
        assert p_moran.primary_modality == QueryModality.SPATIAL
        b_moran = next(b for b in p_moran.data_bindings if b.source_kind == "analytical_run_table")
        assert b_moran.target_artifact_id == run_ny_moran.id
        assert "spatial_analytical_run" in r_moran.resolved_data_slices

        # 3. NYPD borough PELT structural breaks beats national FBI/NCVS PELT run
        p_pelt = compile_understanding_plan(
            session,
            "NYC NYPD borough PELT structural break analysis",
            cas=cas,
            settings=settings,
        )
        verify_understanding_plan(session, p_pelt, cas=cas, allow_synthetic=False)
        b_pelt = next(b for b in p_pelt.data_bindings if b.source_kind == "analytical_run_table")
        assert b_pelt.target_artifact_id == run_nypd_pelt.id

        # 4. NYPD vs NY DCJS Manski partial identification beats national Manski run
        p_manski = compile_understanding_plan(
            session,
            "Compare NYC NYPD vs NY DCJS Manski partial identification bounds",
            cas=cas,
            settings=settings,
        )
        verify_understanding_plan(session, p_manski, cas=cas, allow_synthetic=False)
        b_manski = next(
            b for b in p_manski.data_bindings if b.source_kind == "analytical_run_table"
        )
        assert b_manski.target_artifact_id == run_nypd_manski.id

        # 5. HRDAG MSE capture-recapture dark figure routes to MSE run
        p_mse = compile_understanding_plan(
            session,
            "Estimate HRDAG MSE capture-recapture dark figure completeness",
            cas=cas,
            settings=settings,
        )
        verify_understanding_plan(session, p_mse, cas=cas, allow_synthetic=False)
        b_mse = next(b for b in p_mse.data_bindings if b.source_kind == "analytical_run_table")
        assert b_mse.target_artifact_id == run_hrdag_mse.id

        # 6. Zero-match fallback remains deterministic across repeated calls
        compiler = DeterministicUnderstandingCompiler(settings=settings)
        p_fallback_a = compiler.compile_plan(
            session,
            UnderstandingQuery(query_text="Tell me about the history"),
            cas=cas,
            persist_synthesis=False,
        )
        p_fallback_b = compiler.compile_plan(
            session,
            UnderstandingQuery(query_text="Tell me about the history"),
            cas=cas,
            persist_synthesis=False,
        )
        assert _anchor_entity_id_from_plan(p_fallback_a) == _anchor_entity_id_from_plan(
            p_fallback_b
        )
