"""Unit tests for Real-World Econometric & Spatial Synthesis Engine (`catalog_analyses.py`)."""

from __future__ import annotations

from collections import deque
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from sonderance.dynamics import (
    ANALYSIS_KEY_CATALOG_HRDAG_MSE,
    ANALYSIS_KEY_NY_BYM2_2024,
    ANALYSIS_KEY_NY_EB_2024,
    ANALYSIS_KEY_NY_MORAN_2024,
    ANALYSIS_KEY_NYC_MANSKI_2019_2024,
    ANALYSIS_KEY_NYC_PELT_2019_2025,
    CATALOG_ANALYSIS_KEYS,
    CATALOG_FORECAST_KEYS,
    FORECAST_KEY_NY_DCJS_ABSTENTION,
    FORECAST_KEY_NYC_NYPD_ABSTENTION,
    NY_62_COUNTY_CONTIGUITY_ADJACENCY,
    NYC_FIVE_BOROUGH_FIPS,
    CatalogAnalysisMaterializationReport,
    CatalogForecastMaterializationReport,
    build_spatial_weights,
    materialize_catalog_analytical_runs,
    materialize_catalog_forecasts,
    score_realized_forecast,
)
from sonderance.dynamics.specs import (
    MissingnessRegime,
    SourceModality,
    register_statistical_dataset,
)
from sonderance.ingestion.adapters.curated_corpus import load_foundational_public_domain_corpus
from sonderance.ingestion.batch_manifests import execute_batch_manifest, list_bundled_manifests
from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.case_taxonomy import (
    CaptureChannel,
    CaseFeatureVector,
    FieldObservabilityStatus,
    HarmAndMechanismCategory,
    InstitutionalActorCategory,
    LegalTrackPosture,
    MediaSalienceTier,
    MissingnessAndRedactionRegime,
    ScaleAndScopeStratum,
    SettingDomain,
    upsert_case_classification_profile,
)
from sonderance.kernel.db import Base, build_engine, build_session_factory, init_fts5_if_sqlite
from sonderance.kernel.epistemic import AnalyticalEpistemicRung
from sonderance.kernel.ids import ArkObjectKind, canonical_sha256, mint_ark, new_uuid7
from sonderance.kernel.lineage import propagate_stale_dependency
from sonderance.kernel.models import (
    AnalyticalRun,
    Entity,
    ForecastRegistration,
    LineageEdge,
    LineageNode,
    StatisticalDataset,
)

MANIFEST_DATA_DIR = (
    Path(__file__).resolve().parents[2]
    / "src"
    / "sonderance"
    / "ingestion"
    / "manifests"
    / "data"
)


@pytest.fixture()
def db_and_cas(tmp_path: Path) -> tuple[sessionmaker[Session], ContentAddressedStore]:
    engine = build_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    init_fts5_if_sqlite(engine)
    factory = build_session_factory(engine)
    cas = ContentAddressedStore(tmp_path / "cas")
    return factory, cas


# ===========================================================================
# 1. NY 62-County Queen-Contiguity Topology Verification
# ===========================================================================


def test_ny_62_county_contiguity_adjacency_invariants() -> None:
    adj = NY_62_COUNTY_CONTIGUITY_ADJACENCY
    assert len(adj) == 62

    # Verify exact match against live-harvested NY State DCJS 62-county parquet
    dcjs_table = pq.read_table(
        MANIFEST_DATA_DIR / "ny_state_dcjs_hate_crimes_by_county_2010_2024.parquet"
    )
    dcjs_fips = {str(v).zfill(5) for v in dcjs_table.column("county_fips").to_pylist()}
    assert len(dcjs_fips) == 62
    assert set(adj.keys()) == dcjs_fips

    # Verify exact match against 2020 Census NY counties
    census_table = pq.read_table(
        MANIFEST_DATA_DIR / "us_county_decennial_denominators_2010_2020.parquet"
    )
    census_ny_fips = {
        str(row["county_fips"]).zfill(5)
        for row in census_table.to_pylist()
        if str(row["state_fips"]).zfill(2) == "36" and int(row["census_year"]) == 2020
    }
    assert census_ny_fips == set(adj.keys())

    # Symmetry, zero self-loops, non-empty neighbors, sorted unique tuples
    for county, neighbors in adj.items():
        assert len(neighbors) >= 1, f"Isolated island county detected: {county}"
        assert county not in neighbors, f"Self-loop detected on county {county}"
        assert tuple(sorted(set(neighbors))) == neighbors, f"Unsorted/duplicate neighbors on {county}"
        for nbr in neighbors:
            assert nbr in adj, f"Unknown neighbor FIPS {nbr} referenced by {county}"
            assert county in adj[nbr], f"Asymmetric adjacency edge: {county} -> {nbr}"

    # Single connected component across all 62 counties (zero islands / disconnected NYC/LI)
    start = "36001"
    visited: set[str] = {start}
    queue: deque[str] = deque([start])
    while queue:
        curr = queue.popleft()
        for nbr in adj[curr]:
            if nbr not in visited:
                visited.add(nbr)
                queue.append(nbr)
    assert visited == set(adj.keys())

    # Explicit NYC / Long Island bridge & ferry connectivity checks
    assert "36047" in adj["36085"] and "36085" in adj["36047"]  # Staten Island <-> Brooklyn
    assert "36061" in adj["36085"] and "36085" in adj["36061"]  # Staten Island <-> Manhattan
    assert "36059" in adj["36103"] and "36103" in adj["36059"]  # Suffolk <-> Nassau
    assert "36081" in adj["36059"] and "36059" in adj["36081"]  # Nassau <-> Queens
    for nyc_nbr in ("36047", "36005", "36061"):
        assert nyc_nbr in adj["36081"] and "36081" in adj[nyc_nbr]

    # SpatialWeightsResult builds cleanly with zero islands and S0 == 62.0
    weights = build_spatial_weights(
        unit_ids=sorted(adj.keys()),
        neighbors_map=adj,
        symmetrize_contiguity=True,
        row_standardize=True,
    )
    assert weights.island_units == ()
    assert weights.s0 == pytest.approx(62.0, rel=1e-12)


