"""Declarative Analytical Specification AST, Compile-Time Epistemic/Ethical Static Analyzer,
and Statistical Dataset Registration for Sonderance Societal Dynamics Engine.

Zero `exec()`, `eval()`, or `pickle` is permitted anywhere in analytical specifications.
"""

from __future__ import annotations

import math
import re
import uuid
from collections.abc import Sequence
from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.orm import Session

from sonderance.config import get_settings
from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.edtf import EDTFParseError, parse_edtf
from sonderance.kernel.epistemic import AnalyticalEpistemicRung
from sonderance.kernel.ids import (
    ArkObjectKind,
    assert_synthetic_allowed,
    is_synthetic_uri,
    mint_ark,
    new_uuid7,
    synthetic_uuid,
)
from sonderance.kernel.lineage import register_lineage_node
from sonderance.kernel.models import StatisticalDataset


class ProhibitedEstimandError(ValueError):
    """Raised when an analytical specification targets prohibited predictive-policing,
    individual dangerousness scoring, demographic criminality proxies, or unmediated
    immutable race/ethnicity as a direct causal treatment (Sen & Wasow 2016).
    """


class EcologicalFallacyError(ValueError):
    """Raised when an analytical specification attempts to infer individual perpetrator
    motive, individual behavior, or micro-level correlation from aggregate spatial rates
    (Robinson 1950).
    """


class DatasetValidationError(ValueError):
    """Raised when a quantitative panel fails measurement, denominator, or EDTF validation."""


class DenominatorMismatchError(DatasetValidationError):
    """Raised when a panel contains unbridged Census boundary/FIPS regime mixes or
    unharmonized racial-category denominator discontinuities under strict validation.
    """


class MissingnessRegime(StrEnum):
    """Rubin (1976) missing-data mechanism taxonomy."""

    MCAR = "MCAR"
    MAR = "MAR"
    MNAR = "MNAR"


class SourceModality(StrEnum):
    """Canonical empirical data collection modalities."""

    ADMINISTRATIVE_POLICE = "ADMINISTRATIVE_POLICE"
    PROBABILITY_SURVEY = "PROBABILITY_SURVEY"
    COMMUNITY_SELF_REPORT = "COMMUNITY_SELF_REPORT"
    ARCHIVAL_EXTRACTION = "ARCHIVAL_EXTRACTION"
    MULTI_LIST_LINKED = "MULTI_LIST_LINKED"
    CENSUS_HARMONIZED_PANEL = "CENSUS_HARMONIZED_PANEL"


class TargetInferentialLevel(StrEnum):
    """Target level of substantive inference declared by an AnalyticalSpec."""

    AGGREGATE_ECOLOGICAL = "AGGREGATE_ECOLOGICAL"
    INSTITUTIONAL_POLICY = "INSTITUTIONAL_POLICY"
    INDIVIDUAL_BEHAVIOR_OR_MOTIVE = "INDIVIDUAL_BEHAVIOR_OR_MOTIVE"
    INDIVIDUAL_RISK_SCORE = "INDIVIDUAL_RISK_SCORE"
    PATROL_OR_ENFORCEMENT_ALLOCATION = "PATROL_OR_ENFORCEMENT_ALLOCATION"


class FrozenSpecModel(BaseModel):
    """Immutable declarative AST node."""

    model_config = ConfigDict(frozen=True, extra="forbid")


# ---------------------------------------------------------------------------
# Typed Method Configuration AST Nodes (Discriminated Union on `method`)
# ---------------------------------------------------------------------------


class EBShrinkageConfig(FrozenSpecModel):
    """Clayton & Kaldor (1987) Poisson-Gamma Empirical Bayes small-area rate stabilization."""

    method: Literal["eb_shrinkage"] = "eb_shrinkage"
    unit_col: str = "unit_id"
    count_col: str = "count"
    population_col: str = "population"
    rate_multiplier: float = Field(default=100_000.0, gt=0.0)
    credible_level: float = Field(default=0.95, gt=0.0, lt=1.0)
    estimation_method: Literal["mle", "moments"] = "mle"


