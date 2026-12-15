"""Declarative Batch Corpus Ingestion Engine & Checkpoint Ledger for Sonderance.

Loads strict Pydantic v2 YAML collection manifests (`yaml.safe_load` only) declaring
SKOS-XL concepts, historical places, primary archival sources, W3C/IIIF evidence spans
(with exact offset or verbatim quote verification and wire-reprint provenance chains),
entities, 5D epistemic assertions, typed historical relationships, and spatial crosswalks.

Enforces:
- Tier-3 restricted domain denylist (`assert_domain_permitted` -> `RestrictedSourcePolicyError`),
- CourtListener appellate vs. trial-docket filter (`is_permitted_appellate_precedential_record`
  -> `CourtListenerPrivacyFilterError`),
- Synthetic fixture isolation (`assert_synthetic_allowed` -> `SyntheticLeakageError`),
- CaMeL prompt-injection inspection (`inspect_and_sanitize_archival_text`), quarantining
  poisoned sources in `BatchIngestionCheckpoint` and refusing to publish any `PUBLISHED`
  assertion citing a quarantined source,
- Deterministic per-item `BatchIngestionCheckpoint` idempotency and crash-resume recovery.
"""

from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any, Literal, Self
from urllib.parse import urlsplit

import pyarrow as pa
import pyarrow.parquet as pq
import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from sonderance.community import R3FirewallViolationError, upsert_r3_contemporary_case
from sonderance.config import get_settings
from sonderance.dynamics.specs import (
    DatasetValidationError,
    MissingnessRegime,
    ProhibitedEstimandError,
    SourceModality,
    register_statistical_dataset,
)
from sonderance.ingestion.adapters.base import (
    IngestedSourceBundle,
    index_fts_document_if_available,
    persist_source_artifact,
)
from sonderance.ingestion.adapters.nara_courtlistener import (
    CourtListenerPrivacyFilterError,
    is_permitted_appellate_precedential_record,
)
from sonderance.ingestion.security import (
    assert_domain_permitted,
    inspect_and_sanitize_archival_text,
)
from sonderance.ingestion.spatial_crosswalks import (
    SpatialCrosswalkSpec,
    SpatialCrosswalkValidationError,
    register_spatial_crosswalk,
)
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
from sonderance.kernel.edtf import EDTFParseError, parse_edtf
from sonderance.kernel.epistemic import (
    ComprehensionMode,
    CorroborationProfile,
    EpistemicRelationType,
    EpistemicStateVector,
    EvidenceStance,
    EvidentiaryStatus,
    ExtractionCalibration,
    ExtractionOriginMode,
    HumanReviewStatus,
    LegalDetermination,
    Polarity,
    PublicationState,
    RelationshipSemantics,
    RiskTier,
    SpatialPrecision,
)
from sonderance.kernel.ids import (
    ArkObjectKind,
    assert_synthetic_allowed,
    canonical_json_bytes,
    canonical_sha256,
    generate_record_salt,
    mint_ark,
    new_uuid7,
    salted_envelope_commitment,
    synthetic_uuid,
)
from sonderance.kernel.lineage import (
    add_lineage_dependency,
    count_independent_provenance_chains,
    register_lineage_node,
)
from sonderance.kernel.models import (
    Assertion,
    AssertionEvidenceLink,
    AssertionRevision,
    BatchIngestionCheckpoint,
    Entity,
    EntityAlias,
    EvidenceSpan,
    HistoricalRelationship,
    Place,
    PlaceLocation,
    PlaceRelation,
    SkosConcept,
    SourceArtifact,
    SpatialCrosswalk,
    StatisticalDataset,
)

MANIFESTS_DIR: Path = Path(__file__).resolve().parent / "manifests"

_YAML_SAFE_LOADER: type[Any] = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
_SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")
_IIIF_XYWH_RE = re.compile(r"^(?:xywh=)?(?:pixel:|pct:)?\d+(?:\.\d+)?,\d+(?:\.\d+)?,\d+(?:\.\d+)?,\d+(?:\.\d+)?$")


class BatchManifestValidationError(ValueError):
    """Raised when a declarative batch manifest violates schema, referential integrity,
    character-offset, EDTF, or immutable checkpoint hash invariants.
    """


def _unwrap_manifest_domain_error(exc: ValidationError) -> None:
    for err in exc.errors():
        ctx = err.get("ctx")
        if isinstance(ctx, dict):
            orig = ctx.get("error")
            if isinstance(
                orig,
                (
                    ProhibitedEstimandError,
                    SpatialCrosswalkValidationError,
                    BatchManifestValidationError,
                    R3FirewallViolationError,
                    DatasetValidationError,
                ),
            ):
                raise orig from exc


