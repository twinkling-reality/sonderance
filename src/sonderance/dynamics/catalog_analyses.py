"""Real-World Econometric, Spatial & Forecast-Abstention Synthesis Engine for Sonderance Catalog Datasets.

Materializes five reproducible, cryptographically lineage-linked `AnalyticalRun`s and two
Gate 1 `ForecastRegistration` abstention records (with Manski partial-identification
fallback bounds) directly over live-harvested public-domain quantitative panels and the
multi-scale case classification catalog:

1. `ny_62_county_clayton_kaldor_eb_shrinkage_2024`:
   Clayton & Kaldor (1987) Poisson-Gamma Empirical Bayes small-area rate stabilization
   across all 62 New York counties (2024 NY State DCJS hate crime reports paired with
   2020 Decennial Census county denominators).
2. `ny_62_county_morans_i_spatial_clustering_2024`:
   Global Moran's I (999 seeded permutations) and BH-FDR-controlled Anselin (1995) LISA
   county-level spatial autocorrelation diagnostics over the 62-county EB-smoothed 2024
   rates using verified symmetric Queen-contiguity + NYC bridge/ferry connectivity.
3. `nyc_nypd_borough_pelt_breaks_2019_2025`:
   Exact Poisson-deviance PELT structural break detection + 4-Gate Measurement Attribution
   over complete calendar years 2019-2025 of the zero-PII NYC NYPD five-borough hate-crime
   panel, enforcing an explicit right-truncation guard excluding partial-year Q1-Q3 2026.
4. `nyc_nypd_vs_ny_dcjs_manski_partial_id_2019_2024`:
   Charles Manski nonparametric partial-identification bounds over overlapping 2019-2024
   NYC five-borough totals across BOTH NYPD Open Data complaints and NY State DCJS certified
   county counts under documented BJS NCVS non-reporting regimes (50%-65%), with
   `forbid_central_point_line = True`.
5. `catalog_multi_scale_hrdag_mse_completeness`:
   HRDAG Multiple Systems Estimation (K=3 Fienberg-Cormack Poisson log-linear capture-
   recapture) over active non-tombstoned `CaseClassificationProfile` rows across
   (Judicial/Court Record, Contemporaneous Periodical Press, Government Commission/Statute).
6. `nyc_nypd_borough_hate_crime_forecast_abstention` &
   `ny_state_dcjs_hate_crime_forecast_abstention`:
   5-Stage `ForecastEligibilityGate` pre-registered Gate 1 abstention records over complete
   calendar years (NYC NYPD 2019-2025 excluding right-truncated Q1-Q3 2026; NY State DCJS
   62-county 2010-2024) emitting nonparametric Manski fallback bounds across BJS NCVS
   non-reporting regimes (`gamma` in `{0.35, 0.50, 0.65}`) with `forbid_central_point_line = True`.

Zero `exec()`, `eval()`, or `pickle` is permitted anywhere in this module.
"""

from __future__ import annotations

import math
import uuid
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

import sonderance
from sonderance.config import get_settings
from sonderance.dynamics.causal import (
    cinelli_hazlett_ovb_bounds,
    rosenbaum_gamma_sensitivity,
    synthetic_did,
    vanderweele_ding_evalue,
)
from sonderance.dynamics.forecasting import (
    FailedForecastGateCode,
    ForecastGateDecision,
    evaluate_forecast_eligibility,
)
from sonderance.dynamics.longitudinal import (
    detect_and_attribute_structural_breaks,
    empirical_bayes_rate_shrinkage,
    fit_hawkes_contagion_process,
)
from sonderance.dynamics.measurement import (
    MSEUnidentifiableSparsityError,
    duncan_davis_ecological_bounds,
    estimate_mse_dark_figure,
    manski_missing_data_bounds,
)
from sonderance.dynamics.spatial_diagnostics import (
    assert_aggregate_spatial_scope,
    audit_denominator_consistency,
    build_spatial_weights,
    spatial_autocorrelation_diagnostics,
    spatial_bym2_eb_shrinkage,
)
from sonderance.dynamics.specs import (
    AnalyticalSpec,
    Bym2SpatialEbConfig,
    DuncanDavisBoundsConfig,
    EBShrinkageConfig,
    HawkesContagionConfig,
    ManskiBoundsConfig,
    MSECaptureRecaptureConfig,
    PeltBreaksConfig,
    SpatialMoranConfig,
    SyntheticDidConfig,
    TargetInferentialLevel,
    validate_analytical_spec,
)
from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.case_taxonomy import (
    CaptureChannel,
    case_feature_vector_from_profile,
    extract_mse_capture_matrix,
    summarize_case_feature_vectors,
)
from sonderance.kernel.epistemic import AnalyticalEpistemicRung
from sonderance.kernel.ids import ArkObjectKind, canonical_sha256, mint_ark, new_uuid7
from sonderance.kernel.lineage import add_lineage_dependency, register_lineage_node
from sonderance.kernel.models import (
    AnalyticalRun,
    CaseClassificationProfile,
    Entity,
    ForecastRegistration,
    StatisticalDataset,
)

# ---------------------------------------------------------------------------
# Canonical Dataset Slugs, Analysis Keys, Forecast Keys, and Geographic Constants
# ---------------------------------------------------------------------------

NY_DCJS_DATASET_SLUG = "ny_state_dcjs_hate_crimes_by_county_2010_2024"
NYC_NYPD_DATASET_SLUG = "nyc_nypd_hate_crimes_borough_panel_2019_2026"
US_COUNTY_CENSUS_DATASET_SLUG = "us_county_decennial_denominators_2010_2020"
US_STATE_CENSUS_DATASET_SLUG = "us_state_decennial_census_denominators_2010_2020"
DUAL_MODALITY_NATIONAL_DATASET_SLUG = "dual-modality-fbi-cde-bjs-ncvs-national"
STATE_POLICY_PANEL_DATASET_SLUG = "state-civil-rights-reporting-policy-panel"
CA_DOJ_MONTHLY_DATASET_SLUG = "ca_doj_monthly_timeseries_2001_2025"
CA_NY_120COUNTY_PANEL_DATASET_SLUG = "multi-decade-county-census-denominator-panel"
MASSACRE_4LIST_MSE_DATASET_SLUG = "historical-massacre-multilist-mse-panel"

ANALYSIS_KEY_NY_EB_2024 = "ny_62_county_clayton_kaldor_eb_shrinkage_2024"
ANALYSIS_KEY_NY_MORAN_2024 = "ny_62_county_morans_i_spatial_clustering_2024"
ANALYSIS_KEY_NYC_PELT_2019_2025 = "nyc_nypd_borough_pelt_breaks_2019_2025"
ANALYSIS_KEY_NYC_MANSKI_2019_2024 = "nyc_nypd_vs_ny_dcjs_manski_partial_id_2019_2024"
ANALYSIS_KEY_CATALOG_HRDAG_MSE = "catalog_multi_scale_hrdag_mse_completeness"
ANALYSIS_KEY_STATE_SDID_2010_2025 = "state_51_synthetic_did_reporting_statutes"
ANALYSIS_KEY_CA_HAWKES_SHOCK_FALSIFICATION = "ca_doj_300month_hawkes_with_shock_falsification"
ANALYSIS_KEY_CA_NY_DUNCAN_DAVIS_2024 = "ca_ny_120county_duncan_davis_ecological_bounds"
ANALYSIS_KEY_NY_BYM2_2024 = "ny_62_county_bym2_spatial_eb_2024"
ANALYSIS_KEY_MASSACRE_4LIST_BMA_MSE = "historical_massacre_4list_bma_mse"

CATALOG_ANALYSIS_KEYS: tuple[str, ...] = (
    ANALYSIS_KEY_NY_EB_2024,
    ANALYSIS_KEY_NY_MORAN_2024,
    ANALYSIS_KEY_NYC_PELT_2019_2025,
    ANALYSIS_KEY_NYC_MANSKI_2019_2024,
    ANALYSIS_KEY_CATALOG_HRDAG_MSE,
    ANALYSIS_KEY_STATE_SDID_2010_2025,
    ANALYSIS_KEY_CA_HAWKES_SHOCK_FALSIFICATION,
    ANALYSIS_KEY_CA_NY_DUNCAN_DAVIS_2024,
    ANALYSIS_KEY_NY_BYM2_2024,
    ANALYSIS_KEY_MASSACRE_4LIST_BMA_MSE,
)

FORECAST_KEY_NYC_NYPD_ABSTENTION = "nyc_nypd_borough_hate_crime_forecast_abstention"
FORECAST_KEY_NY_DCJS_ABSTENTION = "ny_state_dcjs_hate_crime_forecast_abstention"

CATALOG_FORECAST_KEYS: tuple[str, ...] = (
    FORECAST_KEY_NYC_NYPD_ABSTENTION,
    FORECAST_KEY_NY_DCJS_ABSTENTION,
)

# BJS NCVS documented police non-reporting regimes (unreported fraction gamma)
_CATALOG_FORECAST_MANSKI_NON_REPORTING_GAMMAS: tuple[float, ...] = (0.35, 0.50, 0.65)

NYC_FIVE_BOROUGH_FIPS: tuple[str, ...] = (
    "36005",  # Bronx
    "36047",  # Kings (Brooklyn)
    "36061",  # New York (Manhattan)
    "36081",  # Queens
    "36085",  # Richmond (Staten Island)
)

MSE_CATALOG_CHANNELS: tuple[CaptureChannel, ...] = (
    CaptureChannel.JUDICIAL_OR_COURT_RECORD,
    CaptureChannel.CONTEMPORANEOUS_PERIODICAL_PRESS,
    CaptureChannel.GOVERNMENT_COMMISSION_OR_STATUTE,
)

# Verified symmetric Queen-contiguity neighbor map across all 62 New York county 5-digit
# FIPS codes (36001 Albany through 36123 Yates), grounded in the U.S. Census Bureau 2024
# County Adjacency File (county_adjacency2024.txt, state FIPS 36) plus symmetric Staten Island
# Ferry / Upper New York Bay connectivity between Richmond (36085) and New York (36061)
# alongside Verrazzano-Narrows Bridge / harbor connectivity (36085 <-> 36047, 36081) and
# Long Island / NYC bridges (36103 <-> 36059 <-> 36081 / 36005 / 36119), guaranteeing a
# single connected 62-county graph with zero self-loops and zero isolated islands.
NY_62_COUNTY_CONTIGUITY_ADJACENCY: dict[str, tuple[str, ...]] = {
    "36001": ("36021", "36039", "36083", "36091", "36093", "36095"),  # Albany
    "36003": ("36009", "36051", "36101", "36121"),  # Allegany
    "36005": ("36059", "36061", "36081", "36119"),  # Bronx
    "36007": ("36017", "36023", "36025", "36107"),  # Broome
    "36009": ("36003", "36013", "36029", "36121"),  # Cattaraugus
    "36011": ("36023", "36045", "36067", "36075", "36099", "36109", "36117"),  # Cayuga
    "36013": ("36009", "36029"),  # Chautauqua
    "36015": ("36097", "36101", "36107", "36109"),  # Chemung
    "36017": ("36007", "36023", "36025", "36053", "36077"),  # Chenango
    "36019": ("36031", "36033"),  # Clinton
    "36021": ("36001", "36027", "36039", "36083", "36111"),  # Columbia
    "36023": ("36007", "36011", "36017", "36053", "36067", "36107", "36109"),  # Cortland
    "36025": ("36007", "36017", "36039", "36077", "36095", "36105", "36111"),  # Delaware
    "36027": ("36021", "36071", "36079", "36111"),  # Dutchess
    "36029": ("36009", "36013", "36037", "36063", "36121"),  # Erie
    "36031": ("36019", "36033", "36041", "36113", "36115"),  # Essex
    "36033": ("36019", "36031", "36041", "36089"),  # Franklin
    "36035": ("36041", "36043", "36057", "36091"),  # Fulton
    "36037": ("36029", "36051", "36055", "36063", "36073", "36121"),  # Genesee
    "36039": ("36001", "36021", "36025", "36083", "36095", "36111"),  # Greene
    "36041": ("36031", "36033", "36035", "36043", "36089", "36091", "36113"),  # Hamilton
    "36043": ("36035", "36041", "36049", "36057", "36065", "36077", "36089"),  # Herkimer
    "36045": ("36011", "36049", "36075", "36089"),  # Jefferson
    "36047": ("36061", "36081", "36085"),  # Kings (Brooklyn)
    "36049": ("36043", "36045", "36065", "36075", "36089"),  # Lewis
    "36051": ("36003", "36037", "36055", "36069", "36101", "36121"),  # Livingston
    "36053": ("36017", "36023", "36065", "36067", "36075", "36077"),  # Madison
    "36055": ("36037", "36051", "36069", "36073", "36117"),  # Monroe
    "36057": ("36035", "36043", "36077", "36091", "36093", "36095"),  # Montgomery
    "36059": ("36005", "36081", "36103", "36119"),  # Nassau
    "36061": ("36005", "36047", "36081", "36085"),  # New York (Manhattan)
    "36063": ("36029", "36037", "36073"),  # Niagara
    "36065": ("36043", "36049", "36053", "36075", "36077"),  # Oneida
    "36067": ("36011", "36023", "36053", "36075"),  # Onondaga
    "36069": ("36051", "36055", "36099", "36101", "36117", "36123"),  # Ontario
    "36071": ("36027", "36079", "36087", "36105", "36111"),  # Orange
    "36073": ("36037", "36055", "36063"),  # Orleans
    "36075": ("36011", "36045", "36049", "36053", "36065", "36067"),  # Oswego
    "36077": ("36017", "36025", "36043", "36053", "36057", "36065", "36095"),  # Otsego
    "36079": ("36027", "36071", "36087", "36119"),  # Putnam
    "36081": ("36005", "36047", "36059", "36061", "36085"),  # Queens
    "36083": ("36001", "36021", "36039", "36091", "36115"),  # Rensselaer
    "36085": ("36047", "36061", "36081"),  # Richmond (Staten Island)
    "36087": ("36071", "36079", "36119"),  # Rockland
    "36089": ("36033", "36041", "36043", "36045", "36049"),  # St. Lawrence
    "36091": ("36001", "36035", "36041", "36057", "36083", "36093", "36113", "36115"),  # Saratoga
    "36093": ("36001", "36057", "36091", "36095"),  # Schenectady
    "36095": ("36001", "36025", "36039", "36057", "36077", "36093"),  # Schoharie
    "36097": ("36015", "36099", "36101", "36109", "36123"),  # Schuyler
    "36099": ("36011", "36069", "36097", "36109", "36117", "36123"),  # Seneca
    "36101": ("36003", "36015", "36051", "36069", "36097", "36123"),  # Steuben
    "36103": ("36059",),  # Suffolk
    "36105": ("36025", "36071", "36111"),  # Sullivan
    "36107": ("36007", "36015", "36023", "36109"),  # Tioga
    "36109": ("36011", "36015", "36023", "36097", "36099", "36107"),  # Tompkins
    "36111": ("36021", "36025", "36027", "36039", "36071", "36105"),  # Ulster
    "36113": ("36031", "36041", "36091", "36115"),  # Warren
    "36115": ("36031", "36083", "36091", "36113"),  # Washington
    "36117": ("36011", "36055", "36069", "36099"),  # Wayne
    "36119": ("36005", "36059", "36079", "36087"),  # Westchester
    "36121": ("36003", "36009", "36029", "36037", "36051"),  # Wyoming
    "36123": ("36069", "36097", "36099", "36101"),  # Yates
}

ANTI_STIGMA_ECOLOGICAL_DISCLAIMER = (
    "ECOLOGICAL_LEVEL_DIAGNOSTIC_ONLY (Robinson 1950; Lum & Isaac 2016): Global Moran's I and "
    "Anselin LISA diagnostics execute strictly at the 62-county aggregate ecological level to "
    "audit regional spatial dependence and reporting heterogeneity. County-level cluster labels "
    "(HIGH_HIGH, LOW_LOW, HIGH_LOW, LOW_HIGH) cannot be extrapolated to individual motives or "
    "behavior and are strictly prohibited from patrol allocation or neighborhood stigmatization."
)

NYPD_HCTF_AND_COVID19_ADMIN_BREAKS: tuple[dict[str, Any], ...] = (
    {
        "year": 2019,
        "code": "NYPD_HCTF_PUBLIC_OPEN_DATA_SERIES_ONSET",
        "description": (
            "NYPD Hate Crime Task Force public open-data release series starts January 1, 2019 "
            "following departmental reporting standardization."
        ),
    },
    {
        "year": 2020,
        "code": "2020_COVID19_LOCKDOWN_MOBILITY_AND_REPORTING_SHOCK",
        "description": (
            "2020 COVID-19 lockdown suppressed overall NYC reported hate-crime complaints "
            "(266 vs. 420 in 2019) while reshaping street/transit exposure and reporting channels."
        ),
    },
    {
        "year": 2021,
        "code": "2021_NYPD_HCTF_OUTREACH_AND_ANTI_ASIAN_REPORTING_SURGE",
        "description": (
            "2021 post-lockdown rebound combined heightened anti-Asian and anti-Jewish reporting "
            "outreach with NYPD Hate Crime Task Force administrative expansion (MNAR)."
        ),
    },
)


@dataclass(frozen=True, slots=True)
class CatalogForecastMaterializationReport:
    """Summary of idempotent real-world catalog `ForecastRegistration` materialization."""

    forecasts_by_key: dict[str, ForecastRegistration]
    created_keys: tuple[str, ...]
    reused_keys: tuple[str, ...]
    skipped_missing_datasets: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class CatalogAnalysisMaterializationReport:
    """Summary of idempotent real-world catalog `AnalyticalRun` and forecast materialization."""

    runs_by_key: dict[str, AnalyticalRun]
    created_keys: tuple[str, ...]
    reused_keys: tuple[str, ...]
    skipped_missing_datasets: tuple[str, ...]
    forecasts_by_key: dict[str, ForecastRegistration] = field(default_factory=dict)
    created_forecast_keys: tuple[str, ...] = ()
    reused_forecast_keys: tuple[str, ...] = ()
    skipped_forecast_keys: tuple[str, ...] = ()