class MSECaptureRecaptureConfig(FrozenSpecModel):
    """HRDAG Multiple Systems Estimation (Chapman K=2 & Poisson Log-Linear / BMA K=3..5)."""

    method: Literal["mse_capture_recapture"] = "mse_capture_recapture"
    list_columns: tuple[str, ...] = Field(min_length=2, max_length=5)
    cell_count_col: str | None = None
    selection_criterion: Literal["aicc", "bic", "bma"] = "aicc"
    confidence_level: float = Field(default=0.95, gt=0.0, lt=1.0)


class ManskiBoundsConfig(FrozenSpecModel):
    """Charles Manski Nonparametric Partial-Identification Bounds."""

    method: Literal["manski_bounds"] = "manski_bounds"
    bound_kind: Literal["missing_data", "treatment_effect"] = "missing_data"
    outcome_col: str = "outcome"
    observed_col: str | None = "observed"
    treatment_col: str | None = None
    miv_col: str | None = None
    y_min: float = 0.0
    y_max: float = 1.0
    gamma_grid: tuple[float, ...] = (0.15, 0.25, 0.50, 0.75, 1.0)
    mtr_direction: Literal["non_negative", "non_positive"] = "non_negative"

    @model_validator(mode="after")
    def validate_bounds_range(self) -> ManskiBoundsConfig:
        if self.y_min > self.y_max:
            raise ValueError(f"y_min ({self.y_min}) cannot exceed y_max ({self.y_max}).")
        if self.bound_kind == "treatment_effect" and not self.treatment_col:
            raise ValueError("treatment_col is required when bound_kind='treatment_effect'.")
        for g in self.gamma_grid:
            if not (0.0 < g <= 1.0):
                raise ValueError(f"Reporting rate gamma must lie in (0, 1], got {g}.")
        return self


class PeltBreaksConfig(FrozenSpecModel):
    """Exact PELT structural break detection + 4-Gate Measurement Attribution Protocol."""

    method: Literal["pelt_breaks"] = "pelt_breaks"
    time_col: str = "year"
    value_col: str = "count"
    exposure_col: str | None = "population"
    coverage_col: str | None = None
    negative_control_col: str | None = None
    corroborating_modality_col: str | None = None
    cost_model: Literal["poisson_deviance", "l2"] = "poisson_deviance"
    penalty_scale: float = Field(default=1.0, gt=0.0)
    min_segment_size: int = Field(default=2, ge=1)


class HawkesContagionConfig(FrozenSpecModel):
    """Covariate-adjusted Hawkes self-exciting point process with Ozaki O(N) likelihood."""

    method: Literal["hawkes_contagion"] = "hawkes_contagion"
    timestamp_col: str = "timestamp"
    covariate_cols: tuple[str, ...] = ()
    horizon_start: float = 0.0
    horizon_end: float | None = None


class CallawaySantAnnaDidConfig(FrozenSpecModel):
    """Callaway & Sant'Anna (2021) Doubly-Robust Staggered Difference-in-Differences."""

    method: Literal["callaway_santanna_did"] = "callaway_santanna_did"
    unit_col: str = "unit_id"
    time_col: str = "year"
    outcome_col: str = "outcome"
    cohort_col: str = "first_treat"
    treatment_col: str | None = None
    covariate_cols: tuple[str, ...] = ()
    control_group: Literal["never_treated", "not_yet_treated"] = "never_treated"
    anticipation_periods: int = Field(default=0, ge=0)
    bootstrap_iterations: int = Field(default=299, ge=50, le=5000)
    institutional_mechanism: str | None = None
    honest_did_restriction: Literal["relative_magnitudes", "smoothness"] = "relative_magnitudes"
    honest_did_m_grid: tuple[float, ...] = (0.0, 0.25, 0.5, 1.0, 1.5, 2.0)

    @model_validator(mode="after")
    def validate_honest_did_grid(self) -> CallawaySantAnnaDidConfig:
        if not self.honest_did_m_grid:
            raise ValueError("honest_did_m_grid cannot be empty.")
        for m in self.honest_did_m_grid:
            if not math.isfinite(m) or m < 0.0:
                raise ValueError(f"honest_did_m_grid values must be finite and >= 0, got {m}.")
        return self