class FrozenManifestModel(BaseModel):
    """Immutable declarative Pydantic v2 base model for batch ingestion manifests."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    def __init__(self, **data: Any) -> None:
        try:
            super().__init__(**data)
        except ValidationError as exc:
            _unwrap_manifest_domain_error(exc)
            raise

    @classmethod
    def model_validate(
        cls,
        obj: Any,
        *,
        strict: bool | None = None,
        extra: Literal["allow", "ignore", "forbid"] | None = None,
        from_attributes: bool | None = None,
        context: Any | None = None,
        by_alias: bool | None = None,
        by_name: bool | None = None,
    ) -> Self:
        try:
            return super().model_validate(
                obj,
                strict=strict,
                extra=extra,
                from_attributes=from_attributes,
                context=context,
                by_alias=by_alias,
                by_name=by_name,
            )
        except ValidationError as exc:
            _unwrap_manifest_domain_error(exc)
            raise


def _validate_edtf_field(value: str, *, field_name: str) -> None:
    try:
        parse_edtf(value)
    except EDTFParseError as exc:
        raise BatchManifestValidationError(
            f"Invalid EDTF string {value!r} in {field_name}: {exc}"
        ) from exc


class ManifestSkosLabelSpec(FrozenManifestModel):
    """SKOS-XL lexical label distinguishing respectful scholarly terms from archival exonyms."""

    literal_form: str
    label_role: Literal["prefLabel", "altLabel", "hiddenLabel", "archivalEuphemism"] = "altLabel"
    language_code: str = "en"
    usage_note: str | None = None

    @model_validator(mode="after")
    def validate_non_empty(self) -> Self:
        if not self.literal_form.strip():
            raise BatchManifestValidationError("ManifestSkosLabelSpec.literal_form cannot be empty.")
        return self


class ManifestSkosConceptSpec(FrozenManifestModel):
    """Declarative SKOS-XL controlled vocabulary concept."""

    concept_slug: str
    pref_label_en: str
    scope_note: str
    scheme_code: str = "SONDERANCE_HISTORICAL_JUSTICE"
    labels_xl: tuple[ManifestSkosLabelSpec, ...] = ()

    @model_validator(mode="after")
    def validate_concept(self) -> Self:
        for attr in ("concept_slug", "pref_label_en", "scope_note", "scheme_code"):
            if not getattr(self, attr).strip():
                raise BatchManifestValidationError(
                    f"ManifestSkosConceptSpec.{attr} cannot be empty."
                )
        return self


class ManifestPlaceRelationSpec(FrozenManifestModel):
    """Diachronic territorial or Indigenous treaty overlap relationship between places."""

    parent_place_key: str
    relation_type: str = "PART_OF"
    valid_edtf: str | None = None

    @model_validator(mode="after")
    def validate_place_rel(self) -> Self:
        if not self.parent_place_key.strip() or not self.relation_type.strip():
            raise BatchManifestValidationError(
                "ManifestPlaceRelationSpec parent_place_key and relation_type must be non-empty."
            )
        if self.valid_edtf is not None:
            _validate_edtf_field(self.valid_edtf, field_name="PlaceRelation.valid_edtf")
        return self


class ManifestPlaceSpec(FrozenManifestModel):
    """Declarative historical place with mandatory 9-tier `SpatialPrecision`."""

    key: str
    canonical_name: str
    feature_class: str = "P"
    spatial_precision: SpatialPrecision = SpatialPrecision.COUNTY_OR_ADMIN_DISTRICT_POLYGON
    latitude: float | None = None
    longitude: float | None = None
    uncertainty_radius_meters: float | None = None
    geojson_geometry: dict[str, Any] | None = None
    valid_edtf: str | None = None
    attested_names: tuple[dict[str, Any], ...] = ()
    relations: tuple[ManifestPlaceRelationSpec, ...] = ()

    @model_validator(mode="after")
    def validate_place(self) -> Self:
        if not self.key.strip() or not self.canonical_name.strip():
            raise BatchManifestValidationError(
                "ManifestPlaceSpec key and canonical_name must be non-empty."
            )
        if self.latitude is not None and (
            not math.isfinite(self.latitude) or not (-90.0 <= self.latitude <= 90.0)
        ):
            raise BatchManifestValidationError(
                f"Place {self.key!r} latitude {self.latitude} outside [-90, 90]."
            )
        if self.longitude is not None and (
            not math.isfinite(self.longitude) or not (-180.0 <= self.longitude <= 180.0)
        ):
            raise BatchManifestValidationError(
                f"Place {self.key!r} longitude {self.longitude} outside [-180, 180]."
            )
        if self.uncertainty_radius_meters is not None and (
            not math.isfinite(self.uncertainty_radius_meters)
            or self.uncertainty_radius_meters < 0.0
        ):
            raise BatchManifestValidationError(
                f"Place {self.key!r} uncertainty_radius_meters must be >= 0."
            )
        if self.valid_edtf is not None:
            _validate_edtf_field(self.valid_edtf, field_name=f"Place[{self.key}].valid_edtf")
        return self


class ManifestSpanSpec(FrozenManifestModel):
    """W3C Web Annotation dual-selector passage + optional IIIF 3.0 `xywh` canvas region."""

    key: str
    exact_quote: str
    char_start: int | None = None
    char_end: int | None = None
    iiif_canvas_uri: str | None = None
    iiif_xywh: str | None = None
    is_uncertain_transcription: bool = False
    translation_en: str | None = None
    contains_harmful_historical_language: bool = False

    @model_validator(mode="after")
    def validate_span_spec(self) -> Self:
        if not self.key.strip() or not self.exact_quote:
            raise BatchManifestValidationError(
                "ManifestSpanSpec key and exact_quote must be non-empty."
            )
        if (self.char_start is None) != (self.char_end is None):
            raise BatchManifestValidationError(
                f"Span {self.key!r} must specify both char_start and char_end or omit both."
            )
        if (
            self.char_start is not None
            and self.char_end is not None
            and (self.char_start < 0 or self.char_end <= self.char_start)
        ):
            raise BatchManifestValidationError(
                f"Span {self.key!r} has invalid offsets ({self.char_start}, {self.char_end})."
            )
        if self.iiif_xywh is not None and not _IIIF_XYWH_RE.match(self.iiif_xywh.strip()):
            raise BatchManifestValidationError(
                f"Span {self.key!r} has malformed IIIF xywh region {self.iiif_xywh!r}."
            )
        return self


class ManifestSourceSpec(FrozenManifestModel):
    """Declarative primary archival witness artifact with verified evidence spans."""

    key: str
    uri: str
    title: str
    source_type: str
    holding_institution: str
    reported_edtf: str
    copyright_status_uri: str = "http://rightsstatements.org/vocab/NoC-US/1.0/"
    tk_bc_labels: tuple[str, ...] = ()
    stewardship_communities: tuple[str, ...] = ()
    risk_tier: RiskTier = RiskTier.R0_PUBLIC_ARCHIVAL
    language_code: str = "en"
    ocr_legibility_score: float | None = Field(default=None, ge=0.0, le=1.0)
    provenance_parent_key: str | None = None
    raw_text: str
    metadata: dict[str, Any] = Field(default_factory=dict)
    spans: tuple[ManifestSpanSpec, ...] = ()
    is_synthetic: bool = False

    @model_validator(mode="after")
    def validate_source_and_spans(self) -> Self:
        for attr in ("key", "uri", "title", "source_type", "holding_institution", "raw_text"):
            if not getattr(self, attr).strip():
                raise BatchManifestValidationError(
                    f"ManifestSourceSpec.{attr} cannot be empty (source={self.key!r})."
                )
        _validate_edtf_field(
            self.reported_edtf,
            field_name=f"Source[{self.key}].reported_edtf",
        )

        for sp in self.spans:
            if sp.char_start is not None and sp.char_end is not None:
                if sp.char_end > len(self.raw_text):
                    raise BatchManifestValidationError(
                        f"Span {sp.key!r} char_end={sp.char_end} exceeds length of source "
                        f"{self.key!r} raw_text ({len(self.raw_text)})."
                    )
                sliced = self.raw_text[sp.char_start : sp.char_end]
                if sliced != sp.exact_quote:
                    raise BatchManifestValidationError(
                        f"Span {sp.key!r} offset mismatch in source {self.key!r}: "
                        f"raw_text[{sp.char_start}:{sp.char_end}]={sliced!r} != {sp.exact_quote!r}."
                    )
            else:
                if self.raw_text.find(sp.exact_quote) < 0:
                    raise BatchManifestValidationError(
                        f"Span {sp.key!r} exact_quote {sp.exact_quote!r} not found in "
                        f"source {self.key!r} raw_text."
                    )
        return self


class ManifestEntityAliasSpec(FrozenManifestModel):
    """Historical spelling, multilingual name, or orthographic alias variant."""

    name_variant: str
    language_code: str = "en"
    alias_kind: str = "VARIANT"
    valid_edtf: str | None = None

    @model_validator(mode="after")
    def validate_alias(self) -> Self:
        if not self.name_variant.strip():
            raise BatchManifestValidationError("ManifestEntityAliasSpec.name_variant cannot be empty.")
        if self.valid_edtf is not None:
            _validate_edtf_field(self.valid_edtf, field_name="EntityAlias.valid_edtf")
        return self


class ManifestEntitySpec(FrozenManifestModel):
    """Declarative historical entity referent (person, cohort, statute, court case, event)."""

    key: str
    canonical_label: str
    entity_type: str
    description: str
    wikidata_qid: str | None = None
    is_living_person: bool = False
    risk_tier: RiskTier = RiskTier.R0_PUBLIC_ARCHIVAL
    stewardship_communities: tuple[str, ...] = ()
    aliases: tuple[ManifestEntityAliasSpec, ...] = ()
    is_synthetic: bool = False

    @model_validator(mode="after")
    def validate_entity(self) -> Self:
        for attr in ("key", "canonical_label", "entity_type", "description"):
            if not getattr(self, attr).strip():
                raise BatchManifestValidationError(
                    f"ManifestEntitySpec.{attr} cannot be empty (entity={self.key!r})."
                )
        return self


def _default_curated_extraction_calibration() -> ExtractionCalibration:
    return ExtractionCalibration(
        origin_mode=ExtractionOriginMode.CURATED_HUMAN,
        extractor_id="sonderance_batch_manifest_curator",
        span_entailment_prob=1.0,
        human_review_status=HumanReviewStatus.VERIFIED_BY_REVIEWER,
        reviewer_id="sonderance_editorial_board",
    )


class ManifestAssertionSpec(FrozenManifestModel):
    """Declarative historical proposition carrying Quad-Temporal EDTF bounds & 5D Epistemic Vector."""

    key: str
    subject_entity_key: str
    predicate: str
    object_entity_key: str | None = None
    object_value: dict[str, Any] | None = None
    place_key: str | None = None
    summary_statement: str
    valid_edtf: str
    epistemic_effective_edtf: str | None = None
    comprehension_mode: ComprehensionMode = ComprehensionMode.EVALUATED_HISTORICAL_ASSERTION
    polarity: Polarity = Polarity.AFFIRMED
    evidentiary_status: EvidentiaryStatus = EvidentiaryStatus.PRIMARY_CONTEMPORANEOUS
    legal_determination: LegalDetermination = Field(default_factory=LegalDetermination)
    extraction_calibration: ExtractionCalibration = Field(
        default_factory=_default_curated_extraction_calibration
    )
    absence_of_evidence_scope: str | None = None
    supporting_span_keys: tuple[str, ...] = ()
    contradicting_span_keys: tuple[str, ...] = ()
    qualifying_span_keys: tuple[str, ...] = ()
    publication_state: PublicationState = PublicationState.PUBLISHED
    risk_tier: RiskTier = RiskTier.R0_PUBLIC_ARCHIVAL
    stewardship_communities: tuple[str, ...] = ()
    created_by: str = "sonderance_batch_manifest_curator"
    reviewed_by: str | None = "sonderance_editorial_board"
    change_rationale: str = "Verified Public Domain declarative batch manifest assertion."
    is_synthetic: bool = False

    @model_validator(mode="after")
    def validate_assertion_fields(self) -> Self:
        for attr in ("key", "subject_entity_key", "predicate", "summary_statement"):
            if not getattr(self, attr).strip():
                raise BatchManifestValidationError(
                    f"ManifestAssertionSpec.{attr} cannot be empty (assertion={self.key!r})."
                )
        _validate_edtf_field(
            self.valid_edtf,
            field_name=f"Assertion[{self.key}].valid_edtf",
        )
        if self.epistemic_effective_edtf is not None:
            _validate_edtf_field(
                self.epistemic_effective_edtf,
                field_name=f"Assertion[{self.key}].epistemic_effective_edtf",
            )
        if self.legal_determination.determination_date_edtf is not None:
            _validate_edtf_field(
                self.legal_determination.determination_date_edtf,
                field_name=f"Assertion[{self.key}].legal_determination.determination_date_edtf",
            )
        if (
            self.publication_state == PublicationState.PUBLISHED
            and self.polarity != Polarity.DOCUMENTED_ABSENCE_OF_EVIDENCE
            and not self.supporting_span_keys
        ):
            raise BatchManifestValidationError(
                f"Published assertion {self.key!r} must cite at least one supporting_span_key."
            )
        return self


class ManifestRelationshipSpec(FrozenManifestModel):
    """Declarative typed relationship between entities anchored to assertions."""

    key: str
    from_entity_key: str
    to_entity_key: str
    relation_type: str
    relationship_semantics: RelationshipSemantics = RelationshipSemantics.DIRECTLY_DOCUMENTED
    epistemic_relation_type: EpistemicRelationType | None = None
    backing_assertion_key: str | None = None
    competing_assertion_key: str | None = None
    valid_edtf: str | None = None
    rationale: str

    @model_validator(mode="after")
    def validate_relationship(self) -> Self:
        for attr in ("key", "from_entity_key", "to_entity_key", "relation_type", "rationale"):
            if not getattr(self, attr).strip():
                raise BatchManifestValidationError(
                    f"ManifestRelationshipSpec.{attr} cannot be empty (relationship={self.key!r})."
                )
        if self.valid_edtf is not None:
            _validate_edtf_field(
                self.valid_edtf,
                field_name=f"Relationship[{self.key}].valid_edtf",
            )
        return self


class ManifestCaseProfileSpec(FrozenManifestModel):
    """Declarative multi-factor case taxonomy & 12-slot heterogeneous record completeness spec."""

    key: str
    event_entity_key: str | None = None
    external_entity_canonical_label: str | None = None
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
    is_synthetic: bool = False

    def to_feature_vector(self) -> CaseFeatureVector:
        """Compile declarative manifest spec into a validated Ring 0 `CaseFeatureVector`."""
        return CaseFeatureVector(
            scale_stratum=self.scale_stratum,
            harm_mechanisms=self.harm_mechanisms,
            primary_setting_domain=self.primary_setting_domain,
            actor_categories=self.actor_categories,
            legal_track_posture=self.legal_track_posture,
            media_salience_tier=self.media_salience_tier,
            missingness_regime=self.missingness_regime,
            capture_channels=self.capture_channels,
            field_observability=dict(self.field_observability),
            affected_persons_lower=self.affected_persons_lower,
            affected_persons_upper=self.affected_persons_upper,
            scope_and_completeness_note=self.scope_and_completeness_note,
        )

    @model_validator(mode="after")
    def validate_case_profile_spec(self) -> Self:
        if not self.key.strip():
            raise BatchManifestValidationError("ManifestCaseProfileSpec.key cannot be empty.")
        has_internal = bool(self.event_entity_key and self.event_entity_key.strip())
        has_external = bool(
            self.external_entity_canonical_label and self.external_entity_canonical_label.strip()
        )
        if has_internal == has_external:
            raise BatchManifestValidationError(
                f"ManifestCaseProfileSpec {self.key!r} must specify exactly one of "
                "`event_entity_key` or `external_entity_canonical_label`."
            )
        try:
            self.to_feature_vector()
        except ValueError as exc:
            raise BatchManifestValidationError(
                f"ManifestCaseProfileSpec {self.key!r} failed CaseFeatureVector validation: {exc}"
            ) from exc
        return self


class ManifestR3CaseEnvelopeSpec(FrozenManifestModel):
    """Declarative R3 contemporary case 4-part epistemic & minor-privacy firewall spec."""

    key: str
    event_entity_key: str
    documented_event_summary: str
    official_charges: tuple[dict[str, Any], ...] = ()
    alleged_motives: tuple[dict[str, Any], ...] = ()
    adjudicated_findings: tuple[dict[str, Any], ...] = ()
    bias_motive_established_in_law: bool = False
    private_living_persons_redacted: bool = True
    disposition_verified_edtf: str = "2026-12"

    @model_validator(mode="after")
    def validate_r3_envelope_spec(self) -> Self:
        if not self.key.strip() or not self.event_entity_key.strip():
            raise BatchManifestValidationError(
                "ManifestR3CaseEnvelopeSpec key and event_entity_key must be non-empty."
            )
        _validate_edtf_field(
            self.disposition_verified_edtf,
            field_name=f"R3CaseEnvelope[{self.key}].disposition_verified_edtf",
        )
        if not self.private_living_persons_redacted:
            raise R3FirewallViolationError(
                f"R3CaseEnvelope {self.key!r} requires private_living_persons_redacted=True "
                "to protect living private individuals from doxxing and defamation per se."
            )
        if not self.documented_event_summary.strip():
            raise R3FirewallViolationError(
                f"R3CaseEnvelope {self.key!r} documented_event_summary cannot be empty."
            )

        for idx, ch in enumerate(self.official_charges):
            if not ch:
                raise R3FirewallViolationError(
                    f"R3CaseEnvelope {self.key!r} official_charges[{idx}] cannot be empty."
                )
            if ch.get("is_minor_respondent") is True or ch.get("juvenile_proceeding") is True:
                lower_keys = {str(k).strip().lower() for k in ch}
                forbidden_minor_keys = lower_keys & {"full_legal_name", "suspect_name"}
                if forbidden_minor_keys:
                    raise R3FirewallViolationError(
                        f"Minor-respondent doxxing violation in R3CaseEnvelope {self.key!r} "
                        f"official_charges[{idx}]: forbidden PII field(s) "
                        f"{sorted(forbidden_minor_keys)!r} present on juvenile/minor proceeding."
                    )
            if (
                ch.get("bias_motive_established_in_law") is True
                or ch.get("adjudicated_guilt") is True
            ):
                raise R3FirewallViolationError(
                    f"R3CaseEnvelope {self.key!r} official_charges[{idx}] cannot assert "
                    "adjudicated guilt or established bias motive in law."
                )
        return self


def _validate_parquet_sidecar_relpath(relpath: str, *, slug: str, version: str) -> None:
    if not relpath or relpath != relpath.strip():
        raise BatchManifestValidationError(
            f"ManifestStatisticalDatasetSpec ({slug!r}, {version!r}) rows_parquet_file cannot be "
            "empty or have leading/trailing whitespace."
        )
    if "\x00" in relpath or "\\" in relpath or relpath.startswith("/"):
        raise BatchManifestValidationError(
            f"ManifestStatisticalDatasetSpec ({slug!r}, {version!r}) rows_parquet_file "
            f"{relpath!r} must be a relative POSIX path without leading '/' or backslashes."
        )
    posix = PurePosixPath(relpath)
    if posix.is_absolute() or ".." in posix.parts:
        raise BatchManifestValidationError(
            f"ManifestStatisticalDatasetSpec ({slug!r}, {version!r}) rows_parquet_file "
            f"{relpath!r} must not contain '..' traversal segments or absolute paths."
        )
    if not relpath.endswith(".parquet") or posix.name == ".parquet":
        raise BatchManifestValidationError(
            f"ManifestStatisticalDatasetSpec ({slug!r}, {version!r}) rows_parquet_file "
            f"{relpath!r} must end with '.parquet'."
        )


class ManifestStatisticalDatasetSpec(FrozenManifestModel):
    """Declarative quantitative panel / statistical dataset spec persisted as Zstd Parquet in CAS."""

    slug: str
    version: str
    title: str
    unit_of_analysis: str
    universe_definition: str
    denominator_methodology: str
    temporal_coverage_edtf: str
    geographic_scope: str
    source_modality: SourceModality
    license_uri: str = "http://rightsstatements.org/vocab/NoC-US/1.0/"
    missingness_regime: MissingnessRegime = MissingnessRegime.MNAR
    known_measurement_breaks: tuple[dict[str, Any], ...] = ()
    population_cols: tuple[str, ...] = ()
    count_cols: tuple[str, ...] = ()
    boundary_harmonized: bool = False
    denominator_harmonized: bool = False
    strict_denominator_guard: bool = False
    source_uri: str | None = None
    rows: tuple[dict[str, Any], ...] = ()
    rows_parquet_file: str | None = None
    rows_parquet_sha256: str | None = None
    is_synthetic: bool = False

    @model_validator(mode="after")
    def validate_dataset_spec(self) -> Self:
        for attr in (
            "slug",
            "version",
            "title",
            "unit_of_analysis",
            "universe_definition",
            "denominator_methodology",
            "geographic_scope",
            "license_uri",
        ):
            if not getattr(self, attr).strip():
                raise BatchManifestValidationError(
                    f"ManifestStatisticalDatasetSpec.{attr} cannot be empty (slug={self.slug!r})."
                )
        _validate_edtf_field(
            self.temporal_coverage_edtf,
            field_name=f"StatisticalDataset[{self.slug}:{self.version}].temporal_coverage_edtf",
        )
        has_inline_rows = len(self.rows) > 0
        has_sidecar_file = self.rows_parquet_file is not None
        has_sidecar_sha = self.rows_parquet_sha256 is not None
        has_any_sidecar = has_sidecar_file or has_sidecar_sha

        if has_inline_rows and has_any_sidecar:
            raise BatchManifestValidationError(
                f"ManifestStatisticalDatasetSpec ({self.slug!r}, {self.version!r}) cannot specify "
                "both inline `rows` and Parquet sidecar fields (`rows_parquet_file` / `rows_parquet_sha256`)."
            )
        if not has_inline_rows and not has_any_sidecar:
            raise BatchManifestValidationError(
                f"ManifestStatisticalDatasetSpec ({self.slug!r}, {self.version!r}) must specify "
                "either non-empty inline `rows` or both `rows_parquet_file` and `rows_parquet_sha256`."
            )
        if has_sidecar_file != has_sidecar_sha:
            raise BatchManifestValidationError(
                f"ManifestStatisticalDatasetSpec ({self.slug!r}, {self.version!r}) must specify "
                "both `rows_parquet_file` and `rows_parquet_sha256` together."
            )
        if has_sidecar_file and has_sidecar_sha:
            assert self.rows_parquet_file is not None
            assert self.rows_parquet_sha256 is not None
            _validate_parquet_sidecar_relpath(
                self.rows_parquet_file,
                slug=self.slug,
                version=self.version,
            )
            if not _SHA256_HEX_RE.match(self.rows_parquet_sha256):
                raise BatchManifestValidationError(
                    f"ManifestStatisticalDatasetSpec ({self.slug!r}, {self.version!r}) "
                    f"rows_parquet_sha256 {self.rows_parquet_sha256!r} must be a lowercase "
                    "64-character hex SHA-256 digest."
                )
        return self


def resolve_manifest_dataset_rows(
    ds: ManifestStatisticalDatasetSpec,
    *,
    base_dir: Path | None = None,
) -> list[dict[str, Any]]:
    """Resolve inline rows or verify and load a content-hashed Zstd Parquet sidecar dataset."""
    if ds.rows:
        return [dict(r) for r in ds.rows]

    if ds.rows_parquet_file is None or ds.rows_parquet_sha256 is None:
        raise BatchManifestValidationError(
            f"StatisticalDataset ({ds.slug!r}, {ds.version!r}) has neither inline rows nor "
            "a complete Parquet sidecar reference."
        )

    _validate_parquet_sidecar_relpath(
        ds.rows_parquet_file,
        slug=ds.slug,
        version=ds.version,
    )
    root = (base_dir or MANIFESTS_DIR).resolve()
    candidate = (root / ds.rows_parquet_file).resolve()
    if not candidate.is_relative_to(root):
        raise BatchManifestValidationError(
            f"StatisticalDataset ({ds.slug!r}, {ds.version!r}) sidecar path "
            f"{ds.rows_parquet_file!r} escapes manifest root {str(root)!r}."
        )
    if not candidate.is_file():
        raise BatchManifestValidationError(
            f"StatisticalDataset ({ds.slug!r}, {ds.version!r}) Parquet sidecar file not found: "
            f"{candidate}"
        )

    raw_bytes = candidate.read_bytes()
    actual_sha256 = hashlib.sha256(raw_bytes).hexdigest()
    if actual_sha256 != ds.rows_parquet_sha256:
        raise BatchManifestValidationError(
            f"StatisticalDataset ({ds.slug!r}, {ds.version!r}) Parquet sidecar SHA-256 mismatch "
            f"for {ds.rows_parquet_file!r}: expected {ds.rows_parquet_sha256}, "
            f"computed {actual_sha256}."
        )

    try:
        table = pq.read_table(candidate)
        loaded_rows = table.to_pylist()
    except (OSError, pa.ArrowException, ValueError) as exc:
        raise BatchManifestValidationError(
            f"StatisticalDataset ({ds.slug!r}, {ds.version!r}) failed to read Parquet sidecar "
            f"{ds.rows_parquet_file!r}: {exc}"
        ) from exc

    if (
        not isinstance(loaded_rows, list)
        or len(loaded_rows) == 0
        or not all(isinstance(r, dict) for r in loaded_rows)
    ):
        raise BatchManifestValidationError(
            f"StatisticalDataset ({ds.slug!r}, {ds.version!r}) Parquet sidecar "
            f"{ds.rows_parquet_file!r} must contain a non-empty list of row records."
        )
    return loaded_rows


class BatchCollectionManifest(FrozenManifestModel):
    """Top-level declarative archival & spatial crosswalk batch ingestion manifest."""

    manifest_slug: str
    manifest_version: str
    title: str
    description: str
    curator_attribution: str = "Sonderance Archival Research Collective"
    license_uri: str = "http://rightsstatements.org/vocab/NoC-US/1.0/"
    created_edtf: str = "2026-12"
    skos_concepts: tuple[ManifestSkosConceptSpec, ...] = ()
    places: tuple[ManifestPlaceSpec, ...] = ()
    sources: tuple[ManifestSourceSpec, ...] = ()
    entities: tuple[ManifestEntitySpec, ...] = ()
    assertions: tuple[ManifestAssertionSpec, ...] = ()
    relationships: tuple[ManifestRelationshipSpec, ...] = ()
    spatial_crosswalks: tuple[SpatialCrosswalkSpec, ...] = ()
    case_profiles: tuple[ManifestCaseProfileSpec, ...] = ()
    r3_case_envelopes: tuple[ManifestR3CaseEnvelopeSpec, ...] = ()
    statistical_datasets: tuple[ManifestStatisticalDatasetSpec, ...] = ()

    @model_validator(mode="after")
    def validate_referential_integrity(self) -> Self:
        for attr in ("manifest_slug", "manifest_version", "title", "description", "license_uri"):
            if not getattr(self, attr).strip():
                raise BatchManifestValidationError(
                    f"BatchCollectionManifest.{attr} cannot be empty."
                )
        _validate_edtf_field(self.created_edtf, field_name="BatchCollectionManifest.created_edtf")

        # 1. Unique SKOS concept slugs
        seen_skos: set[str] = set()
        for sc in self.skos_concepts:
            if sc.concept_slug in seen_skos:
                raise BatchManifestValidationError(
                    f"Duplicate SKOS concept_slug {sc.concept_slug!r} in manifest."
                )
            seen_skos.add(sc.concept_slug)

        # 2. Unique place keys & valid parent_place_key links
        place_keys: set[str] = set()
        for pl in self.places:
            if pl.key in place_keys:
                raise BatchManifestValidationError(f"Duplicate place key {pl.key!r} in manifest.")
            place_keys.add(pl.key)
        for pl in self.places:
            for prel in pl.relations:
                if prel.parent_place_key == pl.key:
                    raise BatchManifestValidationError(
                        f"Place {pl.key!r} cannot reference itself as parent_place_key."
                    )
                if prel.parent_place_key not in place_keys:
                    raise BatchManifestValidationError(
                        f"Place {pl.key!r} references unknown parent_place_key "
                        f"{prel.parent_place_key!r}."
                    )

        # 3. Unique source keys, span keys, & acyclic provenance_parent_key chains
        sources_by_key: dict[str, ManifestSourceSpec] = {}
        span_to_source_key: dict[str, str] = {}
        for src in self.sources:
            if src.key in sources_by_key:
                raise BatchManifestValidationError(f"Duplicate source key {src.key!r} in manifest.")
            sources_by_key[src.key] = src
            for sp in src.spans:
                if sp.key in span_to_source_key:
                    raise BatchManifestValidationError(
                        f"Duplicate span key {sp.key!r} across sources "
                        f"{span_to_source_key[sp.key]!r} and {src.key!r}."
                    )
                span_to_source_key[sp.key] = src.key

        def _resolve_root_source_key(start_key: str) -> str:
            visited: set[str] = set()
            curr = start_key
            while True:
                if curr in visited:
                    raise BatchManifestValidationError(
                        f"Cycle detected in provenance_parent_key chain starting at {start_key!r}."
                    )
                visited.add(curr)
                parent_k = sources_by_key[curr].provenance_parent_key
                if parent_k is None:
                    return curr
                if parent_k not in sources_by_key:
                    raise BatchManifestValidationError(
                        f"Source {curr!r} references unknown provenance_parent_key {parent_k!r}."
                    )
                curr = parent_k

        source_root_by_key: dict[str, str] = {
            sk: _resolve_root_source_key(sk) for sk in sources_by_key
        }

        # 4. Unique entity keys
        entity_keys: set[str] = set()
        for ent in self.entities:
            if ent.key in entity_keys:
                raise BatchManifestValidationError(f"Duplicate entity key {ent.key!r} in manifest.")
            entity_keys.add(ent.key)

        # 5. Assertions referential integrity & compile-time 5D EpistemicStateVector check
        assertion_keys: set[str] = set()
        for asrt in self.assertions:
            if asrt.key in assertion_keys:
                raise BatchManifestValidationError(
                    f"Duplicate assertion key {asrt.key!r} in manifest."
                )
            assertion_keys.add(asrt.key)
            if asrt.subject_entity_key not in entity_keys:
                raise BatchManifestValidationError(
                    f"Assertion {asrt.key!r} references unknown subject_entity_key "
                    f"{asrt.subject_entity_key!r}."
                )
            if asrt.object_entity_key is not None and asrt.object_entity_key not in entity_keys:
                raise BatchManifestValidationError(
                    f"Assertion {asrt.key!r} references unknown object_entity_key "
                    f"{asrt.object_entity_key!r}."
                )
            if asrt.place_key is not None and asrt.place_key not in place_keys:
                raise BatchManifestValidationError(
                    f"Assertion {asrt.key!r} references unknown place_key {asrt.place_key!r}."
                )
            for sp_k in (
                *asrt.supporting_span_keys,
                *asrt.contradicting_span_keys,
                *asrt.qualifying_span_keys,
            ):
                if sp_k not in span_to_source_key:
                    raise BatchManifestValidationError(
                        f"Assertion {asrt.key!r} references unknown span key {sp_k!r}."
                    )

            indep_roots = {
                source_root_by_key[span_to_source_key[sp_k]] for sp_k in asrt.supporting_span_keys
            }
            try:
                EpistemicStateVector(
                    comprehension_mode=asrt.comprehension_mode,
                    polarity=asrt.polarity,
                    evidentiary_status=asrt.evidentiary_status,
                    legal_determination=asrt.legal_determination,
                    corroboration_profile=CorroborationProfile(
                        supporting_evidence_span_count=len(asrt.supporting_span_keys),
                        independent_provenance_chain_count=len(indep_roots),
                        contradicting_assertion_count=len(asrt.contradicting_span_keys),
                        absence_of_evidence_scope=asrt.absence_of_evidence_scope,
                    ),
                    extraction_calibration=asrt.extraction_calibration,
                )
            except ValueError as exc:
                raise BatchManifestValidationError(
                    f"Assertion {asrt.key!r} failed 5D EpistemicStateVector validation: {exc}"
                ) from exc

        # 6. Relationships referential integrity
        rel_keys: set[str] = set()
        for rel in self.relationships:
            if rel.key in rel_keys:
                raise BatchManifestValidationError(
                    f"Duplicate relationship key {rel.key!r} in manifest."
                )
            rel_keys.add(rel.key)
            if rel.from_entity_key not in entity_keys:
                raise BatchManifestValidationError(
                    f"Relationship {rel.key!r} references unknown from_entity_key "
                    f"{rel.from_entity_key!r}."
                )
            if rel.to_entity_key not in entity_keys:
                raise BatchManifestValidationError(
                    f"Relationship {rel.key!r} references unknown to_entity_key "
                    f"{rel.to_entity_key!r}."
                )
            if (
                rel.backing_assertion_key is not None
                and rel.backing_assertion_key not in assertion_keys
            ):
                raise BatchManifestValidationError(
                    f"Relationship {rel.key!r} references unknown backing_assertion_key "
                    f"{rel.backing_assertion_key!r}."
                )
            if (
                rel.competing_assertion_key is not None
                and rel.competing_assertion_key not in assertion_keys
            ):
                raise BatchManifestValidationError(
                    f"Relationship {rel.key!r} references unknown competing_assertion_key "
                    f"{rel.competing_assertion_key!r}."
                )

        # 7. Unique spatial crosswalk (slug, version) pairs
        seen_xwalks: set[tuple[str, str]] = set()
        for xw in self.spatial_crosswalks:
            pair = (xw.slug.strip(), xw.version.strip())
            if pair in seen_xwalks:
                raise BatchManifestValidationError(
                    f"Duplicate spatial_crosswalk (slug, version)={pair!r} in manifest."
                )
            seen_xwalks.add(pair)

        # 8. Case classification profiles referential integrity & uniqueness
        seen_cp_keys: set[str] = set()
        seen_cp_targets: set[tuple[str, str]] = set()
        for cp in self.case_profiles:
            if cp.key in seen_cp_keys:
                raise BatchManifestValidationError(
                    f"Duplicate case_profile key {cp.key!r} in manifest."
                )
            seen_cp_keys.add(cp.key)
            if cp.event_entity_key is not None and cp.event_entity_key.strip():
                ent_k = cp.event_entity_key.strip()
                if ent_k not in entity_keys:
                    raise BatchManifestValidationError(
                        f"CaseProfile {cp.key!r} references unknown event_entity_key {ent_k!r}."
                    )
                target_tag = ("internal", ent_k)
            else:
                assert cp.external_entity_canonical_label is not None
                target_tag = ("external", cp.external_entity_canonical_label.strip())
            if target_tag in seen_cp_targets:
                raise BatchManifestValidationError(
                    f"Duplicate case_profile target {target_tag!r} in manifest."
                )
            seen_cp_targets.add(target_tag)

        # 9. R3 contemporary case envelopes referential integrity & uniqueness
        seen_r3_keys: set[str] = set()
        seen_r3_entities: set[str] = set()
        for env in self.r3_case_envelopes:
            if env.key in seen_r3_keys:
                raise BatchManifestValidationError(
                    f"Duplicate r3_case_envelope key {env.key!r} in manifest."
                )
            seen_r3_keys.add(env.key)
            if env.event_entity_key not in entity_keys:
                raise BatchManifestValidationError(
                    f"R3CaseEnvelope {env.key!r} references unknown event_entity_key "
                    f"{env.event_entity_key!r}."
                )
            if env.event_entity_key in seen_r3_entities:
                raise BatchManifestValidationError(
                    f"Duplicate r3_case_envelope event_entity_key {env.event_entity_key!r} in manifest."
                )
            seen_r3_entities.add(env.event_entity_key)

        # 10. Unique statistical dataset (slug, version) pairs
        seen_datasets: set[tuple[str, str]] = set()
        for ds in self.statistical_datasets:
            ds_pair = (ds.slug.strip(), ds.version.strip())
            if ds_pair in seen_datasets:
                raise BatchManifestValidationError(
                    f"Duplicate statistical_dataset (slug, version)={ds_pair!r} in manifest."
                )
            seen_datasets.add(ds_pair)

        return self


@dataclass(frozen=True, slots=True)
class QuarantinedManifestItem:
    """Audit record for a source, assertion, or relationship quarantined by CaMeL defense."""

    item_key: str
    reason: str
    matched_patterns: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class BatchIngestionReport:
    """Structured execution report returned by `execute_batch_manifest`."""

    manifest_slug: str
    manifest_version: str
    manifest_sha256: str
    dry_run: bool
    total_items: int
    ingested_count: int
    skipped_idempotent_count: int
    quarantined_count: int
    quarantined_items: tuple[QuarantinedManifestItem, ...] = ()
    minted_arks_by_item_key: dict[str, str] = field(default_factory=dict)
    counts_by_kind: dict[str, int] = field(default_factory=dict)


def load_manifest_file(path: Path) -> BatchCollectionManifest:
    """Parse a declarative YAML batch manifest strictly via safe YAML loading (`CSafeLoader`/`SafeLoader`)."""
    manifest_path = Path(path)
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Batch manifest file not found: {manifest_path}")
    raw_text = manifest_path.read_text(encoding="utf-8")
    parsed = yaml.load(raw_text, Loader=_YAML_SAFE_LOADER)
    if not isinstance(parsed, dict):
        raise BatchManifestValidationError(
            f"Expected YAML mapping at root of {manifest_path.name}, got {type(parsed).__name__}."
        )
    return BatchCollectionManifest.model_validate(parsed)


def list_bundled_manifests() -> list[Path]:
    """Return deterministically sorted paths to all bundled Public Domain YAML manifests."""
    if not MANIFESTS_DIR.is_dir():
        return []
    return sorted(MANIFESTS_DIR.glob("*.yaml"), key=lambda p: p.name)


def load_bundled_manifest(name_or_slug: str) -> BatchCollectionManifest:
    """Load one of Sonderance's bundled YAML manifests by filename, stem, or `manifest_slug`."""
    cleaned = name_or_slug.strip()
    if not cleaned:
        raise BatchManifestValidationError("Bundled manifest name_or_slug cannot be empty.")

    norm_target = cleaned.removesuffix(".yaml").removesuffix(".yml").replace("-", "_").lower()
    for candidate_path in list_bundled_manifests():
        if candidate_path.name == cleaned or candidate_path.stem.replace("-", "_").lower() == norm_target:
            return load_manifest_file(candidate_path)

    for candidate_path in list_bundled_manifests():
        manifest = load_manifest_file(candidate_path)
        if (
            manifest.manifest_slug == cleaned
            or manifest.manifest_slug.replace("-", "_").lower() == norm_target
        ):
            return manifest

    raise FileNotFoundError(f"Unknown bundled manifest: {name_or_slug!r}")