# ---------------------------------------------------------------------------
# Internal Helpers (Sanitization, Dataset Lookup, Persistence, Lineage)
# ---------------------------------------------------------------------------


def _sanitize_jcs(obj: Any) -> Any:
    """Convert numeric/NumPy/Pydantic values into finite RFC 8785 JCS-safe JSON primitives."""
    if obj is None or isinstance(obj, bool | int | str):
        return obj
    if isinstance(obj, np.integer):
        return int(obj)
    if isinstance(obj, float | np.floating):
        fval = float(obj)
        return round(fval, 10) if math.isfinite(fval) else None
    if isinstance(obj, uuid.UUID):
        return str(obj)
    if isinstance(obj, np.ndarray):
        return [_sanitize_jcs(v) for v in obj.tolist()]
    if isinstance(obj, list | tuple):
        return [_sanitize_jcs(v) for v in obj]
    if isinstance(obj, dict):
        return {str(k): _sanitize_jcs(v) for k, v in obj.items()}
    if isinstance(obj, BaseModel):
        return _sanitize_jcs(obj.model_dump(mode="json"))
    return str(obj)


def _latest_dataset_by_slug(session: Session, slug: str) -> StatisticalDataset | None:
    return session.scalar(
        select(StatisticalDataset)
        .where(
            StatisticalDataset.slug == slug,
            StatisticalDataset.is_synthetic.is_(False),
        )
        .order_by(StatisticalDataset.created_at.desc(), StatisticalDataset.version.desc())
    )


def _select_mse_anchor_dataset(session: Session) -> StatisticalDataset | None:
    for candidate_slug in (
        US_COUNTY_CENSUS_DATASET_SLUG,
        US_STATE_CENSUS_DATASET_SLUG,
        DUAL_MODALITY_NATIONAL_DATASET_SLUG,
    ):
        ds = _latest_dataset_by_slug(session, candidate_slug)
        if ds is not None:
            return ds
    return session.scalar(
        select(StatisticalDataset)
        .where(StatisticalDataset.is_synthetic.is_(False))
        .order_by(StatisticalDataset.slug.asc(), StatisticalDataset.version.desc())
    )


def _find_existing_run(
    session: Session,
    *,
    dataset_id: uuid.UUID,
    spec_sha256: str,
) -> AnalyticalRun | None:
    return session.scalar(
        select(AnalyticalRun).where(
            AnalyticalRun.dataset_id == dataset_id,
            AnalyticalRun.spec_sha256 == spec_sha256,
        )
    )


def _persist_analytical_run(
    session: Session,
    *,
    primary_dataset: StatisticalDataset,
    research_question: str,
    method_family: str,
    epistemic_rung: AnalyticalEpistemicRung,
    spec_ast: dict[str, Any],
    spec_sha256: str,
    random_seed: int,
    estimates: dict[str, Any],
    uncertainty: dict[str, Any],
    sensitivity: dict[str, Any],
    diagnostics: dict[str, Any],
    limitations: list[str],
    primary_derivation_role: str = "PRIMARY_INPUT_DATASET",
    extra_upstream_datasets: tuple[tuple[StatisticalDataset, str], ...] = (),
    extra_upstream_runs: tuple[tuple[AnalyticalRun, str], ...] = (),
    extra_upstream_case_profiles: tuple[CaseClassificationProfile, ...] = (),
) -> AnalyticalRun:
    clean_spec = _sanitize_jcs(spec_ast)
    clean_estimates = _sanitize_jcs(estimates)
    clean_uncertainty = _sanitize_jcs(uncertainty)
    clean_sensitivity = _sanitize_jcs(sensitivity)
    clean_diagnostics = _sanitize_jcs(diagnostics)
    code_ver = sonderance.__version__

    canonical_manifest: dict[str, Any] = {
        "dataset_id": str(primary_dataset.id),
        "dataset_parquet_sha256": primary_dataset.parquet_sha256,
        "spec_sha256": spec_sha256,
        "code_version": code_ver,
        "random_seed": random_seed,
        "estimates": clean_estimates,
        "uncertainty": clean_uncertainty,
        "sensitivity": clean_sensitivity,
        "diagnostics": clean_diagnostics,
    }
    if extra_upstream_datasets:
        canonical_manifest["extra_upstream_datasets"] = [
            {
                "dataset_id": str(ds.id),
                "parquet_sha256": ds.parquet_sha256,
                "role": role,
            }
            for ds, role in extra_upstream_datasets
        ]

    run_sha256 = canonical_sha256(canonical_manifest)
    settings = get_settings()
    run_id = new_uuid7()
    run_ark = mint_ark(
        ArkObjectKind.ANALYTICAL_RUN,
        run_id,
        naan=settings.ark_naan,
        shoulder=settings.ark_shoulder,
    )

    run = AnalyticalRun(
        id=run_id,
        ark_id=run_ark,
        dataset_id=primary_dataset.id,
        research_question=research_question,
        method_family=method_family.upper(),
        epistemic_rung=epistemic_rung.value,
        spec_ast_json=clean_spec,
        spec_sha256=spec_sha256,
        code_version=code_ver,
        random_seed=random_seed,
        estimates_json=clean_estimates,
        uncertainty_json=clean_uncertainty,
        sensitivity_json=clean_sensitivity,
        diagnostics_json=clean_diagnostics,
        limitations_json=list(limitations),
        freshness_status="FRESH",
        canonical_sha256=run_sha256,
    )
    session.add(run)
    session.flush()

    run_node = register_lineage_node(
        session,
        node_kind="ANALYTICAL_RUN",
        object_id=run.id,
        ark_id=run.ark_id,
        content_sha256=run_sha256,
    )

    primary_ds_node = register_lineage_node(
        session,
        node_kind="DATASET",
        object_id=primary_dataset.id,
        ark_id=primary_dataset.ark_id,
        content_sha256=primary_dataset.parquet_sha256,
    )
    add_lineage_dependency(
        session,
        upstream_node_id=primary_ds_node.id,
        downstream_node_id=run_node.id,
        derivation_role=primary_derivation_role,
    )

    for extra_ds, role in extra_upstream_datasets:
        if extra_ds.id == primary_dataset.id:
            continue
        extra_ds_node = register_lineage_node(
            session,
            node_kind="DATASET",
            object_id=extra_ds.id,
            ark_id=extra_ds.ark_id,
            content_sha256=extra_ds.parquet_sha256,
        )
        add_lineage_dependency(
            session,
            upstream_node_id=extra_ds_node.id,
            downstream_node_id=run_node.id,
            derivation_role=role,
        )

    for up_run, role in extra_upstream_runs:
        up_run_node = register_lineage_node(
            session,
            node_kind="ANALYTICAL_RUN",
            object_id=up_run.id,
            ark_id=up_run.ark_id,
            content_sha256=up_run.canonical_sha256,
        )
        add_lineage_dependency(
            session,
            upstream_node_id=up_run_node.id,
            downstream_node_id=run_node.id,
            derivation_role=role,
        )

    for profile in extra_upstream_case_profiles:
        prof_node = register_lineage_node(
            session,
            node_kind="CASE_PROFILE",
            object_id=profile.id,
            ark_id=profile.ark_id,
            content_sha256=profile.canonical_sha256,
        )
        add_lineage_dependency(
            session,
            upstream_node_id=prof_node.id,
            downstream_node_id=run_node.id,
            derivation_role="CAPTURE_RECAPTURE_INPUT_PROFILE",
        )

    return run


# ---------------------------------------------------------------------------
# Analysis 1: NY 62-County Clayton-Kaldor Empirical Bayes Shrinkage (2024)
# ---------------------------------------------------------------------------


def _materialize_ny_62_county_eb_2024(
    session: Session,
    cas: ContentAddressedStore,
    *,
    dcjs_ds: StatisticalDataset,
    census_ds: StatisticalDataset | None,
) -> tuple[AnalyticalRun, bool]:
    research_question = (
        "How does Clayton-Kaldor Poisson-Gamma Empirical Bayes shrinkage stabilize 2024 "
        "police-reported hate-crime rates per 100,000 residents across all 62 New York counties "
        "(including small rural counties with zero reported incidents) when anchored to 2020 "
        "Decennial Census county population denominators?"
    )
    validated_spec = validate_analytical_spec(
        AnalyticalSpec(
            dataset_id=dcjs_ds.id,
            research_question=research_question,
            epistemic_rung=AnalyticalEpistemicRung.RUNG_1_DESCRIPTIVE_OBSERVED,
            unit_of_analysis="county_year",
            target_inferential_level=TargetInferentialLevel.AGGREGATE_ECOLOGICAL,
            estimand_label="NY 62-County 2024 Clayton-Kaldor Empirical Bayes Stabilized Rates",
            method_config=EBShrinkageConfig(
                unit_col="county_fips",
                count_col="total_incidents",
                population_col="population_2020",
                rate_multiplier=100_000.0,
                credible_level=0.95,
                estimation_method="mle",
            ),
            random_seed=42,
            boundary_harmonized=True,
            denominator_harmonized=True,
        ),
        dataset_unit_of_analysis="county_year",
    )

    spec_ast: dict[str, Any] = {
        **validated_spec.model_dump(mode="json"),
        "analysis_key": ANALYSIS_KEY_NY_EB_2024,
        "estimator_name": "clayton_kaldor_eb_shrinkage",
        "dataset_slug": dcjs_ds.slug,
        "dataset_parquet_sha256": dcjs_ds.parquet_sha256,
        "target_year": 2024,
        "county_universe_count": 62,
        "denominator_dataset_slug": census_ds.slug if census_ds is not None else None,
        "denominator_dataset_parquet_sha256": (
            census_ds.parquet_sha256 if census_ds is not None else None
        ),
    }
    spec_digest = canonical_sha256(_sanitize_jcs(spec_ast))

    existing = _find_existing_run(session, dataset_id=dcjs_ds.id, spec_sha256=spec_digest)
    if existing is not None:
        return existing, False

    dcjs_rows = cas.read_parquet_table(dcjs_ds.parquet_sha256).to_pylist()
    county_fips_sorted = sorted(NY_62_COUNTY_CONTIGUITY_ADJACENCY.keys())

    # Prefer live 2020 Decennial Census county denominators when loaded; fall back to the
    # latest year's DCJS county_total_population (which holds 2020 Census anchors for 2021-2024).
    county_pop: dict[str, float] = {}
    county_names: dict[str, str] = {}
    pop_source = "ny_state_dcjs_hate_crimes_by_county_2010_2024_latest_anchor"

    if census_ds is not None:
        census_rows = cas.read_parquet_table(census_ds.parquet_sha256).to_pylist()
        for row in census_rows:
            if str(row.get("state_fips", "")).zfill(2) == "36" and int(row["census_year"]) == 2020:
                fips = str(row["county_fips"]).zfill(5)
                county_pop[fips] = float(row["total_population"])
                county_names[fips] = str(row["county_name"])
        if len(county_pop) == 62:
            pop_source = census_ds.slug

    # Backfill any missing county name/population from the latest available DCJS row per county
    latest_year_seen: dict[str, int] = {}
    for row in dcjs_rows:
        fips = str(row["county_fips"]).zfill(5)
        yr = int(row["year"])
        if fips not in county_names:
            county_names[fips] = str(row["county_name"])
        if fips not in county_pop or (
            pop_source != US_COUNTY_CENSUS_DATASET_SLUG and yr >= latest_year_seen.get(fips, -1)
        ):
            county_pop[fips] = float(row["county_total_population"])
            latest_year_seen[fips] = yr

    missing_pop = [f for f in county_fips_sorted if f not in county_pop or county_pop[f] <= 0.0]
    if missing_pop:
        raise ValueError(
            f"Missing positive 2020 population denominators for NY counties: {missing_pop!r}"
        )

    counts_2024: dict[str, float] = {fips: 0.0 for fips in county_fips_sorted}
    for row in dcjs_rows:
        if int(row["year"]) == 2024:
            fips = str(row["county_fips"]).zfill(5)
            if fips in counts_2024:
                counts_2024[fips] += float(row["total_incidents"])

    eb = empirical_bayes_rate_shrinkage(
        counts=[counts_2024[f] for f in county_fips_sorted],
        populations=[county_pop[f] for f in county_fips_sorted],
        unit_ids=county_fips_sorted,
        rate_multiplier=100_000.0,
        credible_level=0.95,
        method="mle",
    )

    denom_audit = audit_denominator_consistency(
        dcjs_rows,
        denominator_methodology=dcjs_ds.denominator_methodology,
        temporal_coverage_edtf=dcjs_ds.temporal_coverage_edtf,
        known_measurement_breaks=dcjs_ds.known_measurement_breaks_json,
        boundary_harmonized=True,
        denominator_harmonized=True,
        strict=False,
    )

    unit_records: list[dict[str, Any]] = []
    for u in eb.units:
        pull = 1.0 - u.shrinkage_weight
        unit_records.append(
            {
                "unit_id": u.unit_id,
                "county_fips": u.unit_id,
                "county_name": county_names.get(u.unit_id, u.unit_id),
                "count": int(round(u.count)),
                "population": int(round(u.population)),
                "expected_count": u.expected_count,
                "raw_sir": u.raw_sir,
                "crude_rate": u.crude_rate,
                "shrunk_relative_risk": u.shrunk_relative_risk,
                "shrunk_rate": u.shrunk_rate,
                "shrunk_posterior_mean_rate": u.shrunk_rate,
                "shrinkage_weight": u.shrinkage_weight,
                "shrinkage_pull_toward_prior": pull,
                "ci_lower": u.ci_lower,
                "ci_upper": u.ci_upper,
                "credible_lower": u.ci_lower,
                "credible_upper": u.ci_upper,
            }
        )

    top_10_shrinkage = sorted(
        unit_records,
        key=lambda r: (float(r["shrinkage_weight"]), int(r["population"]), str(r["county_fips"])),
    )[:10]

    total_incidents_2024 = int(round(sum(counts_2024.values())))
    zero_incident_counties = sum(1 for v in counts_2024.values() if v <= 0.0)
    prior_mean_rate_per_100k = eb.prior_mean_theta * eb.global_reference_rate
    var_reduction = (
        1.0 - (eb.shrunk_rate_variance / eb.crude_rate_variance)
        if eb.crude_rate_variance > 0.0
        else 0.0
    )

    estimates: dict[str, Any] = {
        "estimator_name": "clayton_kaldor_eb_shrinkage",
        "alpha_hat": eb.prior_shape_nu,
        "beta_hat": eb.prior_rate_alpha,
        "prior_shape_nu": eb.prior_shape_nu,
        "prior_rate_alpha": eb.prior_rate_alpha,
        "prior_mean_theta": eb.prior_mean_theta,
        "global_reference_rate": eb.global_reference_rate,
        "prior_mean_rate_per_100k": prior_mean_rate_per_100k,
        "county_count": len(unit_records),
        "total_incidents_2024": total_incidents_2024,
        "zero_incident_county_count_2024": zero_incident_counties,
        "top_10_highest_shrinkage_counties": top_10_shrinkage,
        "units": unit_records,
    }
    uncertainty: dict[str, Any] = {
        "credible_level": eb.credible_level,
        "uncertainty_semantics": "BAYESIAN_CREDIBLE_DISTRIBUTION",
        "rate_multiplier": eb.rate_multiplier,
    }
    diagnostics: dict[str, Any] = {
        "estimator_name": "clayton_kaldor_eb_shrinkage",
        "estimation_method": eb.estimation_method,
        "target_year": 2024,
        "crude_rate_variance": eb.crude_rate_variance,
        "shrunk_rate_variance": eb.shrunk_rate_variance,
        "variance_reduction_ratio": var_reduction,
        "population_denominator_source": pop_source,
        "denominator_audit": denom_audit.model_dump(mode="json"),
    }
    limitations = [
        f"Missingness regime declared on input dataset: {dcjs_ds.missingness_regime} (MNAR administrative police reporting).",
        f"Source modality: {dcjs_ds.source_modality}.",
        "Empirical Bayes shrinkage stabilizes small-denominator Poisson sampling variance but does not correct differential law-enforcement agency reporting propensity across New York counties.",
        "Excludes multi-county statewide agency rows coded as County='Multiple' in upstream NY DCJS records to maintain exact one-to-one 62-county FIPS denominators.",
        *denom_audit.warnings,
    ]

    extra_ds: tuple[tuple[StatisticalDataset, str], ...] = (
        ((census_ds, "DENOMINATOR_DATASET"),)
        if census_ds is not None and pop_source == census_ds.slug
        else ()
    )

    run = _persist_analytical_run(
        session,
        primary_dataset=dcjs_ds,
        research_question=research_question,
        method_family="EB_SHRINKAGE",
        epistemic_rung=AnalyticalEpistemicRung.RUNG_1_DESCRIPTIVE_OBSERVED,
        spec_ast=spec_ast,
        spec_sha256=spec_digest,
        random_seed=42,
        estimates=estimates,
        uncertainty=uncertainty,
        sensitivity={},
        diagnostics=diagnostics,
        limitations=limitations,
        extra_upstream_datasets=extra_ds,
    )
    return run, True


# ---------------------------------------------------------------------------
# Analysis 2: NY 62-County Global Moran's I & BH-FDR Anselin LISA (2024)
# ---------------------------------------------------------------------------