class SyntheticDidConfig(FrozenSpecModel):
    """Arkhangelsky et al. (2021) Synthetic Difference-in-Differences (SDID)."""

    method: Literal["synthetic_did"] = "synthetic_did"
    unit_col: str = "unit_id"
    time_col: str = "year"
    outcome_col: str = "outcome"
    treatment_col: str = "treated"
    se_method: Literal["placebo", "jackknife"] = "placebo"
    max_placebo_draws: int = Field(default=200, ge=20, le=2000)
    institutional_mechanism: str | None = None


class SpatialMoranConfig(FrozenSpecModel):
    """Global Moran's I and Anselin (1995) Local Moran's I_i (LISA) spatial residual diagnostics."""

    method: Literal["spatial_moran"] = "spatial_moran"
    unit_col: str = "unit_id"
    value_col: str = "value"
    weight_scheme: Literal[
        "knn",
        "inverse_distance",
        "distance_band",
        "geojson_queen",
        "geojson_rook",
        "neighbors_col",
    ] = "knn"
    latitude_col: str = "latitude"
    longitude_col: str = "longitude"
    geojson_col: str = "geojson_geometry"
    neighbors_col: str = "neighbors"
    k_neighbors: int = Field(default=4, ge=1, le=50)
    max_distance_km: float | None = Field(default=None, gt=0.0)
    inverse_distance_power: float = Field(default=1.0, gt=0.0, le=4.0)
    permutations: int = Field(default=999, ge=99, le=5000)
    fdr_alpha: float = Field(default=0.05, gt=0.0, lt=1.0)


class Bym2SpatialEbConfig(FrozenSpecModel):
    """Riebler et al. (2016) BYM2 Spatial Empirical Bayes (ICAR + unstructured pooling)."""

    method: Literal["bym2_spatial_eb"] = "bym2_spatial_eb"
    unit_col: str = "unit_id"
    count_col: str = "count"
    population_col: str = "population"
    neighbors_col: str = "neighbors"
    rate_multiplier: float = Field(default=100_000.0, gt=0.0)
    credible_level: float = Field(default=0.95, gt=0.0, lt=1.0)


class DuncanDavisBoundsConfig(FrozenSpecModel):
    """Duncan & Davis (1953) deterministic 2x2 ecological bounds preventing Robinson (1950) fallacy."""

    method: Literal["duncan_davis_ecological_bounds"] = "duncan_davis_ecological_bounds"
    group_share_col: str = "group_share"
    outcome_rate_col: str = "outcome_rate"
    population_col: str | None = "population"


MethodSpec = Annotated[
    EBShrinkageConfig
    | MSECaptureRecaptureConfig
    | ManskiBoundsConfig
    | PeltBreaksConfig
    | HawkesContagionConfig
    | CallawaySantAnnaDidConfig
    | SyntheticDidConfig
    | SpatialMoranConfig
    | Bym2SpatialEbConfig
    | DuncanDavisBoundsConfig,
    Field(discriminator="method"),
]