def _is_courtlistener_uri(uri: str) -> bool:
    hostname = (urlsplit(uri.strip()).hostname or "").lower().rstrip(".")
    return (
        hostname == "courtlistener.com"
        or hostname.endswith(".courtlistener.com")
        or "com-courtlistener-storage" in hostname
    )


def _enforce_source_policy_gates(
    src: ManifestSourceSpec,
    *,
    allow_synthetic: bool,
) -> None:
    """Enforce Tier-3 domain denylist, synthetic isolation, and CourtListener RECAP filter."""
    assert_domain_permitted(src.uri)
    target_id = synthetic_uuid(src.uri) if src.is_synthetic else new_uuid7()
    assert_synthetic_allowed(
        is_synthetic=src.is_synthetic,
        uri=src.uri,
        record_id=target_id,
        allow_synthetic=allow_synthetic,
    )
    if _is_courtlistener_uri(src.uri):
        cl_payload: dict[str, Any] = dict(src.metadata)
        cl_payload.setdefault("uri", src.uri)
        if "record_type" not in cl_payload and src.source_type.strip().lower() in {
            "recap",
            "recap_document",
            "recap_docket",
            "docket_entry",
            "pacer_filing",
            "trial_motion",
            "trial_pleading",
        }:
            cl_payload["record_type"] = src.source_type.strip().lower()
        permitted, reason = is_permitted_appellate_precedential_record(cl_payload)
        if not permitted:
            raise CourtListenerPrivacyFilterError(reason)


