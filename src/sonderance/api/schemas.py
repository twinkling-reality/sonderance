"""Pydantic v2 Request & Response DTOs for the Sonderance v1 Public & Stewardship API."""

from __future__ import annotations

import uuid
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from sonderance.community.attestation import StewardAttestationEnvelope
from sonderance.community.workflows import ContributionType, ReviewDecision
from sonderance.discovery.connections import ConnectionClass
from sonderance.ingestion.spatial_crosswalks import SpatialCrosswalkSpec
from sonderance.kernel.case_taxonomy import (
    CaptureChannel,
    FieldObservabilityStatus,
    HarmAndMechanismCategory,
    InstitutionalActorCategory,
    LegalTrackPosture,
    MediaSalienceTier,
    MissingnessAndRedactionRegime,
    ScaleAndScopeStratum,
    SettingDomain,
)
from sonderance.kernel.citations import TombstoneReasonCode
from sonderance.kernel.epistemic import (
    EpistemicRelationType,
    EvidentiaryStatus,
    RiskTier,
)
from sonderance.understanding.contracts import DisclosureDepth, QueryModality


class ApiRequestModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CreateSourceRequest(ApiRequestModel):
    uri: str = Field(min_length=4)
    title: str = Field(min_length=2)
    source_type: str = "NEWSPAPER"
    raw_text: str | None = None
    holding_institution: str | None = None
    reported_edtf: str | None = None
    copyright_status_uri: str = "http://rightsstatements.org/vocab/NoC-US/1.0/"
    tk_bc_labels: list[str] = Field(default_factory=list)
    stewardship_communities: list[str] = Field(default_factory=list)
    risk_tier: RiskTier = RiskTier.R0_PUBLIC_ARCHIVAL
    language_code: str = "en"
    ocr_legibility_score: float | None = Field(default=None, ge=0.0, le=1.0)
    provenance_chain_root_id: uuid.UUID | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    is_synthetic: bool = False


class ExtractCandidatesRequest(ApiRequestModel):
    subject_entity_id: uuid.UUID | None = None
    default_subject_label: str | None = None
    default_valid_edtf: str | None = None
    detect_relations: bool = True


class CreateEntityRequest(ApiRequestModel):
    entity_type: str = "PERSON"
    canonical_label: str = Field(min_length=1)
    description: str | None = None
    wikidata_qid: str | None = None
    is_living_person: bool = False
    risk_tier: RiskTier = RiskTier.R0_PUBLIC_ARCHIVAL
    stewardship_communities: list[str] = Field(default_factory=list)
    aliases: list[dict[str, str]] = Field(default_factory=list)
    is_synthetic: bool = False


class ResolveEntitiesRequest(ApiRequestModel):
    entity_ids: list[uuid.UUID] | None = None
    cannot_link_pairs: list[tuple[uuid.UUID, uuid.UUID]] = Field(default_factory=list)
    match_threshold: float = Field(default=0.72, gt=0.0, lt=1.0)


class PublishAssertionRequest(ApiRequestModel):
    reviewer_id: str = Field(min_length=2)
    evidentiary_status: EvidentiaryStatus | None = None
    review_rationale: str = "Verified against primary archival evidence spans."
    preserve_as_plural_disagreement: bool = False
    competing_with_assertion_id: uuid.UUID | None = None
    epistemic_relation_type: EpistemicRelationType = (
        EpistemicRelationType.INTERPRETIVE_FRAMING_DIVERGENCE
    )


class ReviseAssertionRequest(ApiRequestModel):
    updated_summary_statement: str = Field(min_length=3)
    revised_by: str = Field(min_length=2)
    reviewed_by: str | None = None
    change_rationale: str = Field(min_length=3)
    updated_valid_edtf: str | None = None
    supporting_evidence_span_ids: list[uuid.UUID] | None = None
    epistemic_effective_edtf: str | None = None
    attestation: StewardAttestationEnvelope | None = None


class TombstoneRequest(ApiRequestModel):
    reason_code: TombstoneReasonCode
    public_tombstone_note: str = Field(min_length=5)


class CreateSnapshotRequest(ApiRequestModel):
    edition_tag: str = "2026.12"
    title: str = Field(min_length=3)
    assertion_ids: list[uuid.UUID] = Field(min_length=1)
    responsible_contributors: list[str] = Field(min_length=1)