def _materialize_ny_62_county_morans_i_2024(
    session: Session,
    *,
    dcjs_ds: StatisticalDataset,
    eb_run: AnalyticalRun,
) -> tuple[AnalyticalRun, bool]:
    geographic_unit_label = "new_york_62_counties"
    random_seed = 20261208
    permutations = 999
    fdr_alpha = 0.05

    research_question = (
        "Is there statistically significant county-level spatial autocorrelation (Global Moran's I "
        "and Benjamini-Hochberg FDR-controlled Anselin LISA clusters) in 2024 Clayton-Kaldor "
        "Empirical Bayes smoothed hate-crime reporting rates across New York's 62 counties?"
    )

    assert_aggregate_spatial_scope(
        geographic_unit_label,
        TargetInferentialLevel.AGGREGATE_ECOLOGICAL,
    )
    validated_spec = validate_analytical_spec(
        AnalyticalSpec(
            dataset_id=dcjs_ds.id,
            research_question=research_question,
            epistemic_rung=AnalyticalEpistemicRung.RUNG_2_CONDITIONAL_ASSOCIATION,
            unit_of_analysis=geographic_unit_label,
            target_inferential_level=TargetInferentialLevel.AGGREGATE_ECOLOGICAL,
            estimand_label="NY 62-County 2024 Global Moran's I and FDR-Controlled LISA Residual Diagnostics",
            method_config=SpatialMoranConfig(
                unit_col="county_fips",
                value_col="shrunk_rate",
                weight_scheme="neighbors_col",
                neighbors_col="queen_contiguity_neighbors",
                permutations=permutations,
                fdr_alpha=fdr_alpha,
            ),
            random_seed=random_seed,
            boundary_harmonized=True,
            denominator_harmonized=True,
        ),
        dataset_unit_of_analysis=geographic_unit_label,
    )

    spec_ast: dict[str, Any] = {
        **validated_spec.model_dump(mode="json"),
        "analysis_key": ANALYSIS_KEY_NY_MORAN_2024,
        "estimator_name": "morans_i_and_lisa_county_diagnostics",
        "dataset_slug": dcjs_ds.slug,
        "dataset_parquet_sha256": dcjs_ds.parquet_sha256,
        "geographic_unit_label": geographic_unit_label,
        "contiguity_topology": "ny_62_county_queen_contiguity_with_nyc_bridge_and_ferry_links",
        "upstream_eb_run_spec_sha256": eb_run.spec_sha256,
        "upstream_eb_run_canonical_sha256": eb_run.canonical_sha256,
    }
    spec_digest = canonical_sha256(_sanitize_jcs(spec_ast))

    existing = _find_existing_run(session, dataset_id=dcjs_ds.id, spec_sha256=spec_digest)
    if existing is not None:
        return existing, False

    raw_units = eb_run.estimates_json.get("units", [])
    rates_by_fips: dict[str, float] = {}
    names_by_fips: dict[str, str] = {}
    for item in raw_units:
        if isinstance(item, dict):
            fips = str(item.get("county_fips") or item.get("unit_id") or "").zfill(5)
            rates_by_fips[fips] = float(item["shrunk_rate"])
            names_by_fips[fips] = str(item.get("county_name") or fips)

    county_fips_sorted = sorted(NY_62_COUNTY_CONTIGUITY_ADJACENCY.keys())
    if any(f not in rates_by_fips for f in county_fips_sorted):
        raise ValueError(
            "Upstream NY 62-county EB shrinkage run is missing one or more NY county FIPS rates."
        )

    eb_rates = [rates_by_fips[f] for f in county_fips_sorted]
    weights = build_spatial_weights(
        unit_ids=county_fips_sorted,
        neighbors_map=NY_62_COUNTY_CONTIGUITY_ADJACENCY,
        symmetrize_contiguity=True,
        row_standardize=True,
    )
    sp = spatial_autocorrelation_diagnostics(
        eb_rates,
        weights,
        unit_ids=county_fips_sorted,
        unit_of_analysis=geographic_unit_label,
        target_inferential_level=TargetInferentialLevel.AGGREGATE_ECOLOGICAL,
        fdr_alpha=fdr_alpha,
        permutations=permutations,
        random_seed=random_seed,
    )

    lisa_records = [
        {
            **u.model_dump(mode="json"),
            "county_fips": u.unit_id,
            "county_name": names_by_fips.get(u.unit_id, u.unit_id),
        }
        for u in sp.lisa_units
    ]

    estimates: dict[str, Any] = {
        "estimator_name": "morans_i_and_lisa_county_diagnostics",
        "morans_i": sp.global_moran.morans_i,
        "expected_i": sp.global_moran.expected_i,
        "z_score": sp.global_moran.z_score,
        "p_value_normal": sp.global_moran.p_value_normal,
        "p_value_permutation": sp.global_moran.p_value_permutation,
        "county_count": sp.n_units,
        "cluster_counts": dict(sp.cluster_counts),
        "lisa_units": lisa_records,
    }
    uncertainty: dict[str, Any] = {
        "var_randomization": sp.global_moran.var_randomization,
        "std_error": sp.global_moran.std_error,
        "z_score": sp.global_moran.z_score,
        "p_value_normal": sp.global_moran.p_value_normal,
        "p_value_permutation": sp.global_moran.p_value_permutation,
        "fdr_alpha": sp.fdr_alpha,
        "permutations": sp.global_moran.permutations,
    }
    diagnostics: dict[str, Any] = {
        "estimator_name": "morans_i_and_lisa_county_diagnostics",
        "geographic_unit_label": geographic_unit_label,
        "target_inferential_level": TargetInferentialLevel.AGGREGATE_ECOLOGICAL.value,
        "weight_scheme_used": weights.scheme_used,
        "contiguity_topology": "ny_62_county_queen_contiguity_with_nyc_bridge_and_ferry_links",
        "row_standardized": weights.row_standardized,
        "s0": weights.s0,
        "s1": weights.s1,
        "s2": weights.s2,
        "island_units": list(sp.island_units),
        "island_count": len(sp.island_units),
        "permutations": permutations,
        "random_seed": random_seed,
        "upstream_eb_run_id": str(eb_run.id),
        "upstream_eb_run_ark": eb_run.ark_id,
        "anti_stigma_ecological_disclaimer": ANTI_STIGMA_ECOLOGICAL_DISCLAIMER,
    }
    limitations = [
        ANTI_STIGMA_ECOLOGICAL_DISCLAIMER,
        *sp.warnings,
        "Spatial clustering in police-reported county rates conflates underlying incidence with regional agency classification and reporting practices (MNAR).",
    ]

    run = _persist_analytical_run(
        session,
        primary_dataset=dcjs_ds,
        research_question=research_question,
        method_family="SPATIAL_MORAN",
        epistemic_rung=AnalyticalEpistemicRung.RUNG_2_CONDITIONAL_ASSOCIATION,
        spec_ast=spec_ast,
        spec_sha256=spec_digest,
        random_seed=random_seed,
        estimates=estimates,
        uncertainty=uncertainty,
        sensitivity={},
        diagnostics=diagnostics,
        limitations=limitations,
        extra_upstream_runs=((eb_run, "UPSTREAM_EB_SHRINKAGE_RATES"),),
    )
    return run, True


# ---------------------------------------------------------------------------
# Analysis 3: NYC NYPD Borough PELT Structural Breaks (2019-2025 Complete Years)
# ---------------------------------------------------------------------------


def _materialize_nyc_nypd_pelt_2019_2025(
    session: Session,
    cas: ContentAddressedStore,
    *,
    nypd_ds: StatisticalDataset,
) -> tuple[AnalyticalRun, bool]:
    max_complete_year = 2025
    min_segment_size = 1

    research_question = (
        "Where do exact Poisson-deviance PELT structural breaks occur in deduplicated NYC NYPD "
        "Hate Crime Task Force annual complaints across complete calendar years 2019-2025 "
        "(explicitly excluding right-truncated Q1-Q3 2026), and how does the 4-Gate Measurement "
        "Attribution Protocol classify those transitions given NYPD HCTF expansion and 2020-2021 "
        "COVID-19 reporting shocks?"
    )

    validated_spec = validate_analytical_spec(
        AnalyticalSpec(
            dataset_id=nypd_ds.id,
            research_question=research_question,
            epistemic_rung=AnalyticalEpistemicRung.RUNG_1_DESCRIPTIVE_OBSERVED,
            unit_of_analysis="borough_year",
            target_inferential_level=TargetInferentialLevel.AGGREGATE_ECOLOGICAL,
            estimand_label="NYC NYPD Complete-Year (2019-2025) Exact Poisson PELT Structural Breaks",
            method_config=PeltBreaksConfig(
                time_col="year",
                value_col="incident_count",
                exposure_col="borough_total_population_2020",
                cost_model="poisson_deviance",
                penalty_scale=1.0,
                min_segment_size=min_segment_size,
            ),
            random_seed=42,
            boundary_harmonized=True,
            denominator_harmonized=True,
        ),
        dataset_unit_of_analysis="borough_year",
    )

    spec_ast: dict[str, Any] = {
        **validated_spec.model_dump(mode="json"),
        "analysis_key": ANALYSIS_KEY_NYC_PELT_2019_2025,
        "estimator_name": "exact_poisson_pelt_breaks",
        "dataset_slug": nypd_ds.slug,
        "dataset_parquet_sha256": nypd_ds.parquet_sha256,
        "max_complete_year": max_complete_year,
        "right_truncation_guard_enabled": True,
    }
    spec_digest = canonical_sha256(_sanitize_jcs(spec_ast))

    existing = _find_existing_run(session, dataset_id=nypd_ds.id, spec_sha256=spec_digest)
    if existing is not None:
        return existing, False

    rows = cas.read_parquet_table(nypd_ds.parquet_sha256).to_pylist()

    excluded_years_set: set[int] = set()
    excluded_incident_count = 0
    citywide_counts: dict[int, float] = {}
    citywide_arrests: dict[int, float] = {}
    borough_pop: dict[str, float] = {}
    borough_names: dict[str, str] = {}
    borough_counts: dict[str, dict[int, float]] = {f: {} for f in NYC_FIVE_BOROUGH_FIPS}

    for row in rows:
        yr = int(row["year"])
        fips = str(row["county_fips"]).zfill(5)
        cnt = float(row["incident_count"])
        arr = float(row.get("arrest_recorded_count", 0.0))
        borough_pop[fips] = float(row["borough_total_population_2020"])
        borough_names[fips] = str(row["county_name"])

        if yr > max_complete_year:
            excluded_years_set.add(yr)
            excluded_incident_count += int(round(cnt))
            continue

        citywide_counts[yr] = citywide_counts.get(yr, 0.0) + cnt
        citywide_arrests[yr] = citywide_arrests.get(yr, 0.0) + arr
        if fips in borough_counts:
            borough_counts[fips][yr] = borough_counts[fips].get(yr, 0.0) + cnt

    complete_years = sorted(citywide_counts.keys())
    excluded_right_truncated_years = sorted(excluded_years_set)
    citywide_pop = sum(borough_pop[f] for f in NYC_FIVE_BOROUGH_FIPS if f in borough_pop)

    combined_admin_breaks: list[dict[str, Any]] = [
        *list(nypd_ds.known_measurement_breaks_json or []),
        *list(NYPD_HCTF_AND_COVID19_ADMIN_BREAKS),
    ]

    sb_city = detect_and_attribute_structural_breaks(
        values=[citywide_counts[y] for y in complete_years],
        periods=complete_years,
        exposures=[citywide_pop] * len(complete_years),
        known_admin_breaks=combined_admin_breaks,
        cost_model="poisson_deviance",
        penalty_scale=1.0,
        min_segment_size=min_segment_size,
    )

    borough_panels: dict[str, dict[str, Any]] = {}
    for fips in NYC_FIVE_BOROUGH_FIPS:
        b_pop = borough_pop.get(fips, 0.0)
        b_series = [borough_counts[fips].get(y, 0.0) for y in complete_years]
        sb_b = detect_and_attribute_structural_breaks(
            values=b_series,
            periods=complete_years,
            exposures=[b_pop] * len(complete_years),
            known_admin_breaks=combined_admin_breaks,
            cost_model="poisson_deviance",
            penalty_scale=1.0,
            min_segment_size=min_segment_size,
        )
        borough_panels[fips] = {
            "county_fips": fips,
            "county_name": borough_names.get(fips, fips),
            "population_2020": int(round(b_pop)),
            "annual_counts": [
                {
                    "year": y,
                    "incident_count": int(round(borough_counts[fips].get(y, 0.0))),
                    "rate_per_100k": (
                        (borough_counts[fips].get(y, 0.0) / b_pop) * 100_000.0
                        if b_pop > 0.0
                        else 0.0
                    ),
                }
                for y in complete_years
            ],
            "break_indices": list(sb_b.break_indices),
            "attributed_breaks": [b.model_dump(mode="json") for b in sb_b.attributed_breaks],
        }

    citywide_annual_series = [
        {
            "year": y,
            "incident_count": int(round(citywide_counts[y])),
            "arrest_recorded_count": int(round(citywide_arrests.get(y, 0.0))),
            "population_2020": int(round(citywide_pop)),
            "rate_per_100k": (citywide_counts[y] / citywide_pop) * 100_000.0,
        }
        for y in complete_years
    ]

    denom_audit = audit_denominator_consistency(
        [r for r in rows if int(r["year"]) <= max_complete_year],
        denominator_methodology=nypd_ds.denominator_methodology,
        temporal_coverage_edtf="2019/2025",
        known_measurement_breaks=nypd_ds.known_measurement_breaks_json,
        boundary_harmonized=True,
        denominator_harmonized=True,
        strict=False,
    )

    estimates: dict[str, Any] = {
        "estimator_name": "exact_poisson_pelt_breaks",
        "complete_years": complete_years,
        "complete_year_count": len(complete_years),
        "citywide_population_2020": int(round(citywide_pop)),
        "total_complete_year_incidents_2019_2025": int(round(sum(citywide_counts.values()))),
        "citywide_annual_counts": citywide_annual_series,
        "break_indices": list(sb_city.break_indices),
        "attributed_breaks": [b.model_dump(mode="json") for b in sb_city.attributed_breaks],
        "borough_panels": borough_panels,
    }
    uncertainty: dict[str, Any] = {
        "penalty_value": sb_city.penalty_value,
        "cost_model": sb_city.cost_model,
        "min_segment_size": min_segment_size,
    }
    diagnostics: dict[str, Any] = {
        "estimator_name": "exact_poisson_pelt_breaks",
        "excluded_right_truncated_years": excluded_right_truncated_years,
        "excluded_right_truncated_incident_count": excluded_incident_count,
        "right_truncation_guard_note": (
            "Partial-year Q1-Q3 2026 NYPD observations (through 2026-09-30) are explicitly "
            "excluded prior to PELT segmentation so right-truncated 9-month counts are never "
            "misclassified as a structural decline relative to 12-month calendar years 2019-2025."
        ),
        "total_penalized_cost": sb_city.total_penalized_cost,
        "nypd_hctf_and_covid19_metadata": list(NYPD_HCTF_AND_COVID19_ADMIN_BREAKS),
        "denominator_audit": denom_audit.model_dump(mode="json"),
    }
    limitations = [
        f"Missingness regime declared on input dataset: {nypd_ds.missingness_regime} (MNAR administrative police complaints).",
        f"Source modality: {nypd_ds.source_modality}.",
        f"Right-truncation guard excluded partial year(s) {excluded_right_truncated_years} ({excluded_incident_count} complaints through Q3 2026).",
        "NYPD Hate Crime Task Force series captures strictly incidents formally classified as bias crimes by NYPD and excludes uncharged or contested cases without statutory bias charges.",
        "2020-2021 structural breaks coincide with COVID-19 lockdown mobility shifts and NYPD HCTF reporting outreach and cannot be attributed solely to underlying victimization changes without survey corroboration.",
        *denom_audit.warnings,
    ]

    run = _persist_analytical_run(
        session,
        primary_dataset=nypd_ds,
        research_question=research_question,
        method_family="PELT_BREAKS",
        epistemic_rung=AnalyticalEpistemicRung.RUNG_1_DESCRIPTIVE_OBSERVED,
        spec_ast=spec_ast,
        spec_sha256=spec_digest,
        random_seed=42,
        estimates=estimates,
        uncertainty=uncertainty,
        sensitivity={},
        diagnostics=diagnostics,
        limitations=limitations,
    )
    return run, True


# ---------------------------------------------------------------------------
# Analysis 4: NYC NYPD vs. NY State DCJS Manski Partial Identification (2019-2024)
# ---------------------------------------------------------------------------


