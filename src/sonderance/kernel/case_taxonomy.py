"""Ring 0 Multi-Factor Mathematical Case Taxonomy, Heterogeneous Record Completeness Algebra,
Corpus Stratification & Selection-Bias Diagnostics, and MSE Capture-Matrix Extraction.

Architectural Invariant:
`sonderance.kernel.case_taxonomy` is strictly Ring 0 pure Python 3.12 + Pydantic v2 + SQLAlchemy 2.0.
It MUST NOT import from `ingestion`, `dynamics`, `discovery`, `community`, `understanding`,
`worker`, `config`, `cli`, `evaluation`, or `api`.
"""

from __future__ import annotations

import math
import os
import uuid
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from sonderance.kernel.ids import (
    ArkObjectKind,
    assert_synthetic_allowed,
    canonical_sha256,
    mint_ark,
    new_uuid7,
    synthetic_uuid,
)
from sonderance.kernel.lineage import register_lineage_node
from sonderance.kernel.models import CaseClassificationProfile, Entity


class FrozenCaseTaxonomyModel(BaseModel):
    """Immutable Ring 0 Pydantic v2 base model for case taxonomy and completeness algebra."""

    model_config = ConfigDict(frozen=True, extra="forbid")


class ScaleAndScopeStratum(StrEnum):
    """Six-tier organizational and geographic scale stratum spanning micro-incidents to regimes."""

    INDIVIDUAL_OR_HOUSEHOLD_INCIDENT = "INDIVIDUAL_OR_HOUSEHOLD_INCIDENT"
    WORKPLACE_OR_COMMERCIAL_SITE = "WORKPLACE_OR_COMMERCIAL_SITE"
    NEIGHBORHOOD_OR_TRANSIT_MICRO_SETTING = "NEIGHBORHOOD_OR_TRANSIT_MICRO_SETTING"
    MUNICIPAL_OR_COUNTY_EPISODE = "MUNICIPAL_OR_COUNTY_EPISODE"
    REGIONAL_OR_MULTI_SITE_CAMPAIGN = "REGIONAL_OR_MULTI_SITE_CAMPAIGN"
    NATIONAL_OR_FEDERAL_SYSTEMIC_REGIME = "NATIONAL_OR_FEDERAL_SYSTEMIC_REGIME"


class HarmAndMechanismCategory(StrEnum):
    """Multi-label harm and institutional exclusion mechanism taxonomy (lethal and non-lethal)."""

    LETHAL_INTERPERSONAL_OR_COLLECTIVE_VIOLENCE = "LETHAL_INTERPERSONAL_OR_COLLECTIVE_VIOLENCE"
    NON_LETHAL_BODILY_ASSAULT_OR_BATTERY = "NON_LETHAL_BODILY_ASSAULT_OR_BATTERY"
    VERBAL_HARASSMENT_THREAT_OR_INTIMIDATION = "VERBAL_HARASSMENT_THREAT_OR_INTIMIDATION"
    FORCED_DISPLACEMENT_EXPULSION_OR_INTERNMENT = "FORCED_DISPLACEMENT_EXPULSION_OR_INTERNMENT"
    PROPERTY_ARSON_VANDALISM_OR_SACRED_SITE_DESECRATION = (
        "PROPERTY_ARSON_VANDALISM_OR_SACRED_SITE_DESECRATION"
    )
    LABOR_EXPLOITATION_WAGE_OR_OCCUPATIONAL_EXCLUSION = (
        "LABOR_EXPLOITATION_WAGE_OR_OCCUPATIONAL_EXCLUSION"
    )
    MUNICIPAL_LICENSING_ZONING_OR_HOUSING_EXCLUSION = (
        "MUNICIPAL_LICENSING_ZONING_OR_HOUSING_EXCLUSION"
    )
    EDUCATIONAL_OR_PUBLIC_ACCOMMODATION_SEGREGATION = (
        "EDUCATIONAL_OR_PUBLIC_ACCOMMODATION_SEGREGATION"
    )
    CITIZENSHIP_NATURALIZATION_OR_TREATY_DISENFRANCHISEMENT = (
        "CITIZENSHIP_NATURALIZATION_OR_TREATY_DISENFRANCHISEMENT"
    )
    CUSTODIAL_FAMILY_SEPARATION_OR_INSTITUTIONAL_CONFINEMENT = (
        "CUSTODIAL_FAMILY_SEPARATION_OR_INSTITUTIONAL_CONFINEMENT"
    )
    JUDICIAL_OR_PROSECUTORIAL_UNDER_PROTECTION = "JUDICIAL_OR_PROSECUTORIAL_UNDER_PROTECTION"