def _topological_sort_sources(sources: tuple[ManifestSourceSpec, ...]) -> list[ManifestSourceSpec]:
    """Order sources so root provenance sources precede derivative wire-reprint children."""
    by_key = {s.key: s for s in sources}
    ordered: list[ManifestSourceSpec] = []
    emitted: set[str] = set()

    def _visit(src: ManifestSourceSpec) -> None:
        if src.key in emitted:
            return
        if src.provenance_parent_key is not None and src.provenance_parent_key in by_key:
            _visit(by_key[src.provenance_parent_key])
        emitted.add(src.key)
        ordered.append(src)

    for s in sources:
        _visit(s)
    return ordered


def _upsert_checkpoint(
    session: Session,
    *,
    manifest_slug: str,
    manifest_version: str,
    manifest_sha256: str,
    item_key: str,
    item_sha256: str,
    status: str,
    minted_ark_id: str | None,
    detail_json: dict[str, Any],
) -> BatchIngestionCheckpoint:
    existing = session.scalar(
        select(BatchIngestionCheckpoint).where(
            BatchIngestionCheckpoint.manifest_slug == manifest_slug,
            BatchIngestionCheckpoint.manifest_version == manifest_version,
            BatchIngestionCheckpoint.item_key == item_key,
        )
    )
    if existing is not None:
        if existing.item_sha256 != item_sha256:
            raise BatchManifestValidationError(
                f"Checkpoint hash mismatch for ({manifest_slug!r}, {manifest_version!r}, "
                f"{item_key!r}): stored {existing.item_sha256} != current {item_sha256}."
            )
        existing.status = status
        existing.minted_ark_id = minted_ark_id
        existing.detail_json = detail_json
        existing.processed_at = datetime.now(UTC)
        session.flush()
        return existing

    cp = BatchIngestionCheckpoint(
        manifest_slug=manifest_slug,
        manifest_version=manifest_version,
        manifest_sha256=manifest_sha256,
        item_key=item_key,
        item_sha256=item_sha256,
        status=status,
        minted_ark_id=minted_ark_id,
        detail_json=detail_json,
    )
    session.add(cp)
    session.flush()
    return cp


def _get_verified_checkpoint(
    session: Session,
    *,
    manifest_slug: str,
    manifest_version: str,
    item_key: str,
    expected_item_sha256: str,
) -> BatchIngestionCheckpoint | None:
    cp = session.scalar(
        select(BatchIngestionCheckpoint).where(
            BatchIngestionCheckpoint.manifest_slug == manifest_slug,
            BatchIngestionCheckpoint.manifest_version == manifest_version,
            BatchIngestionCheckpoint.item_key == item_key,
        )
    )
    if cp is not None and cp.item_sha256 != expected_item_sha256:
        raise BatchManifestValidationError(
            f"Immutable checkpoint violation on ({manifest_slug!r}, {manifest_version!r}, "
            f"{item_key!r}): previously ingested sha256={cp.item_sha256}, got {expected_item_sha256}. "
            f"Bump manifest_version to publish modified items."
        )
    return cp


def _persist_or_get_skos(session: Session, spec: ManifestSkosConceptSpec) -> SkosConcept:
    settings = get_settings()
    existing = session.scalar(
        select(SkosConcept).where(SkosConcept.concept_slug == spec.concept_slug)
    )
    if existing is not None:
        return existing
    cid = new_uuid7()
    concept = SkosConcept(
        id=cid,
        ark_id=mint_ark(
            ArkObjectKind.VOCAB,
            spec.concept_slug,
            naan=settings.ark_naan,
            shoulder=settings.ark_shoulder,
        ),
        scheme_code=spec.scheme_code,
        concept_slug=spec.concept_slug,
        pref_label_en=spec.pref_label_en,
        scope_note=spec.scope_note,
        labels_xl_json=[lbl.model_dump(mode="json") for lbl in spec.labels_xl],
    )
    session.add(concept)
    session.flush()
    return concept


def _persist_or_get_place(session: Session, spec: ManifestPlaceSpec) -> Place:
    settings = get_settings()
    existing = session.scalar(
        select(Place).where(Place.canonical_name == spec.canonical_name)
    )
    if existing is not None:
        return existing

    pid = new_uuid7()
    place = Place(
        id=pid,
        ark_id=mint_ark(
            ArkObjectKind.PLACE,
            pid,
            naan=settings.ark_naan,
            shoulder=settings.ark_shoulder,
        ),
        canonical_name=spec.canonical_name,
        feature_class=spec.feature_class,
        attested_names_json=[dict(a) for a in spec.attested_names],
    )
    session.add(place)
    session.flush()

    v_min: int | None = None
    v_max: int | None = None
    if spec.valid_edtf is not None:
        bounds = parse_edtf(spec.valid_edtf)
        v_min = bounds.min_start
        v_max = bounds.max_end

    session.add(
        PlaceLocation(
            place_id=place.id,
            spatial_precision=spec.spatial_precision.value,
            uncertainty_radius_meters=spec.uncertainty_radius_meters,
            latitude=spec.latitude,
            longitude=spec.longitude,
            geojson_geometry=spec.geojson_geometry,
            valid_edtf=spec.valid_edtf,
            valid_min_start=v_min,
            valid_max_end=v_max,
        )
    )
    session.flush()
    return place