class PublishConnectionRequest(ApiRequestModel):
    connection_class: ConnectionClass
    from_entity_id: uuid.UUID
    to_entity_id: uuid.UUID
    title: str = Field(min_length=5)
    proposed_mechanism: str = Field(min_length=10)
    supporting_assertion_ids: list[uuid.UUID] = Field(min_length=1)
    contradicting_assertion_ids: list[uuid.UUID] = Field(default_factory=list)
    structural_divergences: list[str] = Field(min_length=1)
    falsification_criteria: str = Field(min_length=5)
    required_assumptions: list[str] = Field(default_factory=list)


class RegisterDatasetRequest(ApiRequestModel):
    slug: str = Field(min_length=2)
    version: str = "1.0.0"
    title: str = Field(min_length=3)
    unit_of_analysis: str = "county-year"
    universe_definition: str = Field(min_length=3)
    denominator_methodology: str = Field(min_length=3)
    temporal_coverage_edtf: str
    geographic_scope: str = Field(min_length=2)
    source_modality: str = "ARCHIVAL_EXTRACTION"
    missingness_regime: Literal["MCAR", "MAR", "MNAR"] = "MNAR"
    known_measurement_breaks: list[dict[str, Any]] = Field(default_factory=list)
    license_uri: str = "https://creativecommons.org/publicdomain/zero/1.0/"
    rows: list[dict[str, Any]] = Field(min_length=1)
    is_synthetic: bool = False
    source_uri: str | None = None


class RegisterForecastRequest(ApiRequestModel):
    dataset_id: uuid.UUID
    target_quantity: str = Field(min_length=3)
    geographic_scope: str = Field(min_length=2)
    training_period: str = Field(min_length=4)
    horizon_periods: int = Field(default=4, ge=1, le=24)
    value_col: str = "count"
    time_col: str = "year"
    coverage_col: str | None = None
    ascertainment_audited: bool = False
    reporting_rate_bounds: tuple[float, float] | None = None
    seasonal_period: int = Field(default=1, ge=1, le=52)
    model_family: Literal["damped_poisson_state", "linear_trend_glm"] = "damped_poisson_state"
    has_unbridged_regime_break: bool = False


class ScoreForecastRequest(ApiRequestModel):
    realized_values: list[float] = Field(min_length=1)


class SubmitContributionRequest(ApiRequestModel):
    contribution_type: ContributionType
    contributor_id: str = Field(min_length=2)
    contributor_affiliation: str | None = None
    conflict_of_interest_declaration: str = "None declared"
    research_task_id: uuid.UUID | None = None
    risk_tier: RiskTier | None = None
    payload: dict[str, Any]
    attestation: StewardAttestationEnvelope | None = None


class SubmitReviewRequest(ApiRequestModel):
    reviewer_id: str = Field(min_length=2)
    decision: ReviewDecision
    evidentiary_rationale: str = Field(min_length=5)
    reviewer_expertise_tags: list[str] = Field(default_factory=list)
    conflict_of_interest_declaration: str = "None declared"
    has_coi_conflict: bool = False
    preserve_as_plural_disagreement: bool = False
    attestation: StewardAttestationEnvelope | None = None


class AdjudicateContributionRequest(ApiRequestModel):
    preserve_as_plural_disagreement: bool | None = None
    epistemic_relation_type: EpistemicRelationType | None = None
    attestation: StewardAttestationEnvelope | None = None


class RegisterStewardIdentityRequest(ApiRequestModel):
    actor_id: str = Field(min_length=2, max_length=128)
    display_label: str = Field(min_length=2, max_length=180)
    ed25519_public_key_hex: str = Field(min_length=64, max_length=64)
    attestation_mode: Literal[
        "ORCID_VERIFIED",
        "PSEUDONYMOUS_STEWARD_KEY",
        "INSTITUTIONAL_ROLE",
    ] = "PSEUDONYMOUS_STEWARD_KEY"
    orcid_id: str | None = None
    orcid_verified: bool = False
    communities: list[str] = Field(default_factory=list)
    roles: list[str] = Field(default_factory=list)
    affiliation_institution: str | None = None