class SettingDomain(StrEnum):
    """Primary physical, civic, or institutional setting where the historical or contemporary case unfolded."""

    PUBLIC_TRANSIT_OR_CORRIDOR = "PUBLIC_TRANSIT_OR_CORRIDOR"
    STREET_OR_PUBLIC_SPACE = "STREET_OR_PUBLIC_SPACE"
    SMALL_BUSINESS_OR_SERVICE_WORKPLACE = "SMALL_BUSINESS_OR_SERVICE_WORKPLACE"
    INDUSTRIAL_AGRICULTURAL_OR_EXTRACTIVE_SITE = "INDUSTRIAL_AGRICULTURAL_OR_EXTRACTIVE_SITE"
    RESIDENTIAL_OR_NEIGHBORHOOD = "RESIDENTIAL_OR_NEIGHBORHOOD"
    SCHOOL_OR_CAMPUS = "SCHOOL_OR_CAMPUS"
    RELIGIOUS_OR_COMMUNITY_INSTITUTION = "RELIGIOUS_OR_COMMUNITY_INSTITUTION"
    DETENTION_CAMP_OR_BOARDING_INSTITUTION = "DETENTION_CAMP_OR_BOARDING_INSTITUTION"
    COURT_OR_ADMINISTRATIVE_FORUM = "COURT_OR_ADMINISTRATIVE_FORUM"
    SETTING_UNOBSERVED = "SETTING_UNOBSERVED"


class InstitutionalActorCategory(StrEnum):
    """Private, associational, municipal, state, or federal actors documented in the case record."""

    PRIVATE_INDIVIDUAL_OR_SMALL_GROUP = "PRIVATE_INDIVIDUAL_OR_SMALL_GROUP"
    ORGANIZED_VIGILANTE_OR_MOB = "ORGANIZED_VIGILANTE_OR_MOB"
    LABOR_OR_TRADE_ASSOCIATION = "LABOR_OR_TRADE_ASSOCIATION"
    MUNICIPAL_POLICE_OR_PROSECUTOR = "MUNICIPAL_POLICE_OR_PROSECUTOR"
    MUNICIPAL_COUNCIL_OR_LICENSING_BOARD = "MUNICIPAL_COUNCIL_OR_LICENSING_BOARD"
    STATE_LEGISLATURE_OR_EXECUTIVE = "STATE_LEGISLATURE_OR_EXECUTIVE"
    STATE_OR_JUVENILE_COURT = "STATE_OR_JUVENILE_COURT"
    FEDERAL_EXECUTIVE_OR_MILITARY = "FEDERAL_EXECUTIVE_OR_MILITARY"
    FEDERAL_APPELLATE_OR_SUPREME_COURT = "FEDERAL_APPELLATE_OR_SUPREME_COURT"
    ACTOR_UNIDENTIFIED_IN_RECORD = "ACTOR_UNIDENTIFIED_IN_RECORD"


class LegalTrackPosture(StrEnum):
    """Procedural posture across pre-statutory, criminal, split-jurisdiction, civil, and redress tracks."""

    NO_FORMAL_LEGAL_PROCEEDING_RECORDED = "NO_FORMAL_LEGAL_PROCEEDING_RECORDED"
    PRE_STATUTORY_ERA_NO_HATE_CRIME_LAW = "PRE_STATUTORY_ERA_NO_HATE_CRIME_LAW"
    CRIMINAL_CHARGED_WITHOUT_BIAS_ENHANCEMENT = "CRIMINAL_CHARGED_WITHOUT_BIAS_ENHANCEMENT"
    SPLIT_MULTI_TRACK_OR_MULTI_JURISDICTION = "SPLIT_MULTI_TRACK_OR_MULTI_JURISDICTION"
    STATUTORY_HATE_CRIME_OR_CIVIL_RIGHTS_CHARGED_PENDING = (
        "STATUTORY_HATE_CRIME_OR_CIVIL_RIGHTS_CHARGED_PENDING"
    )
    STATUTORY_HATE_CRIME_OR_CIVIL_RIGHTS_ADJUDICATED = (
        "STATUTORY_HATE_CRIME_OR_CIVIL_RIGHTS_ADJUDICATED"
    )
    COMPETENCY_OR_PSYCHIATRIC_COMMITMENT_DIVERSION = (
        "COMPETENCY_OR_PSYCHIATRIC_COMMITMENT_DIVERSION"
    )
    CIVIL_CONSTITUTIONAL_OR_ADMINISTRATIVE_ADJUDICATION = (
        "CIVIL_CONSTITUTIONAL_OR_ADMINISTRATIVE_ADJUDICATION"
    )
    COMMISSION_INDEMNITY_OR_CORAM_NOBIS_REDRESS = "COMMISSION_INDEMNITY_OR_CORAM_NOBIS_REDRESS"
    UNSOLVED_OR_NO_ARREST_RECORDED = "UNSOLVED_OR_NO_ARREST_RECORDED"


class MediaSalienceTier(StrEnum):
    """Contemporaneous archival vs. press salience tier guarding against headline-only selection bias."""

    S0_ARCHIVAL_TRACE_ONLY = "S0_ARCHIVAL_TRACE_ONLY"
    S1_LOCAL_OR_ETHNIC_PRESS_ONLY = "S1_LOCAL_OR_ETHNIC_PRESS_ONLY"
    S2_REGIONAL_MULTI_OUTLET = "S2_REGIONAL_MULTI_OUTLET"
    S3_NATIONAL_OR_LANDMARK_SALIENCE = "S3_NATIONAL_OR_LANDMARK_SALIENCE"