def _materialize_nyc_nypd_vs_dcjs_manski_2019_2024(
    session: Session,
    cas: ContentAddressedStore,
    *,
    nypd_ds: StatisticalDataset,
    dcjs_ds: StatisticalDataset,
) -> tuple[AnalyticalRun, bool]:
    overlap_years = (2019, 2020, 2021, 2022, 2023, 2024)
    # BJS NCVS Hate Crime Victimization documented police non-reporting rate: 50% to 65%
    # => implied police reporting probability gamma = 1 - non_reporting_rate in [0.35, 0.50]
    bjs_non_reporting_range = (0.50, 0.65)
    gamma_grid = (0.35, 0.40, 0.45, 0.50)

    research_question = (
        "Across overlapping complete years 2019-2024 in the five New York City counties "
        "(36005, 36047, 36061, 36081, 36085), how do NYC Open Data NYPD Hate Crime Task Force "
        "complaints compare with NY State DCJS certified hate-crime counts, and what are the "
        "Charles Manski nonparametric partial-identification bounds on true victimization under "
        "documented BJS NCVS police non-reporting rates (50%-65%)?"
    )

    validated_spec = validate_analytical_spec(
        AnalyticalSpec(
            dataset_id=nypd_ds.id,
            research_question=research_question,
            # Matches existing Manski missing-data runs in multi_community_editions.py:2950
            epistemic_rung=AnalyticalEpistemicRung.RUNG_1_DESCRIPTIVE_OBSERVED,
            unit_of_analysis="city_year",
            target_inferential_level=TargetInferentialLevel.AGGREGATE_ECOLOGICAL,
            estimand_label="NYC 2019-2024 NYPD vs. NY DCJS Manski Nonparametric Partial-Identification Bounds",
            method_config=ManskiBoundsConfig(
                bound_kind="missing_data",
                outcome_col="normalized_nyc_incidence",
                observed_col=None,
                y_min=0.0,
                y_max=1.0,
                gamma_grid=gamma_grid,
            ),
            random_seed=42,
            boundary_harmonized=True,
            denominator_harmonized=True,
        ),
        dataset_unit_of_analysis="city_year",
    )

    spec_ast: dict[str, Any] = {
        **validated_spec.model_dump(mode="json"),
        "analysis_key": ANALYSIS_KEY_NYC_MANSKI_2019_2024,
        "estimator_name": "manski_nonparametric_bounds",
        "dataset_slug": nypd_ds.slug,
        "dataset_parquet_sha256": nypd_ds.parquet_sha256,
        "secondary_dataset_id": str(dcjs_ds.id),
        "secondary_dataset_slug": dcjs_ds.slug,
        "secondary_dataset_parquet_sha256": dcjs_ds.parquet_sha256,
        "overlapping_years": list(overlap_years),
        "nyc_county_fips": list(NYC_FIVE_BOROUGH_FIPS),
        "bjs_ncvs_non_reporting_rate_range": list(bjs_non_reporting_range),
        "forbid_central_point_line": True,
    }
    spec_digest = canonical_sha256(_sanitize_jcs(spec_ast))

    existing = _find_existing_run(session, dataset_id=nypd_ds.id, spec_sha256=spec_digest)
    if existing is not None:
        return existing, False

    nypd_rows = cas.read_parquet_table(nypd_ds.parquet_sha256).to_pylist()
    dcjs_rows = cas.read_parquet_table(dcjs_ds.parquet_sha256).to_pylist()

    nyc_fips_set = set(NYC_FIVE_BOROUGH_FIPS)
    overlap_set = set(overlap_years)

    nypd_by_year: dict[int, float] = {y: 0.0 for y in overlap_years}
    dcjs_by_year: dict[int, float] = {y: 0.0 for y in overlap_years}
    borough_pop_2020: dict[str, float] = {}

    for row in nypd_rows:
        fips = str(row["county_fips"]).zfill(5)
        yr = int(row["year"])
        if fips in nyc_fips_set:
            borough_pop_2020[fips] = float(row["borough_total_population_2020"])
            if yr in overlap_set:
                nypd_by_year[yr] += float(row["incident_count"])

    for row in dcjs_rows:
        fips = str(row["county_fips"]).zfill(5)
        yr = int(row["year"])
        if fips in nyc_fips_set and yr in overlap_set:
            dcjs_by_year[yr] += float(row["total_incidents"])

    nyc_pop_2020 = sum(borough_pop_2020[f] for f in NYC_FIVE_BOROUGH_FIPS if f in borough_pop_2020)

    # Annual Manski reporting-sensitivity bounds across both registries
    annual_bounds_rows: list[dict[str, Any]] = []
    for yr in overlap_years:
        nypd_cnt = nypd_by_year[yr]
        dcjs_cnt = dcjs_by_year[yr]
        obs_floor = min(nypd_cnt, dcjs_cnt)
        obs_ceiling = max(nypd_cnt, dcjs_cnt)

        mb_nypd = manski_missing_data_bounds(
            mean_observed=min(1.0, nypd_cnt / max(obs_ceiling / gamma_grid[0], 1.0)),
            p_observed=gamma_grid[0],
            y_min=0.0,
            y_max=1.0,
            observed_incidence=nypd_cnt,
            gamma_grid=gamma_grid,
        )
        mb_dcjs = manski_missing_data_bounds(
            mean_observed=min(1.0, dcjs_cnt / max(obs_ceiling / gamma_grid[0], 1.0)),
            p_observed=gamma_grid[0],
            y_min=0.0,
            y_max=1.0,
            observed_incidence=dcjs_cnt,
            gamma_grid=gamma_grid,
        )

        # Conservative Manski envelope across BOTH registries and 50%-65% BJS NCVS non-reporting
        manski_lower = obs_floor
        manski_upper_50pct = obs_ceiling / 0.50
        manski_upper_65pct = obs_ceiling / 0.35

        annual_bounds_rows.append(
            {
                "year": yr,
                "label": str(yr),
                "nypd_incidents": int(round(nypd_cnt)),
                "dcjs_incidents": int(round(dcjs_cnt)),
                "nypd_minus_dcjs_gap": int(round(nypd_cnt - dcjs_cnt)),
                "relative_registry_divergence_pct": (
                    ((nypd_cnt - dcjs_cnt) / dcjs_cnt) * 100.0 if dcjs_cnt > 0.0 else 0.0
                ),
                "nyc_population_2020": int(round(nyc_pop_2020)),
                "nypd_rate_per_100k": (nypd_cnt / nyc_pop_2020) * 100_000.0,
                "dcjs_rate_per_100k": (dcjs_cnt / nyc_pop_2020) * 100_000.0,
                "lower_bound": manski_lower,
                "upper_bound": manski_upper_65pct,
                "upper_bound_nonreporting_50pct": manski_upper_50pct,
                "upper_bound_nonreporting_65pct": manski_upper_65pct,
                "lower_bound_rate_per_100k": (manski_lower / nyc_pop_2020) * 100_000.0,
                "upper_bound_rate_per_100k": (manski_upper_65pct / nyc_pop_2020) * 100_000.0,
                "gamma_lower": gamma_grid[0],
                "gamma_upper": gamma_grid[-1],
                "nypd_underreporting_envelope": list(mb_nypd.underreporting_envelope),
                "dcjs_underreporting_envelope": list(mb_dcjs.underreporting_envelope),
            }
        )

    cum_nypd = sum(nypd_by_year.values())
    cum_dcjs = sum(dcjs_by_year.values())
    cum_obs_floor = sum(min(nypd_by_year[y], dcjs_by_year[y]) for y in overlap_years)
    cum_obs_ceiling = sum(max(nypd_by_year[y], dcjs_by_year[y]) for y in overlap_years)

    # Worst-case Manski missing-data bounds over normalized annual NYPD/DCJS incidence
    # under the conservative 65% non-reporting (p_observed = 0.35) regime
    max_annual_upper = max(r["upper_bound"] for r in annual_bounds_rows)
    mean_obs_norm = float(np.mean([nypd_by_year[y] / max_annual_upper for y in overlap_years]))
    cum_nypd_mb = manski_missing_data_bounds(
        mean_observed=mean_obs_norm,
        p_observed=gamma_grid[0],
        y_min=0.0,
        y_max=1.0,
        observed_incidence=cum_nypd,
        gamma_grid=gamma_grid,
    )
    cum_dcjs_mb = manski_missing_data_bounds(
        mean_observed=float(np.mean([dcjs_by_year[y] / max_annual_upper for y in overlap_years])),
        p_observed=gamma_grid[0],
        y_min=0.0,
        y_max=1.0,
        observed_incidence=cum_dcjs,
        gamma_grid=gamma_grid,
    )

    cum_lower = cum_obs_floor
    cum_upper = cum_obs_ceiling / gamma_grid[0]

    estimates: dict[str, Any] = {
        "estimator_name": "manski_nonparametric_bounds",
        "overlapping_years": list(overlap_years),
        "nyc_county_fips": list(NYC_FIVE_BOROUGH_FIPS),
        "nyc_population_2020": int(round(nyc_pop_2020)),
        "cumulative_nypd_incidents_2019_2024": int(round(cum_nypd)),
        "cumulative_dcjs_incidents_2019_2024": int(round(cum_dcjs)),
        "cumulative_nypd_minus_dcjs_gap": int(round(cum_nypd - cum_dcjs)),
        "lower_bound": cum_lower,
        "upper_bound": cum_upper,
        "bound_width": cum_upper - cum_lower,
        "forbid_central_point_line": True,
        "bounds": annual_bounds_rows,
        "year_by_year_comparison": annual_bounds_rows,
    }
    uncertainty: dict[str, Any] = {
        "uncertainty_semantics": "PARTIAL_IDENTIFICATION_MANSKI_BOUNDS",
        "forbid_central_point_line": True,
        "bjs_ncvs_non_reporting_rate_range": list(bjs_non_reporting_range),
        "reporting_propensity_gamma_range": [gamma_grid[0], gamma_grid[-1]],
        "underreporting_envelope_nypd_6yr": list(cum_nypd_mb.underreporting_envelope),
        "underreporting_envelope_dcjs_6yr": list(cum_dcjs_mb.underreporting_envelope),
        "worst_case_normalized_missing_bounds": {
            "lower_bound": cum_nypd_mb.lower_bound,
            "upper_bound": cum_nypd_mb.upper_bound,
            "bound_width": cum_nypd_mb.bound_width,
            "mean_observed": cum_nypd_mb.mean_observed,
            "p_observed": cum_nypd_mb.p_observed,
        },
    }
    sensitivity: dict[str, Any] = {
        "reporting_sensitivity_grid": [
            pt.model_dump(mode="json") for pt in cum_nypd_mb.reporting_sensitivity_grid
        ],
        "dcjs_reporting_sensitivity_grid": [
            pt.model_dump(mode="json") for pt in cum_dcjs_mb.reporting_sensitivity_grid
        ],
    }
    diagnostics: dict[str, Any] = {
        "estimator_name": "manski_nonparametric_bounds",
        "forbid_central_point_line": True,
        "primary_dataset_slug": nypd_ds.slug,
        "secondary_dataset_slug": dcjs_ds.slug,
        "exact_2019_parity_verified": int(round(nypd_by_year[2019])) == int(round(dcjs_by_year[2019])),
        "max_annual_nypd_dcjs_gap": max(
            abs(int(round(nypd_by_year[y] - dcjs_by_year[y]))) for y in overlap_years
        ),
        "bjs_ncvs_non_reporting_reference": (
            "Bureau of Justice Statistics National Crime Victimization Survey (NCVS) Hate Crime "
            "Victimization reports document approximately 50%-65% of hate-crime victimizations "
            "not reported to police (reporting propensity gamma in [0.35, 0.50])."
        ),
    }
    limitations = [
        "PARTIAL_IDENTIFICATION_INVARIANT: forbid_central_point_line=True; no midpoint estimate or central trend line is identified within [lower_bound, upper_bound] under MNAR underreporting.",
        "NYPD Open Data complaints and NY State DCJS certified county totals diverge modestly in 2020-2024 due to state UCR/NIBRS submission cutoffs, reclassification lags, and multi-county MTA attribution.",
        "BJS NCVS non-reporting rates (50%-65%) are national household survey benchmarks applied as parametric reporting-propensity brackets rather than NYC-specific survey sub-estimates.",
    ]

    run = _persist_analytical_run(
        session,
        primary_dataset=nypd_ds,
        research_question=research_question,
        method_family="MANSKI_BOUNDS",
        epistemic_rung=AnalyticalEpistemicRung.RUNG_1_DESCRIPTIVE_OBSERVED,
        spec_ast=spec_ast,
        spec_sha256=spec_digest,
        random_seed=42,
        estimates=estimates,
        uncertainty=uncertainty,
        sensitivity=sensitivity,
        diagnostics=diagnostics,
        limitations=limitations,
        extra_upstream_datasets=((dcjs_ds, "SECONDARY_COMPARISON_DATASET"),),
    )
    return run, True


# ---------------------------------------------------------------------------
# Analysis 5: Catalog-Wide Multi-Scale HRDAG MSE Completeness (K=3 Log-Linear)
# ---------------------------------------------------------------------------


def _materialize_catalog_hrdag_mse(
    session: Session,
    *,
    anchor_ds: StatisticalDataset,
    profiles: list[CaseClassificationProfile],
) -> tuple[AnalyticalRun, bool]:
    research_question = (
        "Using HRDAG K=3 Poisson log-linear Multiple Systems Estimation across three independent "
        "archival capture channels (Judicial/Court Records, Contemporaneous Periodical Press, and "
        "Government Commissions/Statutes), what is the estimated catchable prevalence, dark figure, "
        "and inter-list dependence structure across Sonderance's multi-scale case catalog?"
    )

    channel_names = tuple(ch.value for ch in MSE_CATALOG_CHANNELS)
    validated_spec = validate_analytical_spec(
        AnalyticalSpec(
            dataset_id=anchor_ds.id,
            research_question=research_question,
            epistemic_rung=AnalyticalEpistemicRung.RUNG_1_DESCRIPTIVE_OBSERVED,
            unit_of_analysis="catalog_case_profile",
            target_inferential_level=TargetInferentialLevel.AGGREGATE_ECOLOGICAL,
            estimand_label="HRDAG K=3 Multi-Scale Case Catalog Capture-Recapture Completeness",
            method_config=MSECaptureRecaptureConfig(
                list_columns=channel_names,
                selection_criterion="aicc",
                confidence_level=0.95,
            ),
            random_seed=42,
            boundary_harmonized=True,
            denominator_harmonized=True,
        ),
        dataset_unit_of_analysis="catalog_case_profile",
    )

    profile_set_sha256 = canonical_sha256(
        [
            {"profile_id": str(p.id), "canonical_sha256": p.canonical_sha256}
            for p in profiles
        ]
    )

    spec_ast: dict[str, Any] = {
        **validated_spec.model_dump(mode="json"),
        "analysis_key": ANALYSIS_KEY_CATALOG_HRDAG_MSE,
        "estimator_name": "hrdag_capture_recapture_mse_k3",
        "analysis_scope": "CATALOG_WIDE_CASE_CLASSIFICATION_PROFILES",
        "anchor_dataset_slug": anchor_ds.slug,
        "anchor_dataset_role": "SCHEMA_FK_AND_POPULATION_CONTEXT_ANCHOR",
        "capture_channels": list(channel_names),
        "active_profile_count": len(profiles),
        "profile_set_sha256": profile_set_sha256,
    }
    spec_digest = canonical_sha256(_sanitize_jcs(spec_ast))

    existing = _find_existing_run(session, dataset_id=anchor_ds.id, spec_sha256=spec_digest)
    if existing is not None:
        return existing, False

    vectors = [case_feature_vector_from_profile(p) for p in profiles]
    stratification = summarize_case_feature_vectors(vectors)
    matrix = extract_mse_capture_matrix(vectors, MSE_CATALOG_CHANNELS)

    cell_counter = Counter("".join(str(b) for b in row) for row in matrix)
    canonical_cells = {
        code: int(cell_counter.get(code, 0))
        for code in ("100", "010", "001", "110", "101", "011", "111")
    }
    excluded_outside_3list = len(profiles) - len(matrix)

    limitations: list[str] = [
        f"Catalog-wide MSE anchored to StatisticalDataset {anchor_ds.slug!r} ({anchor_ds.version}) for schema FK & population context while estimating strictly over {len(profiles)} active non-tombstoned CaseClassificationProfile rows.",
        f"{excluded_outside_3list} active case profile(s) are documented exclusively in channels outside the 3 selected MSE lists (e.g., oral history, community intake, or police ledger) and are excluded from the 3-list capture table.",
    ]

    try:
        mse = estimate_mse_dark_figure(
            incident_matrix=matrix,
            selection_criterion="aicc",
            confidence_level=0.95,
        )
        estimates: dict[str, Any] = {
            "estimator_name": "hrdag_capture_recapture_mse_k3",
            "identifiable": True,
            "total_catalog_profiles": len(profiles),
            "n_observed": mse.n_observed,
            "dark_figure_estimate": mse.dark_figure_estimate,
            "total_prevalence_estimate": mse.total_prevalence_estimate,
            "completeness_estimate": mse.completeness_estimate,
            "interaction_terms": dict(mse.interaction_terms),
        }
        uncertainty: dict[str, Any] = {
            "std_error": mse.std_error,
            "ci_lower": mse.ci_lower,
            "ci_upper": mse.ci_upper,
            "ci_95": [mse.ci_lower, mse.ci_upper],
            "confidence_level": mse.confidence_level,
        }
        diagnostics: dict[str, Any] = {
            "estimator_name": "hrdag_capture_recapture_mse_k3",
            "identifiable": True,
            "selected_model": mse.selected_model,
            "selection_criterion": mse.selection_criterion,
            "candidate_models": list(mse.candidate_models_summary),
            "capture_channels": list(channel_names),
            "capture_cell_counts": canonical_cells,
            "profiles_excluded_from_3list_window": excluded_outside_3list,
            "anchor_dataset_slug": anchor_ds.slug,
            "corpus_stratification": stratification.model_dump(mode="json"),
        }
        limitations.extend(mse.warnings)
    except MSEUnidentifiableSparsityError as exc:
        estimates = {
            "estimator_name": "hrdag_capture_recapture_mse_k3",
            "identifiable": False,
            "total_catalog_profiles": len(profiles),
            "n_observed": float(len(matrix)),
            "dark_figure_estimate": None,
            "total_prevalence_estimate": None,
            "completeness_estimate": None,
            "interaction_terms": {},
        }
        uncertainty = {
            "std_error": None,
            "ci_lower": None,
            "ci_upper": None,
            "confidence_level": 0.95,
        }
        diagnostics = {
            "estimator_name": "hrdag_capture_recapture_mse_k3",
            "identifiable": False,
            "unidentifiable_sparsity_error": str(exc),
            "capture_channels": list(channel_names),
            "capture_cell_counts": canonical_cells,
            "profiles_excluded_from_3list_window": excluded_outside_3list,
            "anchor_dataset_slug": anchor_ds.slug,
            "corpus_stratification": stratification.model_dump(mode="json"),
        }
        limitations.append(
            f"MSE_UNIDENTIFIABLE_SPARSITY_ABSTENTION (Fienberg & Rinaldo 2012): {exc}"
        )

    run = _persist_analytical_run(
        session,
        primary_dataset=anchor_ds,
        research_question=research_question,
        method_family="MSE_CAPTURE_RECAPTURE",
        epistemic_rung=AnalyticalEpistemicRung.RUNG_1_DESCRIPTIVE_OBSERVED,
        spec_ast=spec_ast,
        spec_sha256=spec_digest,
        random_seed=42,
        estimates=estimates,
        uncertainty=uncertainty,
        sensitivity={},
        diagnostics=diagnostics,
        limitations=limitations,
        primary_derivation_role="CONTEXT_ANCHOR_DATASET",
        extra_upstream_case_profiles=tuple(profiles),
    )
    return run, True


# ---------------------------------------------------------------------------
# Analysis 6: 51-Jurisdiction Synthetic DiD + E-Value & Rosenbaum Gamma (2010-2025)
# ---------------------------------------------------------------------------