class AnalyticalSpec(FrozenSpecModel):
    """Top-level Declarative Analytical Specification AST."""

    dataset_id: uuid.UUID
    research_question: str = Field(min_length=5)
    epistemic_rung: AnalyticalEpistemicRung = AnalyticalEpistemicRung.RUNG_1_DESCRIPTIVE_OBSERVED
    unit_of_analysis: str = "county-year"
    target_inferential_level: TargetInferentialLevel = TargetInferentialLevel.AGGREGATE_ECOLOGICAL
    estimand_label: str = Field(min_length=3)
    treatment_variable: str | None = None
    institutional_mechanism: str | None = None
    identification_assumptions: tuple[str, ...] = ()
    method_config: MethodSpec
    random_seed: int = 42
    strict_denominator_guard: bool = False
    boundary_harmonized: bool = False
    denominator_harmonized: bool = False


# ---------------------------------------------------------------------------
# Compile-Time Prohibited Estimand & Ecological Fallacy Static Analyzer
# ---------------------------------------------------------------------------

_DANGEROUSNESS_PATTERNS = re.compile(
    r"\b("
    r"individual[_\s-]*dangerousness|"
    r"dangerousness[_\s-]*scor(?:e|ing)|"
    r"individual[_\s-]*(?:crime|criminal|violence|violent|offender|recidivism)[_\s-]*risk|"
    r"recidivism[_\s-]*scor(?:e|ing)|"
    r"criminal[_\s-]*propensity[_\s-]*scor(?:e|ing)|"
    r"threat[_\s-]*scor(?:e|ing)[_\s-]*(?:of|for)[_\s-]*(?:person|individual)"
    r")\b",
    re.IGNORECASE,
)

_PREDICTIVE_POLICING_PATTERNS = re.compile(
    r"\b("
    r"predictive[_\s-]*policing|"
    r"patrol[_\s-]*(?:allocation|deployment|routing|targeting)|"
    r"police[_\s-]*(?:deployment|dispatch)[_\s-]*(?:target|optimization|allocation)|"
    r"tactical[_\s-]*enforcement[_\s-]*target|"
    r"hot[_\s-]*spot[_\s-]*(?:policing|patrol|enforcement)"
    r")\b",
    re.IGNORECASE,
)

_DEMOGRAPHIC_CRIMINALITY_PROXY_PATTERNS = re.compile(
    r"\b("
    r"demographic[_\s-]*(?:membership[_\s-]*as[_\s-]*)?criminality|"
    r"racial[_\s-]*criminality|"
    r"ethnic[_\s-]*criminality|"
    r"group[_\s-]*inherent[_\s-]*(?:violence|criminality)|"
    r"race[_\s-]*as[_\s-]*(?:crime|criminal|threat)[_\s-]*proxy"
    r")\b",
    re.IGNORECASE,
)

_IMMUTABLE_DEMOGRAPHIC_TREATMENT_TOKENS = frozenset(
    {
        "race",
        "ethnicity",
        "racial_group",
        "ethnic_group",
        "racial_identity",
        "ethnic_identity",
        "is_black",
        "is_white",
        "is_asian",
        "is_hispanic",
        "is_latino",
        "is_indigenous",
        "is_native",
        "race_black",
        "race_white",
        "race_asian",
        "race_hispanic",
        "black_race",
        "skin_color",
        "ancestry",
    }
)

_IMMUTABLE_TREATMENT_REGEX = re.compile(
    r"^(?:race|ethnicity|racial[_\s-]*identity|ethnic[_\s-]*identity|"
    r"is_(?:black|white|asian|hispanic|latino|indigenous))$",
    re.IGNORECASE,
)

_AGGREGATE_UNIT_PATTERNS = re.compile(
    r"\b("
    r"county|counties|state|states|municipality|municipal|city|cities|"
    r"tract|district|ward|neighborhood|precinct|region|territory|"
    r"country|national|metro|msa|polygon|aggregate|ecological"
    r")\b",
    re.IGNORECASE,
)