class MissingnessAndRedactionRegime(StrEnum):
    """Structural archival missingness, reporting barrier, lawful redaction, or cultural protocol regime."""

    FULLY_OBSERVED_PUBLIC_RECORD = "FULLY_OBSERVED_PUBLIC_RECORD"
    SPARSE_SURVIVING_ARCHIVAL_TRACE = "SPARSE_SURVIVING_ARCHIVAL_TRACE"
    ADMINISTRATIVE_NON_REPORTING_OR_RECLASSIFICATION = (
        "ADMINISTRATIVE_NON_REPORTING_OR_RECLASSIFICATION"
    )
    LANGUAGE_OR_IMMIGRATION_REPORTING_BARRIER = "LANGUAGE_OR_IMMIGRATION_REPORTING_BARRIER"
    STATUTORY_JUVENILE_OR_LIVING_PERSON_REDACTION = (
        "STATUTORY_JUVENILE_OR_LIVING_PERSON_REDACTION"
    )
    CULTURAL_PROTOCOL_RESTRICTED_SCOPE = "CULTURAL_PROTOCOL_RESTRICTED_SCOPE"


class CaptureChannel(StrEnum):
    """Six canonical evidentiary capture lists defining the 6-bit capture-recapture signature."""

    JUDICIAL_OR_COURT_RECORD = "JUDICIAL_OR_COURT_RECORD"
    POLICE_OR_ADMINISTRATIVE_LEDGER = "POLICE_OR_ADMINISTRATIVE_LEDGER"
    CONTEMPORANEOUS_PERIODICAL_PRESS = "CONTEMPORANEOUS_PERIODICAL_PRESS"
    GOVERNMENT_COMMISSION_OR_STATUTE = "GOVERNMENT_COMMISSION_OR_STATUTE"
    CIVIL_RIGHTS_ORG_OR_COMMUNITY_INTAKE = "CIVIL_RIGHTS_ORG_OR_COMMUNITY_INTAKE"
    RETROSPECTIVE_ORAL_HISTORY_OR_MONOGRAPH = "RETROSPECTIVE_ORAL_HISTORY_OR_MONOGRAPH"


CANONICAL_CAPTURE_CHANNEL_ORDER: tuple[CaptureChannel, ...] = (
    CaptureChannel.JUDICIAL_OR_COURT_RECORD,
    CaptureChannel.POLICE_OR_ADMINISTRATIVE_LEDGER,
    CaptureChannel.CONTEMPORANEOUS_PERIODICAL_PRESS,
    CaptureChannel.GOVERNMENT_COMMISSION_OR_STATUTE,
    CaptureChannel.CIVIL_RIGHTS_ORG_OR_COMMUNITY_INTAKE,
    CaptureChannel.RETROSPECTIVE_ORAL_HISTORY_OR_MONOGRAPH,
)


class FieldObservabilityStatus(StrEnum):
    """Open-world slot observability distinguishing missingness from lawful redaction and non-applicability."""

    OBSERVED_VERIFIED = "OBSERVED_VERIFIED"
    OBSERVED_PARTIAL_OR_UNCERTAIN = "OBSERVED_PARTIAL_OR_UNCERTAIN"
    REDACTED_BY_LAW_OR_ETHICS = "REDACTED_BY_LAW_OR_ETHICS"
    NOT_APPLICABLE = "NOT_APPLICABLE"
    UNOBSERVED_MISSING = "UNOBSERVED_MISSING"


CANONICAL_CASE_OBSERVABILITY_SLOTS: tuple[str, ...] = (
    "temporal_anchor",
    "spatial_anchor",
    "affected_persons_or_community",
    "harm_mechanism",
    "setting_domain",
    "actor_profile",
    "official_response",
    "legal_disposition",
    "motive_evidence",
    "primary_verbatim_quote",
    "independent_corroboration",
    "quantitative_context",
)

_CANONICAL_SLOT_SET: frozenset[str] = frozenset(CANONICAL_CASE_OBSERVABILITY_SLOTS)


def _deduplicate_tuple[T](items: Sequence[T]) -> tuple[T, ...]:
    seen: set[T] = set()
    ordered: list[T] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            ordered.append(item)
    return tuple(ordered)


class CaseCompletenessMetrics(FrozenCaseTaxonomyModel):
    """Heterogeneous record completeness & epistemic uncertainty metrics over all 12 observability slots.

    Crucially separates true unobserved missingness (`UNOBSERVED_MISSING`) from lawful juvenile/living-person
    or ethical redaction (`REDACTED_BY_LAW_OR_ETHICS`) and structural non-applicability (`NOT_APPLICABLE`),
    so privacy-preserving R3 cases are never penalized as low-quality or incomplete records.
    """

    normalized_observability: dict[str, FieldObservabilityStatus]
    observed_verified_count: int = Field(ge=0, le=12)
    observed_partial_count: int = Field(ge=0, le=12)
    unobserved_missing_count: int = Field(ge=0, le=12)
    redacted_count: int = Field(ge=0, le=12)
    not_applicable_count: int = Field(ge=0, le=12)
    applicable_unredacted_denominator: int = Field(ge=0, le=12)
    observed_dimension_ratio: float = Field(ge=0.0, le=1.0)
    record_uncertainty_entropy_bits: float = Field(ge=0.0, le=12.0)
    capture_signature: str = Field(min_length=6, max_length=6)