# ===========================================================================
# 2. Graceful Degradation on Empty / Minimal Databases
# ===========================================================================


def test_materialize_catalog_analytical_runs_gracefully_skips_on_empty_db(
    db_and_cas: tuple[sessionmaker[Session], ContentAddressedStore],
) -> None:
    session_factory, cas = db_and_cas
    with session_factory() as session:
        report = materialize_catalog_analytical_runs(session, cas)
        assert isinstance(report, CatalogAnalysisMaterializationReport)
        assert report.runs_by_key == {}
        assert report.created_keys == ()
        assert report.reused_keys == ()
        assert report.skipped_missing_datasets == CATALOG_ANALYSIS_KEYS
        assert report.forecasts_by_key == {}
        assert report.created_forecast_keys == ()
        assert report.reused_forecast_keys == ()
        assert report.skipped_forecast_keys == CATALOG_FORECAST_KEYS
        assert session.scalar(select(func.count()).select_from(AnalyticalRun)) == 0
        assert session.scalar(select(func.count()).select_from(ForecastRegistration)) == 0

        fc_report = materialize_catalog_forecasts(session, cas)
        assert isinstance(fc_report, CatalogForecastMaterializationReport)
        assert fc_report.forecasts_by_key == {}
        assert fc_report.created_keys == ()
        assert fc_report.reused_keys == ()
        assert fc_report.skipped_missing_datasets == CATALOG_FORECAST_KEYS


def test_materialize_ny_eb_and_moran_fallback_without_census_county_dataset(
    db_and_cas: tuple[sessionmaker[Session], ContentAddressedStore],
) -> None:
    """When only NY State DCJS is present, Analyses 1 & 2 and the NY DCJS Gate 1 forecast
    abstention run while NYC NYPD analyses/forecast and MSE skip gracefully without crashing."""
    session_factory, cas = db_and_cas
    dcjs_rows = pq.read_table(
        MANIFEST_DATA_DIR / "ny_state_dcjs_hate_crimes_by_county_2010_2024.parquet"
    ).to_pylist()

    with session_factory() as session:
        register_statistical_dataset(
            session,
            cas,
            slug="ny_state_dcjs_hate_crimes_by_county_2010_2024",
            version="1.0.0",
            title="NY State DCJS Hate Crimes by County (2010-2024)",
            unit_of_analysis="county_year_crime_type",
            universe_definition="NY DCJS 62-county administrative hate-crime reports.",
            denominator_methodology="2010-2020 interpolated & 2020 Decennial Census anchors.",
            temporal_coverage_edtf="2010/2024",
            geographic_scope="US-NY-62-COUNTIES",
            source_modality=SourceModality.ADMINISTRATIVE_POLICE,
            missingness_regime=MissingnessRegime.MNAR,
            license_uri="http://rightsstatements.org/vocab/NoC-US/1.0/",
            rows=dcjs_rows,
            population_cols=("county_total_population",),
            count_cols=("total_incidents",),
            boundary_harmonized=True,
            denominator_harmonized=True,
        )
        session.commit()

        report = materialize_catalog_analytical_runs(session, cas)
        session.commit()

        assert report.created_keys == (
            ANALYSIS_KEY_NY_EB_2024,
            ANALYSIS_KEY_NY_MORAN_2024,
            ANALYSIS_KEY_NY_BYM2_2024,
        )
        assert report.reused_keys == ()
        assert report.skipped_missing_datasets == tuple(
            k
            for k in CATALOG_ANALYSIS_KEYS
            if k
            not in {
                ANALYSIS_KEY_NY_EB_2024,
                ANALYSIS_KEY_NY_MORAN_2024,
                ANALYSIS_KEY_NY_BYM2_2024,
            }
        )
        assert report.created_forecast_keys == (FORECAST_KEY_NY_DCJS_ABSTENTION,)
        assert report.reused_forecast_keys == ()
        assert report.skipped_forecast_keys == (FORECAST_KEY_NYC_NYPD_ABSTENTION,)
        dcjs_fc = report.forecasts_by_key[FORECAST_KEY_NY_DCJS_ABSTENTION]
        assert dcjs_fc.eligibility_gate_passed is False
        assert dcjs_fc.failed_gate_code == "GATE_1_UNIDENTIFIED_REPORTING_DYNAMICS"
        eb_run = report.runs_by_key[ANALYSIS_KEY_NY_EB_2024]
        assert eb_run.estimates_json["county_count"] == 62
        assert (
            eb_run.diagnostics_json["population_denominator_source"]
            == "ny_state_dcjs_hate_crimes_by_county_2010_2024_latest_anchor"
        )