def _ensure_place_relation(
    session: Session,
    *,
    child: Place,
    parent: Place,
    rel_spec: ManifestPlaceRelationSpec,
) -> None:
    existing = session.scalar(
        select(PlaceRelation).where(
            PlaceRelation.child_place_id == child.id,
            PlaceRelation.parent_place_id == parent.id,
            PlaceRelation.relation_type == rel_spec.relation_type,
        )
    )
    if existing is not None:
        return
    v_min: int | None = None
    v_max: int | None = None
    if rel_spec.valid_edtf is not None:
        bounds = parse_edtf(rel_spec.valid_edtf)
        v_min = bounds.min_start
        v_max = bounds.max_end
    session.add(
        PlaceRelation(
            child_place_id=child.id,
            parent_place_id=parent.id,
            relation_type=rel_spec.relation_type,
            valid_edtf=rel_spec.valid_edtf,
            valid_min_start=v_min,
            valid_max_end=v_max,
        )
    )
    session.flush()


def _persist_or_get_span(
    session: Session,
    *,
    source: SourceArtifact,
    span_spec: ManifestSpanSpec,
) -> EvidenceSpan:
    settings = get_settings()
    full_text = source.raw_text or ""
    if (
        span_spec.char_start is not None
        and span_spec.char_end is not None
        and full_text[span_spec.char_start : span_spec.char_end] == span_spec.exact_quote
    ):
        start = span_spec.char_start
        end = span_spec.char_end
    else:
        start = full_text.find(span_spec.exact_quote)
        if start < 0:
            raise BatchManifestValidationError(
                f"Span {span_spec.key!r} quote {span_spec.exact_quote!r} not found in "
                f"stored text of source {source.uri!r}."
            )
        end = start + len(span_spec.exact_quote)

    prefix = full_text[max(0, start - 64) : start]
    suffix = full_text[end : min(len(full_text), end + 64)]

    existing = session.scalar(
        select(EvidenceSpan).where(
            EvidenceSpan.source_id == source.id,
            EvidenceSpan.char_start == start,
            EvidenceSpan.char_end == end,
        )
    )
    if existing is not None:
        if existing.iiif_canvas_uri is None and span_spec.iiif_canvas_uri is not None:
            existing.iiif_canvas_uri = span_spec.iiif_canvas_uri
        if existing.iiif_xywh is None and span_spec.iiif_xywh is not None:
            existing.iiif_xywh = span_spec.iiif_xywh
        session.flush()
        return existing

    sid = new_uuid7()
    span = EvidenceSpan(
        id=sid,
        ark_id=mint_ark(
            ArkObjectKind.SPAN,
            sid,
            naan=settings.ark_naan,
            shoulder=settings.ark_shoulder,
        ),
        source_id=source.id,
        exact_quote=span_spec.exact_quote,
        prefix_context=prefix,
        suffix_context=suffix,
        char_start=start,
        char_end=end,
        iiif_canvas_uri=span_spec.iiif_canvas_uri,
        iiif_xywh=span_spec.iiif_xywh,
        is_uncertain_transcription=span_spec.is_uncertain_transcription,
        translation_en=span_spec.translation_en,
        contains_harmful_historical_language=span_spec.contains_harmful_historical_language,
        span_sha256=canonical_sha256(
            {
                "source_id": source.id,
                "start": start,
                "end": end,
                "quote": span_spec.exact_quote,
            }
        ),
    )
    session.add(span)
    session.flush()

    index_fts_document_if_available(
        session,
        doc_kind="EVIDENCE_SPAN",
        object_id=span.id,
        ark_id=span.ark_id,
        title_or_predicate=source.title,
        body_text=span_spec.exact_quote,
    )
    return span


def _persist_or_get_entity(
    session: Session,
    spec: ManifestEntitySpec,
    *,
    allow_synthetic: bool,
) -> Entity:
    settings = get_settings()
    eid = synthetic_uuid(f"entity:{spec.key}") if spec.is_synthetic else new_uuid7()
    assert_synthetic_allowed(
        is_synthetic=spec.is_synthetic,
        record_id=eid,
        allow_synthetic=allow_synthetic,
    )

    existing = session.scalar(
        select(Entity).where(
            Entity.canonical_label == spec.canonical_label,
            Entity.entity_type == spec.entity_type,
        )
    )
    if existing is not None:
        if existing.wikidata_qid is None and spec.wikidata_qid:
            existing.wikidata_qid = spec.wikidata_qid
        if spec.aliases:
            existing_aliases = {
                (a.name_variant, a.language_code)
                for a in session.scalars(
                    select(EntityAlias).where(EntityAlias.entity_id == existing.id)
                ).all()
            }
            added_alias = False
            for alias in spec.aliases:
                pair = (alias.name_variant, alias.language_code)
                if pair not in existing_aliases:
                    session.add(
                        EntityAlias(
                            entity_id=existing.id,
                            name_variant=alias.name_variant,
                            language_code=alias.language_code,
                            alias_kind=alias.alias_kind,
                            valid_edtf=alias.valid_edtf,
                        )
                    )
                    existing_aliases.add(pair)
                    added_alias = True
            if added_alias:
                session.flush()
        return existing

    entity = Entity(
        id=eid,
        ark_id=mint_ark(
            ArkObjectKind.ENTITY,
            eid,
            naan=settings.ark_naan,
            shoulder=settings.ark_shoulder,
        ),
        entity_type=spec.entity_type,
        canonical_label=spec.canonical_label,
        description=spec.description,
        wikidata_qid=spec.wikidata_qid,
        is_living_person=spec.is_living_person,
        risk_tier=spec.risk_tier.value,
        stewardship_communities_json=list(spec.stewardship_communities),
        is_synthetic=spec.is_synthetic,
    )
    session.add(entity)
    session.flush()

    for alias in spec.aliases:
        session.add(
            EntityAlias(
                entity_id=entity.id,
                name_variant=alias.name_variant,
                language_code=alias.language_code,
                alias_kind=alias.alias_kind,
                valid_edtf=alias.valid_edtf,
            )
        )
    session.flush()
    return entity


def _persist_or_get_assertion(
    session: Session,
    spec: ManifestAssertionSpec,
    *,
    subject: Entity,
    object_entity: Entity | None,
    place: Place | None,
    supporting_spans: list[EvidenceSpan],
    contradicting_spans: list[EvidenceSpan],
    qualifying_spans: list[EvidenceSpan],
    allow_synthetic: bool,
) -> Assertion:
    settings = get_settings()
    aid = synthetic_uuid(f"assertion:{spec.key}") if spec.is_synthetic else new_uuid7()
    assert_synthetic_allowed(
        is_synthetic=spec.is_synthetic,
        record_id=aid,
        allow_synthetic=allow_synthetic,
    )

    candidates = session.scalars(
        select(Assertion).where(
            Assertion.subject_entity_id == subject.id,
            Assertion.predicate == spec.predicate,
        )
    ).all()
    for existing in candidates:
        matching_rev = session.scalar(
            select(AssertionRevision).where(
                AssertionRevision.assertion_id == existing.id,
                AssertionRevision.summary_statement == spec.summary_statement,
            )
        )
        if matching_rev is not None:
            return existing

    indep_chains = count_independent_provenance_chains(
        session,
        [sp.id for sp in supporting_spans],
    )
    bounds = parse_edtf(spec.valid_edtf)
    vec = EpistemicStateVector(
        comprehension_mode=spec.comprehension_mode,
        polarity=spec.polarity,
        evidentiary_status=spec.evidentiary_status,
        legal_determination=spec.legal_determination,
        corroboration_profile=CorroborationProfile(
            supporting_evidence_span_count=len(supporting_spans),
            independent_provenance_chain_count=indep_chains,
            contradicting_assertion_count=len(contradicting_spans),
            absence_of_evidence_scope=spec.absence_of_evidence_scope,
        ),
        extraction_calibration=spec.extraction_calibration,
    )

    salt = generate_record_salt()
    payload = {
        "assertion_id": aid,
        "subject_id": subject.id,
        "predicate": spec.predicate,
        "summary_statement": spec.summary_statement,
        "valid_edtf": spec.valid_edtf,
        "object_value": spec.object_value,
        "version": 1,
    }

    asrt = Assertion(
        id=aid,
        ark_id=mint_ark(
            ArkObjectKind.ASSERTION,
            aid,
            naan=settings.ark_naan,
            shoulder=settings.ark_shoulder,
        ),
        subject_entity_id=subject.id,
        predicate=spec.predicate,
        object_entity_id=object_entity.id if object_entity is not None else None,
        object_value_json=spec.object_value,
        place_id=place.id if place is not None else None,
        latest_version_number=1,
        publication_state=spec.publication_state.value,
        risk_tier=spec.risk_tier.value,
        stewardship_communities_json=list(spec.stewardship_communities),
        record_salt_hex=salt,
        is_synthetic=spec.is_synthetic,
    )
    session.add(asrt)
    session.flush()

    rev = AssertionRevision(
        ark_id=mint_ark(
            ArkObjectKind.ASSERTION,
            aid,
            version=1,
            naan=settings.ark_naan,
            shoulder=settings.ark_shoulder,
        ),
        assertion_id=asrt.id,
        version_number=1,
        summary_statement=spec.summary_statement,
        valid_edtf=spec.valid_edtf,
        valid_min_start=bounds.min_start,
        valid_max_start=bounds.max_start,
        valid_min_end=bounds.min_end,
        valid_max_end=bounds.max_end,
        valid_precision=bounds.precision.value,
        valid_set_semantics=bounds.set_semantics.value,
        comprehension_mode=vec.comprehension_mode.value,
        polarity=vec.polarity.value,
        evidentiary_status=vec.evidentiary_status.value,
        epistemic_vector_json=vec.model_dump(mode="json"),
        created_by=spec.created_by,
        reviewed_by=spec.reviewed_by,
        change_rationale=spec.change_rationale,
        epistemic_effective_edtf=spec.epistemic_effective_edtf,
        canonical_sha256=canonical_sha256(payload),
        salted_commitment_hex=salted_envelope_commitment(salt, payload),
    )
    session.add(rev)
    session.flush()
    asrt.current_revision_id = rev.id

    asrt_lnode = register_lineage_node(
        session,
        node_kind="ASSERTION",
        object_id=asrt.id,
        ark_id=asrt.ark_id,
        content_sha256=rev.canonical_sha256,
    )

    span_groups: tuple[tuple[list[EvidenceSpan], EvidenceStance, str], ...] = (
        (supporting_spans, EvidenceStance.SUPPORTS, "PRIMARY_EVIDENCE"),
        (contradicting_spans, EvidenceStance.CONTRADICTS, "CONTRADICTING_EVIDENCE"),
        (qualifying_spans, EvidenceStance.QUALIFIES_SCOPE, "QUALIFYING_EVIDENCE"),
    )
    for spans_list, stance_enum, deriv_role in span_groups:
        for sp in spans_list:
            session.add(
                AssertionEvidenceLink(
                    assertion_revision_id=rev.id,
                    evidence_span_id=sp.id,
                    stance=stance_enum.value,
                    note=f"Declarative batch manifest link ({stance_enum.value})",
                )
            )
            src = session.get(SourceArtifact, sp.source_id)
            if src is not None:
                src_lnode = register_lineage_node(
                    session,
                    node_kind="SOURCE",
                    object_id=src.id,
                    ark_id=src.ark_id,
                    content_sha256=src.content_sha256,
                )
                add_lineage_dependency(
                    session,
                    upstream_node_id=src_lnode.id,
                    downstream_node_id=asrt_lnode.id,
                    derivation_role=deriv_role,
                )

    index_fts_document_if_available(
        session,
        doc_kind="ASSERTION_REVISION",
        object_id=rev.id,
        ark_id=rev.ark_id,
        title_or_predicate=spec.predicate,
        body_text=spec.summary_statement,
    )
    session.flush()
    return asrt


def _persist_or_get_relationship(
    session: Session,
    spec: ManifestRelationshipSpec,
    *,
    from_entity: Entity,
    to_entity: Entity,
    backing_assertion: Assertion | None,
    competing_assertion: Assertion | None,
) -> HistoricalRelationship:
    settings = get_settings()
    existing = session.scalar(
        select(HistoricalRelationship).where(
            HistoricalRelationship.from_entity_id == from_entity.id,
            HistoricalRelationship.to_entity_id == to_entity.id,
            HistoricalRelationship.relation_type == spec.relation_type,
        )
    )
    if existing is not None:
        return existing

    v_min: int | None = None
    v_max: int | None = None
    if spec.valid_edtf is not None:
        bounds = parse_edtf(spec.valid_edtf)
        v_min = bounds.min_start
        v_max = bounds.max_end

    rid = new_uuid7()
    rel = HistoricalRelationship(
        id=rid,
        ark_id=mint_ark(
            ArkObjectKind.RELATIONSHIP,
            rid,
            naan=settings.ark_naan,
            shoulder=settings.ark_shoulder,
        ),
        from_entity_id=from_entity.id,
        to_entity_id=to_entity.id,
        relationship_semantics=spec.relationship_semantics.value,
        relation_type=spec.relation_type,
        backing_assertion_id=backing_assertion.id if backing_assertion is not None else None,
        competing_assertion_id=competing_assertion.id if competing_assertion is not None else None,
        epistemic_relation_type=(
            spec.epistemic_relation_type.value
            if spec.epistemic_relation_type is not None
            else None
        ),
        valid_edtf=spec.valid_edtf,
        valid_min_start=v_min,
        valid_max_end=v_max,
        rationale=spec.rationale,
    )
    session.add(rel)
    session.flush()
    return rel