def compute_case_completeness_metrics(
    field_observability: Mapping[str, FieldObservabilityStatus],
    capture_channels: Sequence[CaptureChannel],
) -> CaseCompletenessMetrics:
    """Compute 12-slot heterogeneous completeness ratio, uncertainty entropy (bits), and 6-bit capture signature."""
    unknown_keys = sorted(set(field_observability.keys()) - _CANONICAL_SLOT_SET)
    if unknown_keys:
        raise ValueError(
            f"Unknown field_observability slot(s) {unknown_keys!r}; must be subset of "
            f"{CANONICAL_CASE_OBSERVABILITY_SLOTS!r}."
        )
    if not capture_channels:
        raise ValueError("capture_channels must contain at least one CaptureChannel.")

    normalized: dict[str, FieldObservabilityStatus] = {
        slot: field_observability.get(slot, FieldObservabilityStatus.UNOBSERVED_MISSING)
        for slot in CANONICAL_CASE_OBSERVABILITY_SLOTS
    }

    verified = sum(
        1 for st in normalized.values() if st == FieldObservabilityStatus.OBSERVED_VERIFIED
    )
    partial = sum(
        1
        for st in normalized.values()
        if st == FieldObservabilityStatus.OBSERVED_PARTIAL_OR_UNCERTAIN
    )
    missing = sum(
        1 for st in normalized.values() if st == FieldObservabilityStatus.UNOBSERVED_MISSING
    )
    redacted = sum(
        1 for st in normalized.values() if st == FieldObservabilityStatus.REDACTED_BY_LAW_OR_ETHICS
    )
    not_app = sum(1 for st in normalized.values() if st == FieldObservabilityStatus.NOT_APPLICABLE)

    denom = len(CANONICAL_CASE_OBSERVABILITY_SLOTS) - redacted - not_app
    ratio = round((verified + 0.5 * partial) / denom, 6) if denom > 0 else 1.0
    entropy_bits = round(1.0 * missing + 0.5 * partial, 6)

    channel_set = set(capture_channels)
    capture_sig = "".join(
        "1" if ch in channel_set else "0" for ch in CANONICAL_CAPTURE_CHANNEL_ORDER
    )

    return CaseCompletenessMetrics(
        normalized_observability=normalized,
        observed_verified_count=verified,
        observed_partial_count=partial,
        unobserved_missing_count=missing,
        redacted_count=redacted,
        not_applicable_count=not_app,
        applicable_unredacted_denominator=denom,
        observed_dimension_ratio=ratio,
        record_uncertainty_entropy_bits=entropy_bits,
        capture_signature=capture_sig,
    )