# ===========================================================================
# 3. Full Foundational Corpus + Bundled Manifests End-to-End Materialization
# ===========================================================================


def test_materialize_catalog_analytical_runs_end_to_end_idempotency_and_lineage(
    db_and_cas: tuple[sessionmaker[Session], ContentAddressedStore],
) -> None:
    session_factory, cas = db_and_cas

    with session_factory() as session:
        # Load foundational corpus + all bundled YAML manifests (with Parquet sidecars)
        load_foundational_public_domain_corpus(session, cas)
        for manifest_path in list_bundled_manifests():
            execute_batch_manifest(session, cas, manifest_path)
        session.commit()

        runs_before = int(session.scalar(select(func.count()).select_from(AnalyticalRun)) or 0)
        forecasts_before = int(
            session.scalar(select(func.count()).select_from(ForecastRegistration)) or 0
        )

        # Pass 1: Materialize all 10 real-world catalog AnalyticalRuns + 2 Gate 1 ForecastRegistrations
        report_first = materialize_catalog_analytical_runs(session, cas)
        session.commit()

        assert len(report_first.created_keys) == len(CATALOG_ANALYSIS_KEYS)
        assert report_first.created_keys == CATALOG_ANALYSIS_KEYS
        assert report_first.reused_keys == ()
        assert report_first.skipped_missing_datasets == ()
        assert report_first.created_forecast_keys == CATALOG_FORECAST_KEYS
        assert report_first.reused_forecast_keys == ()
        assert report_first.skipped_forecast_keys == ()

        runs_after_first = int(
            session.scalar(select(func.count()).select_from(AnalyticalRun)) or 0
        )
        forecasts_after_first = int(
            session.scalar(select(func.count()).select_from(ForecastRegistration)) or 0
        )
        assert runs_after_first == runs_before + len(CATALOG_ANALYSIS_KEYS)
        assert forecasts_after_first == forecasts_before + 2

        # Pass 2: Verify 100% deterministic idempotency (zero duplicate rows)
        report_second = materialize_catalog_analytical_runs(session, cas)
        session.commit()

        assert report_second.created_keys == ()
        assert report_second.reused_keys == CATALOG_ANALYSIS_KEYS
        assert report_second.skipped_missing_datasets == ()
        assert report_second.created_forecast_keys == ()
        assert report_second.reused_forecast_keys == CATALOG_FORECAST_KEYS
        assert report_second.skipped_forecast_keys == ()

        runs_after_second = int(
            session.scalar(select(func.count()).select_from(AnalyticalRun)) or 0
        )
        forecasts_after_second = int(
            session.scalar(select(func.count()).select_from(ForecastRegistration)) or 0
        )
        assert runs_after_second == runs_after_first
        assert forecasts_after_second == forecasts_after_first

        for key in CATALOG_ANALYSIS_KEYS:
            r1 = report_first.runs_by_key[key]
            r2 = report_second.runs_by_key[key]
            assert r1.id == r2.id
            assert r1.ark_id == r2.ark_id
            assert r1.spec_sha256 == r2.spec_sha256
            assert r1.canonical_sha256 == r2.canonical_sha256
            assert r1.spec_ast_json["analysis_key"] == key

        for fc_key in CATALOG_FORECAST_KEYS:
            f1 = report_first.forecasts_by_key[fc_key]
            f2 = report_second.forecasts_by_key[fc_key]
            assert f1.id == f2.id
            assert f1.ark_id == f2.ark_id
            assert f1.preregistration_sha256 == f2.preregistration_sha256
            assert f1.model_spec_json["forecast_key"] == fc_key

        # --- Analysis 1: NY 62-County Clayton-Kaldor EB Shrinkage (2024) ---
        eb_run = report_first.runs_by_key[ANALYSIS_KEY_NY_EB_2024]
        assert eb_run.epistemic_rung == AnalyticalEpistemicRung.RUNG_1_DESCRIPTIVE_OBSERVED.value
        assert eb_run.method_family == "EB_SHRINKAGE"
        assert eb_run.spec_ast_json["estimator_name"] == "clayton_kaldor_eb_shrinkage"

        eb_est = eb_run.estimates_json
        assert eb_est["county_count"] == 62
        assert len(eb_est["units"]) == 62
        assert eb_est["total_incidents_2024"] == 966
        assert eb_est["zero_incident_county_count_2024"] == 12
        assert eb_est["alpha_hat"] > 0.0
        assert eb_est["beta_hat"] > 0.0
        assert eb_est["prior_mean_rate_per_100k"] > 0.0
        assert len(eb_est["top_10_highest_shrinkage_counties"]) == 10
        # Hamilton County (36041, smallest population in NY) undergoes the strongest shrinkage
        assert eb_est["top_10_highest_shrinkage_counties"][0]["county_fips"] == "36041"
        assert eb_run.diagnostics_json["shrunk_rate_variance"] < (
            eb_run.diagnostics_json["crude_rate_variance"]
        )
        assert (
            eb_run.diagnostics_json["population_denominator_source"]
            == "us_county_decennial_denominators_2010_2020"
        )
        for unit in eb_est["units"]:
            assert 0.0 <= unit["ci_lower"] <= unit["shrunk_rate"] <= unit["ci_upper"]
            assert unit["population"] > 0

        # --- Analysis 2: NY 62-County Global Moran's I & LISA (2024) ---
        moran_run = report_first.runs_by_key[ANALYSIS_KEY_NY_MORAN_2024]
        assert (
            moran_run.epistemic_rung == AnalyticalEpistemicRung.RUNG_2_CONDITIONAL_ASSOCIATION.value
        )
        assert moran_run.method_family == "SPATIAL_MORAN"
        assert moran_run.random_seed == 20261208
        assert moran_run.spec_ast_json["estimator_name"] == "morans_i_and_lisa_county_diagnostics"

        m_est = moran_run.estimates_json
        assert m_est["county_count"] == 62
        assert len(m_est["lisa_units"]) == 62
        assert set(m_est["cluster_counts"].keys()) == {
            "HIGH_HIGH",
            "LOW_LOW",
            "HIGH_LOW",
            "LOW_HIGH",
            "NOT_SIGNIFICANT",
        }
        assert sum(m_est["cluster_counts"].values()) == 62
        assert m_est["morans_i"] > 0.0
        assert 0.0 < m_est["p_value_permutation"] <= 1.0
        assert moran_run.diagnostics_json["geographic_unit_label"] == "new_york_62_counties"
        assert moran_run.diagnostics_json["island_count"] == 0
        assert moran_run.diagnostics_json["island_units"] == []
        assert moran_run.diagnostics_json["permutations"] == 999
        assert "Robinson 1950" in moran_run.diagnostics_json["anti_stigma_ecological_disclaimer"]

        # --- Analysis 3: NYC NYPD Five-Borough PELT Breaks (2019-2025) ---
        pelt_run = report_first.runs_by_key[ANALYSIS_KEY_NYC_PELT_2019_2025]
        assert pelt_run.epistemic_rung == AnalyticalEpistemicRung.RUNG_1_DESCRIPTIVE_OBSERVED.value
        assert pelt_run.method_family == "PELT_BREAKS"
        assert pelt_run.spec_ast_json["estimator_name"] == "exact_poisson_pelt_breaks"

        assert pelt_run.diagnostics_json["excluded_right_truncated_years"] == [2026]
        assert pelt_run.diagnostics_json["excluded_right_truncated_incident_count"] == 480
        assert pelt_run.estimates_json["complete_years"] == [
            2019,
            2020,
            2021,
            2022,
            2023,
            2024,
            2025,
        ]
        assert pelt_run.estimates_json["total_complete_year_incidents_2019_2025"] == 3737
        assert set(pelt_run.estimates_json["borough_panels"].keys()) == set(NYC_FIVE_BOROUGH_FIPS)
        assert len(pelt_run.estimates_json["attributed_breaks"]) >= 1

        # --- Analysis 4: NYC NYPD vs. NY State DCJS Manski Bounds (2019-2024) ---
        manski_run = report_first.runs_by_key[ANALYSIS_KEY_NYC_MANSKI_2019_2024]
        assert (
            manski_run.epistemic_rung == AnalyticalEpistemicRung.RUNG_1_DESCRIPTIVE_OBSERVED.value
        )
        assert manski_run.method_family == "MANSKI_BOUNDS"
        assert manski_run.spec_ast_json["estimator_name"] == "manski_nonparametric_bounds"
        assert manski_run.uncertainty_json["forbid_central_point_line"] is True
        assert manski_run.estimates_json["forbid_central_point_line"] is True
        assert manski_run.uncertainty_json["bjs_ncvs_non_reporting_rate_range"] == [0.5, 0.65]

        mk_est = manski_run.estimates_json
        assert mk_est["overlapping_years"] == [2019, 2020, 2021, 2022, 2023, 2024]
        assert len(mk_est["bounds"]) == 6
        assert mk_est["cumulative_nypd_incidents_2019_2024"] == 3168
        assert mk_est["cumulative_dcjs_incidents_2019_2024"] == 3086
        assert manski_run.diagnostics_json["exact_2019_parity_verified"] is True
        assert mk_est["lower_bound"] < mk_est["upper_bound"]
        for yr_row in mk_est["bounds"]:
            assert (
                yr_row["lower_bound"]
                < yr_row["upper_bound_nonreporting_50pct"]
                < yr_row["upper_bound_nonreporting_65pct"]
            )

        # --- Analysis 5: Catalog-Wide HRDAG K=3 MSE Completeness ---
        mse_run = report_first.runs_by_key[ANALYSIS_KEY_CATALOG_HRDAG_MSE]
        assert mse_run.epistemic_rung == AnalyticalEpistemicRung.RUNG_1_DESCRIPTIVE_OBSERVED.value
        assert mse_run.method_family == "MSE_CAPTURE_RECAPTURE"
        assert mse_run.spec_ast_json["estimator_name"] == "hrdag_capture_recapture_mse_k3"

        mse_est = mse_run.estimates_json
        assert mse_est["identifiable"] is True
        assert mse_est["total_catalog_profiles"] >= 89
        assert mse_est["n_observed"] > 0
        assert mse_est["total_prevalence_estimate"] > mse_est["n_observed"]
        assert mse_est["dark_figure_estimate"] > 0.0
        assert mse_run.uncertainty_json["ci_lower"] >= mse_est["n_observed"]
        assert mse_run.uncertainty_json["ci_upper"] >= mse_est["total_prevalence_estimate"]

        # --- Universal Lineage DAG Verification ---
        dcjs_ds = session.scalar(
            select(StatisticalDataset).where(
                StatisticalDataset.slug == "ny_state_dcjs_hate_crimes_by_county_2010_2024"
            )
        )
        nypd_ds = session.scalar(
            select(StatisticalDataset).where(
                StatisticalDataset.slug == "nyc_nypd_hate_crimes_borough_panel_2019_2026"
            )
        )
        census_ds = session.scalar(
            select(StatisticalDataset).where(
                StatisticalDataset.slug == "us_county_decennial_denominators_2010_2020"
            )
        )
        assert dcjs_ds is not None and nypd_ds is not None and census_ds is not None

        def _upstream_object_ids_by_kind(run_obj: AnalyticalRun) -> dict[str, set[object]]:
            run_node = session.scalar(
                select(LineageNode).where(
                    LineageNode.node_kind == "ANALYTICAL_RUN",
                    LineageNode.object_id == run_obj.id,
                )
            )
            assert run_node is not None
            assert run_node.content_sha256 == run_obj.canonical_sha256
            edges = session.scalars(
                select(LineageEdge).where(LineageEdge.downstream_node_id == run_node.id)
            ).all()
            assert len(edges) >= 1
            by_kind: dict[str, set[object]] = {}
            for edge in edges:
                up_node = session.get(LineageNode, edge.upstream_node_id)
                assert up_node is not None
                by_kind.setdefault(up_node.node_kind, set()).add(up_node.object_id)
            return by_kind

        eb_up = _upstream_object_ids_by_kind(eb_run)
        assert dcjs_ds.id in eb_up["DATASET"]
        assert census_ds.id in eb_up["DATASET"]

        moran_up = _upstream_object_ids_by_kind(moran_run)
        assert dcjs_ds.id in moran_up["DATASET"]
        assert eb_run.id in moran_up["ANALYTICAL_RUN"]

        pelt_up = _upstream_object_ids_by_kind(pelt_run)
        assert nypd_ds.id in pelt_up["DATASET"]

        manski_up = _upstream_object_ids_by_kind(manski_run)
        assert {nypd_ds.id, dcjs_ds.id}.issubset(manski_up["DATASET"])

        mse_up = _upstream_object_ids_by_kind(mse_run)
        assert mse_run.dataset_id in mse_up["DATASET"]
        assert len(mse_up["CASE_PROFILE"]) >= 89

        # --- Real-World Gate 1 Forecast Abstentions & Manski Fallback Bounds ---
        nypd_fc = report_first.forecasts_by_key[FORECAST_KEY_NYC_NYPD_ABSTENTION]
        dcjs_fc = report_first.forecasts_by_key[FORECAST_KEY_NY_DCJS_ABSTENTION]

        def _assert_gate1_manski_abstention(
            fc: ForecastRegistration,
            *,
            expected_ds: StatisticalDataset,
            expected_key: str,
            expected_periods: list[int],
            expected_total_obs: int,
        ) -> None:
            assert fc.dataset_id == expected_ds.id
            assert fc.eligibility_gate_passed is False
            assert fc.failed_gate_code == "GATE_1_UNIDENTIFIED_REPORTING_DYNAMICS"
            assert fc.horizon_periods == 3
            assert fc.training_period == f"{expected_periods[0]}/{expected_periods[-1]}"
            assert fc.forecast_intervals_json == []
            assert fc.model_spec_json["forecast_key"] == expected_key
            assert fc.model_spec_json["forbid_central_point_line"] is True
            assert fc.abstention_rationale is not None
            assert len(fc.invalidation_conditions_json) >= 3

            # Exact canonical pre-registration SHA-256 verification (matches forecasting.py)
            expected_prereg_sha = canonical_sha256(
                {
                    "forecast_id": str(fc.id),
                    "dataset_id": str(expected_ds.id),
                    "dataset_parquet_sha256": expected_ds.parquet_sha256,
                    "target_quantity": fc.target_quantity,
                    "geographic_scope": fc.geographic_scope,
                    "training_period": fc.training_period,
                    "horizon_periods": fc.horizon_periods,
                    "eligibility_gate_passed": fc.eligibility_gate_passed,
                    "failed_gate_code": fc.failed_gate_code,
                    "model_spec": fc.model_spec_json,
                    "forecast_intervals": fc.forecast_intervals_json,
                    "manski_bounds_fallback": fc.manski_bounds_fallback_json,
                }
            )
            assert fc.preregistration_sha256 == expected_prereg_sha

            rows = fc.manski_bounds_fallback_json
            assert len(rows) == len(expected_periods) * 3
            by_period: dict[int, dict[float, dict[str, Any]]] = {}
            for row in rows:
                period = int(row["period"])
                gamma = float(row["gamma"])
                obs = float(row["observed_count"])
                lo = float(row["lower_bound"])
                hi = float(row["upper_bound"])
                assert row["forbid_central_point_line"] is True
                assert lo == pytest.approx(round(obs, 2), abs=1e-9)
                assert hi == pytest.approx(round(obs / (1.0 - gamma), 2), abs=1e-9)
                assert lo < hi
                assert float(row["bound_lower"]) == lo
                assert float(row["bound_upper"]) == hi
                assert float(row["gamma_lower"]) == gamma
                by_period.setdefault(period, {})[gamma] = row

            assert sorted(by_period.keys()) == expected_periods
            total_obs = 0
            for yr in expected_periods:
                gamma_map = by_period[yr]
                assert sorted(gamma_map.keys()) == [0.35, 0.50, 0.65]
                u35 = float(gamma_map[0.35]["upper_bound"])
                u50 = float(gamma_map[0.50]["upper_bound"])
                u65 = float(gamma_map[0.65]["upper_bound"])
                assert u35 < u50 < u65
                total_obs += int(gamma_map[0.50]["observed_count"])
            assert total_obs == expected_total_obs

        _assert_gate1_manski_abstention(
            nypd_fc,
            expected_ds=nypd_ds,
            expected_key=FORECAST_KEY_NYC_NYPD_ABSTENTION,
            expected_periods=[2019, 2020, 2021, 2022, 2023, 2024, 2025],
            expected_total_obs=3737,
        )
        # Zero right-truncated 2026 periods may enter NYC NYPD Manski fallback bounds
        assert all(int(r["period"]) != 2026 for r in nypd_fc.manski_bounds_fallback_json)
        assert nypd_fc.model_spec_json["excluded_right_truncated_years"] == [2026]
        assert nypd_fc.model_spec_json["excluded_right_truncated_incident_count"] == 480
        assert nypd_fc.abstention_rationale is not None
        assert "2026" in nypd_fc.abstention_rationale
        assert "HCTF" in nypd_fc.abstention_rationale
        assert "p_it" in nypd_fc.abstention_rationale

        _assert_gate1_manski_abstention(
            dcjs_fc,
            expected_ds=dcjs_ds,
            expected_key=FORECAST_KEY_NY_DCJS_ABSTENTION,
            expected_periods=list(range(2010, 2025)),
            expected_total_obs=9934,
        )

        # Cryptographic preregistration integrity verified by score_realized_forecast
        scored_nypd = score_realized_forecast(
            session,
            forecast_id=nypd_fc.id,
            realized_values=[550.0, 560.0, 570.0],
        )
        assert scored_nypd.realized_evaluation_json == {
            "status": "ABSTAINED_NO_POINT_FORECAST_SCORED",
            "failed_gate_code": "GATE_1_UNIDENTIFIED_REPORTING_DYNAMICS",
        }

        # Verify Universal Lineage DAG edges (DATASET -> FORECAST)
        for fc_obj, expected_ds in ((nypd_fc, nypd_ds), (dcjs_fc, dcjs_ds)):
            fc_node = session.scalar(
                select(LineageNode).where(
                    LineageNode.node_kind == "FORECAST",
                    LineageNode.object_id == fc_obj.id,
                )
            )
            assert fc_node is not None
            assert fc_node.content_sha256 == fc_obj.preregistration_sha256
            fc_edges = session.scalars(
                select(LineageEdge).where(LineageEdge.downstream_node_id == fc_node.id)
            ).all()
            assert len(fc_edges) >= 1
            up_ids = {
                session.get(LineageNode, edge.upstream_node_id).object_id  # type: ignore[union-attr]
                for edge in fc_edges
            }
            assert expected_ds.id in up_ids

        # Verify lineage staleness propagation from NY DCJS dataset to downstream runs & forecast
        dcjs_node = session.scalar(
            select(LineageNode).where(
                LineageNode.node_kind == "DATASET",
                LineageNode.object_id == dcjs_ds.id,
            )
        )
        assert dcjs_node is not None
        affected = propagate_stale_dependency(
            session,
            trigger_node_id=dcjs_node.id,
            reason_code="TEST_UPSTREAM_REVISION",
            reason_detail="Synthetic test verifying downstream catalog run & forecast staleness propagation.",
        )
        assert {eb_run.id, moran_run.id, manski_run.id, dcjs_fc.id}.issubset(set(affected))
        assert eb_run.freshness_status == "STALE_DEPENDENCY"
        assert moran_run.freshness_status == "STALE_DEPENDENCY"
        assert manski_run.freshness_status == "STALE_DEPENDENCY"
        assert dcjs_fc.freshness_status == "STALE_DEPENDENCY"
        assert pelt_run.freshness_status == "FRESH"
        assert nypd_fc.freshness_status == "FRESH"

        dcjs_fc_node = session.scalar(
            select(LineageNode).where(
                LineageNode.node_kind == "FORECAST",
                LineageNode.object_id == dcjs_fc.id,
            )
        )
        assert dcjs_fc_node is not None
        assert dcjs_fc_node.freshness_status == "STALE_DEPENDENCY"

        # Verify lineage staleness propagation from NYC NYPD dataset to NYPD forecast registration
        nypd_node = session.scalar(
            select(LineageNode).where(
                LineageNode.node_kind == "DATASET",
                LineageNode.object_id == nypd_ds.id,
            )
        )
        assert nypd_node is not None
        affected_nypd = propagate_stale_dependency(
            session,
            trigger_node_id=nypd_node.id,
            reason_code="TEST_NYPD_REVISION",
            reason_detail="Synthetic test verifying NYC NYPD forecast staleness propagation.",
        )
        assert {pelt_run.id, nypd_fc.id}.issubset(set(affected_nypd))
        assert nypd_fc.freshness_status == "STALE_DEPENDENCY"
        nypd_fc_node = session.scalar(
            select(LineageNode).where(
                LineageNode.node_kind == "FORECAST",
                LineageNode.object_id == nypd_fc.id,
            )
        )
        assert nypd_fc_node is not None
        assert nypd_fc_node.freshness_status == "STALE_DEPENDENCY"


