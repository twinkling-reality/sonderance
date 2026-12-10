"""Canonical SQLAlchemy 2.0 ORM Models for Sonderance Ring 0 Kernel.

Realizes the 6 Orthogonal Primitives + Quad-Temporal Axes + 5D Epistemic Vector +
Polycentric Stewardship + Universal Lineage DAG + Durable Job Queue:
  1. SourceArtifact & EvidenceSpan
  2. Entity, EntityAlias, IdentityAssertion, Place, PlaceLocation, PlaceRelation, SkosConcept/Label
  3. Assertion, AssertionRevision, AssertionEvidenceLink, HistoricalRelationship,
     ConnectionHypothesisRecord, R3ContemporaryCaseEnvelope
  4. StatisticalDataset
  5. AnalyticalRun & ForecastRegistration
  6. SynthesisArtifact, PublicationSnapshot, ResearchTask, ContributionRecord,
     ContributionReview, CommunityStewardshipPolicy, CommunityNarrativeLayer,
     LineageNode, LineageEdge, DurableJob
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from sonderance.kernel.db import Base, PortableDateTime, PortableJSON
from sonderance.kernel.epistemic import (
    AnalyticalEpistemicRung,
    ComprehensionMode,
    EvidentiaryStatus,
    Polarity,
    PublicationState,
    RelationshipSemantics,
    RiskTier,
    SpatialPrecision,
)
from sonderance.kernel.ids import new_uuid7


def utcnow() -> datetime:
    return datetime.now(UTC)


# ===========================================================================
# PRIMITIVE 1: SOURCES & EVIDENCE SPANS
# ===========================================================================


class SourceArtifact(Base):
    """Immutable witness artifact (newspaper issue, court ruling, statute, oral history, dataset)."""

    __tablename__ = "source_artifacts"
    __table_args__ = (
        CheckConstraint(
            "(NOT is_synthetic) OR (uri LIKE 'SYNTHETIC://%')",
            name="ck_source_synthetic_uri_prefix",
        ),
        Index("ix_source_artifacts_root_chain", "provenance_chain_root_id"),
        Index("ix_source_artifacts_tombstoned_at", "tombstoned_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid7)
    ark_id: Mapped[str] = mapped_column(String(180), unique=True, nullable=False)
    uri: Mapped[str] = mapped_column(String(1024), unique=True, nullable=False)
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    source_type: Mapped[str] = mapped_column(String(64), nullable=False)
    holding_institution: Mapped[str | None] = mapped_column(String(256), nullable=True)

    # Genealogical deduplication: points to root wire/original source when reprinted
    provenance_chain_root_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("source_artifacts.id"), nullable=True
    )

    # Orthogonal copyright vs Indigenous/community governance protocols
    copyright_status_uri: Mapped[str] = mapped_column(
        String(256), nullable=False, default="http://rightsstatements.org/vocab/NoC-US/1.0/"
    )
    tk_bc_labels_json: Mapped[list[str]] = mapped_column(PortableJSON, default=list, nullable=False)
    stewardship_communities_json: Mapped[list[str]] = mapped_column(
        PortableJSON, default=list, nullable=False
    )
    risk_tier: Mapped[str] = mapped_column(
        String(64), nullable=False, default=RiskTier.R0_PUBLIC_ARCHIVAL.value
    )

    # Temporal Axis T2 (Source / Reporting Time)
    reported_edtf: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reported_min_ord: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reported_max_ord: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Cryptographic content custody
    content_sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    cas_relpath: Mapped[str | None] = mapped_column(String(512), nullable=True)
    raw_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    language_code: Mapped[str] = mapped_column(String(32), nullable=False, default="en")
    ocr_legibility_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(PortableJSON, default=dict, nullable=False)

    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    tombstoned_at: Mapped[datetime | None] = mapped_column(PortableDateTime, nullable=True)
    tombstone_reason: Mapped[str | None] = mapped_column(String(256), nullable=True)

    # Temporal Axis T3 (System Transaction Time)
    ingested_at: Mapped[datetime] = mapped_column(
        PortableDateTime, nullable=False, default=utcnow
    )


class EvidenceSpan(Base):
    """W3C Web Annotation compliant passage or IIIF image region inside a SourceArtifact."""

    __tablename__ = "evidence_spans"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid7)
    ark_id: Mapped[str] = mapped_column(String(180), unique=True, nullable=False)
    source_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("source_artifacts.id"), nullable=False, index=True
    )

    # TextQuoteSelector + TextPositionSelector defense-in-depth
    exact_quote: Mapped[str] = mapped_column(Text, nullable=False)
    prefix_context: Mapped[str | None] = mapped_column(String(256), nullable=True)
    suffix_context: Mapped[str | None] = mapped_column(String(256), nullable=True)
    char_start: Mapped[int | None] = mapped_column(Integer, nullable=True)
    char_end: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # IIIF 3.0 FragmentSelector support
    iiif_canvas_uri: Mapped[str | None] = mapped_column(String(512), nullable=True)
    iiif_xywh: Mapped[str | None] = mapped_column(String(64), nullable=True)

    is_uncertain_transcription: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    translation_en: Mapped[str | None] = mapped_column(Text, nullable=True)
    contains_harmful_historical_language: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    span_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        PortableDateTime, nullable=False, default=utcnow
    )


# ===========================================================================
# PRIMITIVE 2: ENTITIES, NON-DESTRUCTIVE CLUSTERS, PLACES & SKOS-XL VOCAB
# ===========================================================================


class Entity(Base):
    """Historical entity referent (person, attested unnamed person, institution, statute, event)."""

    __tablename__ = "entities"
    __table_args__ = (Index("ix_entities_tombstoned_at", "tombstoned_at"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid7)
    ark_id: Mapped[str] = mapped_column(String(180), unique=True, nullable=False)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    canonical_label: Mapped[str] = mapped_column(String(512), nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    wikidata_qid: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)

    # Non-destructive PersonaCluster view ID (never overwrites underlying mentions)
    persona_cluster_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), nullable=True, index=True
    )

    is_living_person: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    risk_tier: Mapped[str] = mapped_column(
        String(64), nullable=False, default=RiskTier.R0_PUBLIC_ARCHIVAL.value
    )
    stewardship_communities_json: Mapped[list[str]] = mapped_column(
        PortableJSON, default=list, nullable=False
    )
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    tombstoned_at: Mapped[datetime | None] = mapped_column(PortableDateTime, nullable=True)
    tombstone_reason: Mapped[str | None] = mapped_column(String(256), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        PortableDateTime, nullable=False, default=utcnow
    )


class EntityAlias(Base):
    """Multilingual names, historical spellings, and Exclusion-era transliteration/paper aliases."""

    __tablename__ = "entity_aliases"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid7)
    entity_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("entities.id"), nullable=False, index=True
    )
    name_variant: Mapped[str] = mapped_column(String(512), nullable=False, index=True)
    language_code: Mapped[str] = mapped_column(String(32), nullable=False, default="en")
    alias_kind: Mapped[str] = mapped_column(String(64), nullable=False, default="VARIANT")
    valid_edtf: Mapped[str | None] = mapped_column(String(64), nullable=True)


class IdentityAssertion(Base):
    """Auditable probabilistic record-linkage & hard CANNOT_LINK homonym separation."""

    __tablename__ = "identity_assertions"
    __table_args__ = (
        UniqueConstraint("left_entity_id", "right_entity_id", name="uq_identity_pair"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid7)
    left_entity_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("entities.id"), nullable=False, index=True
    )
    right_entity_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("entities.id"), nullable=False, index=True
    )
    link_status: Mapped[str] = mapped_column(String(64), nullable=False)
    fellegi_sunter_weight: Mapped[float | None] = mapped_column(Float, nullable=True)
    posterior_probability: Mapped[float | None] = mapped_column(Float, nullable=True)
    match_features_json: Mapped[dict[str, Any]] = mapped_column(
        PortableJSON, default=dict, nullable=False
    )
    rationale: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        PortableDateTime, nullable=False, default=utcnow
    )


class Place(Base):
    """Conceptual historical place (World Historical Gazetteer / Pleiades tripartite pattern)."""

    __tablename__ = "places"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid7)
    ark_id: Mapped[str] = mapped_column(String(180), unique=True, nullable=False)
    canonical_name: Mapped[str] = mapped_column(String(256), nullable=False, index=True)
    feature_class: Mapped[str] = mapped_column(String(32), nullable=False, default="P")
    attested_names_json: Mapped[list[dict[str, Any]]] = mapped_column(
        PortableJSON, default=list, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        PortableDateTime, nullable=False, default=utcnow
    )


class PlaceLocation(Base):
    """Temporally scoped spatial geometry with mandatory 9-tier SpatialPrecision."""

    __tablename__ = "place_locations"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid7)
    place_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("places.id"), nullable=False, index=True
    )
    spatial_precision: Mapped[str] = mapped_column(
        String(64), nullable=False, default=SpatialPrecision.SETTLEMENT_OR_MUNICIPALITY_CENTROID.value
    )
    uncertainty_radius_meters: Mapped[float | None] = mapped_column(Float, nullable=True)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    geojson_geometry: Mapped[dict[str, Any] | None] = mapped_column(PortableJSON, nullable=True)
    valid_edtf: Mapped[str | None] = mapped_column(String(64), nullable=True)
    valid_min_start: Mapped[int | None] = mapped_column(Integer, nullable=True)
    valid_max_end: Mapped[int | None] = mapped_column(Integer, nullable=True)


class PlaceRelation(Base):
    """Diachronic territorial boundaries (e.g., Wyoming Territory 1885 -> State 1890; Indigenous lands)."""

    __tablename__ = "place_relations"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid7)
    child_place_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("places.id"), nullable=False, index=True
    )
    parent_place_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("places.id"), nullable=False, index=True
    )
    relation_type: Mapped[str] = mapped_column(String(64), nullable=False)  # PART_OF, OVERLAPS_INDIGENOUS_TERRITORY
    valid_edtf: Mapped[str | None] = mapped_column(String(64), nullable=True)
    valid_min_start: Mapped[int | None] = mapped_column(Integer, nullable=True)
    valid_max_end: Mapped[int | None] = mapped_column(Integer, nullable=True)


class SkosConcept(Base):
    """Controlled terminology concept separating respectful labels from archival exonyms/slurs."""

    __tablename__ = "skos_concepts"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid7)
    ark_id: Mapped[str] = mapped_column(String(180), unique=True, nullable=False)
    scheme_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    concept_slug: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    pref_label_en: Mapped[str] = mapped_column(String(256), nullable=False)
    scope_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    labels_xl_json: Mapped[list[dict[str, Any]]] = mapped_column(
        PortableJSON, default=list, nullable=False
    )


# ===========================================================================
# PRIMITIVE 3: VERSIONED ASSERTIONS, RELATIONSHIPS & R3 CONTEMPORARY ENVELOPES
# ===========================================================================


class Assertion(Base):
    """Stable root identity of a historical proposition across revisions."""

    __tablename__ = "assertions"
    __table_args__ = (
        Index(
            "ix_assertions_pub_state_tombstone_subject",
            "publication_state",
            "tombstoned_at",
            "subject_entity_id",
        ),
        Index("ix_assertions_current_revision_id", "current_revision_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid7)
    ark_id: Mapped[str] = mapped_column(String(180), unique=True, nullable=False)
    subject_entity_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("entities.id"), nullable=False, index=True
    )
    predicate: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    object_entity_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("entities.id"), nullable=True, index=True
    )
    object_value_json: Mapped[dict[str, Any] | None] = mapped_column(PortableJSON, nullable=True)
    place_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("places.id"), nullable=True, index=True
    )

    current_revision_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    latest_version_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    publication_state: Mapped[str] = mapped_column(
        String(64), nullable=False, default=PublicationState.DRAFT_QUARANTINE.value, index=True
    )
    risk_tier: Mapped[str] = mapped_column(
        String(64), nullable=False, default=RiskTier.R0_PUBLIC_ARCHIVAL.value
    )
    stewardship_communities_json: Mapped[list[str]] = mapped_column(
        PortableJSON, default=list, nullable=False
    )
    record_salt_hex: Mapped[str | None] = mapped_column(String(64), nullable=True)

    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    tombstoned_at: Mapped[datetime | None] = mapped_column(PortableDateTime, nullable=True)
    tombstone_reason: Mapped[str | None] = mapped_column(String(256), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        PortableDateTime, nullable=False, default=utcnow
    )


class AssertionRevision(Base):
    """Immutable versioned assertion state carrying Quad-Temporal bounds & 5D Epistemic Vector."""

    __tablename__ = "assertion_revisions"
    __table_args__ = (
        UniqueConstraint("assertion_id", "version_number", name="uq_assertion_version"),
        Index("ix_assertion_rev_valid_bounds", "valid_min_start", "valid_max_end"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid7)
    ark_id: Mapped[str] = mapped_column(String(180), unique=True, nullable=False)
    assertion_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("assertions.id"), nullable=False, index=True
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    summary_statement: Mapped[str] = mapped_column(Text, nullable=False)

    # Temporal Axis T1 (Historical / Valid Time via EDTF + 4-bound ordinals)
    valid_edtf: Mapped[str] = mapped_column(String(64), nullable=False)
    valid_min_start: Mapped[int] = mapped_column(Integer, nullable=False)
    valid_max_start: Mapped[int] = mapped_column(Integer, nullable=False)
    valid_min_end: Mapped[int] = mapped_column(Integer, nullable=False)
    valid_max_end: Mapped[int] = mapped_column(Integer, nullable=False)
    valid_precision: Mapped[str] = mapped_column(String(32), nullable=False)
    valid_set_semantics: Mapped[str] = mapped_column(String(32), nullable=False)

    # 5-Dimensional Epistemic State Vector (validated via Pydantic EpistemicStateVector)
    comprehension_mode: Mapped[str] = mapped_column(
        String(64), nullable=False, default=ComprehensionMode.EVALUATED_HISTORICAL_ASSERTION.value
    )
    polarity: Mapped[str] = mapped_column(
        String(64), nullable=False, default=Polarity.AFFIRMED.value
    )
    evidentiary_status: Mapped[str] = mapped_column(
        String(64), nullable=False, default=EvidentiaryStatus.SINGLE_SOURCE_UNCORROBORATED.value
    )
    epistemic_vector_json: Mapped[dict[str, Any]] = mapped_column(PortableJSON, nullable=False)

    created_by: Mapped[str] = mapped_column(String(128), nullable=False)
    reviewed_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    change_rationale: Mapped[str] = mapped_column(Text, nullable=False)

    # Temporal Axis T4 (Epistemic Revision Time) & Axis T3 (System Transaction Time)
    epistemic_effective_edtf: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ingested_at: Mapped[datetime] = mapped_column(
        PortableDateTime, nullable=False, default=utcnow
    )

    canonical_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    salted_commitment_hex: Mapped[str] = mapped_column(String(64), nullable=False)


class AssertionEvidenceLink(Base):
    """Links an AssertionRevision to supporting, contradicting, or qualifying EvidenceSpans."""

    __tablename__ = "assertion_evidence_links"
    __table_args__ = (
        UniqueConstraint(
            "assertion_revision_id", "evidence_span_id", "stance", name="uq_rev_span_stance"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid7)
    assertion_revision_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("assertion_revisions.id"), nullable=False, index=True
    )
    evidence_span_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("evidence_spans.id"), nullable=False, index=True
    )
    stance: Mapped[str] = mapped_column(String(64), nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)


class HistoricalRelationship(Base):
    """Explicitly typed semantic relationship between Entities or Assertions."""

    __tablename__ = "historical_relationships"
    __table_args__ = (
        Index("ix_hist_rel_from_to", "from_entity_id", "to_entity_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid7)
    ark_id: Mapped[str] = mapped_column(String(180), unique=True, nullable=False)
    from_entity_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("entities.id"), nullable=False, index=True
    )
    to_entity_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("entities.id"), nullable=False, index=True
    )
    relationship_semantics: Mapped[str] = mapped_column(
        String(64), nullable=False, default=RelationshipSemantics.DIRECTLY_DOCUMENTED.value
    )
    relation_type: Mapped[str] = mapped_column(String(128), nullable=False)
    backing_assertion_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("assertions.id"), nullable=True
    )
    competing_assertion_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("assertions.id"), nullable=True
    )
    epistemic_relation_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    valid_edtf: Mapped[str | None] = mapped_column(String(64), nullable=True)
    valid_min_start: Mapped[int | None] = mapped_column(Integer, nullable=True)
    valid_max_end: Mapped[int | None] = mapped_column(Integer, nullable=True)
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        PortableDateTime, nullable=False, default=utcnow
    )


class ConnectionHypothesisRecord(Base):
    """Falsifiable Connection Discovery dossier requiring >=3 divergences & negative controls."""

    __tablename__ = "connection_hypotheses"
    __table_args__ = (
        Index("ix_connection_hypotheses_from_to", "from_entity_id", "to_entity_id"),
        Index("ix_connection_hypotheses_status", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid7)
    ark_id: Mapped[str] = mapped_column(String(180), unique=True, nullable=False)
    connection_class: Mapped[str] = mapped_column(String(64), nullable=False)
    from_entity_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("entities.id"), nullable=False
    )
    to_entity_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("entities.id"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    proposed_mechanism: Mapped[str] = mapped_column(Text, nullable=False)
    supporting_assertion_ids_json: Mapped[list[str]] = mapped_column(PortableJSON, nullable=False)
    contradicting_assertion_ids_json: Mapped[list[str]] = mapped_column(
        PortableJSON, default=list, nullable=False
    )
    structural_divergences_json: Mapped[list[str]] = mapped_column(PortableJSON, nullable=False)
    negative_control_summary_json: Mapped[dict[str, Any]] = mapped_column(
        PortableJSON, nullable=False
    )
    falsification_criteria: Mapped[str] = mapped_column(Text, nullable=False)
    required_assumptions_json: Mapped[list[str]] = mapped_column(PortableJSON, nullable=False)
    status: Mapped[str] = mapped_column(String(64), nullable=False, default="PROPOSED_LEAD")
    created_at: Mapped[datetime] = mapped_column(
        PortableDateTime, nullable=False, default=utcnow
    )


class R3ContemporaryCaseEnvelope(Base):
    """Mandatory 4-part epistemic firewall for contemporary cases (defamation & integrity guard)."""

    __tablename__ = "r3_contemporary_case_envelopes"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid7)
    event_entity_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("entities.id"), unique=True, nullable=False
    )
    documented_event_summary: Mapped[str] = mapped_column(Text, nullable=False)
    official_charges_json: Mapped[list[dict[str, Any]]] = mapped_column(
        PortableJSON, default=list, nullable=False
    )
    alleged_motives_json: Mapped[list[dict[str, Any]]] = mapped_column(
        PortableJSON, default=list, nullable=False
    )
    adjudicated_findings_json: Mapped[list[dict[str, Any]]] = mapped_column(
        PortableJSON, default=list, nullable=False
    )
    bias_motive_established_in_law: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    private_living_persons_redacted: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True
    )
    disposition_last_verified_at: Mapped[datetime] = mapped_column(
        PortableDateTime, nullable=False, default=utcnow
    )


class CaseClassificationProfile(Base):
    """Multi-factor mathematical case taxonomy vector & heterogeneous record completeness profile."""

    __tablename__ = "case_classification_profiles"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid7)
    ark_id: Mapped[str] = mapped_column(String(180), unique=True, nullable=False, index=True)
    event_entity_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("entities.id"), unique=True, nullable=False, index=True
    )
    scale_stratum: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    primary_setting_domain: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    legal_track_posture: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    media_salience_tier: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    missingness_regime: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    harm_mechanisms_json: Mapped[list[str]] = mapped_column(
        PortableJSON, nullable=False, default=list
    )
    actor_categories_json: Mapped[list[str]] = mapped_column(
        PortableJSON, nullable=False, default=list
    )
    capture_channels_json: Mapped[list[str]] = mapped_column(
        PortableJSON, nullable=False, default=list
    )
    capture_signature: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    field_observability_json: Mapped[dict[str, str]] = mapped_column(
        PortableJSON, nullable=False, default=dict
    )
    observed_dimension_ratio: Mapped[float] = mapped_column(Float, nullable=False)
    record_uncertainty_entropy_bits: Mapped[float] = mapped_column(Float, nullable=False)
    unobserved_dimension_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    redacted_dimension_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    affected_persons_lower: Mapped[int | None] = mapped_column(Integer, nullable=True)
    affected_persons_upper: Mapped[int | None] = mapped_column(Integer, nullable=True)
    scope_and_completeness_note: Mapped[str] = mapped_column(Text, nullable=False)
    canonical_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        PortableDateTime, nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        PortableDateTime, nullable=False, default=utcnow
    )


# ===========================================================================
# PRIMITIVE 4 & 5: STATISTICAL DATASETS, ANALYTICAL RUNS & FORECAST LEDGER
# ===========================================================================


class StatisticalDataset(Base):
    """Versioned quantitative panel/dataset backed by immutable Apache Parquet in CAS."""

    __tablename__ = "statistical_datasets"
    __table_args__ = (
        UniqueConstraint("slug", "version", name="uq_dataset_slug_version"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid7)
    ark_id: Mapped[str] = mapped_column(String(180), unique=True, nullable=False)
    slug: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    version: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    unit_of_analysis: Mapped[str] = mapped_column(String(128), nullable=False)
    universe_definition: Mapped[str] = mapped_column(Text, nullable=False)
    denominator_methodology: Mapped[str] = mapped_column(Text, nullable=False)
    temporal_coverage_edtf: Mapped[str] = mapped_column(String(64), nullable=False)
    geographic_scope: Mapped[str] = mapped_column(String(256), nullable=False)
    source_modality: Mapped[str] = mapped_column(String(64), nullable=False)
    missingness_regime: Mapped[str] = mapped_column(String(16), nullable=False, default="MNAR")
    known_measurement_breaks_json: Mapped[list[dict[str, Any]]] = mapped_column(
        PortableJSON, default=list, nullable=False
    )
    license_uri: Mapped[str] = mapped_column(String(256), nullable=False)
    parquet_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    parquet_cas_relpath: Mapped[str] = mapped_column(String(512), nullable=False)
    row_count: Mapped[int] = mapped_column(Integer, nullable=False)
    schema_json: Mapped[dict[str, str]] = mapped_column(PortableJSON, nullable=False)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        PortableDateTime, nullable=False, default=utcnow
    )


class AnalyticalRun(Base):
    """Reproducible, zero-exec computational research execution with lineage freshness."""

    __tablename__ = "analytical_runs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid7)
    ark_id: Mapped[str] = mapped_column(String(180), unique=True, nullable=False)
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("statistical_datasets.id"), nullable=False, index=True
    )
    research_question: Mapped[str] = mapped_column(Text, nullable=False)
    method_family: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    epistemic_rung: Mapped[str] = mapped_column(
        String(64), nullable=False, default=AnalyticalEpistemicRung.RUNG_1_DESCRIPTIVE_OBSERVED.value
    )
    spec_ast_json: Mapped[dict[str, Any]] = mapped_column(PortableJSON, nullable=False)
    spec_sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    code_version: Mapped[str] = mapped_column(String(64), nullable=False)
    random_seed: Mapped[int] = mapped_column(Integer, nullable=False, default=42)

    estimates_json: Mapped[dict[str, Any]] = mapped_column(PortableJSON, nullable=False)
    uncertainty_json: Mapped[dict[str, Any]] = mapped_column(PortableJSON, nullable=False)
    sensitivity_json: Mapped[dict[str, Any]] = mapped_column(
        PortableJSON, default=dict, nullable=False
    )
    diagnostics_json: Mapped[dict[str, Any]] = mapped_column(
        PortableJSON, default=dict, nullable=False
    )
    limitations_json: Mapped[list[str]] = mapped_column(PortableJSON, default=list, nullable=False)

    freshness_status: Mapped[str] = mapped_column(String(32), nullable=False, default="FRESH")
    stale_reason_json: Mapped[dict[str, Any] | None] = mapped_column(PortableJSON, nullable=True)
    canonical_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        PortableDateTime, nullable=False, default=utcnow
    )


class ForecastRegistration(Base):
    """Immutable pre-registered forecast or 5-Stage Gate Methodological Abstention record."""

    __tablename__ = "forecast_registrations"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid7)
    ark_id: Mapped[str] = mapped_column(String(180), unique=True, nullable=False)
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("statistical_datasets.id"), nullable=False, index=True
    )
    target_quantity: Mapped[str] = mapped_column(String(256), nullable=False)
    geographic_scope: Mapped[str] = mapped_column(String(256), nullable=False)
    training_period: Mapped[str] = mapped_column(String(64), nullable=False)
    horizon_periods: Mapped[int] = mapped_column(Integer, nullable=False)

    eligibility_gate_passed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    failed_gate_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    abstention_rationale: Mapped[str | None] = mapped_column(Text, nullable=True)

    model_spec_json: Mapped[dict[str, Any]] = mapped_column(PortableJSON, nullable=False)
    baseline_comparison_json: Mapped[dict[str, Any]] = mapped_column(
        PortableJSON, default=dict, nullable=False
    )
    backtest_metrics_json: Mapped[dict[str, Any]] = mapped_column(
        PortableJSON, default=dict, nullable=False
    )
    forecast_intervals_json: Mapped[list[dict[str, Any]]] = mapped_column(
        PortableJSON, default=list, nullable=False
    )
    manski_bounds_fallback_json: Mapped[list[dict[str, Any]]] = mapped_column(
        PortableJSON, default=list, nullable=False
    )
    invalidation_conditions_json: Mapped[list[str]] = mapped_column(
        PortableJSON, default=list, nullable=False
    )
    limitations_json: Mapped[list[str]] = mapped_column(PortableJSON, default=list, nullable=False)

    preregistration_sha256: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    preregistered_at: Mapped[datetime] = mapped_column(
        PortableDateTime, nullable=False, default=utcnow
    )
    realized_evaluation_json: Mapped[dict[str, Any] | None] = mapped_column(
        PortableJSON, nullable=True
    )
    freshness_status: Mapped[str] = mapped_column(String(32), nullable=False, default="FRESH")


# ===========================================================================
# PRIMITIVE 6 + COLLECTIVE INTELLIGENCE, STEWARDSHIP, SNAPSHOTS & LINEAGE DAG
# ===========================================================================


class SynthesisArtifact(Base):
    """Persisted UnderstandingPlan or multi-claim scholarly synthesis anchored to Kernel IDs."""

    __tablename__ = "synthesis_artifacts"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid7)
    ark_id: Mapped[str] = mapped_column(String(180), unique=True, nullable=False)
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    modality: Mapped[str] = mapped_column(String(64), nullable=False)
    plan_payload_json: Mapped[dict[str, Any]] = mapped_column(PortableJSON, nullable=False)
    freshness_status: Mapped[str] = mapped_column(String(32), nullable=False, default="FRESH")
    stale_reason_json: Mapped[dict[str, Any] | None] = mapped_column(PortableJSON, nullable=True)
    canonical_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        PortableDateTime, nullable=False, default=utcnow
    )


class PublicationSnapshot(Base):
    """Tamper-evident Salted Envelope Merkle Tree snapshot supporting redaction tombstones."""

    __tablename__ = "publication_snapshots"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid7)
    ark_id: Mapped[str] = mapped_column(String(180), unique=True, nullable=False)
    edition_tag: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    merkle_root_sha256: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    leaf_commitments_json: Mapped[list[dict[str, Any]]] = mapped_column(
        PortableJSON, nullable=False
    )
    responsible_contributors_json: Mapped[list[str]] = mapped_column(PortableJSON, nullable=False)
    license_uri: Mapped[str] = mapped_column(
        String(256), nullable=False, default="https://creativecommons.org/licenses/by/4.0/"
    )
    published_at: Mapped[datetime] = mapped_column(
        PortableDateTime, nullable=False, default=utcnow
    )


class ResearchTask(Base):
    """AI-prioritized open archival or analytical research gap (scored by EPIG & bridge value)."""

    __tablename__ = "research_tasks"
    __table_args__ = (
        Index("ix_research_tasks_target_entity", "target_entity_id"),
        Index("ix_research_tasks_target_assertion", "target_assertion_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid7)
    ark_id: Mapped[str] = mapped_column(String(180), unique=True, nullable=False)
    gap_category: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    target_entity_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("entities.id"), nullable=True
    )
    target_assertion_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("assertions.id"), nullable=True
    )
    required_expertise_tags_json: Mapped[list[str]] = mapped_column(
        PortableJSON, default=list, nullable=False
    )
    priority_score: Mapped[float] = mapped_column(Float, nullable=False, index=True)
    priority_breakdown_json: Mapped[dict[str, float]] = mapped_column(PortableJSON, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="OPEN", index=True)
    created_at: Mapped[datetime] = mapped_column(
        PortableDateTime, nullable=False, default=utcnow
    )


class ContributionRecord(Base):
    """Structured community or specialist contribution across all 19 contribution types."""

    __tablename__ = "contribution_records"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid7)
    ark_id: Mapped[str] = mapped_column(String(180), unique=True, nullable=False)
    contribution_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    research_task_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("research_tasks.id"), nullable=True, index=True
    )
    contributor_id: Mapped[str] = mapped_column(String(128), nullable=False)
    contributor_affiliation: Mapped[str | None] = mapped_column(String(256), nullable=True)
    conflict_of_interest_declaration: Mapped[str] = mapped_column(
        Text, nullable=False, default="None declared"
    )
    risk_tier: Mapped[str] = mapped_column(
        String(64), nullable=False, default=RiskTier.R0_PUBLIC_ARCHIVAL.value
    )
    payload_json: Mapped[dict[str, Any]] = mapped_column(PortableJSON, nullable=False)
    status: Mapped[str] = mapped_column(String(64), nullable=False, default="SUBMITTED", index=True)
    incorporated_object_ark: Mapped[str | None] = mapped_column(String(180), nullable=True)
    submitted_at: Mapped[datetime] = mapped_column(
        PortableDateTime, nullable=False, default=utcnow
    )


class ContributionReview(Base):
    """Independent expert/steward review adjudication record (never popularity voting)."""

    __tablename__ = "contribution_reviews"
    __table_args__ = (
        UniqueConstraint("contribution_id", "reviewer_id", name="uq_contrib_reviewer"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid7)
    contribution_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("contribution_records.id"), nullable=False, index=True
    )
    reviewer_id: Mapped[str] = mapped_column(String(128), nullable=False)
    reviewer_expertise_tags_json: Mapped[list[str]] = mapped_column(
        PortableJSON, default=list, nullable=False
    )
    conflict_of_interest_declaration: Mapped[str] = mapped_column(
        Text, nullable=False, default="None declared"
    )
    decision: Mapped[str] = mapped_column(String(64), nullable=False)  # APPROVE, DISPUTE, REQUEST_CHANGES, REJECT
    evidentiary_rationale: Mapped[str] = mapped_column(Text, nullable=False)
    preserve_as_plural_disagreement: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    reviewed_at: Mapped[datetime] = mapped_column(
        PortableDateTime, nullable=False, default=utcnow
    )


class CommunityStewardshipPolicy(Base):
    """Polycentric community governance policy participating in Two-Lattice access algebra."""

    __tablename__ = "community_stewardship_policies"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid7)
    community_slug: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    community_name: Mapped[str] = mapped_column(String(256), nullable=False)
    access_level: Mapped[str] = mapped_column(
        String(64), nullable=False, default="PUBLIC_OPEN"
    )  # PUBLIC_OPEN, ATTRIBUTION_AND_WARNING_REQUIRED, COMMUNITY_STEWARD_GATED, EMBARGOED_OR_SACRED
    require_trauma_content_gate: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    forbid_generative_training: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    required_attribution_notice: Mapped[str | None] = mapped_column(Text, nullable=True)
    preferred_terminology_scheme: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        PortableDateTime, nullable=False, default=utcnow
    )


class CommunityNarrativeLayer(Base):
    """Parallel non-overwriting community contextualization slot (Lattice B Interpretive Join)."""

    __tablename__ = "community_narrative_layers"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid7)
    target_entity_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("entities.id"), nullable=False, index=True
    )
    community_slug: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    perspective_title: Mapped[str] = mapped_column(String(256), nullable=False)
    contextual_narrative: Mapped[str] = mapped_column(Text, nullable=False)
    citing_assertion_ids_json: Mapped[list[str]] = mapped_column(PortableJSON, nullable=False)
    steward_contributor_id: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        PortableDateTime, nullable=False, default=utcnow
    )


class LineageNode(Base):
    """Node in the Universal Provenance & Dependency DAG."""

    __tablename__ = "lineage_nodes"
    __table_args__ = (
        UniqueConstraint("node_kind", "object_id", name="uq_lineage_kind_obj"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid7)
    node_kind: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    object_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    ark_id: Mapped[str] = mapped_column(String(180), nullable=False)
    content_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    freshness_status: Mapped[str] = mapped_column(String(32), nullable=False, default="FRESH")
    stale_reason_json: Mapped[dict[str, Any] | None] = mapped_column(PortableJSON, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        PortableDateTime, nullable=False, default=utcnow
    )


class LineageEdge(Base):
    """Directed provenance dependency edge (`upstream_node_id` -> `downstream_node_id`)."""

    __tablename__ = "lineage_edges"
    __table_args__ = (
        UniqueConstraint("upstream_node_id", "downstream_node_id", name="uq_lineage_edge"),
        Index("ix_lineage_upstream", "upstream_node_id"),
        Index("ix_lineage_downstream", "downstream_node_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid7)
    upstream_node_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("lineage_nodes.id"), nullable=False
    )
    downstream_node_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("lineage_nodes.id"), nullable=False
    )
    derivation_role: Mapped[str] = mapped_column(String(64), nullable=False)


class DurableJob(Base):
    """Transactional DB-backed asynchronous job supporting deduplication, leases & cancellation."""

    __tablename__ = "durable_jobs"
    __table_args__ = (
        Index("ix_durable_jobs_status_created", "status", "created_at"),
        Index("ix_durable_jobs_type_status", "job_type", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid7)
    job_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    dedup_key: Mapped[str | None] = mapped_column(String(128), unique=True, nullable=True)
    payload_json: Mapped[dict[str, Any]] = mapped_column(PortableJSON, nullable=False)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="QUEUED", index=True
    )  # QUEUED, RUNNING, COMPLETED, FAILED, CANCELLED
    progress_pct: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    progress_message: Mapped[str | None] = mapped_column(String(256), nullable=True)
    result_json: Mapped[dict[str, Any] | None] = mapped_column(PortableJSON, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    locked_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(
        PortableDateTime, nullable=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        PortableDateTime, nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        PortableDateTime, nullable=False, default=utcnow
    )


class SpatialCrosswalk(Base):
    """Historical county, planning-region, and Indigenous treaty boundary crosswalk metadata."""

    __tablename__ = "spatial_crosswalks"
    __table_args__ = (
        UniqueConstraint("slug", "version", name="uq_spatial_crosswalk_slug_ver"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid7)
    ark_id: Mapped[str] = mapped_column(String(180), unique=True, nullable=False, index=True)
    slug: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    version: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(256), nullable=False)
    source_geography_regime: Mapped[str] = mapped_column(String(96), nullable=False, index=True)
    target_geography_regime: Mapped[str] = mapped_column(String(96), nullable=False, index=True)
    valid_edtf: Mapped[str] = mapped_column(String(64), nullable=False)
    weighting_method: Mapped[str] = mapped_column(String(64), nullable=False)
    methodology_note: Mapped[str] = mapped_column(Text, nullable=False)
    source_uri: Mapped[str] = mapped_column(String(512), nullable=False)
    license_uri: Mapped[str] = mapped_column(String(256), nullable=False)
    geojson_features_json: Mapped[list[dict[str, Any]]] = mapped_column(
        PortableJSON, nullable=False, default=list
    )
    canonical_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        PortableDateTime, nullable=False, default=utcnow
    )


class SpatialCrosswalkWeight(Base):
    """Source-to-target areal or population interpolation weight row inside a SpatialCrosswalk."""

    __tablename__ = "spatial_crosswalk_weights"
    __table_args__ = (
        UniqueConstraint(
            "crosswalk_id",
            "source_unit_code",
            "target_unit_code",
            name="uq_crosswalk_src_tgt",
        ),
        Index("ix_crosswalk_weights_xwalk", "crosswalk_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid7)
    crosswalk_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("spatial_crosswalks.id"), nullable=False
    )
    source_unit_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    source_unit_label: Mapped[str] = mapped_column(String(180), nullable=False)
    target_unit_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    target_unit_label: Mapped[str] = mapped_column(String(180), nullable=False)
    allocation_weight: Mapped[float] = mapped_column(Float, nullable=False)
    overlap_area_sq_km: Mapped[float | None] = mapped_column(Float, nullable=True)


class StewardIdentity(Base):
    """Registered contributor/reviewer identity with optional ORCID iD and Ed25519 public key."""

    __tablename__ = "steward_identities"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid7)
    actor_id: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    display_label: Mapped[str] = mapped_column(String(180), nullable=False)
    attestation_mode: Mapped[str] = mapped_column(
        String(48), nullable=False
    )  # ORCID_VERIFIED, PSEUDONYMOUS_STEWARD_KEY, INSTITUTIONAL_ROLE
    orcid_id: Mapped[str | None] = mapped_column(
        String(32), unique=True, nullable=True, index=True
    )
    orcid_verified_at: Mapped[datetime | None] = mapped_column(PortableDateTime, nullable=True)
    ed25519_public_key_hex: Mapped[str] = mapped_column(
        String(64), unique=True, nullable=False, index=True
    )
    communities_json: Mapped[list[str]] = mapped_column(
        PortableJSON, nullable=False, default=list
    )
    roles_json: Mapped[list[str]] = mapped_column(PortableJSON, nullable=False, default=list)
    affiliation_institution: Mapped[str | None] = mapped_column(String(256), nullable=True)
    key_fingerprint_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(PortableDateTime, nullable=True)
    revocation_reason: Mapped[str | None] = mapped_column(String(256), nullable=True)
    registered_at: Mapped[datetime] = mapped_column(
        PortableDateTime, nullable=False, default=utcnow
    )


class GovernanceAuditEvent(Base):
    """Append-only SHA-256 hash-chained governance and cryptographic attestation audit log."""

    __tablename__ = "governance_audit_events"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid7)
    sequence_number: Mapped[int] = mapped_column(Integer, unique=True, nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    actor_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    target_ark_id: Mapped[str | None] = mapped_column(String(180), nullable=True, index=True)
    attestation_mode: Mapped[str] = mapped_column(String(48), nullable=False)
    ed25519_signature_hex: Mapped[str | None] = mapped_column(String(128), nullable=True)
    signed_nonce: Mapped[str | None] = mapped_column(String(96), unique=True, nullable=True)
    payload_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    event_metadata_json: Mapped[dict[str, Any]] = mapped_column(
        PortableJSON, nullable=False, default=dict
    )
    prev_event_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    event_sha256: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    occurred_at: Mapped[datetime] = mapped_column(
        PortableDateTime, nullable=False, default=utcnow
    )


class BatchIngestionCheckpoint(Base):
    """Idempotent per-item checkpoint ledger for declarative batch collection manifests."""

    __tablename__ = "batch_ingestion_checkpoints"
    __table_args__ = (
        UniqueConstraint(
            "manifest_slug",
            "manifest_version",
            "item_key",
            name="uq_manifest_item_checkpoint",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid7)
    manifest_slug: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    manifest_version: Mapped[str] = mapped_column(String(32), nullable=False)
    manifest_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    item_key: Mapped[str] = mapped_column(String(180), nullable=False)
    item_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    minted_ark_id: Mapped[str | None] = mapped_column(String(180), nullable=True)
    detail_json: Mapped[dict[str, Any]] = mapped_column(
        PortableJSON, nullable=False, default=dict
    )
    processed_at: Mapped[datetime] = mapped_column(
        PortableDateTime, nullable=False, default=utcnow
    )