class CaseFeatureVector(FrozenCaseTaxonomyModel):
    """Multi-factor mathematical taxonomy & observability vector characterizing any Sonderance case."""

    scale_stratum: ScaleAndScopeStratum
    harm_mechanisms: tuple[HarmAndMechanismCategory, ...]
    primary_setting_domain: SettingDomain = SettingDomain.SETTING_UNOBSERVED
    actor_categories: tuple[InstitutionalActorCategory, ...] = (
        InstitutionalActorCategory.ACTOR_UNIDENTIFIED_IN_RECORD,
    )
    legal_track_posture: LegalTrackPosture = LegalTrackPosture.NO_FORMAL_LEGAL_PROCEEDING_RECORDED
    media_salience_tier: MediaSalienceTier = MediaSalienceTier.S1_LOCAL_OR_ETHNIC_PRESS_ONLY
    missingness_regime: MissingnessAndRedactionRegime = (
        MissingnessAndRedactionRegime.SPARSE_SURVIVING_ARCHIVAL_TRACE
    )
    capture_channels: tuple[CaptureChannel, ...]
    field_observability: dict[str, FieldObservabilityStatus] = Field(default_factory=dict)
    affected_persons_lower: int | None = None
    affected_persons_upper: int | None = None
    scope_and_completeness_note: str

    @field_validator("harm_mechanisms", mode="after")
    @classmethod
    def _dedup_harm_mechanisms(
        cls, value: tuple[HarmAndMechanismCategory, ...]
    ) -> tuple[HarmAndMechanismCategory, ...]:
        deduped = _deduplicate_tuple(value)
        if not deduped:
            raise ValueError("harm_mechanisms must contain at least one HarmAndMechanismCategory.")
        return deduped

    @field_validator("actor_categories", mode="after")
    @classmethod
    def _dedup_actor_categories(
        cls, value: tuple[InstitutionalActorCategory, ...]
    ) -> tuple[InstitutionalActorCategory, ...]:
        deduped = _deduplicate_tuple(value)
        if not deduped:
            raise ValueError(
                "actor_categories must contain at least one InstitutionalActorCategory."
            )
        return deduped

    @field_validator("capture_channels", mode="after")
    @classmethod
    def _dedup_capture_channels(cls, value: tuple[CaptureChannel, ...]) -> tuple[CaptureChannel, ...]:
        deduped = _deduplicate_tuple(value)
        if not deduped:
            raise ValueError("capture_channels must contain at least one CaptureChannel.")
        return deduped

    @model_validator(mode="after")
    def _validate_observability_bounds_and_note(self) -> Self:
        unknown_slots = sorted(set(self.field_observability.keys()) - _CANONICAL_SLOT_SET)
        if unknown_slots:
            raise ValueError(
                f"Unknown field_observability slot(s) {unknown_slots!r}; valid slots are "
                f"{CANONICAL_CASE_OBSERVABILITY_SLOTS!r}."
            )
        if self.affected_persons_lower is not None and self.affected_persons_lower < 0:
            raise ValueError(
                f"affected_persons_lower must be >= 0, got {self.affected_persons_lower}."
            )
        if self.affected_persons_upper is not None and self.affected_persons_upper < 0:
            raise ValueError(
                f"affected_persons_upper must be >= 0, got {self.affected_persons_upper}."
            )
        if (
            self.affected_persons_lower is not None
            and self.affected_persons_upper is not None
            and self.affected_persons_upper < self.affected_persons_lower
        ):
            raise ValueError(
                f"affected_persons_upper ({self.affected_persons_upper}) must be >= "
                f"affected_persons_lower ({self.affected_persons_lower})."
            )
        if not self.scope_and_completeness_note.strip():
            raise ValueError("scope_and_completeness_note must be non-empty.")
        return self

    def compute_metrics(self) -> CaseCompletenessMetrics:
        """Compute normalized 12-slot completeness ratio, Shannon uncertainty bits, and capture bitstring."""
        return compute_case_completeness_metrics(self.field_observability, self.capture_channels)

    def canonical_payload(self) -> dict[str, Any]:
        """Return deterministic canonical payload suitable for RFC 8785 JCS SHA-256 hashing."""
        metrics = self.compute_metrics()
        return {
            "scale_stratum": self.scale_stratum.value,
            "harm_mechanisms": [h.value for h in self.harm_mechanisms],
            "primary_setting_domain": self.primary_setting_domain.value,
            "actor_categories": [a.value for a in self.actor_categories],
            "legal_track_posture": self.legal_track_posture.value,
            "media_salience_tier": self.media_salience_tier.value,
            "missingness_regime": self.missingness_regime.value,
            "capture_channels": [c.value for c in self.capture_channels],
            "capture_signature": metrics.capture_signature,
            "field_observability": {
                slot: st.value for slot, st in metrics.normalized_observability.items()
            },
            "observed_dimension_ratio": metrics.observed_dimension_ratio,
            "record_uncertainty_entropy_bits": metrics.record_uncertainty_entropy_bits,
            "affected_persons_lower": self.affected_persons_lower,
            "affected_persons_upper": self.affected_persons_upper,
            "scope_and_completeness_note": self.scope_and_completeness_note.strip(),
        }

    @classmethod
    def from_orm_profile(cls, profile: CaseClassificationProfile) -> CaseFeatureVector:
        """Reconstruct a validated `CaseFeatureVector` from a persisted `CaseClassificationProfile` row."""
        return case_feature_vector_from_profile(profile)


def case_feature_vector_from_profile(profile: CaseClassificationProfile) -> CaseFeatureVector:
    """Reconstruct a validated `CaseFeatureVector` from a `CaseClassificationProfile` ORM row."""
    return CaseFeatureVector(
        scale_stratum=ScaleAndScopeStratum(profile.scale_stratum),
        harm_mechanisms=tuple(
            HarmAndMechanismCategory(v) for v in (profile.harm_mechanisms_json or [])
        ),
        primary_setting_domain=SettingDomain(profile.primary_setting_domain),
        actor_categories=tuple(
            InstitutionalActorCategory(v) for v in (profile.actor_categories_json or [])
        ),
        legal_track_posture=LegalTrackPosture(profile.legal_track_posture),
        media_salience_tier=MediaSalienceTier(profile.media_salience_tier),
        missingness_regime=MissingnessAndRedactionRegime(profile.missingness_regime),
        capture_channels=tuple(
            CaptureChannel(v) for v in (profile.capture_channels_json or [])
        ),
        field_observability={
            str(k): FieldObservabilityStatus(v)
            for k, v in (profile.field_observability_json or {}).items()
        },
        affected_persons_lower=profile.affected_persons_lower,
        affected_persons_upper=profile.affected_persons_upper,
        scope_and_completeness_note=profile.scope_and_completeness_note,
    )