def _materialize_state_51_synthetic_did_2010_2025(
    session: Session,
    cas: ContentAddressedStore,
    *,
    policy_ds: StatisticalDataset,
) -> tuple[AnalyticalRun, bool]:
    research_question = (
        "Using Arkhangelsky et al. (2021) Synthetic Difference-in-Differences on the live-harvested "
        "FBI CDE 50-state + D.C. panel (2010-2025), how did 2019 state hate-crime reporting & "
        "bias-response statutes (NJ, OR, UT, WA) affect reported incident rates per 100,000 "
        "compared to the 40 never-treated donor jurisdictions, and how robust is the estimate "
        "under VanderWeele-Ding E-values, Rosenbaum Gamma, and Cinelli-Hazlett OVB bounds?"
    )
    validated_spec = validate_analytical_spec(
        AnalyticalSpec(
            dataset_id=policy_ds.id,
            research_question=research_question,
            epistemic_rung=AnalyticalEpistemicRung.RUNG_4_IDENTIFIED_OR_BOUNDED_CAUSAL,
            unit_of_analysis="state-year",
            target_inferential_level=TargetInferentialLevel.INSTITUTIONAL_POLICY,
            estimand_label="Synthetic DiD ATT of 2019 State Hate-Crime Reporting Statutes (2010-2025)",
            treatment_variable="mandatory_reporting_audit_statute",
            institutional_mechanism=(
                "2019 statutory bias-reporting hotlines, multilingual intake mandates, and "
                "law-enforcement NIBRS audit provisions (NJ, OR, UT, WA vs. 40 never-treated states)"
            ),
            method_config=SyntheticDidConfig(
                unit_col="unit_id",
                time_col="year",
                outcome_col="outcome",
                treatment_col="mandatory_reporting_audit_statute",
                se_method="placebo",
                max_placebo_draws=120,
                institutional_mechanism=(
                    "State statutory bias-reporting and NIBRS compliance reform (2019 cohort)"
                ),
            ),
            random_seed=42,
            boundary_harmonized=True,
            denominator_harmonized=True,
        ),
        dataset_unit_of_analysis="state-year",
    )

    spec_ast: dict[str, Any] = {
        **validated_spec.model_dump(mode="json"),
        "analysis_key": ANALYSIS_KEY_STATE_SDID_2010_2025,
        "estimator_name": "arkhangelsky_2021_synthetic_did_with_formal_sensitivity",
        "dataset_slug": policy_ds.slug,
        "dataset_parquet_sha256": policy_ds.parquet_sha256,
        "treated_cohort_year": 2019,
    }
    spec_digest = canonical_sha256(_sanitize_jcs(spec_ast))
    existing = _find_existing_run(session, dataset_id=policy_ds.id, spec_sha256=spec_digest)
    if existing is not None:
        return existing, False

    rows = cas.read_parquet_table(policy_ds.parquet_sha256).to_pylist()
    # Build balanced block-adoption panel: 2019 adopters (NJ, OR, UT, WA) vs. 40 never-treated donors
    sdid_rows: list[dict[str, Any]] = []
    treated_units_2019: set[str] = set()
    control_units: set[str] = set()
    all_treated_by_unit: dict[str, list[dict[str, Any]]] = {}
    control_by_region_year: dict[tuple[str, int], list[float]] = {}

    for r in rows:
        ft = int(r.get("first_treat", 0))
        uid = str(r["unit_id"])
        yr = int(r["year"])
        out_val = float(r["outcome"])
        reg = str(r.get("census_region_code", "ALL"))
        if ft == 0:
            control_units.add(uid)
            control_by_region_year.setdefault((reg, yr), []).append(out_val)
            sdid_rows.append(
                {
                    "unit_id": uid,
                    "year": yr,
                    "outcome": out_val,
                    "mandatory_reporting_audit_statute": 0,
                }
            )
        else:
            all_treated_by_unit.setdefault(uid, []).append(r)
            if ft == 2019:
                treated_units_2019.add(uid)
                sdid_rows.append(
                    {
                        "unit_id": uid,
                        "year": yr,
                        "outcome": out_val,
                        "mandatory_reporting_audit_statute": 1 if yr >= 2019 else 0,
                    }
                )

    sd = synthetic_did(
        sdid_rows,
        unit_col="unit_id",
        time_col="year",
        outcome_col="outcome",
        treatment_col="mandatory_reporting_audit_statute",
        se_method="placebo",
        max_placebo_draws=120,
        random_seed=42,
    )

    df_sd = max(2, sd.n_control_units + sd.n_treated_units - 2)
    ovb = cinelli_hazlett_ovb_bounds(sd.t_stat, df_sd)

    # Risk ratio relative to SDID synthetic counterfactual post-period rate for VanderWeele-Ding E-value
    treated_post_vals = [
        float(r["outcome"])
        for r in sdid_rows
        if r["unit_id"] in treated_units_2019 and int(r["year"]) >= 2019
    ]
    tr_post_mean = float(np.mean(treated_post_vals)) if treated_post_vals else 1.0
    counterfactual_mean = max(0.25, tr_post_mean - sd.att)
    rr_point = max(0.1, tr_post_mean / counterfactual_mean)
    rr_low = max(0.1, (counterfactual_mean + sd.ci_lower) / counterfactual_mean)
    rr_high = max(rr_low, (counterfactual_mean + sd.ci_upper) / counterfactual_mean)
    e_val = vanderweele_ding_evalue(rr_point, ci_lower=rr_low, ci_upper=rr_high)

    # Rosenbaum (2002) Gamma matched-pair sensitivity across all 11 treated states vs. regional never-treated mean
    pair_diffs: list[float] = []
    for _uid, u_rows in sorted(all_treated_by_unit.items()):
        ft = int(u_rows[0]["first_treat"])
        reg = str(u_rows[0].get("census_region_code", "ALL"))
        pre_tr = [float(x["outcome"]) for x in u_rows if int(x["year"]) < ft]
        post_tr = [float(x["outcome"]) for x in u_rows if int(x["year"]) >= ft]
        pre_co = [
            float(np.mean(control_by_region_year[(reg, int(x["year"]))]))
            for x in u_rows
            if int(x["year"]) < ft and (reg, int(x["year"])) in control_by_region_year
        ]
        post_co = [
            float(np.mean(control_by_region_year[(reg, int(x["year"]))]))
            for x in u_rows
            if int(x["year"]) >= ft and (reg, int(x["year"])) in control_by_region_year
        ]
        if pre_tr and post_tr and pre_co and post_co:
            pair_diffs.append(
                (float(np.mean(post_tr)) - float(np.mean(pre_tr)))
                - (float(np.mean(post_co)) - float(np.mean(pre_co)))
            )
    rosenbaum = rosenbaum_gamma_sensitivity(pair_diffs)

    top_donors = sorted(sd.unit_weights.items(), key=lambda kv: -kv[1])[:8]
    estimates: dict[str, Any] = {
        "estimator_name": "arkhangelsky_2021_synthetic_did",
        "att": sd.att,
        "simple_did_estimate": sd.simple_did_estimate,
        "treated_post_mean_rate": tr_post_mean,
        "synthetic_counterfactual_rate": counterfactual_mean,
        "implied_rate_ratio": rr_point,
        "treated_units": sorted(treated_units_2019),
        "n_treated_units": sd.n_treated_units,
        "n_control_units": sd.n_control_units,
        "n_pre_periods": sd.n_pre_periods,
        "n_post_periods": sd.n_post_periods,
        "top_donor_weights": [{"unit_id": k, "weight": v} for k, v in top_donors],
        "unit_weights": dict(sd.unit_weights),
        "time_weights": dict(sd.time_weights),
    }
    uncertainty: dict[str, Any] = {
        "std_error": sd.std_error,
        "t_stat": sd.t_stat,
        "ci_lower": sd.ci_lower,
        "ci_upper": sd.ci_upper,
        "se_method_used": sd.se_method_used,
    }
    sensitivity: dict[str, Any] = {
        "cinelli_hazlett_ovb": ovb.model_dump(mode="json"),
        "vanderweele_ding_evalue": e_val.model_dump(mode="json"),
        "rosenbaum_gamma": rosenbaum.model_dump(mode="json"),
    }
    diagnostics: dict[str, Any] = {
        "estimator_name": "arkhangelsky_2021_synthetic_did",
        "pre_treatment_alignment_rmse": sd.pre_treatment_alignment_rmse,
        "zeta_unit_reg": sd.zeta_unit_reg,
        "zeta_time_reg": sd.zeta_time_reg,
        "rosenbaum_matched_treated_states": len(pair_diffs),
        "rosenbaum_critical_gamma": rosenbaum.critical_breakdown_gamma,
        "e_value_point": e_val.e_value_point,
        "e_value_ci": e_val.e_value_ci,
    }
    limitations: list[str] = [
        "MEASUREMENT_CONFOUNDING_CAUTION: Observed ATT on FBI CDE police-reported rates conflates "
        "improved statutory agency/multilingual reporting compliance (p_it increase) with any true "
        "change in latent victimization (Y*_it); a positive ATT reflects recorded capture expansion "
        "rather than necessarily higher underlying hate violence.",
        f"Block-adoption SDID isolates the 2019 statutory cohort ({sorted(treated_units_2019)}) "
        f"against {sd.n_control_units} never-treated donor jurisdictions; Rosenbaum Gamma tests "
        f"all {len(pair_diffs)} 2019-2023 treated states matched to regional never-treated averages.",
        "2021 FBI SRS-to-NIBRS transition depressed national agency coverage; interpret post-2021 "
        "rate ratios alongside the Callaway-Sant'Anna HonestDiD sensitivity fan.",
    ]

    run = _persist_analytical_run(
        session,
        primary_dataset=policy_ds,
        research_question=research_question,
        method_family="SYNTHETIC_DID",
        epistemic_rung=AnalyticalEpistemicRung.RUNG_4_IDENTIFIED_OR_BOUNDED_CAUSAL,
        spec_ast=spec_ast,
        spec_sha256=spec_digest,
        random_seed=42,
        estimates=estimates,
        uncertainty=uncertainty,
        sensitivity=sensitivity,
        diagnostics=diagnostics,
        limitations=limitations,
    )
    return run, True


# ---------------------------------------------------------------------------
# Analysis 7: CA DOJ 300-Month Hawkes Clustering + Reporting-Shock Falsification
# ---------------------------------------------------------------------------


def _materialize_ca_doj_hawkes_shock_falsification(
    session: Session,
    cas: ContentAddressedStore,
    *,
    ca_monthly_ds: StatisticalDataset,
) -> tuple[AnalyticalRun, bool]:
    research_question = (
        "Does the live-harvested 300-month California DOJ OpenJustice anti-Asian hate-crime "
        "time series (2001-01 to 2025-12) exhibit genuine self-exciting temporal clustering "
        "(Hawkes branching ratio alpha), or is apparent clustering confounded by exogenous "
        "2020-2021 pandemic shocks and 2021-2023 CIBRS / AB 485 administrative reporting breaks?"
    )
    validated_spec = validate_analytical_spec(
        AnalyticalSpec(
            dataset_id=ca_monthly_ds.id,
            research_question=research_question,
            epistemic_rung=AnalyticalEpistemicRung.RUNG_2_CONDITIONAL_ASSOCIATION,
            unit_of_analysis="state_month",
            target_inferential_level=TargetInferentialLevel.AGGREGATE_ECOLOGICAL,
            estimand_label="CA DOJ 300-Month Hawkes Clustering & Reporting-Shock Falsification",
            method_config=HawkesContagionConfig(
                timestamp_col="month_index",
                covariate_cols=("covid_2020_2021_shock", "ca_ab485_cibrs_regime"),
                horizon_start=0.0,
                horizon_end=300.0,
            ),
            random_seed=42,
            boundary_harmonized=True,
            denominator_harmonized=True,
        ),
        dataset_unit_of_analysis="state_month",
    )

    spec_ast: dict[str, Any] = {
        **validated_spec.model_dump(mode="json"),
        "analysis_key": ANALYSIS_KEY_CA_HAWKES_SHOCK_FALSIFICATION,
        "estimator_name": "hawkes_ozaki_with_reporting_shock_falsification",
        "dataset_slug": ca_monthly_ds.slug,
        "dataset_parquet_sha256": ca_monthly_ds.parquet_sha256,
        "series_column": "anti_asian",
    }
    spec_digest = canonical_sha256(_sanitize_jcs(spec_ast))
    existing = _find_existing_run(session, dataset_id=ca_monthly_ds.id, spec_sha256=spec_digest)
    if existing is not None:
        return existing, False

    rows = sorted(
        cas.read_parquet_table(ca_monthly_ds.parquet_sha256).to_pylist(),
        key=lambda r: int(r["month_index"]),
    )
    # Deterministic sub-month event times within each month bin [m, m+1)
    timestamps_all: list[float] = []
    covs_all: list[list[float]] = []
    timestamps_pre2020: list[float] = []
    timestamps_post2020: list[float] = []
    annual_totals: dict[int, float] = {}
    covid_months_count = 0.0
    ab485_months_count = 0.0

    for r in rows:
        m_idx = int(r["month_index"])
        yr = int(r["year"])
        mo = int(r["month"])
        cnt = int(r.get("anti_asian", 0))
        annual_totals[yr] = annual_totals.get(yr, 0.0) + float(cnt)
        is_covid_shock = 1.0 if ((yr == 2020 and mo >= 3) or yr == 2021) else 0.0
        is_ab485_regime = 1.0 if yr >= 2021 else 0.0
        covid_months_count += is_covid_shock
        ab485_months_count += is_ab485_regime
        for k in range(cnt):
            t_ev = float(m_idx) + (k + 0.5) / float(cnt)
            timestamps_all.append(t_ev)
            covs_all.append([is_covid_shock, is_ab485_regime])
            if yr < 2020:
                timestamps_pre2020.append(t_ev)
            else:
                timestamps_post2020.append(t_ev)

    horizon_end = float(len(rows))
    hk_unadj = fit_hawkes_contagion_process(
        timestamps_all,
        horizon_start=0.0,
        horizon_end=horizon_end,
    )
    hk_shock_adj = fit_hawkes_contagion_process(
        timestamps_all,
        horizon_start=0.0,
        horizon_end=horizon_end,
        covariates_at_events=covs_all,
        covariate_integrals=[covid_months_count, ab485_months_count],
    )
    hk_pre2020 = fit_hawkes_contagion_process(
        timestamps_pre2020,
        horizon_start=0.0,
        horizon_end=228.0,  # 2001-01 through 2019-12 (19 * 12 = 228 months)
    )
    hk_post2020 = fit_hawkes_contagion_process(
        timestamps_post2020,
        horizon_start=228.0,
        horizon_end=horizon_end,
    )

    # Mandatory PELT structural break falsification overlay on annual totals (2001-2025)
    years_sorted = sorted(annual_totals.keys())
    pelt_overlay = detect_and_attribute_structural_breaks(
        values=[annual_totals[y] for y in years_sorted],
        periods=years_sorted,
        known_admin_breaks=ca_monthly_ds.known_measurement_breaks_json,
        cost_model="poisson_deviance",
        min_segment_size=2,
    )

    alpha_delta = hk_unadj.branching_ratio_alpha - hk_shock_adj.branching_ratio_alpha
    exogenous_eta_sum = float(sum(hk_shock_adj.exogenous_weights_eta))
    shock_confounding_detected = (
        abs(alpha_delta) >= 0.05
        or exogenous_eta_sum > 0.5
        or len(pelt_overlay.attributed_breaks) > 0
    )

    estimates: dict[str, Any] = {
        "estimator_name": "hawkes_ozaki_with_reporting_shock_falsification",
        "n_anti_asian_events_2001_2025": len(timestamps_all),
        "n_months": len(rows),
        "unadjusted_branching_ratio_alpha": hk_unadj.branching_ratio_alpha,
        "shock_adjusted_branching_ratio_alpha": hk_shock_adj.branching_ratio_alpha,
        "alpha_reduction_from_shock_controls": alpha_delta,
        "shock_adjusted_baseline_mu0": hk_shock_adj.baseline_mu0,
        "exogenous_shock_weights_eta": {
            "covid_2020_2021_shock": hk_shock_adj.exogenous_weights_eta[0],
            "ca_ab485_cibrs_regime": hk_shock_adj.exogenous_weights_eta[1],
        },
        "pre_2020_baseline_alpha": hk_pre2020.branching_ratio_alpha,
        "post_2020_regime_alpha": hk_post2020.branching_ratio_alpha,
        "shock_adjusted_decay_rate_beta": hk_shock_adj.decay_rate_beta,
        "shock_adjusted_half_life_months": hk_shock_adj.half_life,
        "shock_adjusted_cluster_multiplier": hk_shock_adj.cluster_size_multiplier,
        "reporting_shock_confounding_detected": shock_confounding_detected,
    }
    uncertainty: dict[str, Any] = {
        "unadjusted_aic": hk_unadj.aic,
        "shock_adjusted_aic": hk_shock_adj.aic,
        "aic_improvement_with_shock_controls": hk_unadj.aic - hk_shock_adj.aic,
        "unadjusted_log_likelihood": hk_unadj.log_likelihood,
        "shock_adjusted_log_likelihood": hk_shock_adj.log_likelihood,
    }
    diagnostics: dict[str, Any] = {
        "estimator_name": "hawkes_ozaki_with_reporting_shock_falsification",
        "meyer_ks_unadjusted": hk_unadj.meyer_ks_statistic,
        "meyer_ks_pvalue_unadjusted": hk_unadj.meyer_ks_pvalue,
        "meyer_ks_shock_adjusted": hk_shock_adj.meyer_ks_statistic,
        "meyer_ks_pvalue_shock_adjusted": hk_shock_adj.meyer_ks_pvalue,
        "pre_2020_n_events": hk_pre2020.n_events,
        "post_2020_n_events": hk_post2020.n_events,
        "pelt_annual_break_years": [b.break_period for b in pelt_overlay.attributed_breaks],
        "pelt_attributed_breaks": [b.model_dump(mode="json") for b in pelt_overlay.attributed_breaks],
        "converged_unadjusted": hk_unadj.converged,
        "converged_shock_adjusted": hk_shock_adj.converged,
    }
    limitations: list[str] = [
        "MANDATORY_REPORTING_SHOCK_FALSIFICATION: Administrative monthly police totals combine "
        "true incident clustering with exogenous reporting/outreach shocks (2020-2021 COVID "
        "visibility + California CIBRS/AB 485 expansion). Unadjusted alpha MUST NEVER be "
        "interpreted as social contagion without comparing against the shock-adjusted and "
        "pre-2020 stationary baseline fits.",
        "Within-month event timestamps are deterministically spaced across each calendar month "
        "(because CA DOJ public microdata strips exact day-of-month/address PII), so sub-month "
        "burstiness is smoothed while multi-month clustering remains identifiable.",
    ]

    run = _persist_analytical_run(
        session,
        primary_dataset=ca_monthly_ds,
        research_question=research_question,
        method_family="HAWKES_CONTAGION",
        epistemic_rung=AnalyticalEpistemicRung.RUNG_2_CONDITIONAL_ASSOCIATION,
        spec_ast=spec_ast,
        spec_sha256=spec_digest,
        random_seed=42,
        estimates=estimates,
        uncertainty=uncertainty,
        sensitivity={},
        diagnostics=diagnostics,
        limitations=limitations,
    )
    return run, True