# ===========================================================================
# 4. Graceful Handling of Unidentifiable MSE Contingency Sparsity
# ===========================================================================


def test_hrdag_mse_handles_unidentifiable_sparsity_gracefully(
    db_and_cas: tuple[sessionmaker[Session], ContentAddressedStore],
) -> None:
    """When >=10 profiles exist but pairwise list overlap is zero (Fienberg & Rinaldo 2012
    boundary sparsity), materialize_catalog_analytical_runs records an abstained diagnostic
    AnalyticalRun instead of raising MSEUnidentifiableSparsityError."""
    session_factory, cas = db_and_cas

    with session_factory() as session:
        register_statistical_dataset(
            session,
            cas,
            slug="us_state_decennial_census_denominators_2010_2020",
            version="1.0.0",
            title="Minimal Census Anchor",
            unit_of_analysis="state_year",
            universe_definition="Minimal test anchor dataset.",
            denominator_methodology="Decennial Census population counts.",
            temporal_coverage_edtf="2020",
            geographic_scope="US-NY",
            source_modality=SourceModality.CENSUS_HARMONIZED_PANEL,
            missingness_regime=MissingnessRegime.MCAR,
            license_uri="http://rightsstatements.org/vocab/NoC-US/1.0/",
            rows=[{"state_fips": "36", "census_year": 2020, "total_population": 20201249}],
            population_cols=("total_population",),
            boundary_harmonized=True,
            denominator_harmonized=True,
        )

        # Create 12 active non-tombstoned profiles split into mutually disjoint single-list captures
        disjoint_channels = (
            CaptureChannel.JUDICIAL_OR_COURT_RECORD,
            CaptureChannel.CONTEMPORANEOUS_PERIODICAL_PRESS,
            CaptureChannel.GOVERNMENT_COMMISSION_OR_STATUTE,
        )
        for idx in range(12):
            eid = new_uuid7()
            ent = Entity(
                id=eid,
                ark_id=mint_ark(ArkObjectKind.ENTITY, eid),
                entity_type="EVENT",
                canonical_label=f"Disjoint Sparse Archival Case {idx + 1}",
                description="Test case with single-channel capture only.",
            )
            session.add(ent)
            session.flush()
            upsert_case_classification_profile(
                session,
                event_entity_id=ent.id,
                feature_vector=CaseFeatureVector(
                    scale_stratum=ScaleAndScopeStratum.INDIVIDUAL_OR_HOUSEHOLD_INCIDENT,
                    harm_mechanisms=(
                        HarmAndMechanismCategory.NON_LETHAL_BODILY_ASSAULT_OR_BATTERY,
                    ),
                    primary_setting_domain=SettingDomain.STREET_OR_PUBLIC_SPACE,
                    actor_categories=(InstitutionalActorCategory.ACTOR_UNIDENTIFIED_IN_RECORD,),
                    legal_track_posture=LegalTrackPosture.NO_FORMAL_LEGAL_PROCEEDING_RECORDED,
                    media_salience_tier=MediaSalienceTier.S0_ARCHIVAL_TRACE_ONLY,
                    missingness_regime=MissingnessAndRedactionRegime.SPARSE_SURVIVING_ARCHIVAL_TRACE,
                    capture_channels=(disjoint_channels[idx % 3],),
                    field_observability={
                        "temporal_anchor": FieldObservabilityStatus.OBSERVED_VERIFIED,
                        "spatial_anchor": FieldObservabilityStatus.OBSERVED_VERIFIED,
                    },
                    scope_and_completeness_note="Disjoint capture test fixture for MSE sparsity guard.",
                ),
            )
        session.commit()

        report = materialize_catalog_analytical_runs(session, cas)
        session.commit()

        assert report.created_keys == (ANALYSIS_KEY_CATALOG_HRDAG_MSE,)
        assert report.skipped_forecast_keys == CATALOG_FORECAST_KEYS
        mse_run = report.runs_by_key[ANALYSIS_KEY_CATALOG_HRDAG_MSE]
        assert mse_run.estimates_json["identifiable"] is False
        assert mse_run.estimates_json["total_prevalence_estimate"] is None
        assert "unidentifiable_sparsity_error" in mse_run.diagnostics_json
        assert any(
            "MSE_UNIDENTIFIABLE_SPARSITY_ABSTENTION" in lim for lim in mse_run.limitations_json
        )