class CorpusStratificationSummary(FrozenCaseTaxonomyModel):
    """Corpus-wide multi-factor stratification, Shannon evenness, HHI concentration, and selection-bias audit."""

    total_cases: int = Field(ge=0)
    scale_stratum_counts: dict[str, int]
    harm_mechanism_counts: dict[str, int]
    primary_setting_domain_counts: dict[str, int]
    actor_category_counts: dict[str, int]
    legal_track_posture_counts: dict[str, int]
    media_salience_tier_counts: dict[str, int]
    missingness_regime_counts: dict[str, int]
    capture_channel_counts: dict[str, int]
    scale_by_salience_contingency: dict[str, dict[str, int]]
    legal_posture_by_harm_contingency: dict[str, dict[str, int]]
    scale_stratum_shannon_evenness: float = Field(ge=0.0, le=1.0)
    scale_stratum_hhi: float = Field(ge=0.0, le=1.0)
    media_salience_shannon_evenness: float = Field(ge=0.0, le=1.0)
    media_salience_hhi: float = Field(ge=0.0, le=1.0)
    s3_landmark_share: float = Field(ge=0.0, le=1.0)
    non_lethal_case_share: float = Field(ge=0.0, le=1.0)
    mean_observed_dimension_ratio: float = Field(ge=0.0, le=1.0)
    min_observed_dimension_ratio: float = Field(ge=0.0, le=1.0)
    max_observed_dimension_ratio: float = Field(ge=0.0, le=1.0)
    mean_uncertainty_entropy_bits: float = Field(ge=0.0, le=12.0)
    headline_bias_warning: bool


def _compute_shannon_evenness_and_hhi(
    counts_by_category: Mapping[str, int],
    *,
    total: int,
    num_categories: int,
) -> tuple[float, float]:
    """Compute normalized Shannon evenness J = H / ln(K) in [0, 1] and Herfindahl-Hirschman Index sum(p_i^2)."""
    if total <= 0 or num_categories <= 0:
        return 0.0, 0.0

    shannon_h = 0.0
    hhi = 0.0
    for count in counts_by_category.values():
        if count > 0:
            p = count / total
            shannon_h -= p * math.log(p)
            hhi += p * p

    evenness = (
        min(1.0, max(0.0, shannon_h / math.log(num_categories)))
        if num_categories > 1
        else 1.0
    )
    return round(evenness, 6), round(min(1.0, max(0.0, hhi)), 6)


def summarize_case_feature_vectors(
    vectors: Sequence[CaseFeatureVector],
) -> CorpusStratificationSummary:
    """Compute marginal distributions, 2D contingency tables, Shannon evenness, HHI, and selection-bias warnings."""
    scale_counts: dict[str, int] = {m.value: 0 for m in ScaleAndScopeStratum}
    harm_counts: dict[str, int] = {m.value: 0 for m in HarmAndMechanismCategory}
    setting_counts: dict[str, int] = {m.value: 0 for m in SettingDomain}
    actor_counts: dict[str, int] = {m.value: 0 for m in InstitutionalActorCategory}
    legal_counts: dict[str, int] = {m.value: 0 for m in LegalTrackPosture}
    salience_counts: dict[str, int] = {m.value: 0 for m in MediaSalienceTier}
    missingness_counts: dict[str, int] = {m.value: 0 for m in MissingnessAndRedactionRegime}
    channel_counts: dict[str, int] = {m.value: 0 for m in CANONICAL_CAPTURE_CHANNEL_ORDER}

    scale_by_salience: dict[str, dict[str, int]] = {
        sc.value: {ms.value: 0 for ms in MediaSalienceTier} for sc in ScaleAndScopeStratum
    }
    legal_by_harm: dict[str, dict[str, int]] = {
        lp.value: {hm.value: 0 for hm in HarmAndMechanismCategory} for lp in LegalTrackPosture
    }

    total = len(vectors)
    non_lethal_cases = 0
    obs_ratios: list[float] = []
    entropies: list[float] = []

    for vec in vectors:
        sc_val = vec.scale_stratum.value
        ms_val = vec.media_salience_tier.value
        lp_val = vec.legal_track_posture.value

        scale_counts[sc_val] += 1
        setting_counts[vec.primary_setting_domain.value] += 1
        legal_counts[lp_val] += 1
        salience_counts[ms_val] += 1
        missingness_counts[vec.missingness_regime.value] += 1
        scale_by_salience[sc_val][ms_val] += 1

        for hm in vec.harm_mechanisms:
            harm_counts[hm.value] += 1
            legal_by_harm[lp_val][hm.value] += 1

        for ac in vec.actor_categories:
            actor_counts[ac.value] += 1

        for ch in vec.capture_channels:
            channel_counts[ch.value] += 1

        if (
            HarmAndMechanismCategory.LETHAL_INTERPERSONAL_OR_COLLECTIVE_VIOLENCE
            not in vec.harm_mechanisms
        ):
            non_lethal_cases += 1

        metrics = vec.compute_metrics()
        obs_ratios.append(metrics.observed_dimension_ratio)
        entropies.append(metrics.record_uncertainty_entropy_bits)

    scale_evenness, scale_hhi = _compute_shannon_evenness_and_hhi(
        scale_counts,
        total=total,
        num_categories=len(ScaleAndScopeStratum),
    )
    salience_evenness, salience_hhi = _compute_shannon_evenness_and_hhi(
        salience_counts,
        total=total,
        num_categories=len(MediaSalienceTier),
    )

    if total > 0:
        raw_s3_share = (
            salience_counts[MediaSalienceTier.S3_NATIONAL_OR_LANDMARK_SALIENCE.value] / total
        )
        s3_share = round(raw_s3_share, 6)
        non_lethal_share = round(non_lethal_cases / total, 6)
        mean_obs = round(sum(obs_ratios) / total, 6)
        min_obs = round(min(obs_ratios), 6)
        max_obs = round(max(obs_ratios), 6)
        mean_ent = round(sum(entropies) / total, 6)
        headline_warning = bool(total >= 5 and raw_s3_share > 0.65)
    else:
        s3_share = 0.0
        non_lethal_share = 0.0
        mean_obs = 0.0
        min_obs = 0.0
        max_obs = 0.0
        mean_ent = 0.0
        headline_warning = False

    return CorpusStratificationSummary(
        total_cases=total,
        scale_stratum_counts=scale_counts,
        harm_mechanism_counts=harm_counts,
        primary_setting_domain_counts=setting_counts,
        actor_category_counts=actor_counts,
        legal_track_posture_counts=legal_counts,
        media_salience_tier_counts=salience_counts,
        missingness_regime_counts=missingness_counts,
        capture_channel_counts=channel_counts,
        scale_by_salience_contingency=scale_by_salience,
        legal_posture_by_harm_contingency=legal_by_harm,
        scale_stratum_shannon_evenness=scale_evenness,
        scale_stratum_hhi=scale_hhi,
        media_salience_shannon_evenness=salience_evenness,
        media_salience_hhi=salience_hhi,
        s3_landmark_share=s3_share,
        non_lethal_case_share=non_lethal_share,
        mean_observed_dimension_ratio=mean_obs,
        min_observed_dimension_ratio=min_obs,
        max_observed_dimension_ratio=max_obs,
        mean_uncertainty_entropy_bits=mean_ent,
        headline_bias_warning=headline_warning,
    )