# ---------------------------------------------------------------------------
# Analysis 8: CA + NY 120-County Duncan & Davis (1953) 2x2 Ecological Bounds
# ---------------------------------------------------------------------------


def _materialize_ca_ny_120county_duncan_davis_2024(
    session: Session,
    cas: ContentAddressedStore,
    *,
    county_panel_ds: StatisticalDataset,
) -> tuple[AnalyticalRun, bool]:
    research_question = (
        "Across all 120 California and New York counties (2024 CA DOJ + NY State DCJS panel), "
        "what are the exact deterministic Duncan & Davis (1953) 2x2 ecological bounds bracketing "
        "anti-Asian reported hate-crime incidence shares without invoking Robinson (1950) "
        "ecological-fallacy extrapolations?"
    )
    validated_spec = validate_analytical_spec(
        AnalyticalSpec(
            dataset_id=county_panel_ds.id,
            research_question=research_question,
            epistemic_rung=AnalyticalEpistemicRung.RUNG_1_DESCRIPTIVE_OBSERVED,
            unit_of_analysis="county_year",
            target_inferential_level=TargetInferentialLevel.AGGREGATE_ECOLOGICAL,
            estimand_label="CA+NY 120-County Deterministic Duncan-Davis 2x2 Ecological Bounds (2024)",
            method_config=DuncanDavisBoundsConfig(
                group_share_col="asian_pop_share",
                outcome_rate_col="anti_asian_incident_share",
                population_col="population",
            ),
            random_seed=42,
            boundary_harmonized=True,
            denominator_harmonized=True,
        ),
        dataset_unit_of_analysis="county_year",
    )

    spec_ast: dict[str, Any] = {
        **validated_spec.model_dump(mode="json"),
        "analysis_key": ANALYSIS_KEY_CA_NY_DUNCAN_DAVIS_2024,
        "estimator_name": "duncan_davis_1953_ecological_bounds",
        "dataset_slug": county_panel_ds.slug,
        "dataset_parquet_sha256": county_panel_ds.parquet_sha256,
    }
    spec_digest = canonical_sha256(_sanitize_jcs(spec_ast))
    existing = _find_existing_run(session, dataset_id=county_panel_ds.id, spec_sha256=spec_digest)
    if existing is not None:
        return existing, False

    rows = cas.read_parquet_table(county_panel_ds.parquet_sha256).to_pylist()
    eligible_rows: list[dict[str, Any]] = []
    group_shares: list[float] = []
    outcome_rates: list[float] = []
    pops: list[float] = []

    for r in rows:
        pop = float(r.get("population", 0.0))
        asian_pop = float(r.get("asian_alone_pop_2020", 0.0))
        tot_inc = float(r.get("incident_count", r.get("count", 0.0)))
        aa_inc = float(r.get("anti_asian_incidents", 0.0))
        if pop <= 0.0 or asian_pop <= 0.0 or asian_pop >= pop or tot_inc <= 0.0:
            continue
        x_share = asian_pop / pop
        t_rate = min(1.0, max(0.0, aa_inc / tot_inc))
        eligible_rows.append(r)
        group_shares.append(x_share)
        outcome_rates.append(t_rate)
        pops.append(pop)

    dd = duncan_davis_ecological_bounds(
        group_shares=group_shares,
        outcome_rates=outcome_rates,
        populations=pops,
    )

    # Top 12 counties by population for inspectable unit-level bounds table
    paired_units: list[dict[str, Any]] = [
        {
            "fips": str(r["fips"]),
            "geography_name": str(r["geography_name"]),
            "state_abbr": str(r["state_abbr"]),
            "population": int(round(float(r["population"]))),
            "incident_count": int(round(float(r.get("incident_count", r.get("count", 0))))),
            "anti_asian_incidents": int(round(float(r.get("anti_asian_incidents", 0)))),
            "group_share_x": ub.group_share_x,
            "outcome_rate_t": ub.outcome_rate_t,
            "beta_group_lower": ub.beta_group_lower,
            "beta_group_upper": ub.beta_group_upper,
            "beta_complement_lower": ub.beta_complement_lower,
            "beta_complement_upper": ub.beta_complement_upper,
        }
        for r, ub in zip(eligible_rows, dd.unit_bounds, strict=True)
    ]
    paired_units.sort(key=lambda u: -int(u["population"]))

    estimates: dict[str, Any] = {
        "estimator_name": "duncan_davis_1953_ecological_bounds",
        "total_counties_in_panel": len(rows),
        "counties_with_nonzero_incidents": len(eligible_rows),
        "aggregate_group_lower": dd.aggregate_group_lower,
        "aggregate_group_upper": dd.aggregate_group_upper,
        "aggregate_complement_lower": dd.aggregate_complement_lower,
        "aggregate_complement_upper": dd.aggregate_complement_upper,
        "top_counties_bounds": paired_units[:15],
    }
    uncertainty: dict[str, Any] = {
        "uncertainty_semantics": "PARTIAL_IDENTIFICATION_MANSKI_BOUNDS",
        "forbid_central_point_line": True,
        "aggregate_group_bound_width": dd.aggregate_group_upper - dd.aggregate_group_lower,
        "aggregate_complement_bound_width": (
            dd.aggregate_complement_upper - dd.aggregate_complement_lower
        ),
    }
    diagnostics: dict[str, Any] = {
        "estimator_name": "duncan_davis_1953_ecological_bounds",
        "anti_stigma_robinson_1950_guard": True,
        "zero_incident_counties_excluded": len(rows) - len(eligible_rows),
    }
    limitations: list[str] = [
        "ECOLOGICAL_FALLACY_GUARD (Robinson 1950; Duncan & Davis 1953): These deterministic 2x2 "
        "accounting bounds strictly bracket cross-level reporting ratios from aggregate county "
        "marginals with forbid_central_point_line=True. They cannot be collapsed to a single "
        "point estimate or extrapolated to individual perpetrator/victim behavior.",
        "CA DOJ OpenJustice and NY State DCJS operate under distinct state statutory reporting "
        "frameworks; aggregate bounds summarize observed 2024 county marginals only.",
    ]

    run = _persist_analytical_run(
        session,
        primary_dataset=county_panel_ds,
        research_question=research_question,
        method_family="DUNCAN_DAVIS_ECOLOGICAL_BOUNDS",
        epistemic_rung=AnalyticalEpistemicRung.RUNG_1_DESCRIPTIVE_OBSERVED,
        spec_ast=spec_ast,
        spec_sha256=spec_digest,
        random_seed=42,
        estimates=estimates,
        uncertainty=uncertainty,
        sensitivity={},
        diagnostics=diagnostics,
        limitations=limitations,
    )
    return run, True


# ---------------------------------------------------------------------------
# Analysis 9: NY 62-County Riebler (2016) BYM2 Spatial Empirical Bayes (2024)
# ---------------------------------------------------------------------------


def _materialize_ny_62_county_bym2_2024(
    session: Session,
    cas: ContentAddressedStore,
    *,
    dcjs_ds: StatisticalDataset,
    census_ds: StatisticalDataset | None,
    eb_run: AnalyticalRun | None,
) -> tuple[AnalyticalRun, bool]:
    research_question = (
        "How does Riebler et al. (2016) BYM2 Spatial Empirical Bayes smoothing (combining "
        "scaled ICAR Queen-neighbor pooling with unstructured heterogeneity) compare against "
        "unstructured Clayton-Kaldor Empirical Bayes across all 62 New York counties in 2024?"
    )
    validated_spec = validate_analytical_spec(
        AnalyticalSpec(
            dataset_id=dcjs_ds.id,
            research_question=research_question,
            epistemic_rung=AnalyticalEpistemicRung.RUNG_1_DESCRIPTIVE_OBSERVED,
            unit_of_analysis="county_year",
            target_inferential_level=TargetInferentialLevel.AGGREGATE_ECOLOGICAL,
            estimand_label="NY 62-County 2024 BYM2 Spatial Empirical Bayes (ICAR + Unstructured)",
            method_config=Bym2SpatialEbConfig(
                unit_col="county_fips",
                count_col="total_incidents",
                population_col="population_2020",
                rate_multiplier=100_000.0,
                credible_level=0.95,
            ),
            random_seed=42,
            boundary_harmonized=True,
            denominator_harmonized=True,
        ),
        dataset_unit_of_analysis="county_year",
    )

    spec_ast: dict[str, Any] = {
        **validated_spec.model_dump(mode="json"),
        "analysis_key": ANALYSIS_KEY_NY_BYM2_2024,
        "estimator_name": "riebler_2016_bym2_spatial_eb_laplace",
        "dataset_slug": dcjs_ds.slug,
        "dataset_parquet_sha256": dcjs_ds.parquet_sha256,
        "target_year": 2024,
        "county_universe_count": 62,
        "denominator_dataset_slug": census_ds.slug if census_ds is not None else None,
        "denominator_dataset_parquet_sha256": (
            census_ds.parquet_sha256 if census_ds is not None else None
        ),
    }
    spec_digest = canonical_sha256(_sanitize_jcs(spec_ast))
    existing = _find_existing_run(session, dataset_id=dcjs_ds.id, spec_sha256=spec_digest)
    if existing is not None:
        return existing, False

    dcjs_rows = cas.read_parquet_table(dcjs_ds.parquet_sha256).to_pylist()
    county_fips_sorted = sorted(NY_62_COUNTY_CONTIGUITY_ADJACENCY.keys())

    county_pop: dict[str, float] = {}
    county_names: dict[str, str] = {}
    if census_ds is not None:
        census_rows = cas.read_parquet_table(census_ds.parquet_sha256).to_pylist()
        for row in census_rows:
            if str(row.get("state_fips", "")).zfill(2) == "36" and int(row["census_year"]) == 2020:
                fips = str(row["county_fips"]).zfill(5)
                county_pop[fips] = float(row["total_population"])
                county_names[fips] = str(row["county_name"])

    for row in dcjs_rows:
        fips = str(row["county_fips"]).zfill(5)
        if fips not in county_names:
            county_names[fips] = str(row["county_name"])
        if fips not in county_pop:
            county_pop[fips] = float(row["county_total_population"])

    counts_2024: dict[str, float] = {fips: 0.0 for fips in county_fips_sorted}
    for row in dcjs_rows:
        if int(row["year"]) == 2024:
            fips = str(row["county_fips"]).zfill(5)
            if fips in counts_2024:
                counts_2024[fips] += float(row["total_incidents"])

    weights = build_spatial_weights(
        unit_ids=county_fips_sorted,
        neighbors_map=NY_62_COUNTY_CONTIGUITY_ADJACENCY,
    )
    bym2 = spatial_bym2_eb_shrinkage(
        unit_ids=county_fips_sorted,
        counts=[counts_2024[f] for f in county_fips_sorted],
        populations=[county_pop[f] for f in county_fips_sorted],
        weights=weights,
        rate_multiplier=100_000.0,
        credible_level=0.95,
        unit_of_analysis="county_year",
        target_inferential_level=TargetInferentialLevel.AGGREGATE_ECOLOGICAL,
    )

    unit_records = [
        {
            "unit_id": u.unit_id,
            "county_fips": u.unit_id,
            "county_name": county_names.get(u.unit_id, u.unit_id),
            "count": int(round(u.count)),
            "population": int(round(u.population)),
            "crude_rate": u.crude_rate,
            "unstructured_eb_rate": u.unstructured_eb_rate,
            "shrunk_rate": u.bym2_shrunk_rate,
            "bym2_shrunk_rate": u.bym2_shrunk_rate,
            "structured_spatial_effect": u.structured_spatial_effect,
            "unstructured_effect": u.unstructured_effect,
            "neighbor_crude_rate_lag": u.neighbor_crude_rate_lag,
            "ci_lower": u.ci_lower,
            "ci_upper": u.ci_upper,
            "shrinkage_weight": u.effective_shrinkage_weight,
        }
        for u in bym2.units
    ]

    estimates: dict[str, Any] = {
        "estimator_name": bym2.estimator_name,
        "global_reference_rate": bym2.global_reference_rate,
        "spatial_mixing_rho": bym2.spatial_mixing_rho,
        "total_precision_tau": bym2.total_precision_tau,
        "intercept_mu": bym2.intercept_mu,
        "units": unit_records,
    }
    uncertainty: dict[str, Any] = {
        "credible_level": bym2.credible_level,
        "uncertainty_semantics": "BAYESIAN_CREDIBLE_DISTRIBUTION",
    }
    diagnostics: dict[str, Any] = {
        "estimator_name": bym2.estimator_name,
        "marginal_log_likelihood": bym2.marginal_log_likelihood,
        "crude_rate_variance": bym2.crude_rate_variance,
        "unstructured_eb_rate_variance": bym2.unstructured_eb_rate_variance,
        "bym2_rate_variance": bym2.bym2_rate_variance,
        "max_abs_rate_diff_vs_unstructured": bym2.max_abs_rate_diff_vs_unstructured,
        "island_units": list(bym2.island_units),
        "anti_stigma_ecological_disclaimer": ANTI_STIGMA_ECOLOGICAL_DISCLAIMER,
    }
    extra_datasets: tuple[tuple[StatisticalDataset, str], ...] = (
        ((census_ds, "POPULATION_DENOMINATOR_DATASET"),) if census_ds is not None else ()
    )
    extra_runs: tuple[tuple[AnalyticalRun, str], ...] = (
        ((eb_run, "UNSTRUCTURED_EB_BENCHMARK"),) if eb_run is not None else ()
    )

    run = _persist_analytical_run(
        session,
        primary_dataset=dcjs_ds,
        research_question=research_question,
        method_family="BYM2_SPATIAL_EB",
        epistemic_rung=AnalyticalEpistemicRung.RUNG_1_DESCRIPTIVE_OBSERVED,
        spec_ast=spec_ast,
        spec_sha256=spec_digest,
        random_seed=42,
        estimates=estimates,
        uncertainty=uncertainty,
        sensitivity={},
        diagnostics=diagnostics,
        limitations=list(bym2.warnings),
        extra_upstream_datasets=extra_datasets,
        extra_upstream_runs=extra_runs,
    )
    return run, True


# ---------------------------------------------------------------------------
# Analysis 10: 4-List HRDAG Bayesian Model Averaging MSE (Historical Massacres)
# ---------------------------------------------------------------------------