class RevokeStewardIdentityRequest(ApiRequestModel):
    reason: str = Field(min_length=4, max_length=256)
    revoked_by: str = Field(min_length=2, max_length=128)


class ExecuteBatchManifestRequest(ApiRequestModel):
    bundled_manifest: str | None = None
    manifest: dict[str, Any] | None = None
    resume: bool = True
    dry_run: bool = False


class RegisterSpatialCrosswalkRequest(ApiRequestModel):
    crosswalk: SpatialCrosswalkSpec


class HarmonizeCrosswalkRequest(ApiRequestModel):
    dataset_id: uuid.UUID
    unit_col: str = "unit_id"
    time_col: str | None = None
    extensive_count_cols: list[str] = Field(default_factory=list)
    intensive_rate_cols: list[str] = Field(default_factory=list)
    population_col: str | None = None
    output_slug: str | None = None
    output_version: str = "harmonized.1"


class CreateStewardshipPolicyRequest(ApiRequestModel):
    community_slug: str = Field(min_length=2)
    community_name: str = Field(min_length=2)
    access_level: Literal[
        "PUBLIC_OPEN",
        "ATTRIBUTION_AND_WARNING_REQUIRED",
        "COMMUNITY_STEWARD_GATED",
        "EMBARGOED_OR_SACRED",
    ] = "PUBLIC_OPEN"
    require_trauma_content_gate: bool = False
    forbid_generative_training: bool = False
    required_attribution_notice: str | None = None
    preferred_terminology_scheme: str | None = None


class UpsertR3CaseRequest(ApiRequestModel):
    event_entity_id: uuid.UUID
    documented_event_summary: str = Field(min_length=5)
    official_charges: list[dict[str, Any]] = Field(default_factory=list)
    alleged_motives: list[dict[str, Any]] = Field(default_factory=list)
    adjudicated_findings: list[dict[str, Any]] = Field(default_factory=list)
    bias_motive_established_in_law: bool = False
    private_living_persons_redacted: bool = True


class UpsertCaseProfileRequest(ApiRequestModel):
    event_entity_id: uuid.UUID
    scale_stratum: ScaleAndScopeStratum
    harm_mechanisms: list[HarmAndMechanismCategory] = Field(min_length=1)
    primary_setting_domain: SettingDomain = SettingDomain.SETTING_UNOBSERVED
    actor_categories: list[InstitutionalActorCategory] = Field(
        default_factory=lambda: [InstitutionalActorCategory.ACTOR_UNIDENTIFIED_IN_RECORD],
        min_length=1,
    )
    legal_track_posture: LegalTrackPosture = LegalTrackPosture.NO_FORMAL_LEGAL_PROCEEDING_RECORDED
    media_salience_tier: MediaSalienceTier = MediaSalienceTier.S1_LOCAL_OR_ETHNIC_PRESS_ONLY
    missingness_regime: MissingnessAndRedactionRegime = (
        MissingnessAndRedactionRegime.SPARSE_SURVIVING_ARCHIVAL_TRACE
    )
    capture_channels: list[CaptureChannel] = Field(min_length=1)
    field_observability: dict[str, FieldObservabilityStatus] = Field(default_factory=dict)
    affected_persons_lower: int | None = Field(default=None, ge=0)
    affected_persons_upper: int | None = Field(default=None, ge=0)
    scope_and_completeness_note: str = Field(min_length=1)
    is_synthetic: bool = False


class UnderstandApiRequest(ApiRequestModel):
    query_text: str = Field(min_length=2)
    modality_hint: QueryModality | None = None
    disclosure_depth: DisclosureDepth = DisclosureDepth.CONTEXTUAL
    focal_entity_id: uuid.UUID | None = None
    focal_dataset_id: uuid.UUID | None = None
    focal_analytical_run_id: uuid.UUID | None = None
    focal_forecast_id: uuid.UUID | None = None
    competing_assertion_ids: list[uuid.UUID] = Field(default_factory=list)
    parameter_bindings: dict[str, Any] = Field(default_factory=dict)


class EnqueueJobRequest(ApiRequestModel):
    job_type: str = Field(min_length=2)
    payload: dict[str, Any] = Field(default_factory=dict)
    dedup_key: str | None = None