def _resolve_case_profile_entity(
    session: Session,
    cp_spec: ManifestCaseProfileSpec,
    *,
    entities_by_key: dict[str, Entity],
) -> Entity:
    if cp_spec.event_entity_key is not None and cp_spec.event_entity_key.strip():
        return entities_by_key[cp_spec.event_entity_key.strip()]
    assert cp_spec.external_entity_canonical_label is not None
    ext_label = cp_spec.external_entity_canonical_label.strip()
    ext_ent = session.scalar(
        select(Entity).where(
            Entity.canonical_label == ext_label,
            Entity.tombstoned_at.is_(None),
        )
    )
    if ext_ent is None:
        raise BatchManifestValidationError(
            f"CaseProfile {cp_spec.key!r} external_entity_canonical_label {ext_label!r} "
            "not found in database."
        )
    return ext_ent


def _persist_or_get_statistical_dataset(
    session: Session,
    cas: ContentAddressedStore,
    ds_spec: ManifestStatisticalDatasetSpec,
    *,
    allow_synthetic: bool,
    resolved_rows: list[dict[str, Any]] | None = None,
    base_dir: Path | None = None,
) -> StatisticalDataset:
    existing_ds = session.scalar(
        select(StatisticalDataset).where(
            StatisticalDataset.slug == ds_spec.slug,
            StatisticalDataset.version == ds_spec.version,
        )
    )
    if existing_ds is not None:
        return existing_ds
    dataset_rows = (
        resolved_rows
        if resolved_rows is not None
        else resolve_manifest_dataset_rows(ds_spec, base_dir=base_dir)
    )
    return register_statistical_dataset(
        session,
        cas,
        slug=ds_spec.slug,
        version=ds_spec.version,
        title=ds_spec.title,
        unit_of_analysis=ds_spec.unit_of_analysis,
        universe_definition=ds_spec.universe_definition,
        denominator_methodology=ds_spec.denominator_methodology,
        temporal_coverage_edtf=ds_spec.temporal_coverage_edtf,
        geographic_scope=ds_spec.geographic_scope,
        source_modality=ds_spec.source_modality,
        license_uri=ds_spec.license_uri,
        rows=dataset_rows,
        missingness_regime=ds_spec.missingness_regime,
        known_measurement_breaks=[dict(b) for b in ds_spec.known_measurement_breaks],
        population_cols=ds_spec.population_cols or None,
        count_cols=ds_spec.count_cols or None,
        boundary_harmonized=ds_spec.boundary_harmonized,
        denominator_harmonized=ds_spec.denominator_harmonized,
        strict_denominator_guard=ds_spec.strict_denominator_guard,
        is_synthetic=ds_spec.is_synthetic,
        source_uri=ds_spec.source_uri,
        allow_synthetic=allow_synthetic,
    )