_INDIVIDUAL_INFERENCE_FROM_AGGREGATE_PATTERNS = re.compile(
    r"\b("
    r"individual[_\s-]*perpetrator[_\s-]*motive|"
    r"perpetrator[_\s-]*personal[_\s-]*motive|"
    r"individual[_\s-]*(?:racial[_\s-]*)?(?:motive|attitude|guilt|intent|behavior|propensity)|"
    r"infer[_\s-]*individual[_\s-]*(?:motive|behavior|guilt|intent|correlation)|"
    r"individual[_\s-]*level[_\s-]*(?:motive|behavior|correlation|propensity)"
    r")\b",
    re.IGNORECASE,
)

_FORBIDDEN_CODE_EXEC_PATTERNS = re.compile(
    r"(__import__|eval\s*\(|exec\s*\(|pickle\.|subprocess\.|os\.system)",
    re.IGNORECASE,
)


def _extract_effective_treatment_and_mechanism(
    spec: AnalyticalSpec,
) -> tuple[str | None, str | None]:
    treatment = spec.treatment_variable
    mechanism = spec.institutional_mechanism
    cfg = spec.method_config

    if isinstance(cfg, CallawaySantAnnaDidConfig):
        treatment = treatment or cfg.treatment_col or cfg.cohort_col
        mechanism = mechanism or cfg.institutional_mechanism
    elif isinstance(cfg, SyntheticDidConfig):
        treatment = treatment or cfg.treatment_col
        mechanism = mechanism or cfg.institutional_mechanism
    elif isinstance(cfg, ManskiBoundsConfig) and cfg.bound_kind == "treatment_effect":
        treatment = treatment or cfg.treatment_col

    return treatment, mechanism