def summarize_case_profiles(
    profiles: Sequence[CaseClassificationProfile],
) -> CorpusStratificationSummary:
    """Summarize persisted `CaseClassificationProfile` ORM rows into a `CorpusStratificationSummary`."""
    return summarize_case_feature_vectors(
        [case_feature_vector_from_profile(p) for p in profiles]
    )


def extract_mse_capture_matrix(
    vectors: Sequence[CaseFeatureVector],
    channels: Sequence[CaptureChannel],
) -> list[tuple[int, ...]]:
    """Extract non-zero K-list binary capture rows (K in {2, 3}) ready for `estimate_mse_dark_figure(incident_matrix=...)`."""
    if len(channels) not in (2, 3):
        raise ValueError(
            f"extract_mse_capture_matrix requires K in {{2, 3}} CaptureChannels; got K={len(channels)}."
        )
    if len(set(channels)) != len(channels):
        raise ValueError(
            f"extract_mse_capture_matrix requires distinct CaptureChannels; got duplicates in {list(channels)!r}."
        )

    matrix: list[tuple[int, ...]] = []
    for vec in vectors:
        vec_channels = set(vec.capture_channels)
        row = tuple(1 if ch in vec_channels else 0 for ch in channels)
        if any(row):
            matrix.append(row)
    return matrix


def _default_allow_synthetic_from_env() -> bool:
    env_mode = os.environ.get("SONDERANCE_ENV", "development").strip().lower()
    if env_mode == "production":
        return False
    raw = os.environ.get("SONDERANCE_ALLOW_SYNTHETIC_RECORDS")
    if raw is None:
        return True
    return raw.strip().lower() not in {"0", "false", "no", "off"}