# ===========================================================================
# 5. Forecast Right-Truncation Flag Guard & Retracted Forecast Re-Materialization
# ===========================================================================


def test_catalog_forecast_right_truncation_flag_and_retraction_recovery(
    db_and_cas: tuple[sessionmaker[Session], ContentAddressedStore],
) -> None:
    """Verify explicit `is_partial_year_right_truncated` flag filtering and that retracted
    (`INVALIDATED_RETRACTED`) registrations are not reused on subsequent materialization."""
    session_factory, cas = db_and_cas
    panel_rows = [
        {
            "year": 2023,
            "county_fips": "36061",
            "incident_count": 120,
            "is_partial_year_right_truncated": False,
        },
        {
            "year": 2024,
            "county_fips": "36047",
            "incident_count": 150,
            "is_partial_year_right_truncated": False,
        },
        {
            "year": 2025,
            "county_fips": "36081",
            "incident_count": 80,
            "is_partial_year_right_truncated": True,
        },
        {
            "year": 2026,
            "county_fips": "36005",
            "incident_count": 60,
            "is_partial_year_right_truncated": False,
        },
    ]

    with session_factory() as session:
        register_statistical_dataset(
            session,
            cas,
            slug="nyc_nypd_hate_crimes_borough_panel_2019_2026",
            version="1.0.0",
            title="NYC NYPD Partial-Year Flag Test Panel",
            unit_of_analysis="borough_year",
            universe_definition="Minimal test fixture for right-truncation flag filtering.",
            denominator_methodology="2020 Decennial Census constant borough denominators.",
            temporal_coverage_edtf="2023/2026",
            geographic_scope="US-NYC-5-BOROUGHS",
            source_modality=SourceModality.ADMINISTRATIVE_POLICE,
            missingness_regime=MissingnessRegime.MNAR,
            license_uri="http://rightsstatements.org/vocab/NoC-US/1.0/",
            rows=panel_rows,
            count_cols=("incident_count",),
            boundary_harmonized=True,
            denominator_harmonized=True,
        )
        session.commit()

        first = materialize_catalog_forecasts(session, cas)
        session.commit()
        assert first.created_keys == (FORECAST_KEY_NYC_NYPD_ABSTENTION,)
        assert first.skipped_missing_datasets == (FORECAST_KEY_NY_DCJS_ABSTENTION,)
        fc1 = first.forecasts_by_key[FORECAST_KEY_NYC_NYPD_ABSTENTION]
        periods_fc1 = sorted({int(r["period"]) for r in fc1.manski_bounds_fallback_json})
        assert periods_fc1 == [2023, 2024]
        assert fc1.model_spec_json["excluded_right_truncated_years"] == [2025, 2026]
        assert fc1.model_spec_json["excluded_right_truncated_incident_count"] == 140

        # Retract the existing registration; next pass must materialize a fresh record
        fc1.freshness_status = "INVALIDATED_RETRACTED"
        session.commit()

        second = materialize_catalog_forecasts(session, cas)
        session.commit()
        assert second.created_keys == (FORECAST_KEY_NYC_NYPD_ABSTENTION,)
        fc2 = second.forecasts_by_key[FORECAST_KEY_NYC_NYPD_ABSTENTION]
        assert fc2.id != fc1.id
        assert fc2.freshness_status == "FRESH"

        # Third pass reuses the fresh non-retracted record idempotently
        third = materialize_catalog_forecasts(session, cas)
        assert third.created_keys == ()
        assert third.reused_keys == (FORECAST_KEY_NYC_NYPD_ABSTENTION,)
        assert third.forecasts_by_key[FORECAST_KEY_NYC_NYPD_ABSTENTION].id == fc2.id