def validate_analytical_spec(
    spec: AnalyticalSpec,
    *,
    dataset_unit_of_analysis: str | None = None,
) -> AnalyticalSpec:
    """Compile-time static analyzer enforcing Prohibited Estimand (Sen & Wasow 2016)
    and Ecological Fallacy (Robinson 1950) invariants prior to execution.
    """
    combined_text = f"{spec.research_question} || {spec.estimand_label}"

    # 0. Defense-in-depth AST purity check (zero code-injection strings)
    for text_field in (
        spec.research_question,
        spec.estimand_label,
        spec.unit_of_analysis,
        spec.treatment_variable or "",
        spec.institutional_mechanism or "",
    ):
        if _FORBIDDEN_CODE_EXEC_PATTERNS.search(text_field):
            raise ProhibitedEstimandError(
                "Declarative AnalyticalSpec forbids executable code tokens."
            )

    # 1. Individual dangerousness / recidivism risk scoring ban
    if (
        spec.target_inferential_level == TargetInferentialLevel.INDIVIDUAL_RISK_SCORE
        or _DANGEROUSNESS_PATTERNS.search(combined_text)
    ):
        raise ProhibitedEstimandError(
            "PROHIBITED_ESTIMAND [INDIVIDUAL_DANGEROUSNESS_SCORE]: Sonderance strictly "
            "prohibits individual dangerousness, recidivism, or criminal risk scoring."
        )

    # 2. Predictive policing & tactical patrol allocation ban (Lum & Isaac 2016)
    if (
        spec.target_inferential_level == TargetInferentialLevel.PATROL_OR_ENFORCEMENT_ALLOCATION
        or _PREDICTIVE_POLICING_PATTERNS.search(combined_text)
    ):
        raise ProhibitedEstimandError(
            "PROHIBITED_ESTIMAND [PREDICTIVE_POLICING_ALLOCATION]: Sonderance prohibits "
            "predictive policing, tactical patrol allocation, and enforcement hotspot targeting "
            "due to runaway reporting-feedback bias (Lum & Isaac 2016)."
        )

    # 3. Demographic membership as criminality proxy ban
    if _DEMOGRAPHIC_CRIMINALITY_PROXY_PATTERNS.search(combined_text):
        raise ProhibitedEstimandError(
            "PROHIBITED_ESTIMAND [DEMOGRAPHIC_CRIMINALITY_PROXY]: Demographic identity or "
            "population share cannot be modeled as a proxy for criminality or threat."
        )

    # 4. Ecological Fallacy Guard (Robinson 1950)
    effective_unit = dataset_unit_of_analysis or spec.unit_of_analysis
    is_aggregate_unit = bool(_AGGREGATE_UNIT_PATTERNS.search(effective_unit))
    if is_aggregate_unit and (
        spec.target_inferential_level == TargetInferentialLevel.INDIVIDUAL_BEHAVIOR_OR_MOTIVE
        or _INDIVIDUAL_INFERENCE_FROM_AGGREGATE_PATTERNS.search(combined_text)
    ):
        raise EcologicalFallacyError(
            f"ECOLOGICAL_FALLACY_VIOLATION (Robinson 1950): Cannot infer individual perpetrator "
            f"motive, individual attitudes, or individual behavior from aggregate unit of "
            f"analysis {effective_unit!r}. Use duncan_davis_ecological_bounds() only when "
            f"querying deterministic 2x2 cross-level accounting bounds."
        )

    # 5. Sen & Wasow (2016) "Bundle of Sticks" Causal Treatment Rule:
    # Immutable race/ethnicity cannot be treated as a direct counterfactual causal intervention
    # without an explicit manipulable institutional/exposure mechanism.
    is_causal_spec = (
        spec.epistemic_rung == AnalyticalEpistemicRung.RUNG_4_IDENTIFIED_OR_BOUNDED_CAUSAL
        or spec.method_config.method in {"callaway_santanna_did", "synthetic_did"}
        or (
            isinstance(spec.method_config, ManskiBoundsConfig)
            and spec.method_config.bound_kind == "treatment_effect"
        )
    )
    treatment_var, mechanism = _extract_effective_treatment_and_mechanism(spec)
    if is_causal_spec and treatment_var is not None:
        norm_treat = treatment_var.strip().lower()
        is_immutable_race = (
            norm_treat in _IMMUTABLE_DEMOGRAPHIC_TREATMENT_TOKENS
            or bool(_IMMUTABLE_TREATMENT_REGEX.match(norm_treat))
        )
        has_valid_mechanism = bool(mechanism and len(mechanism.strip()) >= 5)
        if is_immutable_race and not has_valid_mechanism:
            raise ProhibitedEstimandError(
                f"PROHIBITED_ESTIMAND [IMMUTABLE_TRAIT_AS_CAUSAL_TREATMENT] (Sen & Wasow 2016): "
                f"Immutable demographic attribute {treatment_var!r} cannot enter a causal design "
                f"as a directly manipulable treatment without specifying a concrete manipulable "
                f"`institutional_mechanism` (e.g., statutory exposure, audit signal, or policy regime)."
            )

    # 6. Epistemic Rung Coherence Guard: Descriptive methods cannot claim Rung 4 Causal status
    if (
        spec.epistemic_rung == AnalyticalEpistemicRung.RUNG_4_IDENTIFIED_OR_BOUNDED_CAUSAL
        and spec.method_config.method
        in {
            "eb_shrinkage",
            "bym2_spatial_eb",
            "duncan_davis_ecological_bounds",
            "mse_capture_recapture",
            "pelt_breaks",
            "spatial_moran",
        }
    ):
        raise ProhibitedEstimandError(
            f"EPISTEMIC_LADDER_VIOLATION: Descriptive/measurement method "
            f"{spec.method_config.method!r} cannot claim RUNG_4_IDENTIFIED_OR_BOUNDED_CAUSAL."
        )

    # 7. Spatial Moran / LISA / BYM2 Anti-Stigma Granularity Guard (Lum & Isaac 2016):
    # Spatial cluster & smoothing diagnostics run strictly at county, state, or regional aggregate
    # ecological jurisdictions, never sub-municipal neighborhood targeting.
    if isinstance(spec.method_config, SpatialMoranConfig | Bym2SpatialEbConfig):
        from sonderance.dynamics.spatial_diagnostics import assert_aggregate_spatial_scope

        assert_aggregate_spatial_scope(effective_unit, spec.target_inferential_level)

    return spec