def upsert_case_classification_profile(
    session: Session,
    *,
    event_entity_id: uuid.UUID,
    feature_vector: CaseFeatureVector,
    is_synthetic: bool = False,
    allow_synthetic: bool | None = None,
    naan: str = "99999",
    shoulder: str = "sond",
) -> CaseClassificationProfile:
    """Idempotently create or update a `CaseClassificationProfile` for `event_entity_id` in Ring 0."""
    event_ent = session.get(Entity, event_entity_id)
    if event_ent is None or event_ent.tombstoned_at is not None:
        raise ValueError(f"Event Entity {event_entity_id} is missing or tombstoned.")

    effective_allow_syn = (
        _default_allow_synthetic_from_env() if allow_synthetic is None else allow_synthetic
    )
    effective_is_syn = bool(is_synthetic or event_ent.is_synthetic)
    candidate_id = (
        synthetic_uuid(f"case_profile:{event_entity_id}") if effective_is_syn else new_uuid7()
    )
    assert_synthetic_allowed(
        is_synthetic=effective_is_syn,
        record_id=candidate_id,
        allow_synthetic=effective_allow_syn,
    )
    assert_synthetic_allowed(
        is_synthetic=event_ent.is_synthetic,
        record_id=event_ent.id,
        allow_synthetic=effective_allow_syn,
    )

    metrics = feature_vector.compute_metrics()
    norm_obs_json = {slot: st.value for slot, st in metrics.normalized_observability.items()}
    harm_json = [h.value for h in feature_vector.harm_mechanisms]
    actors_json = [a.value for a in feature_vector.actor_categories]
    channels_json = [c.value for c in feature_vector.capture_channels]
    clean_note = feature_vector.scope_and_completeness_note.strip()
    digest = canonical_sha256(
        {
            "event_entity_id": str(event_entity_id),
            **feature_vector.canonical_payload(),
        }
    )

    existing = session.scalar(
        select(CaseClassificationProfile).where(
            CaseClassificationProfile.event_entity_id == event_entity_id
        )
    )
    if existing is not None:
        if existing.canonical_sha256 == digest and existing.is_synthetic == effective_is_syn:
            return existing

        existing.scale_stratum = feature_vector.scale_stratum.value
        existing.primary_setting_domain = feature_vector.primary_setting_domain.value
        existing.legal_track_posture = feature_vector.legal_track_posture.value
        existing.media_salience_tier = feature_vector.media_salience_tier.value
        existing.missingness_regime = feature_vector.missingness_regime.value
        existing.harm_mechanisms_json = harm_json
        existing.actor_categories_json = actors_json
        existing.capture_channels_json = channels_json
        existing.capture_signature = metrics.capture_signature
        existing.field_observability_json = norm_obs_json
        existing.observed_dimension_ratio = metrics.observed_dimension_ratio
        existing.record_uncertainty_entropy_bits = metrics.record_uncertainty_entropy_bits
        existing.unobserved_dimension_count = metrics.unobserved_missing_count
        existing.redacted_dimension_count = metrics.redacted_count
        existing.affected_persons_lower = feature_vector.affected_persons_lower
        existing.affected_persons_upper = feature_vector.affected_persons_upper
        existing.scope_and_completeness_note = clean_note
        existing.canonical_sha256 = digest
        existing.is_synthetic = effective_is_syn
        existing.updated_at = datetime.now(UTC)
        session.flush()
        register_lineage_node(
            session,
            node_kind="CASE_PROFILE",
            object_id=existing.id,
            ark_id=existing.ark_id,
            content_sha256=digest,
        )
        return existing

    ark = mint_ark(
        ArkObjectKind.CASE_PROFILE,
        candidate_id,
        naan=naan,
        shoulder=shoulder,
    )
    now = datetime.now(UTC)
    profile = CaseClassificationProfile(
        id=candidate_id,
        ark_id=ark,
        event_entity_id=event_entity_id,
        scale_stratum=feature_vector.scale_stratum.value,
        primary_setting_domain=feature_vector.primary_setting_domain.value,
        legal_track_posture=feature_vector.legal_track_posture.value,
        media_salience_tier=feature_vector.media_salience_tier.value,
        missingness_regime=feature_vector.missingness_regime.value,
        harm_mechanisms_json=harm_json,
        actor_categories_json=actors_json,
        capture_channels_json=channels_json,
        capture_signature=metrics.capture_signature,
        field_observability_json=norm_obs_json,
        observed_dimension_ratio=metrics.observed_dimension_ratio,
        record_uncertainty_entropy_bits=metrics.record_uncertainty_entropy_bits,
        unobserved_dimension_count=metrics.unobserved_missing_count,
        redacted_dimension_count=metrics.redacted_count,
        affected_persons_lower=feature_vector.affected_persons_lower,
        affected_persons_upper=feature_vector.affected_persons_upper,
        scope_and_completeness_note=clean_note,
        canonical_sha256=digest,
        is_synthetic=effective_is_syn,
        created_at=now,
        updated_at=now,
    )
    session.add(profile)
    session.flush()
    register_lineage_node(
        session,
        node_kind="CASE_PROFILE",
        object_id=profile.id,
        ark_id=profile.ark_id,
        content_sha256=digest,
    )
    return profile


__all__ = [
    "CANONICAL_CAPTURE_CHANNEL_ORDER",
    "CANONICAL_CASE_OBSERVABILITY_SLOTS",
    "CaptureChannel",
    "CaseCompletenessMetrics",
    "CaseFeatureVector",
    "CorpusStratificationSummary",
    "FieldObservabilityStatus",
    "FrozenCaseTaxonomyModel",
    "HarmAndMechanismCategory",
    "InstitutionalActorCategory",
    "LegalTrackPosture",
    "MediaSalienceTier",
    "MissingnessAndRedactionRegime",
    "ScaleAndScopeStratum",
    "SettingDomain",
    "case_feature_vector_from_profile",
    "compute_case_completeness_metrics",
    "extract_mse_capture_matrix",
    "summarize_case_feature_vectors",
    "summarize_case_profiles",
    "upsert_case_classification_profile",
]
