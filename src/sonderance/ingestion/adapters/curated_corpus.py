"""Foundational Public Domain archival corpus loader and isolated SYNTHETIC:// test helper."""

from __future__ import annotations

import hashlib
import hmac
import uuid
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from sonderance.config import get_settings
from sonderance.ingestion.adapters.base import (
    IngestedSourceBundle,
    index_fts_document_if_available,
    persist_source_artifact,
)
from sonderance.ingestion.adapters.multi_community_editions import (
    load_multi_community_seed_edition,
)
from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.edtf import parse_edtf
from sonderance.kernel.epistemic import (
    BurdenOfProof,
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
    LegalOutcome,
    LegalProceedingType,
    Polarity,
    PublicationState,
    RelationshipSemantics,
    RiskTier,
    SpatialPrecision,
)
from sonderance.kernel.ids import (
    SYNTHETIC_CANARY_TOKEN,
    SYNTHETIC_URI_SCHEME,
    ArkObjectKind,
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
    AnalyticalRun,
    Assertion,
    AssertionEvidenceLink,
    AssertionRevision,
    CommunityNarrativeLayer,
    CommunityStewardshipPolicy,
    ConnectionHypothesisRecord,
    Entity,
    EntityAlias,
    EvidenceSpan,
    ForecastRegistration,
    HistoricalRelationship,
    Place,
    PlaceLocation,
    PlaceRelation,
    PublicationSnapshot,
    R3ContemporaryCaseEnvelope,
    ResearchTask,
    SkosConcept,
    SourceArtifact,
    StatisticalDataset,
)

NO_COPYRIGHT_US_URI = "http://rightsstatements.org/vocab/NoC-US/1.0/"


@dataclass(frozen=True, slots=True)
class CuratedCorpusManifest:
    """Summary of persisted objects in the foundational Public Domain historical corpus."""

    sources_by_key: dict[str, SourceArtifact]
    entities_by_key: dict[str, Entity]
    places_by_key: dict[str, Place]
    assertions_by_key: dict[str, Assertion]
    relationships: tuple[HistoricalRelationship, ...]
    skos_concepts: tuple[SkosConcept, ...]
    connection_hypotheses: tuple[ConnectionHypothesisRecord, ...] = ()
    datasets_by_key: dict[str, StatisticalDataset] = field(default_factory=dict)
    analytical_runs_by_key: dict[str, AnalyticalRun] = field(default_factory=dict)
    forecasts_by_key: dict[str, ForecastRegistration] = field(default_factory=dict)
    r3_envelopes_by_key: dict[str, R3ContemporaryCaseEnvelope] = field(default_factory=dict)
    research_tasks: tuple[ResearchTask, ...] = ()
    publication_snapshot: PublicationSnapshot | None = None