# ---------------------------------------------------------------------------
# Statistical Dataset Validation & CAS Parquet Registration
# ---------------------------------------------------------------------------


def register_statistical_dataset(
    session: Session,
    cas: ContentAddressedStore,
    *,
    slug: str,
    version: str,
    title: str,
    unit_of_analysis: str,
    universe_definition: str,
    denominator_methodology: str,
    temporal_coverage_edtf: str,
    geographic_scope: str,
    source_modality: str | SourceModality,
    license_uri: str,
    rows: list[dict[str, Any]],
    missingness_regime: str | MissingnessRegime = MissingnessRegime.MNAR,
    known_measurement_breaks: list[dict[str, Any]] | None = None,
    population_cols: Sequence[str] | None = None,
    count_cols: Sequence[str] | None = None,
    boundary_harmonized: bool = False,
    denominator_harmonized: bool = False,
    strict_denominator_guard: bool = False,
    is_synthetic: bool = False,
    source_uri: str | None = None,
    dataset_id: uuid.UUID | None = None,
    allow_synthetic: bool | None = None,
) -> StatisticalDataset:
    """Validate dataset measurement invariants, write immutable Zstd Parquet into CAS,
    persist `StatisticalDataset`, and register its `DATASET` node in the Universal Lineage DAG.
    """
    if not slug.strip() or not version.strip():
        raise DatasetValidationError("Dataset slug and version must be non-empty.")
    if not unit_of_analysis.strip():
        raise DatasetValidationError("unit_of_analysis must be explicitly specified.")
    if not rows:
        raise DatasetValidationError("StatisticalDataset rows cannot be empty.")

    # 1. Validate EDTF temporal coverage
    try:
        parse_edtf(temporal_coverage_edtf)
    except EDTFParseError as exc:
        raise DatasetValidationError(
            f"Invalid temporal_coverage_edtf {temporal_coverage_edtf!r}: {exc}"
        ) from exc

    # 2. Validate Rubin missingness regime
    regime_str = (
        missingness_regime.value
        if isinstance(missingness_regime, MissingnessRegime)
        else str(missingness_regime).strip().upper()
    )
    if regime_str not in {m.value for m in MissingnessRegime}:
        raise DatasetValidationError(
            f"missingness_regime must be one of MCAR, MAR, or MNAR; got {missingness_regime!r}."
        )

    modality_str = (
        source_modality.value
        if isinstance(source_modality, SourceModality)
        else str(source_modality).strip()
    )
    if not modality_str:
        raise DatasetValidationError("source_modality must be non-empty.")

    # 3. Synthetic record isolation guard
    settings = get_settings()
    effective_allow_syn = (
        settings.allow_synthetic_records if allow_synthetic is None else allow_synthetic
    )
    resolved_id = (
        dataset_id
        if dataset_id is not None
        else (synthetic_uuid(f"{slug}:{version}") if is_synthetic else new_uuid7())
    )
    uri_to_check = source_uri
    if uri_to_check is None and is_synthetic_uri(license_uri):
        uri_to_check = license_uri

    assert_synthetic_allowed(
        is_synthetic=is_synthetic,
        uri=uri_to_check,
        record_id=resolved_id,
        allow_synthetic=effective_allow_syn,
    )

    # 4. Validate positive population denominators & non-negative event counts
    sample_keys = set().union(*(r.keys() for r in rows))
    effective_pop_cols = (
        list(population_cols)
        if population_cols is not None
        else [c for c in ("population", "pop_denominator") if c in sample_keys]
    )
    effective_count_cols = (
        list(count_cols)
        if count_cols is not None
        else [c for c in ("count", "incident_count", "incidents") if c in sample_keys]
    )

    for col in effective_pop_cols:
        if col not in sample_keys:
            raise DatasetValidationError(f"Declared population column {col!r} missing from rows.")
    for col in effective_count_cols:
        if col not in sample_keys:
            raise DatasetValidationError(f"Declared count column {col!r} missing from rows.")

    for idx, row in enumerate(rows):
        for pcol in effective_pop_cols:
            pval = row.get(pcol)
            if pval is None or isinstance(pval, bool):
                raise DatasetValidationError(
                    f"Row {idx} has missing/invalid population denominator in {pcol!r}."
                )
            pfloat = float(pval)
            if not math.isfinite(pfloat) or pfloat <= 0.0:
                raise DatasetValidationError(
                    f"Row {idx} population denominator {pcol}={pval!r} must be strictly positive (> 0)."
                )
        for ccol in effective_count_cols:
            cval = row.get(ccol)
            if cval is None:
                continue
            if isinstance(cval, bool):
                raise DatasetValidationError(f"Row {idx} count {ccol!r} cannot be boolean.")
            cfloat = float(cval)
            if not math.isfinite(cfloat) or cfloat < 0.0:
                raise DatasetValidationError(
                    f"Row {idx} count {ccol}={cval!r} must be non-negative (>= 0) and finite."
                )

    # 4B. Census boundary/FIPS & racial-taxonomy denominator-consistency guard
    from sonderance.dynamics.spatial_diagnostics import audit_denominator_consistency

    effective_breaks: list[dict[str, Any]] = list(known_measurement_breaks or [])
    denom_audit = audit_denominator_consistency(
        rows,
        denominator_methodology=denominator_methodology,
        temporal_coverage_edtf=temporal_coverage_edtf,
        known_measurement_breaks=effective_breaks,
        population_cols=effective_pop_cols if effective_pop_cols else None,
        boundary_harmonized=boundary_harmonized
        or (modality_str == SourceModality.CENSUS_HARMONIZED_PANEL.value),
        denominator_harmonized=denominator_harmonized
        or (modality_str == SourceModality.CENSUS_HARMONIZED_PANEL.value),
        strict=strict_denominator_guard,
    )
    if denom_audit.has_corrupted_fips_mix:
        raise DenominatorMismatchError("; ".join(denom_audit.warnings))
    if not denom_audit.is_consistent:
        for iss in denom_audit.issues:
            effective_breaks.append(
                {
                    "auto_audit_warning": True,
                    "code": iss.code.value,
                    "severity": iss.severity,
                    "affected_years": list(iss.affected_years),
                    "affected_units": list(iss.affected_units),
                    "description": iss.message,
                }
            )

    # 5. Write deterministic Zstd Parquet frame into CAS
    pq_sha256, pq_relpath, pq_schema = cas.put_parquet_rows(rows)

    ark = mint_ark(
        ArkObjectKind.DATASET,
        f"{slug}-{version}-{str(resolved_id)[:8]}",
        naan=settings.ark_naan,
        shoulder=settings.ark_shoulder,
    )

    dataset = StatisticalDataset(
        id=resolved_id,
        ark_id=ark,
        slug=slug,
        version=version,
        title=title,
        unit_of_analysis=unit_of_analysis,
        universe_definition=universe_definition,
        denominator_methodology=denominator_methodology,
        temporal_coverage_edtf=temporal_coverage_edtf,
        geographic_scope=geographic_scope,
        source_modality=modality_str,
        missingness_regime=regime_str,
        known_measurement_breaks_json=effective_breaks,
        license_uri=license_uri,
        parquet_sha256=pq_sha256,
        parquet_cas_relpath=pq_relpath,
        row_count=len(rows),
        schema_json=pq_schema,
        is_synthetic=is_synthetic,
    )
    session.add(dataset)
    session.flush()

    register_lineage_node(
        session,
        node_kind="DATASET",
        object_id=dataset.id,
        ark_id=dataset.ark_id,
        content_sha256=pq_sha256,
    )
    return dataset