def _materialize_massacre_4list_bma_mse(
    session: Session,
    cas: ContentAddressedStore,
    *,
    massacre_ds: StatisticalDataset,
) -> tuple[AnalyticalRun, bool]:
    research_question = (
        "Using 4-list HRDAG Bayesian Model Averaging (BMA) over decomposable/pairwise log-linear "
        "graphs across Press, Official Commission, Municipal/Coroner Registry, and Hospital/Red Cross "
        "primary rosters (1885 Rock Springs, 1919 Elaine, 1921 Tulsa, 1923 Rosewood), what are the "
        "posterior model weights, interaction inclusion probabilities, and mixture 95% credible "
        "intervals for undocumented casualties?"
    )
    list_cols = (
        "list_press",
        "list_commission",
        "list_municipal_registry",
        "list_hospital_red_cross",
    )
    validated_spec = validate_analytical_spec(
        AnalyticalSpec(
            dataset_id=massacre_ds.id,
            research_question=research_question,
            epistemic_rung=AnalyticalEpistemicRung.RUNG_1_DESCRIPTIVE_OBSERVED,
            unit_of_analysis="casualty_record",
            target_inferential_level=TargetInferentialLevel.AGGREGATE_ECOLOGICAL,
            estimand_label="4-List HRDAG Bayesian Model Averaging MSE Over Historical Massacre Rosters",
            method_config=MSECaptureRecaptureConfig(
                list_columns=list_cols,
                selection_criterion="bma",
                confidence_level=0.95,
            ),
            random_seed=42,
            boundary_harmonized=True,
            denominator_harmonized=True,
        ),
        dataset_unit_of_analysis="casualty_record",
    )

    spec_ast: dict[str, Any] = {
        **validated_spec.model_dump(mode="json"),
        "analysis_key": ANALYSIS_KEY_MASSACRE_4LIST_BMA_MSE,
        "estimator_name": "hrdag_bma_poisson_loglinear_k4",
        "dataset_slug": massacre_ds.slug,
        "dataset_parquet_sha256": massacre_ds.parquet_sha256,
    }
    spec_digest = canonical_sha256(_sanitize_jcs(spec_ast))
    existing = _find_existing_run(session, dataset_id=massacre_ds.id, spec_sha256=spec_digest)
    if existing is not None:
        return existing, False

    rows = cas.read_parquet_table(massacre_ds.parquet_sha256).to_pylist()
    mat4 = [[int(r[col]) for col in list_cols] for r in rows]
    pooled_bma = estimate_mse_dark_figure(
        incident_matrix=mat4,
        selection_criterion="bma",
        confidence_level=0.95,
        suspected_referral_dependence=True,
    )

    # Also compute per-episode BMA brackets cleanly (4-list when connected, else 3-list fallback)
    by_episode: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        ep = str(r.get("episode_label") or r.get("episode_slug") or "Unknown")
        by_episode.setdefault(ep, []).append(r)

    episode_bma_summaries: list[dict[str, Any]] = []
    for ep_label, ep_rows in sorted(by_episode.items()):
        ep_mat4 = [[int(r[col]) for col in list_cols] for r in ep_rows]
        ep_mat3 = [[int(r[col]) for col in list_cols[:3]] for r in ep_rows]
        ep_res = None
        ep_k_used = 4
        try:
            ep_res = estimate_mse_dark_figure(
                incident_matrix=ep_mat4,
                selection_criterion="bma",
                confidence_level=0.95,
            )
        except MSEUnidentifiableSparsityError:
            ep_k_used = 3
            try:
                ep_res = estimate_mse_dark_figure(
                    incident_matrix=ep_mat3,
                    selection_criterion="bma",
                    confidence_level=0.95,
                )
            except MSEUnidentifiableSparsityError:
                ep_res = None

        if ep_res is not None:
            episode_bma_summaries.append(
                {
                    "episode_label": ep_label,
                    "num_lists_used": ep_k_used,
                    "n_observed": ep_res.n_observed,
                    "dark_figure_estimate": ep_res.dark_figure_estimate,
                    "total_prevalence_estimate": ep_res.total_prevalence_estimate,
                    "ci_lower": ep_res.ci_lower,
                    "ci_upper": ep_res.ci_upper,
                    "completeness_estimate": ep_res.completeness_estimate,
                    "top_model": ep_res.selected_model,
                    "between_model_variance_share": ep_res.sparse_overlap_diagnostics.get(
                        "between_model_variance_share", 0.0
                    ),
                }
            )
        else:
            episode_bma_summaries.append(
                {
                    "episode_label": ep_label,
                    "num_lists_used": 0,
                    "n_observed": float(len(ep_rows)),
                    "identifiable": False,
                }
            )

    estimates: dict[str, Any] = {
        "estimator_name": pooled_bma.estimator_name,
        "selected_model": pooled_bma.selected_model,
        "num_lists": pooled_bma.num_lists,
        "n_observed": pooled_bma.n_observed,
        "dark_figure_estimate": pooled_bma.dark_figure_estimate,
        "total_prevalence_estimate": pooled_bma.total_prevalence_estimate,
        "completeness_estimate": pooled_bma.completeness_estimate,
        "interaction_terms": dict(pooled_bma.interaction_terms),
        "episode_bma_summaries": episode_bma_summaries,
    }
    uncertainty: dict[str, Any] = {
        "std_error": pooled_bma.std_error,
        "ci_lower": pooled_bma.ci_lower,
        "ci_upper": pooled_bma.ci_upper,
        "ci_95": [pooled_bma.ci_lower, pooled_bma.ci_upper],
        "confidence_level": pooled_bma.confidence_level,
        "uncertainty_semantics": "BAYESIAN_MODEL_AVERAGED_CREDIBLE_MIXTURE",
    }
    diagnostics: dict[str, Any] = {
        "estimator_name": pooled_bma.estimator_name,
        "selection_criterion": pooled_bma.selection_criterion,
        "selected_model": pooled_bma.selected_model,
        "list_columns": list(list_cols),
        "bma_posterior_model_weights": dict(pooled_bma.bma_posterior_model_weights),
        "bma_inclusion_probabilities": dict(pooled_bma.bma_inclusion_probabilities),
        "sparse_overlap_diagnostics": dict(pooled_bma.sparse_overlap_diagnostics),
        "candidate_models": list(pooled_bma.candidate_models_summary),
    }

    run = _persist_analytical_run(
        session,
        primary_dataset=massacre_ds,
        research_question=research_question,
        method_family="MSE_CAPTURE_RECAPTURE",
        epistemic_rung=AnalyticalEpistemicRung.RUNG_1_DESCRIPTIVE_OBSERVED,
        spec_ast=spec_ast,
        spec_sha256=spec_digest,
        random_seed=42,
        estimates=estimates,
        uncertainty=uncertainty,
        sensitivity={},
        diagnostics=diagnostics,
        limitations=list(pooled_bma.warnings),
    )
    return run, True


# ---------------------------------------------------------------------------
# Forecast Abstention Materialization (5-Stage Gate + Manski Fallback Bounds)
# ---------------------------------------------------------------------------


def _find_existing_forecast(
    session: Session,
    *,
    dataset_id: uuid.UUID,
    forecast_key: str,
) -> ForecastRegistration | None:
    """Return the latest non-retracted `ForecastRegistration` matching `forecast_key` on `dataset_id`."""
    candidates = session.scalars(
        select(ForecastRegistration)
        .where(
            ForecastRegistration.dataset_id == dataset_id,
            ForecastRegistration.freshness_status != "INVALIDATED_RETRACTED",
        )
        .order_by(ForecastRegistration.preregistered_at.desc())
    ).all()
    for candidate in candidates:
        spec = candidate.model_spec_json
        if isinstance(spec, dict) and spec.get("forecast_key") == forecast_key:
            return candidate
    return None


def _build_annual_manski_fallback_rows(
    annual_counts: dict[int, float],
    *,
    complete_years: list[int],
    gammas: tuple[float, ...] = _CATALOG_FORECAST_MANSKI_NON_REPORTING_GAMMAS,
) -> list[dict[str, Any]]:
    """Build deterministic annual Manski partial-identification fallback rows across BJS NCVS
    non-reporting fraction regimes `gamma` (where reporting propensity is `1 - gamma`).
    """
    rows: list[dict[str, Any]] = []
    for year in complete_years:
        obs = float(annual_counts[year])
        obs_int = int(round(obs))
        for g in gammas:
            reporting_rate = round(1.0 - g, 10)
            mb = manski_missing_data_bounds(
                mean_observed=1.0,
                p_observed=reporting_rate,
                y_min=0.0,
                y_max=1.0,
                observed_incidence=obs,
                gamma_grid=(reporting_rate,),
            )
            pt = mb.reporting_sensitivity_grid[0]
            lower_val = round(pt.lower_incidence, 2)
            upper_val = round(pt.upper_incidence, 2)
            rows.append(
                {
                    "period": year,
                    "gamma": g,
                    "observed_count": obs_int,
                    "lower_bound": lower_val,
                    "upper_bound": upper_val,
                    "forbid_central_point_line": True,
                    "horizon_or_period": f"{year} (gamma={g:.2f})",
                    "gamma_lower": g,
                    "gamma_upper": 1.0,
                    "bound_lower": lower_val,
                    "bound_upper": upper_val,
                }
            )
    return rows


def _persist_catalog_forecast_abstention(
    session: Session,
    *,
    dataset: StatisticalDataset,
    forecast_key: str,
    target_quantity: str,
    geographic_scope: str,
    training_period: str,
    horizon_periods: int,
    decision: ForecastGateDecision,
    abstention_rationale: str,
    model_spec: dict[str, Any],
    manski_bounds_fallback: list[dict[str, Any]],
    invalidation_conditions: list[str],
    limitations: list[str],
) -> ForecastRegistration:
    """Persist an immutable Gate 1 abstention `ForecastRegistration` with exact canonical
    `preregistration_sha256` and `DATASET -> FORECAST` Universal Lineage DAG edge.
    """
    if (
        decision.eligibility_gate_passed
        or decision.failed_gate_code
        != FailedForecastGateCode.GATE_1_UNIDENTIFIED_REPORTING_DYNAMICS
    ):
        raise RuntimeError(
            f"Expected deterministic GATE_1_UNIDENTIFIED_REPORTING_DYNAMICS abstention "
            f"for {forecast_key!r}, got passed={decision.eligibility_gate_passed}, "
            f"failed_gate_code={decision.failed_gate_code!r}."
        )

    reg_id = new_uuid7()
    settings = get_settings()
    reg_ark = mint_ark(
        ArkObjectKind.FORECAST,
        reg_id,
        naan=settings.ark_naan,
        shoulder=settings.ark_shoulder,
    )

    clean_model_spec = _sanitize_jcs(model_spec)
    baseline_comp: dict[str, Any] = (
        _sanitize_jcs(
            {
                "candidate_crps": decision.scorecard.candidate_crps,
                "seasonal_naive_crps": decision.scorecard.seasonal_naive_crps,
                "drift_crps": decision.scorecard.drift_crps,
            }
        )
        if decision.scorecard is not None
        else {}
    )
    backtest_metrics: dict[str, Any] = (
        _sanitize_jcs(decision.scorecard.model_dump(mode="json"))
        if decision.scorecard is not None
        else {}
    )
    clean_fc_intervals: list[dict[str, Any]] = _sanitize_jcs(
        [iv.model_dump(mode="json") for iv in decision.forecast_intervals]
    )
    clean_manski_fb: list[dict[str, Any]] = _sanitize_jcs(manski_bounds_fallback)
    failed_code = decision.failed_gate_code.value if decision.failed_gate_code else None

    prereg_payload: dict[str, Any] = {
        "forecast_id": str(reg_id),
        "dataset_id": str(dataset.id),
        "dataset_parquet_sha256": dataset.parquet_sha256,
        "target_quantity": target_quantity,
        "geographic_scope": geographic_scope,
        "training_period": training_period,
        "horizon_periods": horizon_periods,
        "eligibility_gate_passed": decision.eligibility_gate_passed,
        "failed_gate_code": failed_code,
        "model_spec": clean_model_spec,
        "forecast_intervals": clean_fc_intervals,
        "manski_bounds_fallback": clean_manski_fb,
    }
    prereg_hash = canonical_sha256(prereg_payload)

    record = ForecastRegistration(
        id=reg_id,
        ark_id=reg_ark,
        dataset_id=dataset.id,
        target_quantity=target_quantity,
        geographic_scope=geographic_scope,
        training_period=training_period,
        horizon_periods=horizon_periods,
        eligibility_gate_passed=decision.eligibility_gate_passed,
        failed_gate_code=failed_code,
        abstention_rationale=abstention_rationale,
        model_spec_json=clean_model_spec,
        baseline_comparison_json=baseline_comp,
        backtest_metrics_json=backtest_metrics,
        forecast_intervals_json=clean_fc_intervals,
        manski_bounds_fallback_json=clean_manski_fb,
        invalidation_conditions_json=list(dict.fromkeys(invalidation_conditions)),
        limitations_json=list(dict.fromkeys(limitations)),
        preregistration_sha256=prereg_hash,
        freshness_status="FRESH",
    )
    session.add(record)
    session.flush()

    ds_node = register_lineage_node(
        session,
        node_kind="DATASET",
        object_id=dataset.id,
        ark_id=dataset.ark_id,
        content_sha256=dataset.parquet_sha256,
    )
    fc_node = register_lineage_node(
        session,
        node_kind="FORECAST",
        object_id=record.id,
        ark_id=record.ark_id,
        content_sha256=prereg_hash,
    )
    add_lineage_dependency(
        session,
        upstream_node_id=ds_node.id,
        downstream_node_id=fc_node.id,
        derivation_role="FORECAST_TRAINING_FRAME",
    )
    return record


def _materialize_nyc_nypd_forecast_abstention(
    session: Session,
    cas: ContentAddressedStore,
    *,
    nypd_ds: StatisticalDataset,
) -> tuple[ForecastRegistration, bool]:
    existing = _find_existing_forecast(
        session,
        dataset_id=nypd_ds.id,
        forecast_key=FORECAST_KEY_NYC_NYPD_ABSTENTION,
    )
    if existing is not None:
        return existing, False

    rows = cas.read_parquet_table(nypd_ds.parquet_sha256).to_pylist()
    nyc_fips_set = set(NYC_FIVE_BOROUGH_FIPS)
    annual_counts: dict[int, float] = {}
    excluded_years_set: set[int] = set()
    excluded_incident_count = 0

    for row in rows:
        yr = int(row["year"])
        cnt = float(row["incident_count"])
        raw_fips = row.get("county_fips")
        if raw_fips is not None and str(raw_fips).zfill(5) not in nyc_fips_set:
            continue

        is_right_truncated = bool(row.get("is_partial_year_right_truncated", False)) or yr >= 2026
        if is_right_truncated:
            excluded_years_set.add(yr)
            excluded_incident_count += int(round(cnt))
            continue

        if 2019 <= yr <= 2025:
            annual_counts[yr] = annual_counts.get(yr, 0.0) + cnt

    complete_years = sorted(annual_counts.keys())
    if not complete_years:
        raise ValueError(
            f"No complete-year (2019-2025) observations found in dataset {nypd_ds.slug!r}."
        )
    excluded_years = sorted(excluded_years_set)
    annual_values = [annual_counts[y] for y in complete_years]
    total_complete_incidents = int(round(sum(annual_values)))

    target_quantity = (
        "NYC NYPD Five-Borough Police-Reported Hate Crime Complaints "
        "(Complete-Year 2019-2025; Q1-Q3 2026 Right-Truncated)"
    )
    geographic_scope = (
        "New York City (Five Boroughs: Bronx, Kings/Brooklyn, "
        "New York/Manhattan, Queens, Richmond/Staten Island)"
    )
    training_period = f"{complete_years[0]}/{complete_years[-1]}"
    horizon_periods = 3

    decision = evaluate_forecast_eligibility(
        annual_values,
        target_quantity=target_quantity,
        geographic_scope=geographic_scope,
        source_modality=nypd_ds.source_modality,
        ascertainment_audited=False,
        reporting_rate_bounds=None,
        periods=complete_years,
        horizon_periods=horizon_periods,
        seasonal_period=1,
        model_family="damped_poisson_state",
        dispersion_scale=1.0,
        has_unbridged_regime_break=False,
    )

    manski_fallback_rows = _build_annual_manski_fallback_rows(
        annual_counts,
        complete_years=complete_years,
    )

    abstention_rationale = (
        "ABSTAIN [GATE 1]: NYC NYPD five-borough administrative hate-crime complaints "
        f"({nypd_ds.source_modality}, {nypd_ds.missingness_regime}) across complete calendar "
        f"years {complete_years[0]}-{complete_years[-1]} ({total_complete_incidents} deduplicated "
        "complaints) conflate latent victimization incidence Y*_it with unmeasured borough-level "
        "reporting propensity p_it (Stoner et al. 2019; Knox, Lowe, & Mummolo 2020) and NYPD "
        "Hate Crime Task Force (HCTF) classification and outreach shifts. Partial-year Q1-Q3 "
        f"2026 observations ({excluded_years}, {excluded_incident_count} complaints) are "
        "right-truncated and strictly excluded from the complete-year baseline. Emitting "
        "nonparametric Manski partial-identification bounds across BJS NCVS non-reporting "
        "regimes gamma in {0.35, 0.50, 0.65} with forbid_central_point_line=True."
    )

    model_spec: dict[str, Any] = {
        "forecast_key": FORECAST_KEY_NYC_NYPD_ABSTENTION,
        "model_family": "damped_poisson_state",
        "seasonal_period": 1,
        "dispersion_scale": 1.0,
        "value_col": "incident_count",
        "time_col": "year",
        "ascertainment_audited": False,
        "reporting_rate_bounds": None,
        "output_mode": decision.output_mode.value,
        "dataset_slug": nypd_ds.slug,
        "dataset_parquet_sha256": nypd_ds.parquet_sha256,
        "complete_years": complete_years,
        "total_complete_year_incidents": total_complete_incidents,
        "excluded_right_truncated_years": excluded_years,
        "excluded_right_truncated_incident_count": excluded_incident_count,
        "right_truncation_guard_enabled": True,
        "manski_non_reporting_gamma_grid": list(_CATALOG_FORECAST_MANSKI_NON_REPORTING_GAMMAS),
        "forbid_central_point_line": True,
    }

    invalidation_conditions = [
        *decision.invalidation_conditions,
        (
            "Partial-year Q1-Q3 2026 right-truncation requires full 12-month calendar-year "
            "completion before 2026 enters complete-year longitudinal baselines."
        ),
        (
            "Unmeasured borough-level reporting propensity p_it prevents separating true "
            "victimization dynamics from community reporting shifts without an independent "
            "victimization survey or capture-recapture (MSE) ascertainment audit."
        ),
        (
            "NYPD Hate Crime Task Force (HCTF) classification criteria, recording workflows, "
            "or multi-arrest deduplication policy changes invalidate historical continuity."
        ),
    ]

    limitations = [
        *decision.limitations,
        (
            "PARTIAL_IDENTIFICATION_INVARIANT: forbid_central_point_line=True; Manski fallback "
            "rows represent nonparametric ignorance regions across BJS NCVS non-reporting "
            "regimes gamma in {0.35, 0.50, 0.65} with zero central point or trend line."
        ),
        (
            f"Right-truncation guard excluded partial-year observations {excluded_years} "
            f"({excluded_incident_count} complaints) prior to Gate 1 evaluation and Manski "
            "fallback construction."
        ),
        (
            "NYPD HCTF open-data complaints reflect police-classified bias incidents only and "
            "exclude uncharged or contested cases without statutory bias charges."
        ),
    ]

    record = _persist_catalog_forecast_abstention(
        session,
        dataset=nypd_ds,
        forecast_key=FORECAST_KEY_NYC_NYPD_ABSTENTION,
        target_quantity=target_quantity,
        geographic_scope=geographic_scope,
        training_period=training_period,
        horizon_periods=horizon_periods,
        decision=decision,
        abstention_rationale=abstention_rationale,
        model_spec=model_spec,
        manski_bounds_fallback=manski_fallback_rows,
        invalidation_conditions=invalidation_conditions,
        limitations=limitations,
    )
    return record, True