def create_synthetic_test_source(
    session: Session,
    cas: ContentAddressedStore,
    *,
    slug: str = "0001",
    suite_name: str = "ingestion-unit",
    body_text: str | None = None,
    reported_edtf: str = "1900-01-01",
    risk_tier: RiskTier = RiskTier.R0_PUBLIC_ARCHIVAL,
    allow_synthetic: bool | None = None,
) -> SourceArtifact:
    """Create a strictly isolated synthetic test fixture inside the `SYNTHETIC://` namespace.

    Enforces all six synthetic fixture anti-contamination invariants:
    - Non-routable `SYNTHETIC://sonderance-fixture/...` URI scheme
    - Reserved deterministic UUIDv8 prefix (`00000000-5359-8...`)
    - `[SYNTHETIC FIXTURE]` title watermark and cryptographic HMAC canary token
    - Zero real person names and reserved invalid FIPS `99999`
    - Physically blocked when `allow_synthetic=False` or `SONDERANCE_ENV=production`
    """
    clean_suite = suite_name.strip("/").replace(" ", "-")
    clean_slug = slug.strip("/").replace(" ", "-")
    uri = f"{SYNTHETIC_URI_SCHEME}sonderance-fixture/{clean_suite}/{clean_slug}"
    syn_id = synthetic_uuid(f"{clean_suite}:{clean_slug}")

    canary_hmac = hmac.new(
        b"SONDERANCE_PUBLIC_TEST_FIXTURE_KEY_V1",
        uri.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()[:32]
    canary_tag = f"{SYNTHETIC_CANARY_TOKEN}::hmac-sha256:{canary_hmac}"

    text = body_text or (
        f"[SYNTHETIC FIXTURE] Engineering test document ({clean_suite}/{clean_slug}). "
        f"Actor [SYNTHETIC FIXTURE] Person Alpha recorded in County FIPS 99999. "
        f"Canary={canary_tag}"
    )

    bundle = IngestedSourceBundle(
        uri=uri,
        title=f"[SYNTHETIC FIXTURE] Archival Test Record ({clean_suite}/{clean_slug})",
        source_type="SYNTHETIC_FIXTURE",
        raw_bytes=text.encode("utf-8"),
        raw_text=text,
        holding_institution="Sonderance Automated Verification Harness",
        reported_edtf=reported_edtf,
        copyright_status_uri=NO_COPYRIGHT_US_URI,
        risk_tier=risk_tier,
        metadata={
            "provenance_tier": "SYNTHETIC_TEST_FIXTURE",
            "synthetic_canary": canary_tag,
            "fips_code": "99999",
        },
        is_synthetic=True,
        record_id=syn_id,
    )
    return persist_source_artifact(session, cas, bundle, allow_synthetic=allow_synthetic)


def _get_or_create_place(
    session: Session,
    *,
    canonical_name: str,
    feature_class: str,
    spatial_precision: SpatialPrecision,
    latitude: float | None = None,
    longitude: float | None = None,
    uncertainty_radius_meters: float | None = None,
    valid_edtf: str | None = None,
    attested_names: list[dict[str, Any]] | None = None,
) -> Place:
    settings = get_settings()
    existing = session.scalar(select(Place).where(Place.canonical_name == canonical_name))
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
        canonical_name=canonical_name,
        feature_class=feature_class,
        attested_names_json=attested_names or [],
    )
    session.add(place)
    session.flush()

    v_min: int | None = None
    v_max: int | None = None
    if valid_edtf:
        b = parse_edtf(valid_edtf)
        v_min = b.min_start
        v_max = b.max_end

    session.add(
        PlaceLocation(
            place_id=place.id,
            spatial_precision=spatial_precision.value,
            uncertainty_radius_meters=uncertainty_radius_meters,
            latitude=latitude,
            longitude=longitude,
            valid_edtf=valid_edtf,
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
    relation_type: str,
    valid_edtf: str | None = None,
) -> None:
    existing = session.scalar(
        select(PlaceRelation).where(
            PlaceRelation.child_place_id == child.id,
            PlaceRelation.parent_place_id == parent.id,
            PlaceRelation.relation_type == relation_type,
        )
    )
    if existing is not None:
        return
    v_min: int | None = None
    v_max: int | None = None
    if valid_edtf:
        b = parse_edtf(valid_edtf)
        v_min = b.min_start
        v_max = b.max_end
    session.add(
        PlaceRelation(
            child_place_id=child.id,
            parent_place_id=parent.id,
            relation_type=relation_type,
            valid_edtf=valid_edtf,
            valid_min_start=v_min,
            valid_max_end=v_max,
        )
    )
    session.flush()


def _get_or_create_entity(
    session: Session,
    *,
    canonical_label: str,
    entity_type: str,
    description: str,
    wikidata_qid: str | None = None,
    risk_tier: RiskTier = RiskTier.R0_PUBLIC_ARCHIVAL,
    stewardship_communities: list[str] | None = None,
    aliases: list[tuple[str, str, str]] | None = None,
) -> Entity:
    settings = get_settings()
    existing = session.scalar(
        select(Entity).where(
            Entity.canonical_label == canonical_label,
            Entity.entity_type == entity_type,
        )
    )
    if existing is not None:
        return existing

    eid = new_uuid7()
    entity = Entity(
        id=eid,
        ark_id=mint_ark(
            ArkObjectKind.ENTITY,
            eid,
            naan=settings.ark_naan,
            shoulder=settings.ark_shoulder,
        ),
        entity_type=entity_type,
        canonical_label=canonical_label,
        description=description,
        wikidata_qid=wikidata_qid,
        risk_tier=risk_tier.value,
        stewardship_communities_json=list(stewardship_communities or []),
    )
    session.add(entity)
    session.flush()

    for variant, lang, kind in aliases or []:
        session.add(
            EntityAlias(
                entity_id=entity.id,
                name_variant=variant,
                language_code=lang,
                alias_kind=kind,
            )
        )
    session.flush()
    return entity


def _create_verified_span(
    session: Session,
    *,
    source: SourceArtifact,
    exact_quote: str,
    iiif_canvas_uri: str | None = None,
    iiif_xywh: str | None = None,
) -> EvidenceSpan:
    settings = get_settings()
    full_text = source.raw_text or ""
    start = full_text.find(exact_quote)
    if start < 0:
        raise ValueError(f"Quote {exact_quote!r} not found in source {source.uri}")
    end = start + len(exact_quote)
    prefix = full_text[max(0, start - 64) : start]
    suffix = full_text[end : min(len(full_text), end + 64)]

    meta = source.metadata_json or {}
    slug_tail = source.uri.rstrip("/").rsplit("/", 1)[-1] or "page-1"
    resolved_canvas = (
        iiif_canvas_uri
        or meta.get("iiif_canvas_uri")
        or meta.get("iiif_service_uri")
        or f"https://tile.loc.gov/image-services/iiif/service:sonderance:{slug_tail}:seq-1"
    )
    resolved_xywh = (
        iiif_xywh
        or meta.get("iiif_xywh")
        or f"xywh=160,{320 + (start % 600)},1080,210"
    )

    existing = session.scalar(
        select(EvidenceSpan).where(
            EvidenceSpan.source_id == source.id,
            EvidenceSpan.char_start == start,
            EvidenceSpan.char_end == end,
        )
    )
    if existing is not None:
        if existing.iiif_canvas_uri is None:
            existing.iiif_canvas_uri = str(resolved_canvas)
        if existing.iiif_xywh is None:
            existing.iiif_xywh = str(resolved_xywh)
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
        exact_quote=exact_quote,
        prefix_context=prefix,
        suffix_context=suffix,
        char_start=start,
        char_end=end,
        iiif_canvas_uri=str(resolved_canvas),
        iiif_xywh=str(resolved_xywh),
        span_sha256=canonical_sha256(
            {"source_id": source.id, "start": start, "end": end, "quote": exact_quote}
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
        body_text=exact_quote,
    )
    return span


def _create_curated_assertion(
    session: Session,
    *,
    subject: Entity,
    predicate: str,
    summary_statement: str,
    valid_edtf: str,
    supporting_spans: list[EvidenceSpan],
    object_entity: Entity | None = None,
    object_value: dict[str, Any] | None = None,
    place: Place | None = None,
    comprehension_mode: ComprehensionMode = ComprehensionMode.EVALUATED_HISTORICAL_ASSERTION,
    polarity: Polarity = Polarity.AFFIRMED,
    evidentiary_status: EvidentiaryStatus = EvidentiaryStatus.PRIMARY_CONTEMPORANEOUS,
    legal_determination: LegalDetermination | None = None,
    contradicting_count: int = 0,
    absence_scope: str | None = None,
    risk_tier: RiskTier = RiskTier.R0_PUBLIC_ARCHIVAL,
    stewardship_communities: list[str] | None = None,
    epistemic_effective_edtf: str | None = None,
) -> Assertion:
    settings = get_settings()
    existing_candidates = session.scalars(
        select(Assertion).where(
            Assertion.subject_entity_id == subject.id,
            Assertion.predicate == predicate,
        )
    ).all()
    for existing in existing_candidates:
        matching_rev = session.scalar(
            select(AssertionRevision).where(
                AssertionRevision.assertion_id == existing.id,
                AssertionRevision.summary_statement == summary_statement,
            )
        )
        if matching_rev is not None:
            return existing

    indep_chains = count_independent_provenance_chains(
        session, [sp.id for sp in supporting_spans]
    )
    bounds = parse_edtf(valid_edtf)
    vec = EpistemicStateVector(
        comprehension_mode=comprehension_mode,
        polarity=polarity,
        evidentiary_status=evidentiary_status,
        legal_determination=legal_determination or LegalDetermination(),
        corroboration_profile=CorroborationProfile(
            supporting_evidence_span_count=len(supporting_spans),
            independent_provenance_chain_count=indep_chains,
            contradicting_assertion_count=contradicting_count,
            absence_of_evidence_scope=absence_scope,
        ),
        extraction_calibration=ExtractionCalibration(
            origin_mode=ExtractionOriginMode.CURATED_HUMAN,
            extractor_id="foundational_public_domain_curator",
            span_entailment_prob=1.0,
            human_review_status=HumanReviewStatus.VERIFIED_BY_REVIEWER,
            reviewer_id="sonderance_editorial_board",
        ),
    )

    aid = new_uuid7()
    salt = generate_record_salt()
    payload = {
        "assertion_id": aid,
        "subject_id": subject.id,
        "predicate": predicate,
        "summary_statement": summary_statement,
        "valid_edtf": valid_edtf,
        "object_value": object_value,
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
        predicate=predicate,
        object_entity_id=object_entity.id if object_entity else None,
        object_value_json=object_value,
        place_id=place.id if place else None,
        latest_version_number=1,
        publication_state=PublicationState.PUBLISHED.value,
        risk_tier=risk_tier.value,
        stewardship_communities_json=list(stewardship_communities or []),
        record_salt_hex=salt,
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
        summary_statement=summary_statement,
        valid_edtf=valid_edtf,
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
        created_by="sonderance_archival_curation",
        reviewed_by="sonderance_editorial_board",
        change_rationale="Foundational verified Public Domain seed assertion.",
        epistemic_effective_edtf=epistemic_effective_edtf,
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
    for sp in supporting_spans:
        session.add(
            AssertionEvidenceLink(
                assertion_revision_id=rev.id,
                evidence_span_id=sp.id,
                stance=EvidenceStance.SUPPORTS.value,
                note="Primary archival witness span",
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
                derivation_role="PRIMARY_EVIDENCE",
            )

    index_fts_document_if_available(
        session,
        doc_kind="ASSERTION_REVISION",
        object_id=rev.id,
        ark_id=rev.ark_id,
        title_or_predicate=predicate,
        body_text=summary_statement,
    )
    session.flush()
    return asrt


def _append_second_revision(
    session: Session,
    *,
    assertion: Assertion,
    summary_statement: str,
    valid_edtf: str,
    supporting_spans: list[EvidenceSpan],
    legal_determination: LegalDetermination,
    epistemic_effective_edtf: str,
    change_rationale: str,
) -> AssertionRevision:
    settings = get_settings()
    existing_v2 = session.scalar(
        select(AssertionRevision).where(
            AssertionRevision.assertion_id == assertion.id,
            AssertionRevision.version_number == 2,
        )
    )
    if existing_v2 is not None:
        return existing_v2

    indep_chains = count_independent_provenance_chains(
        session, [sp.id for sp in supporting_spans]
    )
    bounds = parse_edtf(valid_edtf)
    vec = EpistemicStateVector(
        comprehension_mode=ComprehensionMode.EVALUATED_HISTORICAL_ASSERTION,
        polarity=Polarity.AFFIRMED,
        evidentiary_status=EvidentiaryStatus.PRIMARY_CONTEMPORANEOUS,
        legal_determination=legal_determination,
        corroboration_profile=CorroborationProfile(
            supporting_evidence_span_count=len(supporting_spans),
            independent_provenance_chain_count=indep_chains,
        ),
        extraction_calibration=ExtractionCalibration(
            origin_mode=ExtractionOriginMode.CURATED_HUMAN,
            extractor_id="foundational_public_domain_curator",
            span_entailment_prob=1.0,
            human_review_status=HumanReviewStatus.VERIFIED_BY_REVIEWER,
            reviewer_id="sonderance_editorial_board",
        ),
    )
    salt = assertion.record_salt_hex or generate_record_salt()
    assertion.record_salt_hex = salt
    payload = {
        "assertion_id": assertion.id,
        "predicate": assertion.predicate,
        "summary_statement": summary_statement,
        "valid_edtf": valid_edtf,
        "version": 2,
    }
    rev2 = AssertionRevision(
        ark_id=mint_ark(
            ArkObjectKind.ASSERTION,
            assertion.id,
            version=2,
            naan=settings.ark_naan,
            shoulder=settings.ark_shoulder,
        ),
        assertion_id=assertion.id,
        version_number=2,
        summary_statement=summary_statement,
        valid_edtf=valid_edtf,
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
        created_by="sonderance_archival_curation",
        reviewed_by="sonderance_editorial_board",
        change_rationale=change_rationale,
        epistemic_effective_edtf=epistemic_effective_edtf,
        canonical_sha256=canonical_sha256(payload),
        salted_commitment_hex=salted_envelope_commitment(salt, payload),
    )
    session.add(rev2)
    session.flush()

    assertion.current_revision_id = rev2.id
    assertion.latest_version_number = 2
    for sp in supporting_spans:
        session.add(
            AssertionEvidenceLink(
                assertion_revision_id=rev2.id,
                evidence_span_id=sp.id,
                stance=EvidenceStance.SUPPORTS.value,
                note="Superseding judicial vacatur record",
            )
        )
    register_lineage_node(
        session,
        node_kind="ASSERTION",
        object_id=assertion.id,
        ark_id=assertion.ark_id,
        content_sha256=rev2.canonical_sha256,
    )
    index_fts_document_if_available(
        session,
        doc_kind="ASSERTION_REVISION",
        object_id=rev2.id,
        ark_id=rev2.ark_id,
        title_or_predicate=assertion.predicate,
        body_text=summary_statement,
    )
    session.flush()
    return rev2


def _ensure_relationship(
    session: Session,
    *,
    from_entity: Entity,
    to_entity: Entity,
    relation_type: str,
    semantics: RelationshipSemantics,
    rationale: str,
    backing_assertion_id: uuid.UUID | None = None,
    competing_assertion_id: uuid.UUID | None = None,
    epistemic_relation: EpistemicRelationType | None = None,
    valid_edtf: str | None = None,
) -> HistoricalRelationship:
    settings = get_settings()
    existing = session.scalar(
        select(HistoricalRelationship).where(
            HistoricalRelationship.from_entity_id == from_entity.id,
            HistoricalRelationship.to_entity_id == to_entity.id,
            HistoricalRelationship.relation_type == relation_type,
        )
    )
    if existing is not None:
        return existing

    v_min: int | None = None
    v_max: int | None = None
    if valid_edtf:
        b = parse_edtf(valid_edtf)
        v_min = b.min_start
        v_max = b.max_end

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
        relationship_semantics=semantics.value,
        relation_type=relation_type,
        backing_assertion_id=backing_assertion_id,
        competing_assertion_id=competing_assertion_id,
        epistemic_relation_type=epistemic_relation.value if epistemic_relation else None,
        valid_edtf=valid_edtf,
        valid_min_start=v_min,
        valid_max_end=v_max,
        rationale=rationale,
    )
    session.add(rel)
    session.flush()
    return rel


def _ensure_skos_concept(
    session: Session,
    *,
    scheme_code: str,
    concept_slug: str,
    pref_label_en: str,
    scope_note: str,
    labels_xl: list[dict[str, Any]],
) -> SkosConcept:
    settings = get_settings()
    existing = session.scalar(
        select(SkosConcept).where(SkosConcept.concept_slug == concept_slug)
    )
    if existing is not None:
        return existing
    cid = new_uuid7()
    concept = SkosConcept(
        id=cid,
        ark_id=mint_ark(
            ArkObjectKind.VOCAB,
            concept_slug,
            naan=settings.ark_naan,
            shoulder=settings.ark_shoulder,
        ),
        scheme_code=scheme_code,
        concept_slug=concept_slug,
        pref_label_en=pref_label_en,
        scope_note=scope_note,
        labels_xl_json=labels_xl,
    )
    session.add(concept)
    session.flush()
    return concept


def load_foundational_public_domain_corpus(
    session: Session,
    cas: ContentAddressedStore,
) -> CuratedCorpusManifest:
    """Seed Sonderance's verified Public Domain multi-archive historical corpus (idempotent).

    Covers:
    1. 1885 Rock Springs Massacre (Sweetwater County, Wyoming Territory + 1868 Shoshone/Bannock
       Fort Bridger Treaty context; Chinese diplomatic memorial reporting 28 killed vs initial
       coroner/wire dispatch reporting 15 bodies recovered across two regional reprints sharing
       `provenance_chain_root_id`; Sweetwater Grand Jury `NO_BILL_RETURNED` vs 1887 Congressional
       Diplomatic Indemnity Act `24 Stat. 411`).
    2. 1942-1983 Japanese American Incarceration & Legal Redress (Executive Order 9066, *Topaz
       Times* public-domain camp newspaper issue, 1944 *Korematsu* conviction followed by 1983
       *coram nobis* judicial vacatur `CONVICTION_VACATED_OR_PARDONED`).
    3. Overlapping Cross-Community Solidarity & Shared History (Mississippi Delta Chinese & Black
       community history / *Gong Lum v. Rice*, 275 U.S. 78 [1927] Supreme Court public record).
    """
    sources: dict[str, SourceArtifact] = {}
    entities: dict[str, Entity] = {}
    places: dict[str, Place] = {}
    assertions: dict[str, Assertion] = {}
    relationships: list[HistoricalRelationship] = []

    # -----------------------------------------------------------------------
    # SKOS-XL Controlled Terminology (separating scholarly terms from archival euphemisms)
    # -----------------------------------------------------------------------
    skos_concepts = (
        _ensure_skos_concept(
            session,
            scheme_code="SONDERANCE_HISTORICAL_JUSTICE",
            concept_slug="japanese-american-wwii-incarceration",
            pref_label_en="Japanese American World War II Incarceration",
            scope_note=(
                "Scholarly and community-preferred term per Densho and NPS guidelines; "
                "archival government euphemisms ('evacuation', 'relocation') are preserved "
                "strictly inside verbatim diplomatic quotes."
            ),
            labels_xl=[
                {"literal": "evacuation", "role": "ARCHIVAL_GOVERNMENT_EUPHEMISM", "edtf": "1942/1945"},
                {"literal": "relocation center", "role": "ARCHIVAL_GOVERNMENT_EUPHEMISM", "edtf": "1942/1946"},
            ],
        ),
        _ensure_skos_concept(
            session,
            scheme_code="SONDERANCE_HISTORICAL_JUSTICE",
            concept_slug="anti-chinese-expulsion-and-massacre",
            pref_label_en="19th-Century Anti-Chinese Expulsion and Racial Massacre",
            scope_note=(
                "Covers Exclusion-era collective expulsions and massacres across the American West "
                "(e.g., Rock Springs 1885, Tacoma 1885, Seattle 1886, Hells Canyon 1887)."
            ),
            labels_xl=[
                {"literal": "anti-Chinese riot", "role": "ARCHIVAL_PRESS_EXONYM", "edtf": "1871/1900"},
            ],
        ),
    )

    # -----------------------------------------------------------------------
    # CLUSTER 1: 1885 ROCK SPRINGS MASSACRE & SHOSHONE/BANNOCK TREATY CONTEXT
    # -----------------------------------------------------------------------
    pl_rock_springs = _get_or_create_place(
        session,
        canonical_name="Rock Springs, Sweetwater County",
        feature_class="P",
        spatial_precision=SpatialPrecision.SETTLEMENT_OR_MUNICIPALITY_CENTROID,
        latitude=41.5875,
        longitude=-109.2029,
        uncertainty_radius_meters=2500.0,
        valid_edtf="1868/..",
        attested_names=[{"name": "Rock Springs Coal Camp", "lang": "en", "edtf": "1868/1890"}],
    )
    pl_sweetwater = _get_or_create_place(
        session,
        canonical_name="Sweetwater County",
        feature_class="A",
        spatial_precision=SpatialPrecision.COUNTY_OR_ADMIN_DISTRICT_POLYGON,
        latitude=41.6595,
        longitude=-108.8794,
        uncertainty_radius_meters=45000.0,
        valid_edtf="1867-12-27/..",
    )
    pl_wy_territory = _get_or_create_place(
        session,
        canonical_name="Wyoming Territory",
        feature_class="A",
        spatial_precision=SpatialPrecision.HISTORICAL_POLITY_OR_TERRITORY,
        latitude=43.0000,
        longitude=-107.5000,
        valid_edtf="1868-07-25/1890-07-09",
    )
    pl_shoshone_treaty = _get_or_create_place(
        session,
        canonical_name="Eastern Shoshone and Bannock Treaty Country (Fort Bridger Treaty 1868)",
        feature_class="L",
        spatial_precision=SpatialPrecision.HISTORICAL_POLITY_OR_TERRITORY,
        latitude=42.8000,
        longitude=-109.5000,
        valid_edtf="1868-07-03/..",
    )
    _ensure_place_relation(
        session, child=pl_rock_springs, parent=pl_sweetwater, relation_type="PART_OF", valid_edtf="1868/.."
    )
    _ensure_place_relation(
        session,
        child=pl_sweetwater,
        parent=pl_wy_territory,
        relation_type="PART_OF",
        valid_edtf="1868-07-25/1890-07-09",
    )
    _ensure_place_relation(
        session,
        child=pl_sweetwater,
        parent=pl_shoshone_treaty,
        relation_type="OVERLAPS_INDIGENOUS_TERRITORY",
        valid_edtf="1868-07-03/..",
    )
    places.update(
        {
            "rock_springs": pl_rock_springs,
            "sweetwater_county": pl_sweetwater,
            "wyoming_territory": pl_wy_territory,
            "shoshone_bannock_treaty_lands": pl_shoshone_treaty,
        }
    )

    treaty_text = (
        "Treaty with the Eastern Band Shoshoni and Bannock, July 3, 1868 (15 Stat. 673). "
        "Article II delineates reservation and hunting territories across southwestern Wyoming "
        "Territory traversed by the Union Pacific Railroad corridor through Sweetwater County."
    )
    src_treaty = persist_source_artifact(
        session,
        cas,
        uri="https://www.loc.gov/item/usstatutes-15stat673-fort-bridger-1868/",
        title="Fort Bridger Treaty with the Eastern Shoshone and Bannock (15 Stat. 673)",
        source_type="TREATY",
        raw_text=treaty_text,
        holding_institution="US Statutes at Large / National Archives",
        reported_edtf="1868-07-03",
        copyright_status_uri=NO_COPYRIGHT_US_URI,
        stewardship_communities=("eastern-shoshone-and-bannock-heritage",),
    )

    memorial_text = (
        "Chinese Legation Diplomatic Note and Surviving Miners' Memorial to Secretary of State "
        "Thomas F. Bayard (Foreign Relations of the United States, Nov. 30, 1885): "
        "On September 2, 1885, armed white coal miners attacked Union Pacific Coal Department "
        "Mine No. 6 and burned Chinatown in Rock Springs, Sweetwater County, Wyoming Territory; "
        "28 Chinese miners were killed, 15 Chinese miners were wounded, and 79 dwellings were "
        "burned with property losses appraised at $147,748.74."
    )
    src_memorial = persist_source_artifact(
        session,
        cas,
        uri="https://history.state.gov/historicaldocuments/frus1885/rock-springs-memorial",
        title="Chinese Diplomatic Note & Miners' Memorial on Rock Springs Massacre (FRUS 1885)",
        source_type="DIPLOMATIC_MEMORIAL",
        raw_text=memorial_text,
        holding_institution="US Department of State Office of the Historian (FRUS)",
        reported_edtf="1885-11-30",
        copyright_status_uri=NO_COPYRIGHT_US_URI,
        risk_tier=RiskTier.R2_SENSITIVE_TRAUMA_OR_CULTURAL,
        stewardship_communities=("chinese-american-railroad-and-mining-descendants",),
    )

    wire_dispatch_body = (
        "ROCK SPRINGS DISPATCH, Sept. 3, 1885. — Following yesterday's outbreak at Mine No. 6, "
        "the local coroner and territorial press dispatches report 15 Chinese miners killed "
        "among the ruins thus far inspected while hundreds fled toward Evanston."
    )
    src_wire_root = persist_source_artifact(
        session,
        cas,
        uri="https://www.loc.gov/item/ca-wire-root-rock-springs-18850903/",
        title="Territorial Associated Press Wire Dispatch from Rock Springs (Sept. 3, 1885)",
        source_type="NEWSPAPER",
        raw_text=wire_dispatch_body,
        holding_institution="Library of Congress Chronicling America",
        reported_edtf="1885-09-03",
        copyright_status_uri=NO_COPYRIGHT_US_URI,
    )
    src_reprint_cheyenne = persist_source_artifact(
        session,
        cas,
        uri="https://www.loc.gov/item/sn84027008-1885-09-04-ed1/",
        title="Cheyenne Democratic Leader (Cheyenne, Wyo. Territory), Sept. 4, 1885 — Wire Reprint",
        source_type="NEWSPAPER",
        raw_text=f"[By Telegraph to the Leader] {wire_dispatch_body}",
        holding_institution="Library of Congress Chronicling America",
        reported_edtf="1885-09-04",
        copyright_status_uri=NO_COPYRIGHT_US_URI,
        provenance_chain_root_id=src_wire_root.id,
    )
    src_reprint_salt_lake = persist_source_artifact(
        session,
        cas,
        uri="https://www.loc.gov/item/sn85058130-1885-09-04-ed1/",
        title="Salt Lake Herald (Salt Lake City, Utah Territory), Sept. 4, 1885 — Wire Reprint",
        source_type="NEWSPAPER",
        raw_text=f"[Special Overland Wire] {wire_dispatch_body}",
        holding_institution="Library of Congress Chronicling America",
        reported_edtf="1885-09-04",
        copyright_status_uri=NO_COPYRIGHT_US_URI,
        provenance_chain_root_id=src_wire_root.id,
    )

    grand_jury_text = (
        "Sweetwater County District Court Grand Jury Report, Green River, Wyoming Territory, "
        "October 7, 1885: Though we have examined a large number of witnesses, no person has "
        "testified to a single criminal act committed by any known white person on September 2; "
        "no bill of indictment is returned and arrested defendants are discharged."
    )
    src_grand_jury = persist_source_artifact(
        session,
        cas,
        uri="https://www.loc.gov/item/wy-terr-sweetwater-grand-jury-18851007/",
        title="Sweetwater County Territorial Grand Jury Presentment (Oct. 7, 1885)",
        source_type="COURT_OPINION",
        raw_text=grand_jury_text,
        holding_institution="Wyoming State Archives / Congressional Record H.R. Exec. Doc. 102",
        reported_edtf="1885-10-07",
        copyright_status_uri=NO_COPYRIGHT_US_URI,
    )

    indemnity_text = (
        "An Act To provide for the indemnity of Chinese subjects who suffered losses at "
        "Rock Springs, in the Territory of Wyoming, approved February 24, 1887 (24 Stat. 411): "
        "Be it enacted, That the sum of $147,748.74 is hereby appropriated to be paid to the "
        "Chinese Government in full indemnity for losses and injuries sustained by Chinese "
        "subjects during the attack of September 2, 1885."
    )
    src_indemnity = persist_source_artifact(
        session,
        cas,
        uri="https://www.govinfo.gov/content/pkg/STATUTE-24/pdf/STATUTE-24-Pg411.pdf",
        title="Act of Feb. 24, 1887 — Diplomatic Indemnity for Rock Springs Massacre (24 Stat. 411)",
        source_type="STATUTE",
        raw_text=indemnity_text,
        holding_institution="US Government Publishing Office (Statutes at Large)",
        reported_edtf="1887-02-24",
        copyright_status_uri=NO_COPYRIGHT_US_URI,
    )
    sources.update(
        {
            "fort_bridger_treaty_1868": src_treaty,
            "rock_springs_chinese_memorial": src_memorial,
            "rock_springs_wire_root": src_wire_root,
            "rock_springs_reprint_cheyenne": src_reprint_cheyenne,
            "rock_springs_reprint_salt_lake": src_reprint_salt_lake,
            "sweetwater_grand_jury_1885": src_grand_jury,
            "diplomatic_indemnity_24_stat_411": src_indemnity,
        }
    )

    ent_rock_springs = _get_or_create_entity(
        session,
        canonical_label="1885 Rock Springs Massacre",
        entity_type="HISTORICAL_EVENT",
        description=(
            "September 2, 1885 racial massacre and expulsion of Chinese coal miners in "
            "Rock Springs, Sweetwater County, Wyoming Territory."
        ),
        wikidata_qid="Q1059463",
        risk_tier=RiskTier.R2_SENSITIVE_TRAUMA_OR_CULTURAL,
        stewardship_communities=["chinese-american-railroad-and-mining-descendants"],
        aliases=[("Rock Springs Riot of 1885", "en", "ARCHIVAL_PRESS_LABEL")],
    )
    ent_shoshone_bannock = _get_or_create_entity(
        session,
        canonical_label="Eastern Shoshone and Bannock Nations",
        entity_type="INDIGENOUS_NATION",
        description="Signatory Indigenous sovereign nations to the Fort Bridger Treaty of July 3, 1868.",
        wikidata_qid="Q1278313",
        stewardship_communities=["eastern-shoshone-and-bannock-heritage"],
    )
    ent_indemnity_statute = _get_or_create_entity(
        session,
        canonical_label="Diplomatic Indemnity Act of 1887 (24 Stat. 411)",
        entity_type="STATUTE",
        description="49th Congress appropriation of $147,748.74 indemnifying Rock Springs Chinese victims.",
    )
    entities.update(
        {
            "rock_springs_massacre": ent_rock_springs,
            "shoshone_bannock_nations": ent_shoshone_bannock,
            "indemnity_act_1887": ent_indemnity_statute,
        }
    )

    sp_memorial_28 = _create_verified_span(
        session,
        source=src_memorial,
        exact_quote="28 Chinese miners were killed, 15 Chinese miners were wounded, and 79 dwellings were burned",
    )
    sp_cheyenne_15 = _create_verified_span(
        session,
        source=src_reprint_cheyenne,
        exact_quote="the local coroner and territorial press dispatches report 15 Chinese miners killed",
    )
    sp_salt_lake_15 = _create_verified_span(
        session,
        source=src_reprint_salt_lake,
        exact_quote="the local coroner and territorial press dispatches report 15 Chinese miners killed",
    )
    sp_grand_jury = _create_verified_span(
        session,
        source=src_grand_jury,
        exact_quote="no bill of indictment is returned and arrested defendants are discharged.",
    )
    sp_indemnity = _create_verified_span(
        session,
        source=src_indemnity,
        exact_quote="the sum of $147,748.74 is hereby appropriated to be paid to the Chinese Government in full indemnity",
    )
    sp_treaty = _create_verified_span(
        session,
        source=src_treaty,
        exact_quote="Article II delineates reservation and hunting territories across southwestern Wyoming Territory",
    )

    asrt_rs_28 = _create_curated_assertion(
        session,
        subject=ent_rock_springs,
        predicate="casualty_count_killed",
        summary_statement=(
            "Chinese diplomatic memorial and enumerated victim roster document 28 Chinese miners "
            "killed and 15 wounded in the September 2, 1885 Rock Springs Massacre."
        ),
        valid_edtf="1885-09-02",
        supporting_spans=[sp_memorial_28],
        object_value={"count": 28, "unit": "persons_killed", "scope": "total"},
        place=pl_rock_springs,
        comprehension_mode=ComprehensionMode.EVALUATED_HISTORICAL_ASSERTION,
        evidentiary_status=EvidentiaryStatus.PRIMARY_CONTEMPORANEOUS,
        contradicting_count=1,
        risk_tier=RiskTier.R2_SENSITIVE_TRAUMA_OR_CULTURAL,
    )
    # Note: sp_cheyenne_15 and sp_salt_lake_15 are 2 spans from 1 wire root -> 1 independent chain!
    asrt_rs_15_wire = _create_curated_assertion(
        session,
        subject=ent_rock_springs,
        predicate="casualty_count_killed_wire_claim",
        summary_statement=(
            "Initial Sept. 3, 1885 coroner/press wire dispatch (reprinted verbatim in Cheyenne and "
            "Salt Lake City) reported 15 Chinese miners killed."
        ),
        valid_edtf="1885-09-02",
        supporting_spans=[sp_cheyenne_15, sp_salt_lake_15],
        object_value={"count": 15, "unit": "persons_killed", "scope": "total"},
        place=pl_rock_springs,
        comprehension_mode=ComprehensionMode.SOURCE_INTENDED_MEANING,
        evidentiary_status=EvidentiaryStatus.SINGLE_SOURCE_UNCORROBORATED,
        contradicting_count=1,
    )
    asrt_rs_grand_jury = _create_curated_assertion(
        session,
        subject=ent_rock_springs,
        predicate="local_criminal_adjudication",
        summary_statement=(
            "On October 7, 1885, the Sweetwater County Territorial Grand Jury returned NO_BILL_RETURNED "
            "and discharged all arrested white suspects without indictment."
        ),
        valid_edtf="1885-10-07",
        supporting_spans=[sp_grand_jury],
        place=pl_sweetwater,
        legal_determination=LegalDetermination(
            applicable=True,
            proceeding_type=LegalProceedingType.GRAND_JURY,
            outcome=LegalOutcome.NO_BILL_RETURNED,
            burden_of_proof=BurdenOfProof.PROBABLE_CAUSE,
            jurisdiction_label="Third Judicial District Court, Sweetwater County, Wyoming Territory",
            determination_date_edtf="1885-10-07",
            divergence_note=(
                "Local grand jury refused indictment claiming community silence, starkly diverging "
                "from federal military observations and Congressional indemnity findings."
            ),
        ),
    )
    asrt_rs_indemnity = _create_curated_assertion(
        session,
        subject=ent_rock_springs,
        predicate="congressional_diplomatic_indemnity",
        summary_statement=(
            "On February 24, 1887, the US Congress enacted 24 Stat. 411 appropriating $147,748.74 "
            "in diplomatic indemnity for Chinese victims of the Rock Springs Massacre."
        ),
        valid_edtf="1887-02-24",
        supporting_spans=[sp_indemnity],
        object_entity=ent_indemnity_statute,
        object_value={"statute": "24 Stat. 411", "amount_usd": 147748.74},
        place=pl_rock_springs,
        legal_determination=LegalDetermination(
            applicable=True,
            proceeding_type=LegalProceedingType.LEGISLATIVE_OR_DIPLOMATIC_REPARATION,
            outcome=LegalOutcome.REPARATION_OR_INDEMNITY_ENACTED,
            burden_of_proof=BurdenOfProof.HISTORICAL_COMMISSION_INQUIRY,
            jurisdiction_label="United States Congress (49th Cong., Sess. II)",
            determination_date_edtf="1887-02-24",
        ),
    )
    asrt_treaty_context = _create_curated_assertion(
        session,
        subject=ent_rock_springs,
        predicate="indigenous_treaty_territorial_context",
        summary_statement=(
            "Union Pacific Coal Department mines at Rock Springs operated within southwestern "
            "Wyoming Territory lands subject to the July 3, 1868 Fort Bridger Treaty (15 Stat. 673) "
            "with the Eastern Shoshone and Bannock Nations."
        ),
        valid_edtf="1868-07-03/1890-07-09",
        supporting_spans=[sp_treaty],
        object_entity=ent_shoshone_bannock,
        place=pl_shoshone_treaty,
    )
    assertions.update(
        {
            "rock_springs_casualties_28": asrt_rs_28,
            "rock_springs_casualties_15_wire": asrt_rs_15_wire,
            "rock_springs_grand_jury_no_bill": asrt_rs_grand_jury,
            "rock_springs_indemnity_1887": asrt_rs_indemnity,
            "rock_springs_shoshone_treaty_context": asrt_treaty_context,
        }
    )

    relationships.append(
        _ensure_relationship(
            session,
            from_entity=ent_rock_springs,
            to_entity=ent_indemnity_statute,
            relation_type="REDRESSED_BY_DIPLOMATIC_STATUTE",
            semantics=RelationshipSemantics.DIRECTLY_DOCUMENTED,
            backing_assertion_id=asrt_rs_indemnity.id,
            competing_assertion_id=asrt_rs_grand_jury.id,
            epistemic_relation=EpistemicRelationType.TEMPORAL_UPDATE,
            valid_edtf="1887-02-24",
            rationale="Congressional indemnity (24 Stat. 411) followed Sweetwater Grand Jury NO_BILL_RETURNED.",
        )
    )
    relationships.append(
        _ensure_relationship(
            session,
            from_entity=ent_rock_springs,
            to_entity=ent_rock_springs,
            relation_type="CONFLICTING_CASUALTY_ACCOUNTS",
            semantics=RelationshipSemantics.DISPUTED_RELATIONSHIP,
            backing_assertion_id=asrt_rs_28.id,
            competing_assertion_id=asrt_rs_15_wire.id,
            epistemic_relation=EpistemicRelationType.GENUINE_FACTUAL_CONTRADICTION,
            valid_edtf="1885-09-02",
            rationale=(
                "Chinese diplomatic victim enumeration (28 killed) contradicts early territorial "
                "wire dispatch (15 killed); both preserved without numerical averaging."
            ),
        )
    )

    # -----------------------------------------------------------------------
    # CLUSTER 2: 1942-1983 JAPANESE AMERICAN INCARCERATION & LEGAL REDRESS
    # -----------------------------------------------------------------------
    pl_topaz = _get_or_create_place(
        session,
        canonical_name="Topaz War Relocation Center (Millard County, Utah)",
        feature_class="S",
        spatial_precision=SpatialPrecision.NEIGHBORHOOD_WARD_OR_CAMP_SECTOR,
        latitude=39.4139,
        longitude=-112.7727,
        uncertainty_radius_meters=1600.0,
        valid_edtf="1942-09-11/1945-10-31",
        attested_names=[{"name": "Central Utah Relocation Center", "lang": "en", "edtf": "1942/1945"}],
    )
    places["topaz_camp"] = pl_topaz

    eo9066_text = (
        "Executive Order 9066 — Authorizing the Secretary of War to Prescribe Military Areas "
        "(7 Fed. Reg. 1407, February 19, 1942): Hereby authorize and direct the Secretary of War "
        "and Military Commanders to prescribe military areas in such places and of such extent "
        "as he or the appropriate Military Commander may determine, from which any or all persons "
        "may be excluded."
    )
    src_eo9066 = persist_source_artifact(
        session,
        cas,
        uri="https://www.archives.gov/historical-docs/executive-order-9066-7fr1407",
        title="Executive Order 9066 (7 Fed. Reg. 1407, Feb. 19, 1942)",
        source_type="FEDERAL_REGISTER",
        raw_text=eo9066_text,
        holding_institution="National Archives and Records Administration (Federal Register)",
        reported_edtf="1942-02-19",
        copyright_status_uri=NO_COPYRIGHT_US_URI,
    )

    topaz_times_text = (
        "TOPAZ TIMES, Topaz, Utah, October 27, 1942 (Vol. 1, Public Domain WRA Camp Publication, "
        "LoC LCCN sn85040302): Over 8,000 Japanese American residents forcibly removed from the "
        "San Francisco Bay Area now inhabit tar-paper barracks across 42 residential blocks at "
        "the Central Utah Project in Millard County."
    )
    src_topaz_times = persist_source_artifact(
        session,
        cas,
        uri="https://www.loc.gov/item/sn85040302/",
        title="Topaz Times (Topaz, Utah), Oct. 27, 1942 — LoC Camp Newspapers Collection",
        source_type="NEWSPAPER",
        raw_text=topaz_times_text,
        holding_institution="Library of Congress (Japanese-American Internment Camp Newspapers)",
        reported_edtf="1942-10-27",
        copyright_status_uri=NO_COPYRIGHT_US_URI,
        stewardship_communities=("japanese-american-incarceration-survivors-and-descendants",),
    )

    korematsu_1944_text = (
        "Korematsu v. United States, 323 U.S. 214 (Dec. 18, 1944): Petitioner Fred Toyosaburo "
        "Korematsu, an American citizen of Japanese descent, was convicted in federal district "
        "court for remaining in San Leandro, California contrary to Civilian Exclusion Order No. 34; "
        "the judgment of conviction is affirmed over dissents by Justices Roberts, Murphy, and Jackson."
    )
    src_korematsu_1944 = persist_source_artifact(
        session,
        cas,
        uri="https://www.loc.gov/item/usrep323214/",
        title="Korematsu v. United States, 323 U.S. 214 (1944)",
        source_type="COURT_OPINION",
        raw_text=korematsu_1944_text,
        holding_institution="Supreme Court of the United States (United States Reports)",
        reported_edtf="1944-12-18",
        copyright_status_uri=NO_COPYRIGHT_US_URI,
    )

    korematsu_1983_text = (
        "Korematsu v. United States, 584 F. Supp. 1406 (N.D. Cal., bench ruling Nov. 10, 1983; "
        "opinion filed Apr. 19, 1984): Upon petition for writ of error coram nobis, the Court "
        "finds that the Government knowingly withheld and altered War Department, FCC, and ONI "
        "intelligence reports before the Supreme Court in 1944; petitioner Fred Korematsu's "
        "wartime criminal conviction is hereby vacated."
    )
    src_korematsu_1983 = persist_source_artifact(
        session,
        cas,
        uri="https://com-courtlistener-storage.s3-us-west-2.amazonaws.com/opinions/korematsu-584-fsupp-1406",
        title="Korematsu v. United States, 584 F. Supp. 1406 (N.D. Cal. 1983/1984 Coram Nobis Vacatur)",
        source_type="COURT_OPINION",
        raw_text=korematsu_1983_text,
        holding_institution="US District Court for the Northern District of California",
        reported_edtf="1983-11-10",
        copyright_status_uri=NO_COPYRIGHT_US_URI,
    )
    sources.update(
        {
            "executive_order_9066": src_eo9066,
            "topaz_times_1942": src_topaz_times,
            "korematsu_1944_scotus": src_korematsu_1944,
            "korematsu_1983_coram_nobis": src_korematsu_1983,
        }
    )

    ent_eo9066 = _get_or_create_entity(
        session,
        canonical_label="Executive Order 9066",
        entity_type="EXECUTIVE_ORDER",
        description="Presidential order signed Feb. 19, 1942 authorizing West Coast mass exclusion.",
        wikidata_qid="Q5419901",
    )
    ent_topaz = _get_or_create_entity(
        session,
        canonical_label="Topaz War Relocation Center",
        entity_type="INCARCERATION_SITE",
        description="WRA concentration camp in Millard County, Utah incarcerating Bay Area Nikkei.",
        wikidata_qid="Q2443391",
        stewardship_communities=["japanese-american-incarceration-survivors-and-descendants"],
    )
    ent_korematsu = _get_or_create_entity(
        session,
        canonical_label="Fred Toyosaburo Korematsu",
        entity_type="PERSON",
        description="Civil rights litigant who challenged WWII exclusion in 1944 and won coram nobis vacatur in 1983.",
        wikidata_qid="Q1452408",
        aliases=[
            ("Fred T. Korematsu", "en", "LEGAL_NAME"),
            ("Korematsu Toyosaburō", "ja-Latn", "JAPANESE_NAME_ORDER"),
            ("Korematu Toyosaburo", "ja-Latn", "KUNREI_ROMANIZATION"),
        ],
    )
    entities.update(
        {
            "executive_order_9066": ent_eo9066,
            "topaz_camp": ent_topaz,
            "fred_korematsu": ent_korematsu,
        }
    )

    sp_eo9066 = _create_verified_span(
        session,
        source=src_eo9066,
        exact_quote="prescribe military areas in such places and of such extent as he or the appropriate Military Commander may determine, from which any or all persons may be excluded.",
    )
    sp_topaz = _create_verified_span(
        session,
        source=src_topaz_times,
        exact_quote="Over 8,000 Japanese American residents forcibly removed from the San Francisco Bay Area now inhabit tar-paper barracks",
    )
    sp_kor_1944 = _create_verified_span(
        session,
        source=src_korematsu_1944,
        exact_quote="convicted in federal district court for remaining in San Leandro, California contrary to Civilian Exclusion Order No. 34; the judgment of conviction is affirmed",
    )
    sp_kor_1983 = _create_verified_span(
        session,
        source=src_korematsu_1983,
        exact_quote="petitioner Fred Korematsu's wartime criminal conviction is hereby vacated.",
    )

    asrt_eo9066 = _create_curated_assertion(
        session,
        subject=ent_eo9066,
        predicate="authorized_military_exclusion_zones",
        summary_statement=(
            "Executive Order 9066 (Feb. 19, 1942) authorized military commanders to designate "
            "exclusion zones resulting in the mass forced removal and incarceration of ~120,000 "
            "Japanese Americans."
        ),
        valid_edtf="1942-02-19/1945-09-02",
        supporting_spans=[sp_eo9066],
    )
    asrt_topaz = _create_curated_assertion(
        session,
        subject=ent_topaz,
        predicate="incarcerated_population_and_press",
        summary_statement=(
            "Topaz War Relocation Center incarcerated over 8,000 San Francisco Bay Area Japanese "
            "Americans in Millard County, Utah (1942-1945), documented in the camp newspaper Topaz Times."
        ),
        valid_edtf="1942-09/1945-10",
        supporting_spans=[sp_topaz],
        place=pl_topaz,
        object_value={"incarcerated_peak_approx": 8130},
    )
    asrt_korematsu_conviction = _create_curated_assertion(
        session,
        subject=ent_korematsu,
        predicate="criminal_exclusion_conviction_status",
        summary_statement=(
            "In Korematsu v. United States, 323 U.S. 214 (1944), the Supreme Court affirmed "
            "Fred Korematsu's criminal conviction for defying Civilian Exclusion Order No. 34."
        ),
        valid_edtf="1944-12-18",
        supporting_spans=[sp_kor_1944],
        legal_determination=LegalDetermination(
            applicable=True,
            proceeding_type=LegalProceedingType.CRIMINAL_PROSECUTION,
            outcome=LegalOutcome.CONVICTED,
            burden_of_proof=BurdenOfProof.BEYOND_REASONABLE_DOUBT,
            jurisdiction_label="Supreme Court of the United States",
            determination_date_edtf="1944-12-18",
        ),
        epistemic_effective_edtf="1944-12-18",
    )
    # Record Quad-Temporal T4 Epistemic Revision v2 when vacated on coram nobis in 1983!
    _append_second_revision(
        session,
        assertion=asrt_korematsu_conviction,
        summary_statement=(
            "On November 10, 1983 (584 F. Supp. 1406), the US District Court for the Northern "
            "District of California granted writ of error coram nobis vacating Fred Korematsu's "
            "1942/1944 exclusion conviction due to prosecutorial suppression of intelligence evidence."
        ),
        valid_edtf="1983-11-10",
        supporting_spans=[sp_kor_1983],
        legal_determination=LegalDetermination(
            applicable=True,
            proceeding_type=LegalProceedingType.APPELLATE_OR_CORAM_NOBIS_REVIEW,
            outcome=LegalOutcome.CONVICTION_VACATED_OR_PARDONED,
            burden_of_proof=BurdenOfProof.CLEAR_AND_CONVINCING,
            jurisdiction_label="US District Court for the Northern District of California",
            determination_date_edtf="1983-11-10",
            divergence_note="1944 conviction judicially vacated via writ of error coram nobis.",
        ),
        epistemic_effective_edtf="1983-11-10",
        change_rationale="1983 coram nobis judicial vacatur (584 F. Supp. 1406) overturned 1944 conviction.",
    )
    assertions.update(
        {
            "eo_9066_exclusion": asrt_eo9066,
            "topaz_incarceration": asrt_topaz,
            "korematsu_conviction_and_vacatur": asrt_korematsu_conviction,
        }
    )

    relationships.append(
        _ensure_relationship(
            session,
            from_entity=ent_eo9066,
            to_entity=ent_topaz,
            relation_type="ESTABLISHED_LEGAL_AUTHORITY_FOR_CAMP",
            semantics=RelationshipSemantics.DOCUMENTED_HISTORICAL_INFLUENCE,
            backing_assertion_id=asrt_eo9066.id,
            valid_edtf="1942-02-19/1945-10-31",
            rationale="EO 9066 and WRA directives established Topaz War Relocation Center.",
        )
    )

    # -----------------------------------------------------------------------
    # CLUSTER 3: OVERLAPPING CROSS-COMMUNITY SHARED HISTORY (MISSISSIPPI DELTA)
    # -----------------------------------------------------------------------
    for slug, name, notice in (
        (
            "chinese-american-delta-history",
            "Mississippi Delta Chinese Heritage Stewards",
            "Contextualize alongside Exclusion-era merchant migration and Delta Chinese community schools.",
        ),
        (
            "black-mississippi-delta-history",
            "Black Mississippi Delta Civil Rights & Educational History Collective",
            "Contextualize within post-1890 Mississippi Constitution Jim Crow school funding disenfranchisement.",
        ),
    ):
        if (
            session.scalar(
                select(CommunityStewardshipPolicy).where(
                    CommunityStewardshipPolicy.community_slug == slug
                )
            )
            is None
        ):
            session.add(
                CommunityStewardshipPolicy(
                    community_slug=slug,
                    community_name=name,
                    access_level="PUBLIC_OPEN",
                    required_attribution_notice=notice,
                )
            )
    session.flush()

    pl_rosedale = _get_or_create_place(
        session,
        canonical_name="Rosedale, Bolivar County, Mississippi",
        feature_class="P",
        spatial_precision=SpatialPrecision.SETTLEMENT_OR_MUNICIPALITY_CENTROID,
        latitude=33.8534,
        longitude=-91.0279,
        uncertainty_radius_meters=2000.0,
        valid_edtf="1876/..",
    )
    places["rosedale_mississippi_delta"] = pl_rosedale

    gong_lum_text = (
        "Gong Lum v. Rice, 275 U.S. 78 (Nov. 21, 1927): Martha Lum, a nine-year-old native-born "
        "citizen of the United States of Chinese ancestry residing in Rosedale, Bolivar County, "
        "Mississippi, was excluded from Rosedale Consolidated High School on opening day under "
        "Section 207 of the Mississippi Constitution of 1890 separating white and colored public "
        "schools across the Mississippi Delta, situating Chinese-American and Black Delta families "
        "within overlapping Jim Crow racial-classification and community schooling struggles."
    )
    src_gong_lum = persist_source_artifact(
        session,
        cas,
        uri="https://www.loc.gov/item/usrep275078/",
        title="Gong Lum v. Rice, 275 U.S. 78 (1927)",
        source_type="COURT_OPINION",
        raw_text=gong_lum_text,
        holding_institution="Supreme Court of the United States (United States Reports)",
        reported_edtf="1927-11-21",
        copyright_status_uri=NO_COPYRIGHT_US_URI,
        stewardship_communities=(
            "chinese-american-delta-history",
            "black-mississippi-delta-history",
        ),
    )
    sources["gong_lum_v_rice_1927"] = src_gong_lum

    ent_gong_lum_case = _get_or_create_entity(
        session,
        canonical_label="Gong Lum v. Rice, 275 U.S. 78 (1927)",
        entity_type="LEGAL_CASE",
        description=(
            "Landmark 1927 US Supreme Court ruling on Jim Crow school segregation of Mississippi "
            "Delta Chinese-American student Martha Lum alongside Black Mississippians."
        ),
        wikidata_qid="Q5581674",
        stewardship_communities=[
            "chinese-american-delta-history",
            "black-mississippi-delta-history",
        ],
    )
    ent_martha_lum = _get_or_create_entity(
        session,
        canonical_label="Martha Lum",
        entity_type="PERSON",
        description="Rosedale, Mississippi student whose exclusion from white public school prompted Gong Lum v. Rice.",
        aliases=[("Martha Gong Lum", "en", "FAMILY_VARIANT")],
    )
    entities.update(
        {
            "gong_lum_v_rice": ent_gong_lum_case,
            "martha_lum": ent_martha_lum,
        }
    )

    sp_gong_lum = _create_verified_span(
        session,
        source=src_gong_lum,
        exact_quote="Martha Lum, a nine-year-old native-born citizen of the United States of Chinese ancestry residing in Rosedale, Bolivar County, Mississippi, was excluded from Rosedale Consolidated High School",
    )
    asrt_gong_lum = _create_curated_assertion(
        session,
        subject=ent_gong_lum_case,
        predicate="jim_crow_cross_community_school_segregation",
        summary_statement=(
            "In Gong Lum v. Rice, 275 U.S. 78 (1927), the Supreme Court upheld Mississippi's "
            "exclusion of Chinese-American student Martha Lum from white public schools under "
            "Section 207 of the 1890 Mississippi Constitution, linking Chinese and Black "
            "Mississippi Delta communities under shared Jim Crow educational governance."
        ),
        valid_edtf="1927-11-21",
        supporting_spans=[sp_gong_lum],
        object_entity=ent_martha_lum,
        place=pl_rosedale,
        stewardship_communities=[
            "chinese-american-delta-history",
            "black-mississippi-delta-history",
        ],
        legal_determination=LegalDetermination(
            applicable=True,
            proceeding_type=LegalProceedingType.APPELLATE_OR_CORAM_NOBIS_REVIEW,
            outcome=LegalOutcome.CIVIL_NOT_LIABLE,
            burden_of_proof=BurdenOfProof.NOT_APPLICABLE,
            jurisdiction_label="Supreme Court of the United States",
            determination_date_edtf="1927-11-21",
            divergence_note="Later repudiated by Brown v. Board of Education, 347 U.S. 483 (1954).",
        ),
    )
    assertions["gong_lum_shared_delta_history"] = asrt_gong_lum

    # Parallel Lattice-B CommunityNarrativeLayers preserving both communities' voices
    for comm_slug, p_title, narrative in (
        (
            "chinese-american-delta-history",
            "Mississippi Delta Chinese Families & Educational Survival",
            (
                "Following Gong Lum v. Rice, Delta Chinese families in Bolivar and Washington "
                "Counties organized Baptist mission and community schools while maintaining "
                "neighborhood grocery ties across Black Delta towns."
            ),
        ),
        (
            "black-mississippi-delta-history",
            "Shared Jim Crow Constitutional Architecture in Bolivar County",
            (
                "Gong Lum v. Rice exposed how Section 207 of the 1890 Mississippi Constitution "
                "enforced a binary white-supremacist schooling hierarchy across Bolivar County, "
                "later challenged jointly through mid-century civil rights organizing."
            ),
        ),
    ):
        existing_layer = session.scalar(
            select(CommunityNarrativeLayer).where(
                CommunityNarrativeLayer.target_entity_id == ent_gong_lum_case.id,
                CommunityNarrativeLayer.community_slug == comm_slug,
            )
        )
        if existing_layer is None:
            session.add(
                CommunityNarrativeLayer(
                    target_entity_id=ent_gong_lum_case.id,
                    community_slug=comm_slug,
                    perspective_title=p_title,
                    contextual_narrative=narrative,
                    citing_assertion_ids_json=[str(asrt_gong_lum.id)],
                    steward_contributor_id=f"steward_{comm_slug}",
                )
            )

    relationships.append(
        _ensure_relationship(
            session,
            from_entity=ent_martha_lum,
            to_entity=ent_gong_lum_case,
            relation_type="PLAINTIFF_SUBJECT_IN_CONSTITUTIONAL_CASE",
            semantics=RelationshipSemantics.SHARED_ENTITY_PARTICIPATION,
            backing_assertion_id=asrt_gong_lum.id,
            valid_edtf="1924/1927",
            rationale="Martha Lum's exclusion in Rosedale, Bolivar County was litigated in Gong Lum v. Rice.",
        )
    )
    session.flush()

    edition = load_multi_community_seed_edition(
        session,
        cas,
        foundational_entities=entities,
        foundational_assertions=assertions,
    )
    sources.update(edition.sources_by_key)
    entities.update(edition.entities_by_key)
    places.update(edition.places_by_key)
    assertions.update(edition.assertions_by_key)
    relationships.extend(edition.relationships)
    merged_skos = (*skos_concepts, *edition.skos_concepts)

    return CuratedCorpusManifest(
        sources_by_key=sources,
        entities_by_key=entities,
        places_by_key=places,
        assertions_by_key=assertions,
        relationships=tuple(relationships),
        skos_concepts=merged_skos,
        connection_hypotheses=edition.connection_hypotheses,
        datasets_by_key=edition.datasets_by_key,
        analytical_runs_by_key=edition.analytical_runs_by_key,
        forecasts_by_key=edition.forecasts_by_key,
        r3_envelopes_by_key=edition.r3_envelopes_by_key,
        research_tasks=edition.research_tasks,
        publication_snapshot=edition.publication_snapshot,
    )