def execute_batch_manifest(
    session: Session,
    cas: ContentAddressedStore,
    manifest: BatchCollectionManifest | Path,
    *,
    resume: bool = True,
    dry_run: bool = False,
    allow_synthetic: bool | None = None,
    manifest_base_dir: Path | None = None,
) -> BatchIngestionReport:
    """Validate and execute a declarative `BatchCollectionManifest` with full security gates
    and per-item `BatchIngestionCheckpoint` idempotency / crash-resume support.
    """
    loaded = load_manifest_file(manifest) if isinstance(manifest, Path) else manifest
    effective_manifest_base_dir: Path | None = (
        manifest_base_dir
        if manifest_base_dir is not None
        else (manifest.resolve().parent if isinstance(manifest, Path) else None)
    )
    settings = get_settings()
    effective_allow_syn = (
        settings.allow_synthetic_records if allow_synthetic is None else allow_synthetic
    )

    # -----------------------------------------------------------------------
    # Pre-flight Policy & Security Gate Pass (zero partial DB mutation on policy blocks)
    # -----------------------------------------------------------------------
    for src_spec in loaded.sources:
        _enforce_source_policy_gates(src_spec, allow_synthetic=effective_allow_syn)

    for ent_spec in loaded.entities:
        ent_check_id = (
            synthetic_uuid(f"entity:{ent_spec.key}") if ent_spec.is_synthetic else new_uuid7()
        )
        assert_synthetic_allowed(
            is_synthetic=ent_spec.is_synthetic,
            record_id=ent_check_id,
            allow_synthetic=effective_allow_syn,
        )

    for asrt_spec in loaded.assertions:
        asrt_check_id = (
            synthetic_uuid(f"assertion:{asrt_spec.key}") if asrt_spec.is_synthetic else new_uuid7()
        )
        assert_synthetic_allowed(
            is_synthetic=asrt_spec.is_synthetic,
            record_id=asrt_check_id,
            allow_synthetic=effective_allow_syn,
        )

    for xw_spec in loaded.spatial_crosswalks:
        xw_check_id = (
            synthetic_uuid(f"xwalk:{xw_spec.slug}:{xw_spec.version}")
            if xw_spec.is_synthetic
            else new_uuid7()
        )
        assert_synthetic_allowed(
            is_synthetic=xw_spec.is_synthetic,
            uri=xw_spec.source_uri,
            record_id=xw_check_id,
            allow_synthetic=effective_allow_syn,
        )
        if not xw_spec.is_synthetic:
            assert_domain_permitted(xw_spec.source_uri)

    for cp_spec in loaded.case_profiles:
        cp_check_id = (
            synthetic_uuid(f"case_profile:{cp_spec.key}")
            if cp_spec.is_synthetic
            else new_uuid7()
        )
        assert_synthetic_allowed(
            is_synthetic=cp_spec.is_synthetic,
            record_id=cp_check_id,
            allow_synthetic=effective_allow_syn,
        )
        if (
            not dry_run
            and cp_spec.external_entity_canonical_label is not None
            and cp_spec.external_entity_canonical_label.strip()
        ):
            ext_lbl = cp_spec.external_entity_canonical_label.strip()
            ext_check = session.scalar(
                select(Entity).where(
                    Entity.canonical_label == ext_lbl,
                    Entity.tombstoned_at.is_(None),
                )
            )
            if ext_check is None:
                raise BatchManifestValidationError(
                    f"CaseProfile {cp_spec.key!r} external_entity_canonical_label {ext_lbl!r} "
                    "not found in database."
                )

    resolved_dataset_rows_by_pair: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for ds_spec in loaded.statistical_datasets:
        ds_check_id = (
            synthetic_uuid(f"{ds_spec.slug}:{ds_spec.version}")
            if ds_spec.is_synthetic
            else new_uuid7()
        )
        assert_synthetic_allowed(
            is_synthetic=ds_spec.is_synthetic,
            uri=ds_spec.source_uri,
            record_id=ds_check_id,
            allow_synthetic=effective_allow_syn,
        )
        if not ds_spec.is_synthetic and ds_spec.source_uri is not None:
            assert_domain_permitted(ds_spec.source_uri)
        resolved_dataset_rows_by_pair[(ds_spec.slug, ds_spec.version)] = (
            resolve_manifest_dataset_rows(
                ds_spec,
                base_dir=effective_manifest_base_dir,
            )
        )

    manifest_sha = canonical_sha256(loaded.model_dump(mode="json"))
    ordered_sources = _topological_sort_sources(loaded.sources)

    total_items = (
        len(loaded.skos_concepts)
        + len(loaded.places)
        + len(loaded.sources)
        + len(loaded.entities)
        + len(loaded.assertions)
        + len(loaded.relationships)
        + len(loaded.spatial_crosswalks)
        + len(loaded.case_profiles)
        + len(loaded.r3_case_envelopes)
        + len(loaded.statistical_datasets)
    )

    ingested_count = 0
    skipped_idempotent_count = 0
    quarantined_items: list[QuarantinedManifestItem] = []
    minted_arks: dict[str, str] = {}
    counts_by_kind: dict[str, int] = {
        "skos_concepts": 0,
        "places": 0,
        "sources": 0,
        "spans": 0,
        "entities": 0,
        "assertions": 0,
        "relationships": 0,
        "spatial_crosswalks": 0,
        "case_profiles": 0,
        "r3_case_envelopes": 0,
        "statistical_datasets": 0,
    }

    poisoned_source_keys: set[str] = set()
    poisoned_span_keys: set[str] = set()
    quarantined_assertion_keys: set[str] = set()

    if dry_run:
        for src_spec in ordered_sources:
            scan = inspect_and_sanitize_archival_text(
                src_spec.raw_text,
                risk_tier=src_spec.risk_tier,
            )
            parent_poisoned = (
                src_spec.provenance_parent_key is not None
                and src_spec.provenance_parent_key in poisoned_source_keys
            )
            if scan.injection_detected or parent_poisoned:
                poisoned_source_keys.add(src_spec.key)
                for sp in src_spec.spans:
                    poisoned_span_keys.add(sp.key)
                reason = (
                    "CAMEL_PROMPT_INJECTION_DETECTED"
                    if scan.injection_detected
                    else "UPSTREAM_PROVENANCE_PARENT_QUARANTINED"
                )
                quarantined_items.append(
                    QuarantinedManifestItem(
                        item_key=f"source:{src_spec.key}",
                        reason=reason,
                        matched_patterns=scan.matched_patterns,
                    )
                )
            else:
                counts_by_kind["sources"] += 1
                counts_by_kind["spans"] += len(src_spec.spans)

        for asrt_spec in loaded.assertions:
            cited_spans = (
                *asrt_spec.supporting_span_keys,
                *asrt_spec.contradicting_span_keys,
                *asrt_spec.qualifying_span_keys,
            )
            if any(sk in poisoned_span_keys for sk in cited_spans):
                quarantined_assertion_keys.add(asrt_spec.key)
                quarantined_items.append(
                    QuarantinedManifestItem(
                        item_key=f"assertion:{asrt_spec.key}",
                        reason="CITES_QUARANTINED_POISONED_SOURCE",
                    )
                )
            else:
                counts_by_kind["assertions"] += 1

        for rel_spec in loaded.relationships:
            if (
                rel_spec.backing_assertion_key in quarantined_assertion_keys
                or rel_spec.competing_assertion_key in quarantined_assertion_keys
            ):
                quarantined_items.append(
                    QuarantinedManifestItem(
                        item_key=f"relationship:{rel_spec.key}",
                        reason="REFERENCES_QUARANTINED_ASSERTION",
                    )
                )
            else:
                counts_by_kind["relationships"] += 1

        counts_by_kind["skos_concepts"] = len(loaded.skos_concepts)
        counts_by_kind["places"] = len(loaded.places)
        counts_by_kind["entities"] = len(loaded.entities)
        counts_by_kind["spatial_crosswalks"] = len(loaded.spatial_crosswalks)
        counts_by_kind["case_profiles"] = len(loaded.case_profiles)
        counts_by_kind["r3_case_envelopes"] = len(loaded.r3_case_envelopes)
        counts_by_kind["statistical_datasets"] = len(loaded.statistical_datasets)

        return BatchIngestionReport(
            manifest_slug=loaded.manifest_slug,
            manifest_version=loaded.manifest_version,
            manifest_sha256=manifest_sha,
            dry_run=True,
            total_items=total_items,
            ingested_count=0,
            skipped_idempotent_count=0,
            quarantined_count=len(quarantined_items),
            quarantined_items=tuple(quarantined_items),
            minted_arks_by_item_key={},
            counts_by_kind=counts_by_kind,
        )

    # -----------------------------------------------------------------------
    # 1. SKOS-XL Controlled Vocabulary Concepts
    # -----------------------------------------------------------------------
    for skos_spec in loaded.skos_concepts:
        item_key = f"skos:{skos_spec.concept_slug}"
        item_sha = canonical_sha256(skos_spec.model_dump(mode="json"))
        cp = _get_verified_checkpoint(
            session,
            manifest_slug=loaded.manifest_slug,
            manifest_version=loaded.manifest_version,
            item_key=item_key,
            expected_item_sha256=item_sha,
        )
        if resume and cp is not None and cp.status == "INGESTED":
            concept = _persist_or_get_skos(session, skos_spec)
            minted_arks[item_key] = concept.ark_id
            skipped_idempotent_count += 1
            continue

        concept = _persist_or_get_skos(session, skos_spec)
        _upsert_checkpoint(
            session,
            manifest_slug=loaded.manifest_slug,
            manifest_version=loaded.manifest_version,
            manifest_sha256=manifest_sha,
            item_key=item_key,
            item_sha256=item_sha,
            status="INGESTED",
            minted_ark_id=concept.ark_id,
            detail_json={"concept_slug": concept.concept_slug},
        )
        minted_arks[item_key] = concept.ark_id
        counts_by_kind["skos_concepts"] += 1
        ingested_count += 1

    # -----------------------------------------------------------------------
    # 2. Historical Places & Territorial / Treaty PlaceRelations
    # -----------------------------------------------------------------------
    places_by_key: dict[str, Place] = {}
    for place_spec in loaded.places:
        item_key = f"place:{place_spec.key}"
        item_sha = canonical_sha256(place_spec.model_dump(mode="json"))
        cp = _get_verified_checkpoint(
            session,
            manifest_slug=loaded.manifest_slug,
            manifest_version=loaded.manifest_version,
            item_key=item_key,
            expected_item_sha256=item_sha,
        )
        if resume and cp is not None and cp.status == "INGESTED":
            place = _persist_or_get_place(session, place_spec)
            places_by_key[place_spec.key] = place
            minted_arks[item_key] = place.ark_id
            skipped_idempotent_count += 1
            continue

        place = _persist_or_get_place(session, place_spec)
        places_by_key[place_spec.key] = place
        _upsert_checkpoint(
            session,
            manifest_slug=loaded.manifest_slug,
            manifest_version=loaded.manifest_version,
            manifest_sha256=manifest_sha,
            item_key=item_key,
            item_sha256=item_sha,
            status="INGESTED",
            minted_ark_id=place.ark_id,
            detail_json={"canonical_name": place.canonical_name},
        )
        minted_arks[item_key] = place.ark_id
        counts_by_kind["places"] += 1
        ingested_count += 1

    for place_spec in loaded.places:
        child_place = places_by_key[place_spec.key]
        for prel_spec in place_spec.relations:
            parent_place = places_by_key[prel_spec.parent_place_key]
            _ensure_place_relation(
                session,
                child=child_place,
                parent=parent_place,
                rel_spec=prel_spec,
            )

    # -----------------------------------------------------------------------
    # 3. Primary Witness Sources, CaMeL Quarantine & EvidenceSpans
    # -----------------------------------------------------------------------
    sources_by_key: dict[str, SourceArtifact] = {}
    spans_by_key: dict[str, EvidenceSpan] = {}

    for src_spec in ordered_sources:
        item_key = f"source:{src_spec.key}"
        item_sha = canonical_sha256(src_spec.model_dump(mode="json"))
        cp = _get_verified_checkpoint(
            session,
            manifest_slug=loaded.manifest_slug,
            manifest_version=loaded.manifest_version,
            item_key=item_key,
            expected_item_sha256=item_sha,
        )

        scan = inspect_and_sanitize_archival_text(
            src_spec.raw_text,
            risk_tier=src_spec.risk_tier,
        )
        parent_poisoned = (
            src_spec.provenance_parent_key is not None
            and src_spec.provenance_parent_key in poisoned_source_keys
        )

        if scan.injection_detected or parent_poisoned:
            poisoned_source_keys.add(src_spec.key)
            for sp in src_spec.spans:
                poisoned_span_keys.add(sp.key)
            reason = (
                "CAMEL_PROMPT_INJECTION_DETECTED"
                if scan.injection_detected
                else "UPSTREAM_PROVENANCE_PARENT_QUARANTINED"
            )
            q_item = QuarantinedManifestItem(
                item_key=item_key,
                reason=reason,
                matched_patterns=scan.matched_patterns,
            )
            quarantined_items.append(q_item)
            if resume and cp is not None and cp.status == "QUARANTINED":
                skipped_idempotent_count += 1
            else:
                _upsert_checkpoint(
                    session,
                    manifest_slug=loaded.manifest_slug,
                    manifest_version=loaded.manifest_version,
                    manifest_sha256=manifest_sha,
                    item_key=item_key,
                    item_sha256=item_sha,
                    status="QUARANTINED",
                    minted_ark_id=None,
                    detail_json={
                        "reason": reason,
                        "matched_patterns": list(scan.matched_patterns),
                        "redacted_preview": scan.redacted_preview[:240],
                    },
                )
            continue

        # Resolve genealogical provenance root UUID for wire-reprint chains
        root_source_id = None
        if src_spec.provenance_parent_key is not None:
            parent_art = sources_by_key[src_spec.provenance_parent_key]
            root_source_id = parent_art.provenance_chain_root_id or parent_art.id

        if resume and cp is not None and cp.status == "INGESTED":
            existing_src = session.scalar(
                select(SourceArtifact).where(SourceArtifact.uri == src_spec.uri)
            )
            if existing_src is None:
                bundle = IngestedSourceBundle(
                    uri=src_spec.uri,
                    title=src_spec.title,
                    source_type=src_spec.source_type,
                    raw_bytes=canonical_json_bytes(src_spec.model_dump(mode="json")),
                    raw_text=src_spec.raw_text,
                    holding_institution=src_spec.holding_institution,
                    reported_edtf=src_spec.reported_edtf,
                    copyright_status_uri=src_spec.copyright_status_uri,
                    tk_bc_labels=src_spec.tk_bc_labels,
                    stewardship_communities=src_spec.stewardship_communities,
                    risk_tier=src_spec.risk_tier,
                    language_code=src_spec.language_code,
                    ocr_legibility_score=src_spec.ocr_legibility_score,
                    provenance_chain_root_id=root_source_id,
                    metadata=dict(src_spec.metadata),
                    is_synthetic=src_spec.is_synthetic,
                )
                existing_src = persist_source_artifact(
                    session,
                    cas,
                    bundle,
                    allow_synthetic=effective_allow_syn,
                )
            sources_by_key[src_spec.key] = existing_src
            for sp_spec in src_spec.spans:
                spans_by_key[sp_spec.key] = _persist_or_get_span(
                    session,
                    source=existing_src,
                    span_spec=sp_spec,
                )
            minted_arks[item_key] = existing_src.ark_id
            skipped_idempotent_count += 1
            continue

        bundle = IngestedSourceBundle(
            uri=src_spec.uri,
            title=src_spec.title,
            source_type=src_spec.source_type,
            raw_bytes=canonical_json_bytes(src_spec.model_dump(mode="json")),
            raw_text=src_spec.raw_text,
            holding_institution=src_spec.holding_institution,
            reported_edtf=src_spec.reported_edtf,
            copyright_status_uri=src_spec.copyright_status_uri,
            tk_bc_labels=src_spec.tk_bc_labels,
            stewardship_communities=src_spec.stewardship_communities,
            risk_tier=src_spec.risk_tier,
            language_code=src_spec.language_code,
            ocr_legibility_score=src_spec.ocr_legibility_score,
            provenance_chain_root_id=root_source_id,
            metadata=dict(src_spec.metadata),
            is_synthetic=src_spec.is_synthetic,
        )
        artifact = persist_source_artifact(
            session,
            cas,
            bundle,
            allow_synthetic=effective_allow_syn,
        )
        if (
            root_source_id is not None
            and artifact.provenance_chain_root_id is None
            and artifact.id != root_source_id
        ):
            artifact.provenance_chain_root_id = root_source_id
            session.flush()

        sources_by_key[src_spec.key] = artifact
        span_arks: dict[str, str] = {}
        for sp_spec in src_spec.spans:
            sp_obj = _persist_or_get_span(session, source=artifact, span_spec=sp_spec)
            spans_by_key[sp_spec.key] = sp_obj
            span_arks[sp_spec.key] = sp_obj.ark_id

        _upsert_checkpoint(
            session,
            manifest_slug=loaded.manifest_slug,
            manifest_version=loaded.manifest_version,
            manifest_sha256=manifest_sha,
            item_key=item_key,
            item_sha256=item_sha,
            status="INGESTED",
            minted_ark_id=artifact.ark_id,
            detail_json={"uri": artifact.uri, "span_arks": span_arks},
        )
        minted_arks[item_key] = artifact.ark_id
        counts_by_kind["sources"] += 1
        counts_by_kind["spans"] += len(src_spec.spans)
        ingested_count += 1

    # -----------------------------------------------------------------------
    # 4. Historical Entities & Aliases
    # -----------------------------------------------------------------------
    entities_by_key: dict[str, Entity] = {}
    for ent_spec in loaded.entities:
        item_key = f"entity:{ent_spec.key}"
        item_sha = canonical_sha256(ent_spec.model_dump(mode="json"))
        cp = _get_verified_checkpoint(
            session,
            manifest_slug=loaded.manifest_slug,
            manifest_version=loaded.manifest_version,
            item_key=item_key,
            expected_item_sha256=item_sha,
        )
        if resume and cp is not None and cp.status == "INGESTED":
            ent = _persist_or_get_entity(
                session,
                ent_spec,
                allow_synthetic=effective_allow_syn,
            )
            entities_by_key[ent_spec.key] = ent
            minted_arks[item_key] = ent.ark_id
            skipped_idempotent_count += 1
            continue

        ent = _persist_or_get_entity(
            session,
            ent_spec,
            allow_synthetic=effective_allow_syn,
        )
        entities_by_key[ent_spec.key] = ent
        _upsert_checkpoint(
            session,
            manifest_slug=loaded.manifest_slug,
            manifest_version=loaded.manifest_version,
            manifest_sha256=manifest_sha,
            item_key=item_key,
            item_sha256=item_sha,
            status="INGESTED",
            minted_ark_id=ent.ark_id,
            detail_json={"canonical_label": ent.canonical_label},
        )
        minted_arks[item_key] = ent.ark_id
        counts_by_kind["entities"] += 1
        ingested_count += 1

    # -----------------------------------------------------------------------
    # 5. Versioned 5D Epistemic Assertions (Blocking Poisoned Upstream Citations)
    # -----------------------------------------------------------------------
    assertions_by_key: dict[str, Assertion] = {}
    for asrt_spec in loaded.assertions:
        item_key = f"assertion:{asrt_spec.key}"
        item_sha = canonical_sha256(asrt_spec.model_dump(mode="json"))
        cp = _get_verified_checkpoint(
            session,
            manifest_slug=loaded.manifest_slug,
            manifest_version=loaded.manifest_version,
            item_key=item_key,
            expected_item_sha256=item_sha,
        )

        cited_span_keys = (
            *asrt_spec.supporting_span_keys,
            *asrt_spec.contradicting_span_keys,
            *asrt_spec.qualifying_span_keys,
        )
        poisoned_citations = sorted({sk for sk in cited_span_keys if sk in poisoned_span_keys})
        if poisoned_citations:
            quarantined_assertion_keys.add(asrt_spec.key)
            quarantined_items.append(
                QuarantinedManifestItem(
                    item_key=item_key,
                    reason="CITES_QUARANTINED_POISONED_SOURCE",
                    matched_patterns=tuple(poisoned_citations),
                )
            )
            if resume and cp is not None and cp.status == "QUARANTINED":
                skipped_idempotent_count += 1
            else:
                _upsert_checkpoint(
                    session,
                    manifest_slug=loaded.manifest_slug,
                    manifest_version=loaded.manifest_version,
                    manifest_sha256=manifest_sha,
                    item_key=item_key,
                    item_sha256=item_sha,
                    status="QUARANTINED",
                    minted_ark_id=None,
                    detail_json={
                        "reason": "CITES_QUARANTINED_POISONED_SOURCE",
                        "poisoned_span_keys": poisoned_citations,
                    },
                )
            continue

        subj = entities_by_key[asrt_spec.subject_entity_key]
        obj_ent = (
            entities_by_key[asrt_spec.object_entity_key]
            if asrt_spec.object_entity_key is not None
            else None
        )
        pl_obj = places_by_key[asrt_spec.place_key] if asrt_spec.place_key is not None else None
        sup_spans = [spans_by_key[sk] for sk in asrt_spec.supporting_span_keys]
        con_spans = [spans_by_key[sk] for sk in asrt_spec.contradicting_span_keys]
        qual_spans = [spans_by_key[sk] for sk in asrt_spec.qualifying_span_keys]

        if resume and cp is not None and cp.status == "INGESTED":
            asrt_obj = _persist_or_get_assertion(
                session,
                asrt_spec,
                subject=subj,
                object_entity=obj_ent,
                place=pl_obj,
                supporting_spans=sup_spans,
                contradicting_spans=con_spans,
                qualifying_spans=qual_spans,
                allow_synthetic=effective_allow_syn,
            )
            assertions_by_key[asrt_spec.key] = asrt_obj
            minted_arks[item_key] = asrt_obj.ark_id
            skipped_idempotent_count += 1
            continue

        asrt_obj = _persist_or_get_assertion(
            session,
            asrt_spec,
            subject=subj,
            object_entity=obj_ent,
            place=pl_obj,
            supporting_spans=sup_spans,
            contradicting_spans=con_spans,
            qualifying_spans=qual_spans,
            allow_synthetic=effective_allow_syn,
        )
        assertions_by_key[asrt_spec.key] = asrt_obj
        _upsert_checkpoint(
            session,
            manifest_slug=loaded.manifest_slug,
            manifest_version=loaded.manifest_version,
            manifest_sha256=manifest_sha,
            item_key=item_key,
            item_sha256=item_sha,
            status="INGESTED",
            minted_ark_id=asrt_obj.ark_id,
            detail_json={"predicate": asrt_obj.predicate},
        )
        minted_arks[item_key] = asrt_obj.ark_id
        counts_by_kind["assertions"] += 1
        ingested_count += 1

    # -----------------------------------------------------------------------
    # 6. Typed Historical Relationships
    # -----------------------------------------------------------------------
    for rel_spec in loaded.relationships:
        item_key = f"relationship:{rel_spec.key}"
        item_sha = canonical_sha256(rel_spec.model_dump(mode="json"))
        cp = _get_verified_checkpoint(
            session,
            manifest_slug=loaded.manifest_slug,
            manifest_version=loaded.manifest_version,
            item_key=item_key,
            expected_item_sha256=item_sha,
        )

        if (
            rel_spec.backing_assertion_key in quarantined_assertion_keys
            or rel_spec.competing_assertion_key in quarantined_assertion_keys
        ):
            quarantined_items.append(
                QuarantinedManifestItem(
                    item_key=item_key,
                    reason="REFERENCES_QUARANTINED_ASSERTION",
                )
            )
            if resume and cp is not None and cp.status == "QUARANTINED":
                skipped_idempotent_count += 1
            else:
                _upsert_checkpoint(
                    session,
                    manifest_slug=loaded.manifest_slug,
                    manifest_version=loaded.manifest_version,
                    manifest_sha256=manifest_sha,
                    item_key=item_key,
                    item_sha256=item_sha,
                    status="QUARANTINED",
                    minted_ark_id=None,
                    detail_json={"reason": "REFERENCES_QUARANTINED_ASSERTION"},
                )
            continue

        from_ent = entities_by_key[rel_spec.from_entity_key]
        to_ent = entities_by_key[rel_spec.to_entity_key]
        backing_asrt = (
            assertions_by_key[rel_spec.backing_assertion_key]
            if rel_spec.backing_assertion_key is not None
            else None
        )
        competing_asrt = (
            assertions_by_key[rel_spec.competing_assertion_key]
            if rel_spec.competing_assertion_key is not None
            else None
        )

        if resume and cp is not None and cp.status == "INGESTED":
            rel_obj = _persist_or_get_relationship(
                session,
                rel_spec,
                from_entity=from_ent,
                to_entity=to_ent,
                backing_assertion=backing_asrt,
                competing_assertion=competing_asrt,
            )
            minted_arks[item_key] = rel_obj.ark_id
            skipped_idempotent_count += 1
            continue

        rel_obj = _persist_or_get_relationship(
            session,
            rel_spec,
            from_entity=from_ent,
            to_entity=to_ent,
            backing_assertion=backing_asrt,
            competing_assertion=competing_asrt,
        )
        _upsert_checkpoint(
            session,
            manifest_slug=loaded.manifest_slug,
            manifest_version=loaded.manifest_version,
            manifest_sha256=manifest_sha,
            item_key=item_key,
            item_sha256=item_sha,
            status="INGESTED",
            minted_ark_id=rel_obj.ark_id,
            detail_json={"relation_type": rel_obj.relation_type},
        )
        minted_arks[item_key] = rel_obj.ark_id
        counts_by_kind["relationships"] += 1
        ingested_count += 1

    # -----------------------------------------------------------------------
    # 7. Declarative Spatial Crosswalks
    # -----------------------------------------------------------------------
    for xw_spec in loaded.spatial_crosswalks:
        item_key = f"crosswalk:{xw_spec.slug}:{xw_spec.version}"
        item_sha = canonical_sha256(xw_spec.canonical_payload())
        cp = _get_verified_checkpoint(
            session,
            manifest_slug=loaded.manifest_slug,
            manifest_version=loaded.manifest_version,
            item_key=item_key,
            expected_item_sha256=item_sha,
        )
        if resume and cp is not None and cp.status == "INGESTED":
            existing_xw = session.scalar(
                select(SpatialCrosswalk).where(
                    SpatialCrosswalk.slug == xw_spec.slug,
                    SpatialCrosswalk.version == xw_spec.version,
                )
            )
            xw_obj = existing_xw or register_spatial_crosswalk(
                session,
                xw_spec,
                allow_synthetic=effective_allow_syn,
            )
            minted_arks[item_key] = xw_obj.ark_id
            skipped_idempotent_count += 1
            continue

        xw_obj = register_spatial_crosswalk(
            session,
            xw_spec,
            allow_synthetic=effective_allow_syn,
        )
        _upsert_checkpoint(
            session,
            manifest_slug=loaded.manifest_slug,
            manifest_version=loaded.manifest_version,
            manifest_sha256=manifest_sha,
            item_key=item_key,
            item_sha256=item_sha,
            status="INGESTED",
            minted_ark_id=xw_obj.ark_id,
            detail_json={
                "slug": xw_obj.slug,
                "version": xw_obj.version,
                "weighting_method": xw_obj.weighting_method,
            },
        )
        minted_arks[item_key] = xw_obj.ark_id
        counts_by_kind["spatial_crosswalks"] += 1
        ingested_count += 1

    # -----------------------------------------------------------------------
    # 8. Multi-Factor Case Classification Profiles
    # -----------------------------------------------------------------------
    for cp_spec in loaded.case_profiles:
        item_key = f"case_profile:{cp_spec.key}"
        item_sha = canonical_sha256(cp_spec.model_dump(mode="json"))
        cp = _get_verified_checkpoint(
            session,
            manifest_slug=loaded.manifest_slug,
            manifest_version=loaded.manifest_version,
            item_key=item_key,
            expected_item_sha256=item_sha,
        )
        target_ent = _resolve_case_profile_entity(
            session,
            cp_spec,
            entities_by_key=entities_by_key,
        )
        feature_vec = cp_spec.to_feature_vector()

        if resume and cp is not None and cp.status == "INGESTED":
            profile_obj = upsert_case_classification_profile(
                session,
                event_entity_id=target_ent.id,
                feature_vector=feature_vec,
                is_synthetic=cp_spec.is_synthetic,
                allow_synthetic=effective_allow_syn,
                naan=settings.ark_naan,
                shoulder=settings.ark_shoulder,
            )
            minted_arks[item_key] = profile_obj.ark_id
            skipped_idempotent_count += 1
            continue

        profile_obj = upsert_case_classification_profile(
            session,
            event_entity_id=target_ent.id,
            feature_vector=feature_vec,
            is_synthetic=cp_spec.is_synthetic,
            allow_synthetic=effective_allow_syn,
            naan=settings.ark_naan,
            shoulder=settings.ark_shoulder,
        )
        _upsert_checkpoint(
            session,
            manifest_slug=loaded.manifest_slug,
            manifest_version=loaded.manifest_version,
            manifest_sha256=manifest_sha,
            item_key=item_key,
            item_sha256=item_sha,
            status="INGESTED",
            minted_ark_id=profile_obj.ark_id,
            detail_json={
                "event_entity_ark": target_ent.ark_id,
                "scale_stratum": profile_obj.scale_stratum,
                "capture_signature": profile_obj.capture_signature,
                "observed_dimension_ratio": profile_obj.observed_dimension_ratio,
            },
        )
        minted_arks[item_key] = profile_obj.ark_id
        counts_by_kind["case_profiles"] += 1
        ingested_count += 1

    # -----------------------------------------------------------------------
    # 9. R3 Contemporary Case Envelopes (Quadripartite Legal & Privacy Firewall)
    # -----------------------------------------------------------------------
    for env_spec in loaded.r3_case_envelopes:
        item_key = f"r3_envelope:{env_spec.key}"
        item_sha = canonical_sha256(env_spec.model_dump(mode="json"))
        cp = _get_verified_checkpoint(
            session,
            manifest_slug=loaded.manifest_slug,
            manifest_version=loaded.manifest_version,
            item_key=item_key,
            expected_item_sha256=item_sha,
        )
        target_ent = entities_by_key[env_spec.event_entity_key]

        if resume and cp is not None and cp.status == "INGESTED":
            upsert_r3_contemporary_case(
                session,
                event_entity_id=target_ent.id,
                documented_event_summary=env_spec.documented_event_summary,
                official_charges=env_spec.official_charges,
                alleged_motives=env_spec.alleged_motives,
                adjudicated_findings=env_spec.adjudicated_findings,
                bias_motive_established_in_law=env_spec.bias_motive_established_in_law,
                private_living_persons_redacted=env_spec.private_living_persons_redacted,
            )
            minted_arks[item_key] = target_ent.ark_id
            skipped_idempotent_count += 1
            continue

        env_obj = upsert_r3_contemporary_case(
            session,
            event_entity_id=target_ent.id,
            documented_event_summary=env_spec.documented_event_summary,
            official_charges=env_spec.official_charges,
            alleged_motives=env_spec.alleged_motives,
            adjudicated_findings=env_spec.adjudicated_findings,
            bias_motive_established_in_law=env_spec.bias_motive_established_in_law,
            private_living_persons_redacted=env_spec.private_living_persons_redacted,
        )
        _upsert_checkpoint(
            session,
            manifest_slug=loaded.manifest_slug,
            manifest_version=loaded.manifest_version,
            manifest_sha256=manifest_sha,
            item_key=item_key,
            item_sha256=item_sha,
            status="INGESTED",
            minted_ark_id=target_ent.ark_id,
            detail_json={
                "envelope_id": str(env_obj.id),
                "event_entity_ark": target_ent.ark_id,
                "bias_motive_established_in_law": env_obj.bias_motive_established_in_law,
                "disposition_verified_edtf": env_spec.disposition_verified_edtf,
            },
        )
        minted_arks[item_key] = target_ent.ark_id
        counts_by_kind["r3_case_envelopes"] += 1
        ingested_count += 1

    # -----------------------------------------------------------------------
    # 10. Quantitative Panels & Statistical Datasets (Zstd Parquet in CAS)
    # -----------------------------------------------------------------------
    for ds_spec in loaded.statistical_datasets:
        item_key = f"dataset:{ds_spec.slug}:{ds_spec.version}"
        item_sha = canonical_sha256(ds_spec.model_dump(mode="json"))
        cp = _get_verified_checkpoint(
            session,
            manifest_slug=loaded.manifest_slug,
            manifest_version=loaded.manifest_version,
            item_key=item_key,
            expected_item_sha256=item_sha,
        )
        resolved_rows = resolved_dataset_rows_by_pair[(ds_spec.slug, ds_spec.version)]
        if resume and cp is not None and cp.status == "INGESTED":
            ds_obj = _persist_or_get_statistical_dataset(
                session,
                cas,
                ds_spec,
                allow_synthetic=effective_allow_syn,
                resolved_rows=resolved_rows,
                base_dir=effective_manifest_base_dir,
            )
            minted_arks[item_key] = ds_obj.ark_id
            skipped_idempotent_count += 1
            continue

        ds_obj = _persist_or_get_statistical_dataset(
            session,
            cas,
            ds_spec,
            allow_synthetic=effective_allow_syn,
            resolved_rows=resolved_rows,
            base_dir=effective_manifest_base_dir,
        )
        _upsert_checkpoint(
            session,
            manifest_slug=loaded.manifest_slug,
            manifest_version=loaded.manifest_version,
            manifest_sha256=manifest_sha,
            item_key=item_key,
            item_sha256=item_sha,
            status="INGESTED",
            minted_ark_id=ds_obj.ark_id,
            detail_json={
                "slug": ds_obj.slug,
                "version": ds_obj.version,
                "row_count": ds_obj.row_count,
                "parquet_sha256": ds_obj.parquet_sha256,
            },
        )
        minted_arks[item_key] = ds_obj.ark_id
        counts_by_kind["statistical_datasets"] += 1
        ingested_count += 1

    session.flush()
    return BatchIngestionReport(
        manifest_slug=loaded.manifest_slug,
        manifest_version=loaded.manifest_version,
        manifest_sha256=manifest_sha,
        dry_run=False,
        total_items=total_items,
        ingested_count=ingested_count,
        skipped_idempotent_count=skipped_idempotent_count,
        quarantined_count=len(quarantined_items),
        quarantined_items=tuple(quarantined_items),
        minted_arks_by_item_key=minted_arks,
        counts_by_kind=counts_by_kind,
    )