def _materialize_ny_dcjs_forecast_abstention(
    session: Session,
    cas: ContentAddressedStore,
    *,
    dcjs_ds: StatisticalDataset,
) -> tuple[ForecastRegistration, bool]:
    existing = _find_existing_forecast(
        session,
        dataset_id=dcjs_ds.id,
        forecast_key=FORECAST_KEY_NY_DCJS_ABSTENTION,
    )
    if existing is not None:
        return existing, False

    rows = cas.read_parquet_table(dcjs_ds.parquet_sha256).to_pylist()
    annual_counts: dict[int, float] = {}
    observed_counties: set[str] = set()

    for row in rows:
        if bool(row.get("is_partial_year_right_truncated", False)):
            continue
        yr = int(row["year"])
        cnt = float(row["total_incidents"])
        annual_counts[yr] = annual_counts.get(yr, 0.0) + cnt
        raw_fips = row.get("county_fips")
        if raw_fips is not None:
            observed_counties.add(str(raw_fips).zfill(5))

    complete_years = sorted(annual_counts.keys())
    if not complete_years:
        raise ValueError(f"No complete-year observations found in dataset {dcjs_ds.slug!r}.")
    annual_values = [annual_counts[y] for y in complete_years]
    total_complete_incidents = int(round(sum(annual_values)))

    target_quantity = "New York State DCJS 62-County Certified Hate Crime Incidents (2010-2024)"
    geographic_scope = "New York State (62 Counties)"
    training_period = f"{complete_years[0]}/{complete_years[-1]}"
    horizon_periods = 3

    decision = evaluate_forecast_eligibility(
        annual_values,
        target_quantity=target_quantity,
        geographic_scope=geographic_scope,
        source_modality=dcjs_ds.source_modality,
        ascertainment_audited=False,
        reporting_rate_bounds=None,
        periods=complete_years,
        horizon_periods=horizon_periods,
        seasonal_period=1,
        model_family="damped_poisson_state",
        dispersion_scale=1.0,
        has_unbridged_regime_break=False,
    )

    manski_fallback_rows = _build_annual_manski_fallback_rows(
        annual_counts,
        complete_years=complete_years,
    )

    abstention_rationale = (
        "ABSTAIN [GATE 1]: New York State DCJS 62-county certified hate-crime totals "
        f"({dcjs_ds.source_modality}, {dcjs_ds.missingness_regime}) across complete calendar "
        f"years {complete_years[0]}-{complete_years[-1]} ({len(complete_years)} years; "
        f"{total_complete_incidents} incidents) conflate latent statewide victimization Y*_it "
        "with unmeasured county-level reporting propensity p_it, heterogeneous local law-"
        "enforcement agency submission practices, and NYS Penal Law Article 485 classification "
        "shifts (Stoner et al. 2019; Knox, Lowe, & Mummolo 2020). Emitting 15-year statewide "
        "nonparametric Manski partial-identification bounds across BJS NCVS non-reporting "
        "regimes gamma in {0.35, 0.50, 0.65} with forbid_central_point_line=True."
    )

    model_spec: dict[str, Any] = {
        "forecast_key": FORECAST_KEY_NY_DCJS_ABSTENTION,
        "model_family": "damped_poisson_state",
        "seasonal_period": 1,
        "dispersion_scale": 1.0,
        "value_col": "total_incidents",
        "time_col": "year",
        "ascertainment_audited": False,
        "reporting_rate_bounds": None,
        "output_mode": decision.output_mode.value,
        "dataset_slug": dcjs_ds.slug,
        "dataset_parquet_sha256": dcjs_ds.parquet_sha256,
        "complete_years": complete_years,
        "county_count": len(observed_counties),
        "total_complete_year_incidents": total_complete_incidents,
        "manski_non_reporting_gamma_grid": list(_CATALOG_FORECAST_MANSKI_NON_REPORTING_GAMMAS),
        "forbid_central_point_line": True,
    }

    invalidation_conditions = [
        *decision.invalidation_conditions,
        (
            "Unmeasured county-by-year victim reporting propensity p_it and heterogeneous agency "
            "participation across New York's 62 counties prevent parametric identification "
            "without independent victimization survey or MSE corroboration."
        ),
        (
            "NYS Penal Law Article 485 statutory amendments, DCJS UCR/NIBRS submission cutoffs, "
            "or reattribution of County='Multiple' statewide agency incidents invalidate "
            "historical comparability."
        ),
    ]

    limitations = [
        *decision.limitations,
        (
            "PARTIAL_IDENTIFICATION_INVARIANT: forbid_central_point_line=True; Manski fallback "
            "rows represent nonparametric ignorance regions across BJS NCVS non-reporting "
            "regimes gamma in {0.35, 0.50, 0.65} with zero central point or trend line."
        ),
        (
            "Excludes multi-county statewide agency rows coded as County='Multiple' in upstream "
            "NY DCJS records to preserve one-to-one 62-county FIPS coverage."
        ),
        (
            "Annual statewide counts aggregate 62 counties with heterogeneous law-enforcement "
            "reporting infrastructures and MNAR administrative missingness."
        ),
    ]

    record = _persist_catalog_forecast_abstention(
        session,
        dataset=dcjs_ds,
        forecast_key=FORECAST_KEY_NY_DCJS_ABSTENTION,
        target_quantity=target_quantity,
        geographic_scope=geographic_scope,
        training_period=training_period,
        horizon_periods=horizon_periods,
        decision=decision,
        abstention_rationale=abstention_rationale,
        model_spec=model_spec,
        manski_bounds_fallback=manski_fallback_rows,
        invalidation_conditions=invalidation_conditions,
        limitations=limitations,
    )
    return record, True


def materialize_catalog_forecasts(
    session: Session,
    cas: ContentAddressedStore,
) -> CatalogForecastMaterializationReport:
    """Idempotently materialize Gate 1 `ForecastRegistration` abstention records with Manski
    partial-identification fallback bounds for the real-world NYC NYPD and NY State DCJS panels.

    Gracefully skips any forecast whose required `StatisticalDataset` is not yet loaded in
    `session`, recording its key in `skipped_missing_datasets`.
    """
    forecasts_by_key: dict[str, ForecastRegistration] = {}
    created_keys: list[str] = []
    reused_keys: list[str] = []
    skipped_keys: list[str] = []

    nypd_ds = _latest_dataset_by_slug(session, NYC_NYPD_DATASET_SLUG)
    dcjs_ds = _latest_dataset_by_slug(session, NY_DCJS_DATASET_SLUG)

    # 1. NYC NYPD Five-Borough Complete-Year (2019-2025) Gate 1 Abstention
    if nypd_ds is None:
        skipped_keys.append(FORECAST_KEY_NYC_NYPD_ABSTENTION)
    else:
        nypd_fc, was_created = _materialize_nyc_nypd_forecast_abstention(
            session,
            cas,
            nypd_ds=nypd_ds,
        )
        forecasts_by_key[FORECAST_KEY_NYC_NYPD_ABSTENTION] = nypd_fc
        (created_keys if was_created else reused_keys).append(FORECAST_KEY_NYC_NYPD_ABSTENTION)

    # 2. NY State DCJS 62-County (2010-2024) Gate 1 Abstention
    if dcjs_ds is None:
        skipped_keys.append(FORECAST_KEY_NY_DCJS_ABSTENTION)
    else:
        dcjs_fc, was_created = _materialize_ny_dcjs_forecast_abstention(
            session,
            cas,
            dcjs_ds=dcjs_ds,
        )
        forecasts_by_key[FORECAST_KEY_NY_DCJS_ABSTENTION] = dcjs_fc
        (created_keys if was_created else reused_keys).append(FORECAST_KEY_NY_DCJS_ABSTENTION)

    return CatalogForecastMaterializationReport(
        forecasts_by_key=forecasts_by_key,
        created_keys=tuple(created_keys),
        reused_keys=tuple(reused_keys),
        skipped_missing_datasets=tuple(skipped_keys),
    )


# ---------------------------------------------------------------------------
# Public Orchestrator Entrypoint
# ---------------------------------------------------------------------------


def materialize_catalog_analytical_runs(
    session: Session,
    cas: ContentAddressedStore,
) -> CatalogAnalysisMaterializationReport:
    """Idempotently materialize all five real-world catalog `AnalyticalRun`s and two real-world
    Gate 1 `ForecastRegistration` abstention records with full Universal Lineage DAG edges.

    Gracefully skips any analysis or forecast whose required `StatisticalDataset` (or >=10
    active case classification profiles for HRDAG MSE) is not yet loaded in `session`,
    recording its key in `skipped_missing_datasets` / `skipped_forecast_keys` rather than
    crashing on minimal databases.
    """
    runs_by_key: dict[str, AnalyticalRun] = {}
    created_keys: list[str] = []
    reused_keys: list[str] = []
    skipped_keys: list[str] = []

    dcjs_ds = _latest_dataset_by_slug(session, NY_DCJS_DATASET_SLUG)
    nypd_ds = _latest_dataset_by_slug(session, NYC_NYPD_DATASET_SLUG)
    census_county_ds = _latest_dataset_by_slug(session, US_COUNTY_CENSUS_DATASET_SLUG)

    # 1. NY 62-County Clayton-Kaldor Empirical Bayes Shrinkage (2024)
    eb_run: AnalyticalRun | None = None
    if dcjs_ds is None:
        skipped_keys.append(ANALYSIS_KEY_NY_EB_2024)
    else:
        eb_run, was_created = _materialize_ny_62_county_eb_2024(
            session,
            cas,
            dcjs_ds=dcjs_ds,
            census_ds=census_county_ds,
        )
        runs_by_key[ANALYSIS_KEY_NY_EB_2024] = eb_run
        (created_keys if was_created else reused_keys).append(ANALYSIS_KEY_NY_EB_2024)

    # 2. NY 62-County Global Moran's I & LISA Spatial Clustering (2024)
    if dcjs_ds is None or eb_run is None:
        skipped_keys.append(ANALYSIS_KEY_NY_MORAN_2024)
    else:
        moran_run, was_created = _materialize_ny_62_county_morans_i_2024(
            session,
            dcjs_ds=dcjs_ds,
            eb_run=eb_run,
        )
        runs_by_key[ANALYSIS_KEY_NY_MORAN_2024] = moran_run
        (created_keys if was_created else reused_keys).append(ANALYSIS_KEY_NY_MORAN_2024)

    # 3. NYC NYPD Five-Borough Exact Poisson PELT Structural Breaks (2019-2025)
    if nypd_ds is None:
        skipped_keys.append(ANALYSIS_KEY_NYC_PELT_2019_2025)
    else:
        pelt_run, was_created = _materialize_nyc_nypd_pelt_2019_2025(
            session,
            cas,
            nypd_ds=nypd_ds,
        )
        runs_by_key[ANALYSIS_KEY_NYC_PELT_2019_2025] = pelt_run
        (created_keys if was_created else reused_keys).append(ANALYSIS_KEY_NYC_PELT_2019_2025)

    # 4. NYC NYPD vs. NY State DCJS Manski Partial Identification Bounds (2019-2024)
    if nypd_ds is None or dcjs_ds is None:
        skipped_keys.append(ANALYSIS_KEY_NYC_MANSKI_2019_2024)
    else:
        manski_run, was_created = _materialize_nyc_nypd_vs_dcjs_manski_2019_2024(
            session,
            cas,
            nypd_ds=nypd_ds,
            dcjs_ds=dcjs_ds,
        )
        runs_by_key[ANALYSIS_KEY_NYC_MANSKI_2019_2024] = manski_run
        (created_keys if was_created else reused_keys).append(ANALYSIS_KEY_NYC_MANSKI_2019_2024)

    # 5. Catalog-Wide Multi-Scale HRDAG K=3 MSE Completeness
    active_profiles = list(
        session.scalars(
            select(CaseClassificationProfile)
            .join(Entity, CaseClassificationProfile.event_entity_id == Entity.id)
            .where(
                Entity.tombstoned_at.is_(None),
                CaseClassificationProfile.is_synthetic.is_(False),
            )
            .order_by(CaseClassificationProfile.ark_id.asc())
        ).all()
    )
    anchor_ds = _select_mse_anchor_dataset(session)
    if len(active_profiles) < 10 or anchor_ds is None:
        skipped_keys.append(ANALYSIS_KEY_CATALOG_HRDAG_MSE)
    else:
        mse_run, was_created = _materialize_catalog_hrdag_mse(
            session,
            anchor_ds=anchor_ds,
            profiles=active_profiles,
        )
        runs_by_key[ANALYSIS_KEY_CATALOG_HRDAG_MSE] = mse_run
        (created_keys if was_created else reused_keys).append(ANALYSIS_KEY_CATALOG_HRDAG_MSE)

    # 6. 51-Jurisdiction Synthetic DiD + VanderWeele-Ding E-Value & Rosenbaum Gamma (2010-2025)
    policy_ds = _latest_dataset_by_slug(session, STATE_POLICY_PANEL_DATASET_SLUG)
    if policy_ds is None:
        skipped_keys.append(ANALYSIS_KEY_STATE_SDID_2010_2025)
    else:
        sdid_run, was_created = _materialize_state_51_synthetic_did_2010_2025(
            session,
            cas,
            policy_ds=policy_ds,
        )
        runs_by_key[ANALYSIS_KEY_STATE_SDID_2010_2025] = sdid_run
        (created_keys if was_created else reused_keys).append(ANALYSIS_KEY_STATE_SDID_2010_2025)

    # 7. CA DOJ 300-Month Hawkes Clustering + Mandatory Reporting-Shock Falsification
    ca_monthly_ds = _latest_dataset_by_slug(session, CA_DOJ_MONTHLY_DATASET_SLUG)
    if ca_monthly_ds is None:
        skipped_keys.append(ANALYSIS_KEY_CA_HAWKES_SHOCK_FALSIFICATION)
    else:
        hawkes_run, was_created = _materialize_ca_doj_hawkes_shock_falsification(
            session,
            cas,
            ca_monthly_ds=ca_monthly_ds,
        )
        runs_by_key[ANALYSIS_KEY_CA_HAWKES_SHOCK_FALSIFICATION] = hawkes_run
        (created_keys if was_created else reused_keys).append(
            ANALYSIS_KEY_CA_HAWKES_SHOCK_FALSIFICATION
        )

    # 8. CA + NY 120-County Deterministic Duncan & Davis (1953) Ecological Bounds
    county_panel_ds = _latest_dataset_by_slug(session, CA_NY_120COUNTY_PANEL_DATASET_SLUG)
    if county_panel_ds is None:
        skipped_keys.append(ANALYSIS_KEY_CA_NY_DUNCAN_DAVIS_2024)
    else:
        dd_run, was_created = _materialize_ca_ny_120county_duncan_davis_2024(
            session,
            cas,
            county_panel_ds=county_panel_ds,
        )
        runs_by_key[ANALYSIS_KEY_CA_NY_DUNCAN_DAVIS_2024] = dd_run
        (created_keys if was_created else reused_keys).append(ANALYSIS_KEY_CA_NY_DUNCAN_DAVIS_2024)

    # 9. NY 62-County Riebler (2016) BYM2 Spatial Empirical Bayes (ICAR + Unstructured)
    if dcjs_ds is None:
        skipped_keys.append(ANALYSIS_KEY_NY_BYM2_2024)
    else:
        bym2_run, was_created = _materialize_ny_62_county_bym2_2024(
            session,
            cas,
            dcjs_ds=dcjs_ds,
            census_ds=census_county_ds,
            eb_run=eb_run,
        )
        runs_by_key[ANALYSIS_KEY_NY_BYM2_2024] = bym2_run
        (created_keys if was_created else reused_keys).append(ANALYSIS_KEY_NY_BYM2_2024)

    # 10. 4-List HRDAG Bayesian Model Averaging MSE (Historical Massacre Primary Rosters)
    massacre_ds = _latest_dataset_by_slug(session, MASSACRE_4LIST_MSE_DATASET_SLUG)
    if massacre_ds is None:
        skipped_keys.append(ANALYSIS_KEY_MASSACRE_4LIST_BMA_MSE)
    else:
        bma_mse_run, was_created = _materialize_massacre_4list_bma_mse(
            session,
            cas,
            massacre_ds=massacre_ds,
        )
        runs_by_key[ANALYSIS_KEY_MASSACRE_4LIST_BMA_MSE] = bma_mse_run
        (created_keys if was_created else reused_keys).append(ANALYSIS_KEY_MASSACRE_4LIST_BMA_MSE)

    # 11. Real-World Gate 1 Forecast Abstentions (NYC NYPD & NY State DCJS)
    forecast_report = materialize_catalog_forecasts(session, cas)

    return CatalogAnalysisMaterializationReport(
        runs_by_key=runs_by_key,
        created_keys=tuple(created_keys),
        reused_keys=tuple(reused_keys),
        skipped_missing_datasets=tuple(skipped_keys),
        forecasts_by_key=forecast_report.forecasts_by_key,
        created_forecast_keys=forecast_report.created_keys,
        reused_forecast_keys=forecast_report.reused_keys,
        skipped_forecast_keys=forecast_report.skipped_missing_datasets,
    )


__all__ = [
    "ANALYSIS_KEY_CATALOG_HRDAG_MSE",
    "ANALYSIS_KEY_CA_HAWKES_SHOCK_FALSIFICATION",
    "ANALYSIS_KEY_CA_NY_DUNCAN_DAVIS_2024",
    "ANALYSIS_KEY_MASSACRE_4LIST_BMA_MSE",
    "ANALYSIS_KEY_NYC_MANSKI_2019_2024",
    "ANALYSIS_KEY_NYC_PELT_2019_2025",
    "ANALYSIS_KEY_NY_BYM2_2024",
    "ANALYSIS_KEY_NY_EB_2024",
    "ANALYSIS_KEY_NY_MORAN_2024",
    "ANALYSIS_KEY_STATE_SDID_2010_2025",
    "CATALOG_ANALYSIS_KEYS",
    "CATALOG_FORECAST_KEYS",
    "CatalogAnalysisMaterializationReport",
    "CatalogForecastMaterializationReport",
    "FORECAST_KEY_NYC_NYPD_ABSTENTION",
    "FORECAST_KEY_NY_DCJS_ABSTENTION",
    "MSE_CATALOG_CHANNELS",
    "NYC_FIVE_BOROUGH_FIPS",
    "NY_62_COUNTY_CONTIGUITY_ADJACENCY",
    "materialize_catalog_analytical_runs",
    "materialize_catalog_forecasts",
]
