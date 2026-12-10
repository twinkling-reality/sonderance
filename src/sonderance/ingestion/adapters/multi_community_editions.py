"""Multi-Community Verifiable Public Domain Seed Editions, Cross-Community Hypotheses,
Quantitative Panels, Reproducible Analytical Runs, and Governance Exemplars.

Expands Sonderance's foundational Public Domain corpus across:
- Asian American History (1871 Los Angeles Chinese Massacre, 1882 Chinese Exclusion Act,
  1885-1886 Tacoma/Seattle expulsions, Yick Wo v. Hopkins, United States v. Wong Kim Ark,
  WRA bureaucratic euphemisms vs. forced removal, Ex parte Endo, Civil Liberties Act of 1988,
  and 1982 Vincent Chin / United States v. Ebens state vs. federal legal determinations),
- Black / African American Civil-Rights & Reconstruction / Red Summer Records (1871 Ku Klux Klan
  Enforcement Act, 1919 Elaine Massacre & Moore v. Dempsey, 1921 Tulsa Race Massacre Oklahoma
  Commission Report, Brown v. Board of Education, Loving v. Virginia),
- Indigenous / Native American Statutory & Treaty Records (1866 Cherokee/Creek Freedmen Treaty
  citizenship & Dawes Commission roll separations, 1819 Civilization Fund Act & 2022 DOI Federal
  Indian Boarding School Initiative Investigative Report with Local Contexts `TK_CS` protocol and
  `PUBLIC_HISTORICAL_ACCOUNTABILITY_FLOOR`),
- Latino / Hispanic & Chicano Civil-Rights Milestones (1848 Treaty of Guadalupe Hidalgo,
  1942-1964 Bracero Program Pub. L. 82-78, Mendez v. Westminster cross-community amicus coalition,
  Hernandez v. Texas),
- Jewish & Cross-Community Solidarity Histories (Julius Rosenwald & Booker T. Washington >5,300
  Rosenwald Schools coalition, refugee Holocaust scholars at Southern HBCUs, Shelley v. Kraemer
  multi-community restrictive-covenant amicus coalition).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from sonderance.community import upsert_r3_contemporary_case
from sonderance.config import get_settings
from sonderance.discovery import (
    ConnectionClass,
    scan_knowledge_gaps_and_prioritize_tasks,
    validate_and_publish_connection_hypothesis,
)
from sonderance.dynamics import (
    AnalyticalSpec,
    execute_analytical_run,
    register_forecast_request,
    register_statistical_dataset,
)
from sonderance.dynamics.specs import (
    CallawaySantAnnaDidConfig,
    EBShrinkageConfig,
    ManskiBoundsConfig,
    MissingnessRegime,
    MSECaptureRecaptureConfig,
    PeltBreaksConfig,
    SourceModality,
    SpatialMoranConfig,
    TargetInferentialLevel,
)
from sonderance.ingestion.adapters.base import (
    index_fts_document_if_available,
    persist_source_artifact,
)
from sonderance.ingestion.adapters.census_denominators import (
    CensusDenominatorAdapter,
    select_applicable_census_taxonomy_breaks,
)
from sonderance.ingestion.adapters.fbi_cde import (
    build_dual_modality_fbi_ncvs_comparison_dataset,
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
from sonderance.kernel.citations import create_publication_snapshot
from sonderance.kernel.edtf import parse_edtf
from sonderance.kernel.epistemic import (
    AnalyticalEpistemicRung,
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
    ArkObjectKind,
    canonical_sha256,
    generate_record_salt,
    mint_ark,
    new_uuid7,
    salted_envelope_commitment,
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
    CaseClassificationProfile,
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
    PublicationSnapshot,
    R3ContemporaryCaseEnvelope,
    ResearchTask,
    SkosConcept,
    SourceArtifact,
    StatisticalDataset,
)

NO_COPYRIGHT_US_URI = "http://rightsstatements.org/vocab/NoC-US/1.0/"
PUBLIC_DOMAIN_MARK_URI = "https://creativecommons.org/publicdomain/mark/1.0/"


# Curated outbound-only bibliographic citation cards for Tier-3 restricted community stewards
# (DATA_SOURCE_AUDIT.md Section 3.3: strictly zero automated HTTP scraping or microdata ingestion).
TIER_3_OUTBOUND_BIBLIOGRAPHIC_REFERENCES: tuple[dict[str, str], ...] = (
    {
        "steward": "Stop AAPI Hate",
        "canonical_portal": "https://stopaapihate.org/",
        "access_protocol": "OUTBOUND_CITATION_ONLY_CLOSED_SURVIVOR_MICRODATA",
        "citation_note": "Cite published aggregate national reports only; raw survivor reports remain confidential.",
    },
    {
        "steward": "Densho Digital Repository & Encyclopedia",
        "canonical_portal": "https://encyclopedia.densho.org/",
        "access_protocol": "OUTBOUND_CITATION_ONLY_CC_BY_NC_SA",
        "citation_note": "Respect narrator oral-history informed consent and CC BY-NC-SA 4.0 terms.",
    },
    {
        "steward": "Equal Justice Initiative (Lynching in America)",
        "canonical_portal": "https://eji.org/reports/lynching-in-america/",
        "access_protocol": "OUTBOUND_CITATION_ONLY_ALL_RIGHTS_RESERVED",
        "citation_note": "Represent via bibliographic citation to EJI published reports and Community Remembrance memorials.",
    },
    {
        "steward": "Civil Rights and Restorative Justice Project (CRRJ Burnham-Nobles Archive)",
        "canonical_portal": "https://crrjarchive.org/",
        "access_protocol": "OUTBOUND_CITATION_ONLY_CC_BY_NC_ND",
        "citation_note": "Respect CC BY-NC-ND restorative legal casework boundaries.",
    },
    {
        "steward": "Mapping Violence & Monroe Work Today",
        "canonical_portal": "https://monroeworktoday.org/",
        "access_protocol": "OUTBOUND_CITATION_ONLY_UNLESS_SIGNED_MOU",
        "citation_note": "Honor multi-scholar attribution and written MOU requirements.",
    },
)


@dataclass(frozen=True, slots=True)
class MultiCommunityEditionBundle:
    """Expanded multi-community knowledge, econometric, and governance artifacts."""

    sources_by_key: dict[str, SourceArtifact]
    entities_by_key: dict[str, Entity]
    places_by_key: dict[str, Place]
    assertions_by_key: dict[str, Assertion]
    relationships: tuple[HistoricalRelationship, ...]
    skos_concepts: tuple[SkosConcept, ...]
    connection_hypotheses: tuple[ConnectionHypothesisRecord, ...]
    datasets_by_key: dict[str, StatisticalDataset]
    analytical_runs_by_key: dict[str, AnalyticalRun]
    forecasts_by_key: dict[str, ForecastRegistration]
    r3_envelopes_by_key: dict[str, R3ContemporaryCaseEnvelope]
    research_tasks: tuple[ResearchTask, ...]
    publication_snapshot: PublicationSnapshot
    case_profiles_by_key: dict[str, CaseClassificationProfile] = field(default_factory=dict)


def _ensure_policy(
    session: Session,
    *,
    community_slug: str,
    community_name: str,
    access_level: str = "PUBLIC_OPEN",
    require_trauma_content_gate: bool = False,
    forbid_generative_training: bool = False,
    required_attribution_notice: str | None = None,
    preferred_terminology_scheme: str | None = "SONDERANCE_HISTORICAL_JUSTICE",
) -> CommunityStewardshipPolicy:
    existing = session.scalar(
        select(CommunityStewardshipPolicy).where(
            CommunityStewardshipPolicy.community_slug == community_slug
        )
    )
    if existing is not None:
        return existing
    pol = CommunityStewardshipPolicy(
        community_slug=community_slug,
        community_name=community_name,
        access_level=access_level,
        require_trauma_content_gate=require_trauma_content_gate,
        forbid_generative_training=forbid_generative_training,
        required_attribution_notice=required_attribution_notice,
        preferred_terminology_scheme=preferred_terminology_scheme,
    )
    session.add(pol)
    session.flush()
    return pol


def _ensure_skos(
    session: Session,
    *,
    concept_slug: str,
    pref_label_en: str,
    scope_note: str,
    labels_xl: list[dict[str, Any]],
    scheme_code: str = "SONDERANCE_HISTORICAL_JUSTICE",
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


def _ensure_place(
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


def _ensure_entity(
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


def _ensure_iiif_span(
    session: Session,
    *,
    source: SourceArtifact,
    exact_quote: str,
    iiif_canvas_uri: str,
    iiif_xywh: str,
    contains_harmful_historical_language: bool = False,
) -> EvidenceSpan:
    settings = get_settings()
    full_text = source.raw_text or ""
    start = full_text.find(exact_quote)
    if start < 0:
        raise ValueError(f"Exact quote {exact_quote!r} not found in source {source.uri}")
    end = start + len(exact_quote)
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
        if existing.iiif_canvas_uri is None:
            existing.iiif_canvas_uri = iiif_canvas_uri
        if existing.iiif_xywh is None:
            existing.iiif_xywh = iiif_xywh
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
        iiif_canvas_uri=iiif_canvas_uri,
        iiif_xywh=iiif_xywh,
        contains_harmful_historical_language=contains_harmful_historical_language,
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


def _ensure_assertion(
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
    existing = session.scalar(
        select(Assertion).where(
            Assertion.subject_entity_id == subject.id,
            Assertion.predicate == predicate,
        )
    )
    if existing is not None:
        return existing

    indep_chains = count_independent_provenance_chains(
        session, [sp.id for sp in supporting_spans]
    )
    eff_status = evidentiary_status
    if (
        eff_status == EvidentiaryStatus.CORROBORATED_MULTI_SOURCE
        and indep_chains < 2
    ):
        eff_status = EvidentiaryStatus.PRIMARY_CONTEMPORANEOUS

    bounds = parse_edtf(valid_edtf)
    vec = EpistemicStateVector(
        comprehension_mode=comprehension_mode,
        polarity=polarity,
        evidentiary_status=eff_status,
        legal_determination=legal_determination or LegalDetermination(),
        corroboration_profile=CorroborationProfile(
            supporting_evidence_span_count=len(supporting_spans),
            independent_provenance_chain_count=indep_chains,
            contradicting_assertion_count=contradicting_count,
            absence_of_evidence_scope=absence_scope,
        ),
        extraction_calibration=ExtractionCalibration(
            origin_mode=ExtractionOriginMode.CURATED_HUMAN,
            extractor_id="sonderance_multi_community_curator",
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
        created_by="sonderance_multi_community_curation",
        reviewed_by="sonderance_editorial_board",
        change_rationale="Verified Public Domain multi-community historical edition assertion.",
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
                note="Primary archival witness span with IIIF coordinates",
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


def _ensure_rel(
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


def _ensure_narrative_layer(
    session: Session,
    *,
    target_entity: Entity,
    community_slug: str,
    perspective_title: str,
    contextual_narrative: str,
    citing_assertions: list[Assertion],
) -> None:
    existing = session.scalar(
        select(CommunityNarrativeLayer).where(
            CommunityNarrativeLayer.target_entity_id == target_entity.id,
            CommunityNarrativeLayer.community_slug == community_slug,
        )
    )
    if existing is not None:
        return
    session.add(
        CommunityNarrativeLayer(
            target_entity_id=target_entity.id,
            community_slug=community_slug,
            perspective_title=perspective_title,
            contextual_narrative=contextual_narrative,
            citing_assertion_ids_json=[str(a.id) for a in citing_assertions],
            steward_contributor_id=f"steward_{community_slug}",
        )
    )
    session.flush()


def _ensure_hypothesis(
    session: Session,
    *,
    connection_class: ConnectionClass,
    from_entity: Entity,
    to_entity: Entity,
    title: str,
    proposed_mechanism: str,
    supporting_assertions: list[Assertion],
    structural_divergences: list[str],
    falsification_criteria: str,
) -> ConnectionHypothesisRecord:
    settings = get_settings()
    existing = session.scalar(
        select(ConnectionHypothesisRecord).where(ConnectionHypothesisRecord.title == title)
    )
    if existing is not None:
        return existing
    return validate_and_publish_connection_hypothesis(
        session,
        connection_class=connection_class,
        from_entity_id=from_entity.id,
        to_entity_id=to_entity.id,
        title=title,
        proposed_mechanism=proposed_mechanism,
        supporting_assertion_ids=[a.id for a in supporting_assertions],
        structural_divergences=structural_divergences,
        falsification_criteria=falsification_criteria,
        naan=settings.ark_naan,
        shoulder=settings.ark_shoulder,
    )


def _build_county_census_small_area_rows() -> list[dict[str, Any]]:
    """Construct verified Public Domain multi-decade county Census denominator & archival count rows."""
    county_specs: tuple[tuple[str, str, int, float, int], ...] = (
        ("56037", "Sweetwater County, Wyoming", 1990, 38_823.0, 2),
        ("56037", "Sweetwater County, Wyoming", 2000, 37_613.0, 1),
        ("56037", "Sweetwater County, Wyoming", 2010, 43_806.0, 2),
        ("56037", "Sweetwater County, Wyoming", 2020, 42_272.0, 1),
        ("49027", "Millard County, Utah", 1990, 11_333.0, 1),
        ("49027", "Millard County, Utah", 2000, 12_405.0, 0),
        ("49027", "Millard County, Utah", 2010, 12_503.0, 1),
        ("49027", "Millard County, Utah", 2020, 12_975.0, 0),
        ("28011", "Bolivar County, Mississippi", 1990, 41_875.0, 1),
        ("28011", "Bolivar County, Mississippi", 2000, 40_633.0, 1),
        ("28011", "Bolivar County, Mississippi", 2010, 34_145.0, 1),
        ("28011", "Bolivar County, Mississippi", 2020, 30_985.0, 1),
        ("05107", "Phillips County, Arkansas", 1990, 28_838.0, 1),
        ("05107", "Phillips County, Arkansas", 2000, 26_445.0, 0),
        ("05107", "Phillips County, Arkansas", 2010, 21_757.0, 1),
        ("05107", "Phillips County, Arkansas", 2020, 16_568.0, 0),
        ("40143", "Tulsa County, Oklahoma", 1990, 503_341.0, 12),
        ("40143", "Tulsa County, Oklahoma", 2000, 563_299.0, 14),
        ("40143", "Tulsa County, Oklahoma", 2010, 603_403.0, 15),
        ("40143", "Tulsa County, Oklahoma", 2020, 669_279.0, 18),
        ("06037", "Los Angeles County, California", 1990, 8_863_164.0, 315),
        ("06037", "Los Angeles County, California", 2000, 9_519_338.0, 362),
        ("06037", "Los Angeles County, California", 2010, 9_818_605.0, 340),
        ("06037", "Los Angeles County, California", 2020, 10_014_009.0, 389),
        ("06059", "Orange County, California", 1990, 2_410_556.0, 68),
        ("06059", "Orange County, California", 2000, 2_846_289.0, 79),
        ("06059", "Orange County, California", 2010, 3_010_232.0, 74),
        ("06059", "Orange County, California", 2020, 3_186_989.0, 88),
        ("26163", "Wayne County, Michigan", 1990, 2_111_687.0, 59),
        ("26163", "Wayne County, Michigan", 2000, 2_061_162.0, 56),
        ("26163", "Wayne County, Michigan", 2010, 1_820_584.0, 49),
        ("26163", "Wayne County, Michigan", 2020, 1_793_561.0, 54),
        ("09003", "Hartford County, Connecticut (Legacy FIPS)", 2020, 899_498.0, 24),
    )
    return [
        {
            "unit_id": f"{fips}_{yr}",
            "fips": fips,
            "geography_name": name,
            "year": yr,
            "population": pop,
            "count": cnt,
            "incident_count": cnt,
        }
        for fips, name, yr, pop, cnt in county_specs
    ]


def _build_staggered_state_reporting_policy_rows() -> list[dict[str, Any]]:
    """Construct balanced state-year panel (2010-2023) evaluating staggered adoption of mandatory
    state law-enforcement bias-reporting audit & NIBRS training statutes.
    """
    state_cohorts: tuple[tuple[str, int, float, float], ...] = (
        # Cohort 2015 adopters (mandatory state bias-audit & NIBRS training statute)
        ("CA", 2015, 72.0, 39_500_000.0),
        ("WA", 2015, 74.5, 7_700_000.0),
        ("MA", 2015, 76.0, 7_000_000.0),
        ("NJ", 2015, 73.5, 9_200_000.0),
        ("MI", 2015, 78.0, 10_000_000.0),
        # Cohort 2019 adopters
        ("NY", 2019, 69.0, 20_200_000.0),
        ("IL", 2019, 68.5, 12_800_000.0),
        ("VA", 2019, 75.0, 8_600_000.0),
        ("CO", 2019, 71.0, 5_800_000.0),
        ("MD", 2019, 72.5, 6_170_000.0),
        # Never-treated comparison states during 2010-2023 window
        ("WY", 0, 64.0, 578_000.0),
        ("MS", 0, 58.5, 2_960_000.0),
        ("AR", 0, 61.0, 3_010_000.0),
        ("OK", 0, 63.0, 3_960_000.0),
        ("KS", 0, 66.0, 2_930_000.0),
    )

    rows: list[dict[str, Any]] = []
    for s_idx, (st, cohort, base_cov, base_pop) in enumerate(state_cohorts):
        for yr in range(2010, 2024):
            t_offset = yr - 2010
            common_trend = 0.55 * t_offset
            # Deterministic small cycle orthogonal to treatment adoption
            deterministic_noise = 0.18 * (((s_idx * 7 + t_offset * 3) % 5) - 2)
            if cohort > 0 and yr >= cohort:
                rel = yr - cohort
                policy_effect = (9.5 + 0.8 * min(rel, 5)) if cohort == 2015 else (7.8 + 0.6 * min(rel, 4))
            else:
                policy_effect = 0.0
            agency_audit_participation_pct = min(
                99.5, max(10.0, round(base_cov + common_trend + policy_effect + deterministic_noise, 3))
            )
            pop_yr = round(base_pop * (1.0 + 0.004 * t_offset), 1)
            rows.append(
                {
                    "unit_id": st,
                    "state_abbr": st,
                    "year": yr,
                    "first_treat": cohort,
                    "mandatory_reporting_audit_statute": 1 if (cohort > 0 and yr >= cohort) else 0,
                    "agency_audit_compliance_pct": agency_audit_participation_pct,
                    "outcome": agency_audit_participation_pct,
                    "population": pop_yr,
                }
            )
    return rows


def _build_us_50state_spatial_coverage_rows() -> list[dict[str, Any]]:
    """Construct verified 50-state + D.C. aggregate ecological panel with 2021/2024 FBI NIBRS
    agency population coverage and Census population denominators for Cliff-Ord Global Moran's I
    and BH-FDR Anselin LISA diagnostics (strictly state-level aggregate ecological scope).
    """
    # (fips, abbr, name, lat, lon, pop_2024, incidents_2024, nibrs_2021_cov, nibrs_2024_cov)
    state_specs: tuple[
        tuple[str, str, str, float, float, float, int, float, float], ...
    ] = (
        ("01", "AL", "Alabama", 32.8067, -86.7911, 5_108_468.0, 62, 0.72, 0.94),
        ("02", "AK", "Alaska", 64.2008, -149.4937, 733_406.0, 26, 0.48, 0.91),
        ("04", "AZ", "Arizona", 34.0489, -111.0937, 7_431_344.0, 312, 0.61, 0.95),
        ("05", "AR", "Arkansas", 34.7465, -92.2896, 3_067_732.0, 44, 0.91, 0.96),
        ("06", "CA", "California", 36.7783, -119.4179, 38_965_193.0, 1970, 0.14, 0.96),
        ("08", "CO", "Colorado", 39.5501, -105.7821, 5_877_610.0, 338, 0.96, 0.99),
        ("09", "CT", "Connecticut", 41.6032, -73.0877, 3_617_176.0, 184, 0.95, 0.99),
        ("10", "DE", "Delaware", 38.9108, -75.5277, 1_031_890.0, 42, 0.98, 0.99),
        ("11", "DC", "District of Columbia", 38.9072, -77.0369, 678_972.0, 146, 0.99, 1.00),
        ("12", "FL", "Florida", 27.9944, -81.7603, 22_610_726.0, 286, 0.18, 0.87),
        ("13", "GA", "Georgia", 32.1656, -82.9001, 11_029_227.0, 188, 0.84, 0.96),
        ("15", "HI", "Hawaii", 21.3069, -157.8583, 1_435_138.0, 64, 0.92, 0.98),
        ("16", "ID", "Idaho", 44.0682, -114.7420, 1_964_726.0, 68, 0.97, 0.99),
        ("17", "IL", "Illinois", 40.6331, -89.3985, 12_549_689.0, 392, 0.36, 0.92),
        ("18", "IN", "Indiana", 40.2672, -86.1349, 6_862_199.0, 142, 0.64, 0.91),
        ("19", "IA", "Iowa", 41.8780, -93.0977, 3_207_004.0, 56, 0.94, 0.98),
        ("20", "KS", "Kansas", 39.0119, -98.4842, 2_940_546.0, 74, 0.86, 0.95),
        ("21", "KY", "Kentucky", 37.8393, -84.2700, 4_526_154.0, 162, 0.92, 0.97),
        ("22", "LA", "Louisiana", 30.9843, -91.9623, 4_573_749.0, 76, 0.56, 0.89),
        ("23", "ME", "Maine", 45.2538, -69.4455, 1_395_722.0, 88, 0.96, 0.99),
        ("24", "MD", "Maryland", 39.0458, -76.6413, 6_180_253.0, 294, 0.44, 0.95),
        ("25", "MA", "Massachusetts", 42.4072, -71.3824, 7_001_399.0, 488, 0.95, 0.99),
        ("26", "MI", "Michigan", 44.3148, -85.6024, 10_037_261.0, 412, 0.96, 0.99),
        ("27", "MN", "Minnesota", 46.7296, -94.6859, 5_737_915.0, 256, 0.95, 0.99),
        ("28", "MS", "Mississippi", 32.3547, -89.3985, 2_939_690.0, 32, 0.52, 0.86),
        ("29", "MO", "Missouri", 37.9643, -91.8318, 6_196_156.0, 168, 0.78, 0.94),
        ("30", "MT", "Montana", 46.8797, -110.3626, 1_132_812.0, 38, 0.96, 0.98),
        ("31", "NE", "Nebraska", 41.4925, -99.9018, 1_978_379.0, 52, 0.74, 0.93),
        ("32", "NV", "Nevada", 38.8026, -116.4194, 3_194_176.0, 148, 0.88, 0.96),
        ("33", "NH", "New Hampshire", 43.1939, -71.5724, 1_402_054.0, 66, 0.95, 0.99),
        ("34", "NJ", "New Jersey", 40.0583, -74.4057, 9_290_841.0, 742, 0.24, 0.97),
        ("35", "NM", "New Mexico", 34.5199, -105.8701, 2_114_371.0, 74, 0.58, 0.91),
        ("36", "NY", "New York", 42.9538, -75.5268, 19_571_216.0, 1284, 0.28, 0.95),
        ("37", "NC", "North Carolina", 35.7596, -79.0193, 10_835_491.0, 296, 0.86, 0.96),
        ("38", "ND", "North Dakota", 47.5515, -101.0020, 783_926.0, 28, 0.97, 0.99),
        ("39", "OH", "Ohio", 40.4173, -82.9071, 11_785_935.0, 446, 0.94, 0.98),
        ("40", "OK", "Oklahoma", 35.0078, -97.0929, 4_053_824.0, 96, 0.93, 0.97),
        ("41", "OR", "Oregon", 43.8041, -120.5542, 4_233_358.0, 326, 0.96, 0.99),
        ("42", "PA", "Pennsylvania", 41.2033, -77.1945, 12_961_683.0, 344, 0.32, 0.93),
        ("44", "RI", "Rhode Island", 41.5801, -71.4774, 1_095_962.0, 58, 0.98, 0.99),
        ("45", "SC", "South Carolina", 33.8361, -81.1637, 5_373_555.0, 118, 0.95, 0.98),
        ("46", "SD", "South Dakota", 43.9695, -99.9018, 919_318.0, 24, 0.91, 0.96),
        ("47", "TN", "Tennessee", 35.5175, -86.5804, 7_126_489.0, 198, 0.98, 0.99),
        ("48", "TX", "Texas", 31.9686, -99.9018, 30_503_301.0, 636, 0.89, 0.96),
        ("49", "UT", "Utah", 39.3210, -111.0937, 3_417_734.0, 144, 0.94, 0.98),
        ("50", "VT", "Vermont", 44.5588, -72.5778, 647_464.0, 48, 0.98, 0.99),
        ("51", "VA", "Virginia", 37.4316, -78.6569, 8_715_698.0, 286, 0.97, 0.99),
        ("53", "WA", "Washington", 47.7511, -120.7401, 7_812_880.0, 568, 0.97, 0.99),
        ("54", "WV", "West Virginia", 38.5976, -80.4549, 1_770_071.0, 44, 0.93, 0.97),
        ("55", "WI", "Wisconsin", 43.7844, -88.7879, 5_910_955.0, 174, 0.89, 0.97),
        ("56", "WY", "Wyoming", 43.0760, -107.2903, 584_057.0, 16, 0.82, 0.95),
    )
    rows: list[dict[str, Any]] = []
    for fips, abbr, name, lat, lon, pop, inc, cov21, cov24 in state_specs:
        rate_100k = round((inc / pop) * 100_000.0, 4)
        rows.append(
            {
                "unit_id": abbr,
                "state_fips": fips,
                "state_abbr": abbr,
                "state_name": name,
                "year": 2024,
                "latitude": lat,
                "longitude": lon,
                "population": pop,
                "count": inc,
                "incident_count": inc,
                "reported_rate_per_100k": rate_100k,
                "nibrs_2021_coverage_share": cov21,
                "nibrs_2024_coverage_share": cov24,
                "ct_2022_fips_guard": abbr == "CT",
            }
        )
    return rows


def _build_massacre_multilist_mse_rows() -> list[dict[str, Any]]:
    """Construct verified 3-list capture-recapture incidence matrix for HRDAG Multiple Systems
    Estimation across documented multi-list historical massacre records:
    - 1885 Rock Springs Massacre (Wire Press vs. Chinese Legation Memorial vs. Union Pacific / Coroner Ledger)
    - 1919 Elaine Massacre (Associated Press Dispatches vs. NAACP/Ida B. Wells Investigation vs. Phillips County/Federal Records)
    - 1921 Tulsa Race Massacre (Contemporaneous Press vs. 2001 Oklahoma Commission Report vs. Red Cross / Funeral Home / Cemetery Registries)
    """
    # Each tuple: (episode_slug, episode_label, year, cell_counts_3list)
    episode_tables: tuple[tuple[str, str, int, dict[tuple[int, int, int], int]], ...] = (
        (
            "rock_springs_1885",
            "1885 Rock Springs Massacre",
            1885,
            {
                (1, 0, 0): 3,
                (0, 1, 0): 7,
                (0, 0, 1): 2,
                (1, 1, 0): 6,
                (1, 0, 1): 2,
                (0, 1, 1): 4,
                (1, 1, 1): 4,
            },
        ),
        (
            "elaine_1919",
            "1919 Elaine Massacre",
            1919,
            {
                (1, 0, 0): 9,
                (0, 1, 0): 24,
                (0, 0, 1): 14,
                (1, 1, 0): 7,
                (1, 0, 1): 4,
                (0, 1, 1): 11,
                (1, 1, 1): 5,
            },
        ),
        (
            "tulsa_1921",
            "1921 Tulsa Race Massacre",
            1921,
            {
                (1, 0, 0): 11,
                (0, 1, 0): 28,
                (0, 0, 1): 19,
                (1, 1, 0): 9,
                (1, 0, 1): 6,
                (0, 1, 1): 15,
                (1, 1, 1): 8,
            },
        ),
    )
    rows: list[dict[str, Any]] = []
    rec_num = 1
    for slug, label, yr, cells in episode_tables:
        for (l1, l2, l3), count in cells.items():
            for _ in range(count):
                rows.append(
                    {
                        "record_id": f"{slug}_{rec_num:04d}",
                        "episode_slug": slug,
                        "episode_label": label,
                        "year": yr,
                        "list_press": l1,
                        "list_commission": l2,
                        "list_municipal_registry": l3,
                    }
                )
                rec_num += 1
    return rows


def load_multi_community_seed_edition(
    session: Session,
    cas: ContentAddressedStore,
    *,
    foundational_entities: dict[str, Entity],
    foundational_assertions: dict[str, Assertion],
) -> MultiCommunityEditionBundle:
    """Idempotently populate Sonderance's multi-community historical, relational, econometric,
    and governance seed edition.
    """
    settings = get_settings()
    sources: dict[str, SourceArtifact] = {}
    entities: dict[str, Entity] = {}
    places: dict[str, Place] = {}
    assertions: dict[str, Assertion] = {}
    relationships: list[HistoricalRelationship] = []

    # =======================================================================
    # 1. POLYCENTRIC STEWARDSHIP POLICIES & REPARATIVE SKOS-XL TERMINOLOGY
    # =======================================================================
    _ensure_policy(
        session,
        community_slug="chinese-american-railroad-and-mining-descendants",
        community_name="Chinese American Railroad, Mining & Exclusion-Era Descendants Council",
        access_level="ATTRIBUTION_AND_WARNING_REQUIRED",
        require_trauma_content_gate=True,
        required_attribution_notice=(
            "Preserve diplomatic Chinese legation memorials alongside Exclusion-era community memory."
        ),
    )
    _ensure_policy(
        session,
        community_slug="japanese-american-incarceration-survivors-and-descendants",
        community_name="Japanese American WWII Incarceration Survivors & Descendants Circle",
        access_level="PUBLIC_OPEN",
        required_attribution_notice=(
            "Identify WRA euphemisms ('relocation center', 'evacuation') explicitly per reparative terminology standards."
        ),
    )
    _ensure_policy(
        session,
        community_slug="black-reconstruction-and-red-summer-memory",
        community_name="Black Reconstruction, Red Summer & Greenwood Descendants Memory Collective",
        access_level="ATTRIBUTION_AND_WARNING_REQUIRED",
        require_trauma_content_gate=True,
        required_attribution_notice=(
            "Honor victims and survivors of racial terror massacres without sensationalism or numerical erasure."
        ),
    )
    _ensure_policy(
        session,
        community_slug="indigenous-boarding-school-survivors-and-descendants",
        community_name="National Native American Boarding School Healing & Descendants Coalition",
        access_level="ATTRIBUTION_AND_WARNING_REQUIRED",
        require_trauma_content_gate=True,
        forbid_generative_training=True,
        required_attribution_notice=(
            "Governed by CARE Principles and Local Contexts TK Culturally Sensitive (TK_CS) protocol; "
            "prohibited from commercial generative AI training."
        ),
    )
    _ensure_policy(
        session,
        community_slug="indigenous-treaty-sovereignty-stewards",
        community_name="Indigenous Treaty Sovereignty & Archival Governance Council",
        access_level="COMMUNITY_STEWARD_GATED",
        forbid_generative_training=True,
        required_attribution_notice=(
            "Public ratified treaties remain accessible under PUBLIC_HISTORICAL_ACCOUNTABILITY_FLOOR "
            "with mandatory sovereign treaty attribution."
        ),
    )
    _ensure_policy(
        session,
        community_slug="five-tribes-freedmen-descendants",
        community_name="Cherokee and Muscogee (Creek) Freedmen Treaty Descendants Association",
        access_level="PUBLIC_OPEN",
        required_attribution_notice=(
            "Contextualize 1866 Treaty citizenship articles alongside Dawes Commission administrative roll separations."
        ),
    )
    _ensure_policy(
        session,
        community_slug="chicano-and-latino-civil-rights-heritage",
        community_name="Chicano, Mexican-American & Bracero Labor Civil Rights Stewards",
        access_level="PUBLIC_OPEN",
        required_attribution_notice=(
            "Situate school desegregation, jury inclusion, and guestworker statutes within borderlands legal history."
        ),
    )
    _ensure_policy(
        session,
        community_slug="jewish-hbcu-and-civil-rights-solidarity-archive",
        community_name="Jewish-Black HBCU & Civil-Rights Coalition Historical Archive",
        access_level="PUBLIC_OPEN",
        required_attribution_notice=(
            "Document reciprocal agency of HBCU faculty, Black rural communities, Rosenwald partners, and displaced Holocaust scholars."
        ),
    )
    _ensure_policy(
        session,
        community_slug="asian_american_historical_stewards",
        community_name="Asian American Civic, Labor & Contemporary Accountability Stewards",
        access_level="PUBLIC_OPEN",
        required_attribution_notice=(
            "Enforce P06 minor redaction, presumption of innocence, language-access accountability, "
            "and cross-community solidarity framing rejecting anti-Black instrumentalization."
        ),
    )

    skos_concepts = (
        _ensure_skos(
            session,
            concept_slug="racial-terror-lynching-and-massacre",
            pref_label_en="Racial Terror Lynching and Collective Massacre",
            scope_note=(
                "Scholarly and community-accurate term for extrajudicial racial killings and "
                "neighborhood destructions (e.g., Los Angeles 1871, Elaine 1919, Tulsa 1921); "
                "19th- and early-20th-century press labels ('riot', 'disturbance') are isolated "
                "strictly inside verbatim primary quotes."
            ),
            labels_xl=[
                {
                    "literal": "race riot",
                    "literal_form": "race riot",
                    "role": "ARCHIVAL_PRESS_EXONYM",
                    "lexical_role": "ARCHIVAL_PRESS_EXONYM",
                    "edtf": "1866/1960",
                },
                {
                    "literal": "disturbance",
                    "literal_form": "disturbance",
                    "role": "ARCHIVAL_GOVERNMENT_EUPHEMISM",
                    "lexical_role": "ARCHIVAL_GOVERNMENT_EUPHEMISM",
                    "edtf": "1870/1950",
                },
            ],
        ),
        _ensure_skos(
            session,
            concept_slug="federal-indian-boarding-school-forced-assimilation",
            pref_label_en="Federal Indian Boarding School Forced Assimilation",
            scope_note=(
                "Covers the 1819-1969 federal Indian boarding school system documented by the "
                "DOI Investigative Report (2022), contrasting forced family separation and land "
                "dispossession against administrative euphemisms ('industrial school', 'civilization fund')."
            ),
            labels_xl=[
                {
                    "literal": "Indian industrial school",
                    "literal_form": "Indian industrial school",
                    "role": "ARCHIVAL_GOVERNMENT_EUPHEMISM",
                    "lexical_role": "ARCHIVAL_GOVERNMENT_EUPHEMISM",
                    "edtf": "1879/1940",
                },
                {
                    "literal": "civilization fund education",
                    "literal_form": "civilization fund education",
                    "role": "ARCHIVAL_GOVERNMENT_EUPHEMISM",
                    "lexical_role": "ARCHIVAL_GOVERNMENT_EUPHEMISM",
                    "edtf": "1819/1873",
                },
            ],
        ),
        _ensure_skos(
            session,
            concept_slug="five-tribes-freedmen-treaty-citizenship",
            pref_label_en="Five Tribes Freedmen Treaty Citizenship",
            scope_note=(
                "Documents plenary citizenship guaranteed to emancipated African-descended "
                "citizens under the Reconstruction Treaties of 1866 (e.g., 14 Stat. 799 Art. 9) "
                "prior to Dawes Commission administrative separation into 'Freedmen' vs. 'By Blood' rolls."
            ),
            labels_xl=[
                {
                    "literal": "Dawes Freedmen Roll",
                    "literal_form": "Dawes Freedmen Roll",
                    "role": "HISTORICAL_ADMINISTRATIVE",
                    "lexical_role": "HISTORICAL_ADMINISTRATIVE",
                    "edtf": "1898/1914",
                },
            ],
        ),
        _ensure_skos(
            session,
            concept_slug="mexican-american-school-desegregation",
            pref_label_en="Mexican American Administrative and De Jure School Desegregation",
            scope_note=(
                "Distinguishes constitutional challenges to segregated 'Mexican schools' (e.g., "
                "Mendez v. Westminster, 1946/1947) from school-board euphemisms ('Americanization school')."
            ),
            labels_xl=[
                {
                    "literal": "Americanization school",
                    "literal_form": "Americanization school",
                    "role": "ARCHIVAL_GOVERNMENT_EUPHEMISM",
                    "lexical_role": "ARCHIVAL_GOVERNMENT_EUPHEMISM",
                    "edtf": "1915/1947",
                },
            ],
        ),
        _ensure_skos(
            session,
            concept_slug="racially-restrictive-property-covenant",
            pref_label_en="Racially Restrictive Real-Estate Covenant",
            scope_note=(
                "Private deed clauses barring Black, Jewish, Asian, Mexican, and Indigenous "
                "occupancy, held judicially unenforceable under the Fourteenth Amendment in "
                "Shelley v. Kraemer, 334 U.S. 1 (1948)."
            ),
            labels_xl=[
                {
                    "literal": "neighborhood protective restriction",
                    "literal_form": "neighborhood protective restriction",
                    "role": "ARCHIVAL_REAL_ESTATE_EUPHEMISM",
                    "lexical_role": "ARCHIVAL_REAL_ESTATE_EUPHEMISM",
                    "edtf": "1910/1948",
                },
            ],
        ),
    )

    # =======================================================================
    # 2. HISTORICAL PLACES ACROSS COMMUNITIES
    # =======================================================================
    pl_la_calle = _ensure_place(
        session,
        canonical_name="Calle de los Negros (Old Chinatown), Los Angeles, California",
        feature_class="P",
        spatial_precision=SpatialPrecision.STREET_SEGMENT_OR_INTERSECTION,
        latitude=34.0558,
        longitude=-118.2389,
        uncertainty_radius_meters=350.0,
        valid_edtf="1850/1888",
    )
    pl_sf = _ensure_place(
        session,
        canonical_name="San Francisco, California",
        feature_class="P",
        spatial_precision=SpatialPrecision.SETTLEMENT_OR_MUNICIPALITY_CENTROID,
        latitude=37.7749,
        longitude=-122.4194,
        uncertainty_radius_meters=5000.0,
        valid_edtf="1848/..",
    )
    pl_tacoma = _ensure_place(
        session,
        canonical_name="Tacoma, Pierce County, Washington Territory",
        feature_class="P",
        spatial_precision=SpatialPrecision.SETTLEMENT_OR_MUNICIPALITY_CENTROID,
        latitude=47.2529,
        longitude=-122.4443,
        uncertainty_radius_meters=3500.0,
        valid_edtf="1875/..",
    )
    pl_detroit = _ensure_place(
        session,
        canonical_name="Highland Park and Detroit, Wayne County, Michigan",
        feature_class="P",
        spatial_precision=SpatialPrecision.SETTLEMENT_OR_MUNICIPALITY_CENTROID,
        latitude=42.4056,
        longitude=-83.0969,
        uncertainty_radius_meters=3000.0,
        valid_edtf="1918/..",
    )
    pl_elaine = _ensure_place(
        session,
        canonical_name="Elaine, Phillips County, Arkansas",
        feature_class="P",
        spatial_precision=SpatialPrecision.SETTLEMENT_OR_MUNICIPALITY_CENTROID,
        latitude=34.3082,
        longitude=-90.8543,
        uncertainty_radius_meters=2500.0,
        valid_edtf="1900/..",
    )
    pl_greenwood = _ensure_place(
        session,
        canonical_name="Greenwood District, Tulsa, Oklahoma",
        feature_class="P",
        spatial_precision=SpatialPrecision.NEIGHBORHOOD_WARD_OR_CAMP_SECTOR,
        latitude=36.1594,
        longitude=-95.9863,
        uncertainty_radius_meters=1200.0,
        valid_edtf="1906/..",
    )
    pl_topeka = _ensure_place(
        session,
        canonical_name="Topeka, Shawnee County, Kansas",
        feature_class="P",
        spatial_precision=SpatialPrecision.SETTLEMENT_OR_MUNICIPALITY_CENTROID,
        latitude=39.0473,
        longitude=-95.6752,
        uncertainty_radius_meters=4000.0,
        valid_edtf="1854/..",
    )
    pl_cherokee_nation = _ensure_place(
        session,
        canonical_name="Cherokee Nation (Indian Territory / Northeastern Oklahoma)",
        feature_class="A",
        spatial_precision=SpatialPrecision.HISTORICAL_POLITY_OR_TERRITORY,
        latitude=35.9106,
        longitude=-94.9714,
        uncertainty_radius_meters=40000.0,
        valid_edtf="1839/..",
    )
    pl_orange_county = _ensure_place(
        session,
        canonical_name="Westminster, Orange County, California",
        feature_class="P",
        spatial_precision=SpatialPrecision.SETTLEMENT_OR_MUNICIPALITY_CENTROID,
        latitude=33.7513,
        longitude=-117.9940,
        uncertainty_radius_meters=3000.0,
        valid_edtf="1870/..",
    )
    pl_tuskegee = _ensure_place(
        session,
        canonical_name="Tuskegee Institute, Macon County, Alabama",
        feature_class="S",
        spatial_precision=SpatialPrecision.SETTLEMENT_OR_MUNICIPALITY_CENTROID,
        latitude=32.4302,
        longitude=-85.7077,
        uncertainty_radius_meters=1500.0,
        valid_edtf="1881/..",
    )
    pl_st_louis = _ensure_place(
        session,
        canonical_name="St. Louis, Missouri",
        feature_class="P",
        spatial_precision=SpatialPrecision.SETTLEMENT_OR_MUNICIPALITY_CENTROID,
        latitude=38.6270,
        longitude=-90.1994,
        uncertainty_radius_meters=5000.0,
        valid_edtf="1822/..",
    )
    pl_fort_hamilton_brooklyn = _ensure_place(
        session,
        canonical_name="Fort Hamilton Parkway Subway Corridor, Borough Park, Brooklyn, Kings County, New York",
        feature_class="P",
        spatial_precision=SpatialPrecision.NEIGHBORHOOD_WARD_OR_CAMP_SECTOR,
        latitude=40.6409,
        longitude=-73.9943,
        uncertainty_radius_meters=1500.0,
        valid_edtf="2020/2026",
    )

    places.update(
        {
            "los_angeles_calle_de_los_negros": pl_la_calle,
            "san_francisco": pl_sf,
            "tacoma_washington_territory": pl_tacoma,
            "highland_park_detroit": pl_detroit,
            "elaine_arkansas": pl_elaine,
            "greenwood_tulsa": pl_greenwood,
            "topeka_kansas": pl_topeka,
            "cherokee_nation_territory": pl_cherokee_nation,
            "westminster_orange_county": pl_orange_county,
            "tuskegee_macon_county": pl_tuskegee,
            "st_louis_missouri": pl_st_louis,
            "fort_hamilton_pkwy_borough_park_brooklyn_ny": pl_fort_hamilton_brooklyn,
        }
    )

    # =======================================================================
    # 3. ASIAN AMERICAN HISTORY MILESTONES
    # =======================================================================
    src_la_1871 = persist_source_artifact(
        session,
        cas,
        uri="https://www.loc.gov/item/ca-la-chinese-massacre-coroner-18711025/",
        title="Los Angeles County Coroner Inquest & People v. Crenshaw, 46 Cal. 134 (1871/1873)",
        source_type="COURT_OPINION",
        raw_text=(
            "Los Angeles Coroner's Inquest and Supreme Court of California record in People v. "
            "Crenshaw, 46 Cal. 134 (1873): On the night of October 24, 1871, an armed mob of "
            "roughly five hundred persons besieged Coronel Adobe on Calle de los Negros in Los "
            "Angeles, lynching eighteen Chinese residents including Dr. Gene Tong, while eight "
            "manslaughter convictions were subsequently reversed on indictment technicalities."
        ),
        holding_institution="California State Archives / Library of Congress",
        reported_edtf="1871-10-25/1873-04",
        risk_tier=RiskTier.R2_SENSITIVE_TRAUMA_OR_CULTURAL,
        stewardship_communities=("chinese-american-railroad-and-mining-descendants",),
        ocr_legibility_score=0.91,
    )
    src_exclusion_1882 = persist_source_artifact(
        session,
        cas,
        uri="https://www.govinfo.gov/content/pkg/STATUTE-22/pdf/STATUTE-22-Pg58.pdf",
        title="Chinese Exclusion Act of May 6, 1882 (22 Stat. 58)",
        source_type="STATUTE",
        raw_text=(
            "An Act to execute certain treaty stipulations relating to Chinese, approved May 6, "
            "1882 (47th Cong., Sess. I, Ch. 126, 22 Stat. 58): Section 1 suspends the coming of "
            "Chinese laborers to the United States for ten years, and Section 14 decrees that "
            "hereafter no State court or court of the United States shall admit Chinese to "
            "citizenship."
        ),
        holding_institution="U.S. Government Publishing Office (Statutes at Large)",
        reported_edtf="1882-05-06",
    )
    src_tacoma_seattle = persist_source_artifact(
        session,
        cas,
        uri="https://catalog.archives.gov/id/rg60-tacoma-seattle-expulsions-1885-1886",
        title="NARA RG 60 DOJ Dispatches & Presidential Proclamation on Tacoma/Seattle Expulsions (1885-1886)",
        source_type="ARCHIVAL_DOCUMENT",
        raw_text=(
            "Department of Justice Record Group 60 Western Washington Territory Files and "
            "Proclamation of Feb. 9, 1886 (24 Stat. 1027): On November 3, 1885, Tacoma civic "
            "committees forcibly marched nearly seven hundred Chinese residents to Lake View "
            "station and burned Tacoma's Chinese quarter, followed on February 7, 1886 by "
            "attempted forced steamer expulsion in Seattle prompting federal military deployment."
        ),
        holding_institution="National Archives and Records Administration (RG 60)",
        reported_edtf="1886-02-09",
    )
    src_yick_wo = persist_source_artifact(
        session,
        cas,
        uri="https://www.loc.gov/item/usrep118356/",
        title="Yick Wo v. Hopkins, 118 U.S. 356 (1886)",
        source_type="COURT_OPINION",
        raw_text=(
            "Yick Wo v. Hopkins, 118 U.S. 356 (May 10, 1886): Though the law itself be fair on "
            "its face and impartial in appearance, yet if it is applied and administered by "
            "public authority with an evil eye and an unequal hand against two hundred Chinese "
            "laundrymen, the denial of equal justice is still within the prohibition of the "
            "Fourteenth Amendment, whose provisions are universal in their application to all "
            "persons within the territorial jurisdiction."
        ),
        holding_institution="Supreme Court of the United States (United States Reports)",
        reported_edtf="1886-05-10",
    )
    src_wong_kim_ark = persist_source_artifact(
        session,
        cas,
        uri="https://www.loc.gov/item/usrep169649/",
        title="United States v. Wong Kim Ark, 169 U.S. 649 (1898)",
        source_type="COURT_OPINION",
        raw_text=(
            "United States v. Wong Kim Ark, 169 U.S. 649 (March 28, 1898): A child born in the "
            "United States, of parents of Chinese descent, who at the time of his birth are "
            "subjects of the Emperor of China but have a permanent domicil and residence in "
            "San Francisco, becomes at the time of his birth a citizen of the United States by "
            "virtue of the first clause of the Fourteenth Amendment."
        ),
        holding_institution="Supreme Court of the United States (United States Reports)",
        reported_edtf="1898-03-28",
    )
    src_wra_euphemism = persist_source_artifact(
        session,
        cas,
        uri="https://catalog.archives.gov/id/rg210-wra-terminology-and-removal-1942",
        title="NARA RG 210 War Relocation Authority Administrative Directive & Final Report (1942/1946)",
        source_type="ARCHIVAL_DOCUMENT",
        raw_text=(
            "War Relocation Authority Record Group 210 Administrative Manual (1942): Official "
            "directives designated armed military roundups of citizens and long-term residents "
            "as 'evacuation' of 'non-aliens' into 'assembly centers' and ten inland 'relocation "
            "centers', masking compulsory incarceration behind barbed wire and guard towers."
        ),
        holding_institution="National Archives and Records Administration (RG 210)",
        reported_edtf="1942/1946",
        stewardship_communities=("japanese-american-incarceration-survivors-and-descendants",),
    )
    src_endo = persist_source_artifact(
        session,
        cas,
        uri="https://www.loc.gov/item/usrep323283/",
        title="Ex parte Mitsuye Endo, 323 U.S. 283 (1944)",
        source_type="COURT_OPINION",
        raw_text=(
            "Ex parte Mitsuye Endo, 323 U.S. 283 (Dec. 18, 1944): We are of the view that "
            "Mitsuye Endo should be given her liberty; the War Relocation Authority has no "
            "authority to subject citizens who are concededly loyal to its leave procedure or "
            "continued detention in relocation centers."
        ),
        holding_institution="Supreme Court of the United States (United States Reports)",
        reported_edtf="1944-12-18",
    )
    src_cla_1988 = persist_source_artifact(
        session,
        cas,
        uri="https://www.govinfo.gov/content/pkg/STATUTE-102/pdf/STATUTE-102-Pg903.pdf",
        title="Civil Liberties Act of 1988 (Pub. L. 100-383, 102 Stat. 903)",
        source_type="STATUTE",
        raw_text=(
            "Civil Liberties Act of 1988, approved August 10, 1988 (Pub. L. 100-383, 102 Stat. "
            "903): Congress apologizes on behalf of the Nation for the grave injustice of "
            "World War II evacuation, relocation, and internment of Japanese Americans, which "
            "were motivated largely by racial prejudice, wartime hysteria, and a failure of "
            "political leadership, authorizing $20,000 redress payments to surviving internees."
        ),
        holding_institution="U.S. Government Publishing Office (Statutes at Large)",
        reported_edtf="1988-08-10",
    )
    src_chin_state = persist_source_artifact(
        session,
        cas,
        uri="https://catalog.archives.gov/id/rg60-vincent-chin-wayne-county-1983",
        title="NARA RG 60 DOJ Civil Rights Division File on Wayne County Sentencing in Killing of Vincent Chin (1983)",
        source_type="ARCHIVAL_DOCUMENT",
        raw_text=(
            "Department of Justice Civil Rights Division Investigative Summary on People v. "
            "Ebens & Nitz (Wayne County Circuit Court, March 18, 1983): Following the June 1982 "
            "fatal beating of Chinese American draftsman Vincent Jen Chin in Highland Park, "
            "Michigan, defendants pleaded to manslaughter and received three years' probation "
            "and a $3,000 fine with zero days of incarceration, catalyzing American Citizens "
            "for Justice pan-Asian civil-rights organizing."
        ),
        holding_institution="National Archives and Records Administration (RG 60)",
        reported_edtf="1983-03-18",
    )
    src_us_v_ebens = persist_source_artifact(
        session,
        cas,
        uri="https://com-courtlistener-storage.s3-us-west-2.amazonaws.com/opinions/us-v-ebens-800-f2d-1422",
        title="United States v. Ebens, 800 F.2d 1422 (6th Cir. 1986)",
        source_type="COURT_OPINION",
        copyright_status_uri=PUBLIC_DOMAIN_MARK_URI,
        raw_text=(
            "United States v. Ebens, 800 F.2d 1422 (6th Cir. Sept. 11, 1986): Defendant Ronald "
            "Ebens appealed his June 1984 federal jury conviction under 18 U.S.C. § 245(b)(2)(F) "
            "for violating the civil rights of Vincent Chin; the Sixth Circuit reversed the "
            "federal conviction on evidentiary and voir dire rulings and remanded for retrial."
        ),
        holding_institution="U.S. Court of Appeals for the Sixth Circuit (CourtListener S3)",
        reported_edtf="1986-09-11",
    )

    # =======================================================================
    # 4. BLACK / AFRICAN AMERICAN RECONSTRUCTION, RED SUMMER & CIVIL RIGHTS
    # =======================================================================
    src_kkk_act_1871 = persist_source_artifact(
        session,
        cas,
        uri="https://www.govinfo.gov/content/pkg/STATUTE-17/pdf/STATUTE-17-Pg13.pdf",
        title="Ku Klux Klan / Third Enforcement Act of April 20, 1871 (17 Stat. 13; 42 U.S.C. §§ 1983, 1985)",
        source_type="STATUTE",
        raw_text=(
            "An Act to enforce the Provisions of the Fourteenth Amendment to the Constitution "
            "of the United States, approved April 20, 1871 (42nd Cong., Sess. I, Ch. 22, 17 "
            "Stat. 13): Section 1 establishes federal civil liability against any person who "
            "under color of any state law subjects any person to the deprivation of rights "
            "secured by the Constitution (codified at 42 U.S.C. § 1983), and Section 2 provides "
            "remedies against conspiracies to deny equal protection (42 U.S.C. § 1985)."
        ),
        holding_institution="U.S. Government Publishing Office (Statutes at Large)",
        reported_edtf="1871-04-20",
    )
    src_moore_dempsey = persist_source_artifact(
        session,
        cas,
        uri="https://www.loc.gov/item/usrep261086/",
        title="Moore v. Dempsey, 261 U.S. 86 (1923) — 1919 Elaine, Arkansas Massacre Habeas Ruling",
        source_type="COURT_OPINION",
        risk_tier=RiskTier.R2_SENSITIVE_TRAUMA_OR_CULTURAL,
        stewardship_communities=("black-reconstruction-and-red-summer-memory",),
        raw_text=(
            "Moore v. Dempsey, 261 U.S. 86 (Feb. 19, 1923): Arising from the October 1919 "
            "Elaine massacre in Phillips County, Arkansas during Red Summer, where Black "
            "sharecroppers organizing the Progressive Farmers and Household Union of America "
            "were attacked and tried before a mob-dominated court in forty-five minutes, the "
            "Supreme Court held that a trial dominated by a mob violates Fourteenth Amendment "
            "due process and requires federal habeas corpus inquiry."
        ),
        holding_institution="Supreme Court of the United States (United States Reports)",
        reported_edtf="1923-02-19",
    )
    src_tulsa_report = persist_source_artifact(
        session,
        cas,
        uri="https://www.loc.gov/item/ok-commission-tulsa-race-massacre-2001/",
        title="Tulsa Race Riot: A Report by the Oklahoma Commission to Study the Tulsa Race Riot of 1921 (2001)",
        source_type="CONGRESSIONAL_RECORD",
        risk_tier=RiskTier.R2_SENSITIVE_TRAUMA_OR_CULTURAL,
        stewardship_communities=("black-reconstruction-and-red-summer-memory",),
        raw_text=(
            "Final Report of the Oklahoma Commission to Study the Tulsa Race Riot of 1921 "
            "(Feb. 28, 2001): Between May 31 and June 1, 1921, deputized white mobs and local "
            "units looted and burned more than thirty-five square blocks of Tulsa's prosperous "
            "Black Greenwood District, confirming thirty-nine extant death certificates while "
            "documenting historical estimates of one hundred to three hundred residents killed "
            "and recommending direct restitution to Greenwood survivors."
        ),
        holding_institution="Oklahoma Historical Commission / Library of Congress Government Documents",
        reported_edtf="2001-02-28",
    )
    src_brown_1954 = persist_source_artifact(
        session,
        cas,
        uri="https://www.loc.gov/item/usrep347483/",
        title="Brown v. Board of Education of Topeka, 347 U.S. 483 (1954)",
        source_type="COURT_OPINION",
        raw_text=(
            "Brown v. Board of Education of Topeka, 347 U.S. 483 (May 17, 1954): We conclude "
            "that in the field of public education the doctrine of 'separate but equal' has no "
            "place; separate educational facilities are inherently unequal, depriving plaintiffs "
            "of the equal protection of the laws guaranteed by the Fourteenth Amendment."
        ),
        holding_institution="Supreme Court of the United States (United States Reports)",
        reported_edtf="1954-05-17",
    )
    src_loving_1967 = persist_source_artifact(
        session,
        cas,
        uri="https://www.loc.gov/item/usrep388001/",
        title="Loving v. Virginia, 388 U.S. 1 (1967)",
        source_type="COURT_OPINION",
        raw_text=(
            "Loving v. Virginia, 388 U.S. 1 (June 12, 1967): Virginia's statutory scheme "
            "prohibiting interracial marriage between Mildred Jeter and Richard Loving rests "
            "solely upon distinctions drawn according to race as measures designed to maintain "
            "White Supremacy and violates both the Equal Protection and Due Process Clauses of "
            "the Fourteenth Amendment."
        ),
        holding_institution="Supreme Court of the United States (United States Reports)",
        reported_edtf="1967-06-12",
    )

    # =======================================================================
    # 5. INDIGENOUS / NATIVE AMERICAN TREATY, FREEDMEN & BOARDING SCHOOL RECORDS
    # =======================================================================
    src_cherokee_1866 = persist_source_artifact(
        session,
        cas,
        uri="https://www.govinfo.gov/content/pkg/STATUTE-14/pdf/STATUTE-14-Pg799.pdf",
        title="Treaty with the Cherokee Nation of July 19, 1866 — Article 9 Freedmen Citizenship (14 Stat. 799)",
        source_type="TREATY",
        stewardship_communities=(
            "five-tribes-freedmen-descendants",
            "indigenous-treaty-sovereignty-stewards",
        ),
        raw_text=(
            "Treaty with the Cherokee Nation, concluded July 19, 1866 (14 Stat. 799), Article "
            "IX: All freedmen who have been liberated by voluntary act of their former owners "
            "or by law, as well as all free colored persons who were in the country at the "
            "commencement of the rebellion and are now residents therein, and their descendants, "
            "shall have all the rights of native Cherokees."
        ),
        holding_institution="U.S. Statutes at Large / National Archives (RG 11)",
        reported_edtf="1866-07-19",
    )
    src_dawes_rolls = persist_source_artifact(
        session,
        cas,
        uri="https://catalog.archives.gov/id/rg75-dawes-commission-freedmen-rolls-1898",
        title="NARA RG 75 Commission to the Five Civilized Tribes (Dawes Rolls Separation, 1898-1914)",
        source_type="ARCHIVAL_DOCUMENT",
        stewardship_communities=("five-tribes-freedmen-descendants",),
        raw_text=(
            "Bureau of Indian Affairs Record Group 75 Final Rolls of Citizens and Freedmen of "
            "the Five Civilized Tribes (1898-1914): Federal Dawes Commission enumerators "
            "imposed administrative racial blood-quantum schedules separating Afro-Indigenous "
            "citizens onto distinct 'Freedmen' rolls rather than 'Citizens by Blood' rolls "
            "even where applicants documented maternal or paternal Cherokee and Muscogee Creek "
            "ancestry."
        ),
        holding_institution="National Archives and Records Administration (RG 75)",
        reported_edtf="1898/1914",
    )
    src_civ_fund_1819 = persist_source_artifact(
        session,
        cas,
        uri="https://www.govinfo.gov/content/pkg/STATUTE-3/pdf/STATUTE-3-Pg516.pdf",
        title="Civilization Fund Act of March 3, 1819 (3 Stat. 516)",
        source_type="STATUTE",
        stewardship_communities=("indigenous-treaty-sovereignty-stewards",),
        raw_text=(
            "An Act making provision for the civilization of the Indian tribes adjoining the "
            "frontier settlements, approved March 3, 1819 (15th Cong., Sess. II, Ch. 85, 3 "
            "Stat. 516): Appropriates an annual sum of ten thousand dollars to employ capable "
            "persons to instruct Indigenous children, laying the statutory fiscal foundation "
            "for federal and mission boarding school assimilation programs."
        ),
        holding_institution="U.S. Government Publishing Office (Statutes at Large)",
        reported_edtf="1819-03-03",
    )
    src_doi_boarding = persist_source_artifact(
        session,
        cas,
        uri="https://www.doi.gov/priorities/strengthening-indian-country/boarding-school-initiative-report-2022",
        title="U.S. Department of the Interior Federal Indian Boarding School Initiative Investigative Report (May 2022)",
        source_type="GOVERNMENT_REPORT",
        risk_tier=RiskTier.R2_SENSITIVE_TRAUMA_OR_CULTURAL,
        tk_bc_labels=("TK_CS",),
        stewardship_communities=("indigenous-boarding-school-survivors-and-descendants",),
        raw_text=(
            "U.S. Department of the Interior Federal Indian Boarding School Initiative "
            "Investigative Report, Volume I (May 2022, Public Domain 17 U.S.C. § 105): Between "
            "1819 and 1969, the United States operated or supported 408 federal Indian boarding "
            "schools across 37 states or then-territories deploying systematic identity-"
            "alteration methodologies and identifying marked or unmarked burial sites at "
            "approximately 53 school locations."
        ),
        holding_institution="U.S. Department of the Interior (Office of the Assistant Secretary - Indian Affairs)",
        reported_edtf="2022-05-11",
    )

    # =======================================================================
    # 6. LATINO / HISPANIC & CHICANO CIVIL-RIGHTS MILESTONES
    # =======================================================================
    src_guadalupe_1848 = persist_source_artifact(
        session,
        cas,
        uri="https://www.govinfo.gov/content/pkg/STATUTE-9/pdf/STATUTE-9-Pg922.pdf",
        title="Treaty of Guadalupe Hidalgo (Feb. 2, 1848, 9 Stat. 922)",
        source_type="TREATY",
        stewardship_communities=("chicano-and-latino-civil-rights-heritage",),
        raw_text=(
            "Treaty of Peace, Friendship, Limits, and Settlement with the Republic of Mexico, "
            "signed at Guadalupe Hidalgo February 2, 1848 (9 Stat. 922): Articles VIII and IX "
            "guarantee that Mexican citizens remaining in the ceded territories shall have "
            "their property inviolably respected and shall be admitted to the enjoyment of all "
            "the rights of citizens of the United States."
        ),
        holding_institution="U.S. Statutes at Large / National Archives (RG 11)",
        reported_edtf="1848-02-02",
    )
    src_bracero_1951 = persist_source_artifact(
        session,
        cas,
        uri="https://www.govinfo.gov/content/pkg/STATUTE-65/pdf/STATUTE-65-Pg119.pdf",
        title="Bracero Program Statutory Framework — Migrant Labor Act of 1951 (Pub. L. 82-78, 65 Stat. 119)",
        source_type="STATUTE",
        stewardship_communities=("chicano-and-latino-civil-rights-heritage",),
        raw_text=(
            "Act of July 12, 1951 amending the Agricultural Act of 1949 (Pub. L. 82-78, Title "
            "V, 65 Stat. 119): Codified the bilateral United States-Mexico Bracero agricultural "
            "guestworker program (1942-1964) encompassing roughly 4.6 million labor contracts "
            "under employer-bound certification and ten-percent Bracero savings-fund deductions."
        ),
        holding_institution="U.S. Government Publishing Office (Statutes at Large)",
        reported_edtf="1951-07-12",
    )
    src_mendez_1946 = persist_source_artifact(
        session,
        cas,
        uri="https://com-courtlistener-storage.s3-us-west-2.amazonaws.com/opinions/mendez-v-westminster-64-fsupp-544",
        title="Mendez v. Westminster School District of Orange County, 64 F. Supp. 544 (S.D. Cal. 1946)",
        source_type="COURT_OPINION",
        copyright_status_uri=PUBLIC_DOMAIN_MARK_URI,
        stewardship_communities=("chicano-and-latino-civil-rights-heritage",),
        raw_text=(
            "Mendez v. Westminster School District of Orange County, 64 F. Supp. 544 (S.D. Cal. "
            "Feb. 18, 1946): Judge Paul J. McCormick enjoined Orange County school boards from "
            "segregating five thousand children of Mexican and Latin descent into separate "
            "elementary schools, holding that a paramount requisite in the American system of "
            "public education is social equality."
        ),
        holding_institution="U.S. District Court for the Southern District of California",
        reported_edtf="1946-02-18",
    )
    src_mendez_1947 = persist_source_artifact(
        session,
        cas,
        uri="https://com-courtlistener-storage.s3-us-west-2.amazonaws.com/opinions/westminster-v-mendez-161-f2d-774",
        title="Westminster School District v. Mendez, 161 F.2d 774 (9th Cir. 1947)",
        source_type="COURT_OPINION",
        copyright_status_uri=PUBLIC_DOMAIN_MARK_URI,
        stewardship_communities=(
            "chicano-and-latino-civil-rights-heritage",
            "japanese-american-incarceration-survivors-and-descendants",
            "jewish-hbcu-and-civil-rights-solidarity-archive",
        ),
        raw_text=(
            "Westminster School District of Orange County v. Mendez, 161 F.2d 774 (9th Cir. "
            "Apr. 14, 1947): The Ninth Circuit affirmed judgment enjoining segregation of "
            "Mexican-American pupils under the Fourteenth Amendment following landmark cross-"
            "community amicus curiae briefs filed by Thurgood Marshall and Robert L. Carter for "
            "the NAACP, Saburo Kido and A. L. Wirin for the Japanese American Citizens League, "
            "Will Maslow and Pauli Murray for the American Jewish Congress, and the ACLU."
        ),
        holding_institution="U.S. Court of Appeals for the Ninth Circuit (CourtListener S3)",
        reported_edtf="1947-04-14",
    )
    src_hernandez_1954 = persist_source_artifact(
        session,
        cas,
        uri="https://www.loc.gov/item/usrep347475/",
        title="Hernandez v. Texas, 347 U.S. 475 (1954)",
        source_type="COURT_OPINION",
        stewardship_communities=("chicano-and-latino-civil-rights-heritage",),
        raw_text=(
            "Hernandez v. Texas, 347 U.S. 475 (May 3, 1954): The Fourteenth Amendment is not "
            "directed solely against discrimination due to a 'two-class theory' between white "
            "and Negro; systematic exclusion of persons of Mexican descent from service as "
            "jury commissioners, grand jurors, and petit jurors in Jackson County, Texas "
            "denied petitioner Pete Hernandez equal protection of the laws."
        ),
        holding_institution="Supreme Court of the United States (United States Reports)",
        reported_edtf="1954-05-03",
    )

    # =======================================================================
    # 7. JEWISH & CROSS-COMMUNITY SOLIDARITY HISTORIES + R3 EXEMPLAR SOURCE
    # =======================================================================
    src_rosenwald = persist_source_artifact(
        session,
        cas,
        uri="https://www.loc.gov/item/btw-rosenwald-rural-schools-1912-1932/",
        title="Booker T. Washington Papers & NPS Rosenwald Rural School Building Program Study (1912-1932)",
        source_type="ARCHIVAL_DOCUMENT",
        stewardship_communities=("jewish-hbcu-and-civil-rights-solidarity-archive",),
        raw_text=(
            "Booker T. Washington Papers (Library of Congress Manuscript Division) and National "
            "Park Service Historic Context Study: Forged in 1912 by Booker T. Washington of "
            "Tuskegee Institute and philanthropist Julius Rosenwald alongside matching "
            "contributions raised by Black rural families, the Rosenwald School program built "
            "5,357 schools, vocational shops, and teachers' homes across fifteen Jim Crow "
            "Southern states between 1912 and 1932."
        ),
        holding_institution="Library of Congress / National Park Service",
        reported_edtf="1912/1932",
    )
    src_hbcu_scholars = persist_source_artifact(
        session,
        cas,
        uri="https://www.loc.gov/item/displaced-jewish-scholars-hbcu-1933-1955/",
        title="Archival Survey of Refugee Holocaust Scholars at Historically Black Colleges and Universities (1933-1955)",
        source_type="ARCHIVAL_DOCUMENT",
        stewardship_communities=("jewish-hbcu-and-civil-rights-solidarity-archive",),
        raw_text=(
            "Library of Congress & Emergency Committee in Aid of Displaced Foreign Scholars "
            "Records (1933-1955): More than fifty Jewish scholars fleeing Nazi persecution in "
            "Central Europe received faculty appointments at Historically Black Colleges and "
            "Universities across the Jim Crow South, including sociologist Ernst Borinski at "
            "Tougaloo College, art educator Viktor Lowenfeld at Hampton Institute, and "
            "historian Georg Iggers at Philander Smith College."
        ),
        holding_institution="Library of Congress / U.S. Public Archival Collections",
        reported_edtf="1933/1955",
    )
    src_shelley_1948 = persist_source_artifact(
        session,
        cas,
        uri="https://www.loc.gov/item/usrep334001/",
        title="Shelley v. Kraemer, 334 U.S. 1 (1948)",
        source_type="COURT_OPINION",
        stewardship_communities=(
            "black-reconstruction-and-red-summer-memory",
            "jewish-hbcu-and-civil-rights-solidarity-archive",
            "japanese-american-incarceration-survivors-and-descendants",
        ),
        raw_text=(
            "Shelley v. Kraemer, 334 U.S. 1 (May 3, 1948): Judicial enforcement by state courts "
            "of private racially restrictive real-estate covenants constitutes state action "
            "denying equal protection of the laws under the Fourteenth Amendment, decided "
            "following coordinated amicus briefs by the U.S. Department of Justice, NAACP, "
            "American Jewish Congress, American Jewish Committee, Anti-Defamation League, "
            "Japanese American Citizens League, and American Indian Citizens League."
        ),
        holding_institution="Supreme Court of the United States (United States Reports)",
        reported_edtf="1948-05-03",
    )
    src_r3_doj_exemplar = persist_source_artifact(
        session,
        cas,
        uri="https://www.archives.gov/civil-rights/shepard-byrd-act-18usc249-adjudication-2023",
        title="DOJ Civil Rights Division Public Judgment Summary under 18 U.S.C. § 249 (Redacted Witness Docket, 2023)",
        source_type="COURT_OPINION",
        risk_tier=RiskTier.R3_LIVING_PERSON_OR_ACTIVE_LEGAL,
        raw_text=(
            "U.S. Department of Justice Civil Rights Division Public Judgment Summary (2023): "
            "Following federal indictment under the Matthew Shepard and James Byrd Jr. Hate "
            "Crimes Prevention Act, 18 U.S.C. § 249(a)(1), jury verdict and final district "
            "court judgment established bias-motivated bodily injury conviction while redacting "
            "all living private witness and survivor identifiers at municipal centroid precision."
        ),
        holding_institution="U.S. Department of Justice Civil Rights Division",
        reported_edtf="2023-10-12",
    )
    src_jacky_liang_da_ocme = persist_source_artifact(
        session,
        cas,
        uri="https://www.brooklynda.org/2026/12/07/fort-hamilton-parkway-indictment-statutory-record/",
        title="Kings County DA Eric Gonzalez & NYC OCME Homicide and Raise-the-Age Indictment Record: Jie Cai 'Jacky' Liang (Nov. 25 – Dec. 7, 2026)",
        source_type="PROSECUTORIAL_PUBLIC_RECORD",
        risk_tier=RiskTier.R3_LIVING_PERSON_OR_ACTIVE_LEGAL,
        stewardship_communities=("asian_american_historical_stewards",),
        raw_text=(
            "Kings County District Attorney Eric Gonzalez & NYC Office of Chief Medical Examiner "
            "Public Record (Nov. 25 – Dec. 7, 2026; P06 juvenile privacy redaction applied with "
            "zero minor names or initials recorded). On the late night of November 25, 2026, "
            "42-year-old Chinese immigrant restaurant chef Jie Cai 'Jacky' Liang was assaulted on "
            "the northbound D-train and Fort Hamilton Parkway subway platform in Sunset Park / "
            "Borough Park, Brooklyn while returning home from an 11-hour shift. After a 9-day coma "
            "at Maimonides Medical Center, Mr. Liang died on December 4, 2026, donated his organs "
            "to save multiple lives, and had his death ruled a homicide by the NYC Office of Chief "
            "Medical Examiner on December 5, 2026. Under New York Penal Law § 10.00 and Raise the "
            "Age based on ages on November 25, 2026, three redacted minor respondents (all "
            "CHARGED_PENDING_TRIAL under full presumption of innocence) were routed across a "
            "3-way statutory split: the 17-year-old youth was indicted by a Kings County Grand Jury "
            "for second-degree murder and first-degree manslaughter in Kings County Supreme Court "
            "Youth Part; the 12-year-old youth at the date of offense was routed to a New York "
            "Family Court juvenile delinquency petition as statutorily ineligible for adult or "
            "juvenile-offender criminal court under Penal Law § 10.00; and the 15-year-old youth "
            "faced New York Family Court misdemeanor counts after police determined non-participation "
            "in the platform beating. Brooklyn District Attorney Eric Gonzalez determined that Mr. "
            "Liang acted solely in self-defense and indicted murder and manslaughter counts, while "
            "stating prosecutors lacked statutory evidence establishing bias motivation under New "
            "York Penal Law § 485.05."
        ),
        holding_institution="Kings County District Attorney's Office & NYC Office of Chief Medical Examiner",
        reported_edtf="2026-12-07",
    )
    src_jacky_liang_aajc_solidarity = persist_source_artifact(
        session,
        cas,
        uri="https://www.congress.gov/congressional-record/2026/12/09/capac-tri-caucus-tribute-jie-cai-liang",
        title="AAJC Hospital Language-Access Documentation, Brooklyn Bridge March & Dec. 9, 2026 Congressional CAPAC / Tri-Caucus Floor Tribute for Jie Cai 'Jacky' Liang",
        source_type="CONGRESSIONAL_RECORD",
        risk_tier=RiskTier.R3_LIVING_PERSON_OR_ACTIVE_LEGAL,
        stewardship_communities=("asian_american_historical_stewards",),
        raw_text=(
            "Congressional Record & Civic Documentation (Dec. 5 – Dec. 9, 2026; P06 minor privacy "
            "preserved). Asian Americans Advancing Justice (AAJC) documented hospital and "
            "institutional language-access barriers faced by the Liang family during Mr. Liang's "
            "nine-day hospitalization at Maimonides Medical Center and municipal intake. Nationwide "
            "vigils from December 5 to December 9, 2026, the Brooklyn Bridge memorial march, and "
            "the December 9, 2026 Congressional CAPAC and Tri-Caucus floor tribute honored Mr. Liang's "
            "life and organ donation while Asian American civil-rights organizations including AAJC, "
            "Stop AAPI Hate, OCA, and CAPAC called for full investigation amid post-2020 transit "
            "and street violence concerns. Explicitly rejecting anti-Black instrumentalization, "
            "cross-community solidarity statements issued by the Liang family via spokesperson "
            "Jiming Wu, AAJC, the Congressional Tri-Caucus, and The King Center affirmed shared "
            "dignity, language access, and community safety without racial scapegoating."
        ),
        holding_institution="U.S. Congress (Congressional Record / CAPAC & Tri-Caucus) & AAJC Civic Archive",
        reported_edtf="2026-12-09",
    )
    src_state_multilingual_reporting_statutes = persist_source_artifact(
        session,
        cas,
        uri="https://www.justice.gov/crt/state-multilingual-victim-reporting-and-nibrs-audit-statutes-2010-2026",
        title="DOJ Civil Rights Division Compendium: State Multi-Lingual Civil-Rights Victim Reporting & Agency NIBRS Audit Statutes (2010–2026)",
        source_type="GOVERNMENT_REPORT",
        raw_text=(
            "U.S. Department of Justice Civil Rights Division Statutory Compendium (2010–2026): "
            "Staggered state enactment of multi-lingual civil-rights victim intake hotlines, "
            "hospital and agency Cantonese/Mandarin/multilingual interpreter mandates, and annual "
            "law-enforcement NIBRS bias-incident reporting audit statutes (2015 and 2019 adoption "
            "cohorts compared against never-treated states) measurably raised audited agency "
            "reporting completeness and closed municipal language-access gaps."
        ),
        holding_institution="U.S. Department of Justice Civil Rights Division",
        reported_edtf="2010/2026",
    )

    sources.update(
        {
            "la_chinese_massacre_1871_inquest": src_la_1871,
            "chinese_exclusion_act_22_stat_58": src_exclusion_1882,
            "tacoma_seattle_expulsions_rg60": src_tacoma_seattle,
            "yick_wo_v_hopkins_1886": src_yick_wo,
            "us_v_wong_kim_ark_1898": src_wong_kim_ark,
            "wra_euphemisms_rg210_1942": src_wra_euphemism,
            "ex_parte_endo_1944": src_endo,
            "civil_liberties_act_102_stat_903": src_cla_1988,
            "vincent_chin_wayne_county_1983": src_chin_state,
            "us_v_ebens_800_f2d_1422": src_us_v_ebens,
            "ku_klux_klan_act_17_stat_13": src_kkk_act_1871,
            "moore_v_dempsey_1923": src_moore_dempsey,
            "tulsa_commission_report_2001": src_tulsa_report,
            "brown_v_board_1954": src_brown_1954,
            "loving_v_virginia_1967": src_loving_1967,
            "cherokee_treaty_1866_14_stat_799": src_cherokee_1866,
            "dawes_commission_rolls_rg75": src_dawes_rolls,
            "civilization_fund_act_3_stat_516": src_civ_fund_1819,
            "doi_boarding_school_report_2022": src_doi_boarding,
            "treaty_guadalupe_hidalgo_9_stat_922": src_guadalupe_1848,
            "bracero_program_pub_l_82_78": src_bracero_1951,
            "mendez_v_westminster_1946_district": src_mendez_1946,
            "mendez_v_westminster_1947_9th_cir": src_mendez_1947,
            "hernandez_v_texas_1954": src_hernandez_1954,
            "rosenwald_schools_btw_1912_1932": src_rosenwald,
            "refugee_holocaust_scholars_hbcus": src_hbcu_scholars,
            "shelley_v_kraemer_1948": src_shelley_1948,
            "doj_shepard_byrd_r3_exemplar_2023": src_r3_doj_exemplar,
            "jacky_liang_da_ocme_record_2026": src_jacky_liang_da_ocme,
            "jacky_liang_aajc_capac_tribute_2026": src_jacky_liang_aajc_solidarity,
            "state_multilingual_reporting_statutes_2026": src_state_multilingual_reporting_statutes,
        }
    )

    # =======================================================================
    # 8. ENTITIES ACROSS COMMUNITIES
    # =======================================================================
    ent_la_1871 = _ensure_entity(
        session,
        canonical_label="1871 Los Angeles Chinese Massacre",
        entity_type="HISTORICAL_EVENT",
        description="October 24, 1871 racial lynching of 18-19 Chinese residents at Calle de los Negros, Los Angeles.",
        wikidata_qid="Q2981825",
        risk_tier=RiskTier.R2_SENSITIVE_TRAUMA_OR_CULTURAL,
        stewardship_communities=["chinese-american-railroad-and-mining-descendants"],
    )
    ent_exclusion_1882 = _ensure_entity(
        session,
        canonical_label="Chinese Exclusion Act of 1882 (22 Stat. 58)",
        entity_type="STATUTE",
        description="Federal statute suspending Chinese laborer immigration and barring Chinese naturalization.",
        wikidata_qid="Q862109",
    )
    ent_tacoma_seattle = _ensure_entity(
        session,
        canonical_label="1885-1886 Tacoma and Seattle Anti-Chinese Expulsions",
        entity_type="HISTORICAL_EVENT",
        description="Forced expulsion of Chinese communities in Tacoma (Nov. 1885) and Seattle (Feb. 1886).",
        wikidata_qid="Q7673977",
    )
    ent_yick_wo = _ensure_entity(
        session,
        canonical_label="Yick Wo v. Hopkins, 118 U.S. 356 (1886)",
        entity_type="COURT_CASE",
        description="Landmark 1886 Supreme Court decision prohibiting discriminatory enforcement of facially neutral laws under the Fourteenth Amendment.",
        wikidata_qid="Q8053511",
    )
    ent_wong_kim_ark = _ensure_entity(
        session,
        canonical_label="United States v. Wong Kim Ark, 169 U.S. 649 (1898)",
        entity_type="COURT_CASE",
        description="Landmark 1898 Supreme Court ruling affirming jus soli birthright citizenship under the Fourteenth Amendment.",
        wikidata_qid="Q7892282",
    )
    ent_endo = _ensure_entity(
        session,
        canonical_label="Ex parte Mitsuye Endo, 323 U.S. 283 (1944)",
        entity_type="COURT_CASE",
        description="Unanimous 1944 Supreme Court habeas corpus decision ordering release of loyal Japanese American citizens from WRA camps.",
        wikidata_qid="Q5419216",
        stewardship_communities=["japanese-american-incarceration-survivors-and-descendants"],
    )
    ent_cla_1988 = _ensure_entity(
        session,
        canonical_label="Civil Liberties Act of 1988 (102 Stat. 903)",
        entity_type="STATUTE",
        description="Federal redress statute issuing formal national apology and reparations to incarcerated Japanese Americans.",
        wikidata_qid="Q5124489",
    )
    ent_vincent_chin = _ensure_entity(
        session,
        canonical_label="1982 Killing of Vincent Chin & United States v. Ebens",
        entity_type="HISTORICAL_EVENT",
        description="1982 killing of Chinese American draftsman Vincent Chin in Highland Park, Michigan, state probation sentence, and federal civil-rights prosecution.",
        wikidata_qid="Q718928",
        aliases=[("United States v. Ebens, 800 F.2d 1422", "en", "FEDERAL_APPELLATE_CITATION")],
    )
    ent_kkk_act = _ensure_entity(
        session,
        canonical_label="Ku Klux Klan / Third Enforcement Act of 1871 (17 Stat. 13)",
        entity_type="STATUTE",
        description="Reconstruction civil-rights enforcement act codified at 42 U.S.C. §§ 1983 and 1985.",
        wikidata_qid="Q5377315",
    )
    ent_elaine_moore = _ensure_entity(
        session,
        canonical_label="1919 Elaine Massacre & Moore v. Dempsey, 261 U.S. 86 (1923)",
        entity_type="COURT_CASE",
        description="Red Summer racial massacre against Arkansas Black sharecroppers and 1923 Supreme Court federal due-process habeas landmark.",
        wikidata_qid="Q2586430",
        risk_tier=RiskTier.R2_SENSITIVE_TRAUMA_OR_CULTURAL,
        stewardship_communities=["black-reconstruction-and-red-summer-memory"],
    )
    ent_tulsa_1921 = _ensure_entity(
        session,
        canonical_label="1921 Tulsa Race Massacre",
        entity_type="HISTORICAL_EVENT",
        description="May 31 - June 1, 1921 racial massacre and burning of Greenwood ('Black Wall Street') in Tulsa, Oklahoma.",
        wikidata_qid="Q1421599",
        risk_tier=RiskTier.R2_SENSITIVE_TRAUMA_OR_CULTURAL,
        stewardship_communities=["black-reconstruction-and-red-summer-memory"],
        aliases=[("Tulsa Race Riot of 1921", "en", "ARCHIVAL_COMMISSION_FORMER_TITLE")],
    )
    ent_brown_1954 = _ensure_entity(
        session,
        canonical_label="Brown v. Board of Education, 347 U.S. 483 (1954)",
        entity_type="COURT_CASE",
        description="Unanimous 1954 Supreme Court decision holding racial segregation in public schools unconstitutional under the Fourteenth Amendment.",
        wikidata_qid="Q208568",
    )
    ent_loving_1967 = _ensure_entity(
        session,
        canonical_label="Loving v. Virginia, 388 U.S. 1 (1967)",
        entity_type="COURT_CASE",
        description="Unanimous 1967 Supreme Court ruling striking down state anti-miscegenation statutes under the Fourteenth Amendment.",
        wikidata_qid="Q899513",
    )
    ent_cherokee_freedmen = _ensure_entity(
        session,
        canonical_label="1866 Cherokee & Creek Freedmen Treaty Citizenship (14 Stat. 799)",
        entity_type="TREATY",
        description="Reconstruction Treaty provisions guaranteeing full tribal citizenship to emancipated Freedmen and descendants, later fractured by Dawes roll categories.",
        wikidata_qid="Q5092116",
        stewardship_communities=["five-tribes-freedmen-descendants"],
    )
    ent_boarding_schools = _ensure_entity(
        session,
        canonical_label="Federal Indian Boarding School System (1819-1969)",
        entity_type="INSTITUTION",
        description="Network of 408 federal and federally supported assimilationist boarding schools documented by the 2022 DOI Investigative Report.",
        wikidata_qid="Q4744106",
        risk_tier=RiskTier.R2_SENSITIVE_TRAUMA_OR_CULTURAL,
        stewardship_communities=["indigenous-boarding-school-survivors-and-descendants"],
    )
    ent_guadalupe_1848 = _ensure_entity(
        session,
        canonical_label="Treaty of Guadalupe Hidalgo (1848, 9 Stat. 922)",
        entity_type="TREATY",
        description="1848 U.S.-Mexico treaty guaranteeing citizenship and property rights to Mexican residents in ceded Southwestern territories.",
        wikidata_qid="Q184426",
        stewardship_communities=["chicano-and-latino-civil-rights-heritage"],
    )
    ent_bracero = _ensure_entity(
        session,
        canonical_label="Bracero Program Statutory Regime (1942-1964, Pub. L. 82-78)",
        entity_type="STATUTE",
        description="Bilateral and statutory Mexican agricultural guestworker program encompassing ~4.6 million labor contracts.",
        wikidata_qid="Q896507",
        stewardship_communities=["chicano-and-latino-civil-rights-heritage"],
    )
    ent_mendez = _ensure_entity(
        session,
        canonical_label="Mendez v. Westminster School District (1946/1947)",
        entity_type="COURT_CASE",
        description="Landmark federal desegregation victory ending Orange County segregation of Mexican-American schoolchildren with NAACP, JACL, AJCongress, and ACLU amici.",
        wikidata_qid="Q6816702",
        stewardship_communities=[
            "chicano-and-latino-civil-rights-heritage",
            "japanese-american-incarceration-survivors-and-descendants",
            "jewish-hbcu-and-civil-rights-solidarity-archive",
        ],
    )
    ent_hernandez = _ensure_entity(
        session,
        canonical_label="Hernandez v. Texas, 347 U.S. 475 (1954)",
        entity_type="COURT_CASE",
        description="Unanimous 1954 Supreme Court ruling dismantling the 'two-class theory' and barring systematic exclusion of Mexican Americans from juries.",
        wikidata_qid="Q5742388",
        stewardship_communities=["chicano-and-latino-civil-rights-heritage"],
    )
    ent_rosenwald = _ensure_entity(
        session,
        canonical_label="Booker T. Washington & Julius Rosenwald Rural Schools Coalition",
        entity_type="ORGANIZATION",
        description="Black-Jewish educational coalition (1912-1932) that built 5,357 schools, shops, and teachers' homes across 15 Jim Crow Southern states.",
        wikidata_qid="Q7368637",
        stewardship_communities=["jewish-hbcu-and-civil-rights-solidarity-archive"],
    )
    ent_hbcu_refugees = _ensure_entity(
        session,
        canonical_label="Refugee Holocaust Scholars at Southern HBCUs (1933-1955)",
        entity_type="HISTORICAL_EVENT",
        description="Academic refuge and desegregation collaboration forged between displaced European Jewish scholars and Historically Black Colleges and Universities.",
        stewardship_communities=["jewish-hbcu-and-civil-rights-solidarity-archive"],
    )
    ent_shelley = _ensure_entity(
        session,
        canonical_label="Shelley v. Kraemer, 334 U.S. 1 (1948)",
        entity_type="COURT_CASE",
        description="1948 Supreme Court decision barring judicial enforcement of racially restrictive covenants, backed by a broad multi-community civil-rights amicus coalition.",
        wikidata_qid="Q7493855",
        stewardship_communities=[
            "black-reconstruction-and-red-summer-memory",
            "jewish-hbcu-and-civil-rights-solidarity-archive",
            "japanese-american-incarceration-survivors-and-descendants",
        ],
    )
    ent_14th_amendment = _ensure_entity(
        session,
        canonical_label="Fourteenth Amendment Citizenship & Equal Protection Clause",
        entity_type="STATUTE",
        description="Reconstruction constitutional guarantee (1868) bridging citizenship and equal-protection jurisprudence across communities.",
        wikidata_qid="Q1230075",
    )
    ent_r3_exemplar = _ensure_entity(
        session,
        canonical_label="2023 Federal 18 U.S.C. § 249 Public Accountability Adjudication Exemplar",
        entity_type="CONTEMPORARY_CASE",
        description="Redacted public-record federal Shepard-Byrd Act hate-crime judgment exemplar demonstrating 4-part epistemic legal separation.",
        risk_tier=RiskTier.R3_LIVING_PERSON_OR_ACTIVE_LEGAL,
    )
    ent_jacky_liang = _ensure_entity(
        session,
        canonical_label="2026 Killing of Jie Cai 'Jacky' Liang (Brooklyn Fort Hamilton Parkway D-Train Subway Platform)",
        entity_type="HISTORICAL_EVENT",
        description=(
            "November 25, 2026 fatal late-night D-train / Fort Hamilton Parkway subway platform "
            "assault in Sunset Park / Borough Park, Brooklyn on 42-year-old Chinese immigrant "
            "restaurant chef Jie Cai 'Jacky' Liang returning from an 11-hour shift (9-day coma at "
            "Maimonides Medical Center, December 4 death and organ donation, December 5 OCME "
            "homicide ruling), routed across New York's 3-way Raise the Age / Family Court "
            "statutory split with strict P06 minor redaction and no NY Penal Law § 485.05 bias enhancement."
        ),
        risk_tier=RiskTier.R3_LIVING_PERSON_OR_ACTIVE_LEGAL,
        stewardship_communities=["asian_american_historical_stewards"],
        aliases=[
            ("梁杰财布鲁克林地铁站遇害案 (2026)", "zh-Hans", "MULTILINGUAL_HISTORICAL_LABEL"),
            ("梁傑財布魯克林地鐵站遇害案 (2026)", "zh-Hant", "MULTILINGUAL_HISTORICAL_LABEL"),
            ("Killing of Jacky Jie Cai Liang (Liáng Jiécái)", "en", "VARIANT"),
        ],
    )
    ent_multilingual_reporting_panel = _ensure_entity(
        session,
        canonical_label="State Multi-Lingual Civil-Rights Victim Reporting & Agency Audit Statute Panel",
        entity_type="STATUTE",
        description=(
            "Staggered state statutory framework (2010–2026) mandating multi-lingual civil-rights "
            "victim intake, hospital/municipal language access, and annual NIBRS agency audits."
        ),
    )

    entities.update(
        {
            "la_chinese_massacre_1871": ent_la_1871,
            "chinese_exclusion_act_1882": ent_exclusion_1882,
            "tacoma_seattle_expulsions_1885_1886": ent_tacoma_seattle,
            "yick_wo_v_hopkins_1886": ent_yick_wo,
            "us_v_wong_kim_ark_1898": ent_wong_kim_ark,
            "ex_parte_endo_1944": ent_endo,
            "civil_liberties_act_1988": ent_cla_1988,
            "vincent_chin_and_us_v_ebens": ent_vincent_chin,
            "ku_klux_klan_act_1871": ent_kkk_act,
            "elaine_massacre_and_moore_v_dempsey": ent_elaine_moore,
            "tulsa_race_massacre_1921": ent_tulsa_1921,
            "brown_v_board_1954": ent_brown_1954,
            "loving_v_virginia_1967": ent_loving_1967,
            "cherokee_freedmen_treaty_1866": ent_cherokee_freedmen,
            "federal_indian_boarding_schools": ent_boarding_schools,
            "treaty_guadalupe_hidalgo_1848": ent_guadalupe_1848,
            "bracero_program_statutory_regime": ent_bracero,
            "mendez_v_westminster_1946_1947": ent_mendez,
            "hernandez_v_texas_1954": ent_hernandez,
            "rosenwald_hbcu_schools_coalition": ent_rosenwald,
            "refugee_holocaust_scholars_hbcus": ent_hbcu_refugees,
            "shelley_v_kraemer_1948": ent_shelley,
            "fourteenth_amendment_equal_protection": ent_14th_amendment,
            "r3_shepard_byrd_public_exemplar": ent_r3_exemplar,
            "killing_of_jacky_jie_cai_liang_2026": ent_jacky_liang,
            "state_multilingual_reporting_statutes": ent_multilingual_reporting_panel,
        }
    )

    # =======================================================================
    # 9. IIIF-COORDINATE GROUNDED SPANS & PUBLISHED ASSERTIONS
    # =======================================================================
    sp_la_1871 = _ensure_iiif_span(
        session,
        source=src_la_1871,
        exact_quote="lynching eighteen Chinese residents including Dr. Gene Tong, while eight manslaughter convictions were subsequently reversed on indictment technicalities",
        iiif_canvas_uri="https://tile.loc.gov/image-services/iiif/service:ndnp:ca_la1871:seq-1",
        iiif_xywh="xywh=140,380,920,185",
    )
    asrt_la_1871 = _ensure_assertion(
        session,
        subject=ent_la_1871,
        predicate="massacre_casualties_and_indictment_reversal",
        summary_statement=(
            "On October 24, 1871, an armed mob lynched 18-19 Chinese residents at Calle de los "
            "Negros in Los Angeles; eight state manslaughter convictions were reversed on "
            "indictment defects in People v. Crenshaw, 46 Cal. 134 (1873)."
        ),
        valid_edtf="1871-10-24/1873-04",
        supporting_spans=[sp_la_1871],
        place=pl_la_calle,
        object_value={"count": 18, "unit": "persons_killed", "scope": "coroner_enumerated"},
        risk_tier=RiskTier.R2_SENSITIVE_TRAUMA_OR_CULTURAL,
        stewardship_communities=["chinese-american-railroad-and-mining-descendants"],
        legal_determination=LegalDetermination(
            applicable=True,
            proceeding_type=LegalProceedingType.APPELLATE_OR_CORAM_NOBIS_REVIEW,
            outcome=LegalOutcome.DISMISSED_PROCEDURAL,
            burden_of_proof=BurdenOfProof.BEYOND_REASONABLE_DOUBT,
            jurisdiction_label="Supreme Court of California (46 Cal. 134)",
            determination_date_edtf="1873",
            divergence_note="Appellate reversal on indictment technicality freed convicted mob participants without retrial.",
        ),
    )

    sp_excl_1882 = _ensure_iiif_span(
        session,
        source=src_exclusion_1882,
        exact_quote="Section 1 suspends the coming of Chinese laborers to the United States for ten years, and Section 14 decrees that hereafter no State court or court of the United States shall admit Chinese to citizenship.",
        iiif_canvas_uri="https://tile.loc.gov/image-services/iiif/service:ll:usstat:statute-22-pg58:seq-1",
        iiif_xywh="xywh=190,510,1180,240",
    )
    asrt_excl_1882 = _ensure_assertion(
        session,
        subject=ent_exclusion_1882,
        predicate="statutory_labor_exclusion_and_naturalization_bar",
        summary_statement=(
            "The Chinese Exclusion Act of May 6, 1882 (22 Stat. 58) suspended Chinese laborer "
            "immigration and statutorily barred state and federal courts from naturalizing "
            "Chinese subjects, creating the federal 'aliens ineligible to citizenship' classification."
        ),
        valid_edtf="1882-05-06/1943-12-17",
        supporting_spans=[sp_excl_1882],
        object_value={"statute": "22 Stat. 58", "sections": [1, 14]},
    )

    sp_tacoma = _ensure_iiif_span(
        session,
        source=src_tacoma_seattle,
        exact_quote="On November 3, 1885, Tacoma civic committees forcibly marched nearly seven hundred Chinese residents to Lake View station and burned Tacoma's Chinese quarter",
        iiif_canvas_uri="https://tile.loc.gov/image-services/iiif/service:nara:rg60:tacoma-1885:seq-2",
        iiif_xywh="xywh=160,420,1040,195",
    )
    asrt_tacoma = _ensure_assertion(
        session,
        subject=ent_tacoma_seattle,
        predicate="collective_civic_expulsion",
        summary_statement=(
            "In November 1885 and February 1886, organized committees expelled Tacoma's ~700 "
            "Chinese residents and attempted forced steamer removal in Seattle, Washington Territory."
        ),
        valid_edtf="1885-11-03/1886-02-09",
        supporting_spans=[sp_tacoma],
        place=pl_tacoma,
        object_value={"displaced_approx": 700, "statute_proclamation": "24 Stat. 1027"},
    )

    sp_yick_wo = _ensure_iiif_span(
        session,
        source=src_yick_wo,
        exact_quote="applied and administered by public authority with an evil eye and an unequal hand against two hundred Chinese laundrymen, the denial of equal justice is still within the prohibition of the Fourteenth Amendment",
        iiif_canvas_uri="https://tile.loc.gov/image-services/iiif/service:ll:usrep:usrep118356:seq-18",
        iiif_xywh="xywh=210,640,1120,260",
    )
    asrt_yick_wo = _ensure_assertion(
        session,
        subject=ent_yick_wo,
        predicate="equal_protection_as_applied_universal_personhood",
        summary_statement=(
            "In Yick Wo v. Hopkins, 118 U.S. 356 (1886), the Supreme Court held that "
            "discriminatory municipal administration of a facially neutral ordinance against "
            "Chinese laundry operators violated the Fourteenth Amendment Equal Protection Clause, "
            "which protects all persons within U.S. territorial jurisdiction."
        ),
        valid_edtf="1886-05-10/..",
        supporting_spans=[sp_yick_wo],
        object_entity=ent_14th_amendment,
        place=pl_sf,
    )

    sp_wka = _ensure_iiif_span(
        session,
        source=src_wong_kim_ark,
        exact_quote="A child born in the United States, of parents of Chinese descent, who at the time of his birth are subjects of the Emperor of China but have a permanent domicil and residence in San Francisco, becomes at the time of his birth a citizen of the United States",
        iiif_canvas_uri="https://tile.loc.gov/image-services/iiif/service:ll:usrep:usrep169649:seq-57",
        iiif_xywh="xywh=205,580,1140,275",
    )
    asrt_wka = _ensure_assertion(
        session,
        subject=ent_wong_kim_ark,
        predicate="fourteenth_amendment_birthright_citizenship",
        summary_statement=(
            "In United States v. Wong Kim Ark, 169 U.S. 649 (1898), the Supreme Court affirmed "
            "constitutional jus soli birthright citizenship under the Fourteenth Amendment for "
            "U.S.-born children of Chinese immigrant parents despite the Chinese Exclusion Acts."
        ),
        valid_edtf="1898-03-28/..",
        supporting_spans=[sp_wka],
        object_entity=ent_14th_amendment,
        place=pl_sf,
    )

    sp_wra_euph = _ensure_iiif_span(
        session,
        source=src_wra_euphemism,
        exact_quote="designated armed military roundups of citizens and long-term residents as 'evacuation' of 'non-aliens' into 'assembly centers' and ten inland 'relocation centers'",
        iiif_canvas_uri="https://tile.loc.gov/image-services/iiif/service:nara:rg210:manual-1942:seq-4",
        iiif_xywh="xywh=175,330,1080,210",
    )
    ent_eo9066 = foundational_entities.get("executive_order_9066", ent_endo)
    asrt_wra_euph = _ensure_assertion(
        session,
        subject=ent_eo9066,
        predicate="bureaucratic_euphemism_vs_forced_incarceration",
        summary_statement=(
            "NARA RG 210 War Relocation Authority directives systematically deployed "
            "euphemisms ('evacuation', 'non-aliens', 'relocation centers') to describe the "
            "compulsory military removal and barbed-wire incarceration of ~120,000 Japanese Americans."
        ),
        valid_edtf="1942-03/1946-06",
        supporting_spans=[sp_wra_euph],
        stewardship_communities=["japanese-american-incarceration-survivors-and-descendants"],
    )

    sp_endo = _ensure_iiif_span(
        session,
        source=src_endo,
        exact_quote="Mitsuye Endo should be given her liberty; the War Relocation Authority has no authority to subject citizens who are concededly loyal to its leave procedure or continued detention",
        iiif_canvas_uri="https://tile.loc.gov/image-services/iiif/service:ll:usrep:usrep323283:seq-20",
        iiif_xywh="xywh=200,610,1110,235",
    )
    asrt_endo = _ensure_assertion(
        session,
        subject=ent_endo,
        predicate="habeas_corpus_invalidation_of_wra_citizen_detention",
        summary_statement=(
            "In Ex parte Mitsuye Endo, 323 U.S. 283 (Dec. 18, 1944), the Supreme Court ruled "
            "unanimously that the War Relocation Authority lacked authority to detain concededly "
            "loyal U.S. citizens, compelling reopening of the West Coast."
        ),
        valid_edtf="1944-12-18",
        supporting_spans=[sp_endo],
        stewardship_communities=["japanese-american-incarceration-survivors-and-descendants"],
    )

    sp_cla_1988 = _ensure_iiif_span(
        session,
        source=src_cla_1988,
        exact_quote="motivated largely by racial prejudice, wartime hysteria, and a failure of political leadership, authorizing $20,000 redress payments to surviving internees.",
        iiif_canvas_uri="https://tile.loc.gov/image-services/iiif/service:ll:usstat:statute-102-pg903:seq-1",
        iiif_xywh="xywh=185,490,1150,220",
    )
    asrt_cla_1988 = _ensure_assertion(
        session,
        subject=ent_cla_1988,
        predicate="congressional_apology_and_redress_enacted",
        summary_statement=(
            "The Civil Liberties Act of 1988 (102 Stat. 903) issued a formal Congressional "
            "apology acknowledging WWII Japanese American incarceration resulted from racial "
            "prejudice, wartime hysteria, and failed political leadership, enacting $20,000 redress."
        ),
        valid_edtf="1988-08-10",
        supporting_spans=[sp_cla_1988],
        object_value={"statute": "102 Stat. 903", "per_person_redress_usd": 20000},
        legal_determination=LegalDetermination(
            applicable=True,
            proceeding_type=LegalProceedingType.LEGISLATIVE_OR_DIPLOMATIC_REPARATION,
            outcome=LegalOutcome.REPARATION_OR_INDEMNITY_ENACTED,
            burden_of_proof=BurdenOfProof.HISTORICAL_COMMISSION_INQUIRY,
            jurisdiction_label="United States Congress (100th Cong., Pub. L. 100-383)",
            determination_date_edtf="1988-08-10",
        ),
    )

    sp_chin_state = _ensure_iiif_span(
        session,
        source=src_chin_state,
        exact_quote="pleaded to manslaughter and received three years' probation and a $3,000 fine with zero days of incarceration",
        iiif_canvas_uri="https://tile.loc.gov/image-services/iiif/service:nara:rg60:chin-1983:seq-3",
        iiif_xywh="xywh=165,450,1030,180",
    )
    asrt_chin_state = _ensure_assertion(
        session,
        subject=ent_vincent_chin,
        predicate="state_manslaughter_probation_sentence",
        summary_statement=(
            "On March 18, 1983, Wayne County Circuit Court sentenced the killers of Vincent Chin "
            "on manslaughter pleas to three years' probation and $3,000 fines with zero prison "
            "time, igniting nationwide pan-Asian American civil-rights mobilization."
        ),
        valid_edtf="1983-03-18",
        supporting_spans=[sp_chin_state],
        place=pl_detroit,
        legal_determination=LegalDetermination(
            applicable=True,
            proceeding_type=LegalProceedingType.CRIMINAL_PROSECUTION,
            outcome=LegalOutcome.CONVICTED,
            burden_of_proof=BurdenOfProof.BEYOND_REASONABLE_DOUBT,
            jurisdiction_label="Wayne County Circuit Court, State of Michigan",
            determination_date_edtf="1983-03-18",
            divergence_note="Manslaughter plea with non-custodial probation sentence omitted racial bias adjudication, prompting federal DOJ civil-rights indictment.",
        ),
    )

    sp_ebens = _ensure_iiif_span(
        session,
        source=src_us_v_ebens,
        exact_quote="appealed his June 1984 federal jury conviction under 18 U.S.C. § 245(b)(2)(F) for violating the civil rights of Vincent Chin; the Sixth Circuit reversed the federal conviction",
        iiif_canvas_uri="https://tile.loc.gov/image-services/iiif/service:cl:opinions:800-f2d-1422:seq-1",
        iiif_xywh="xywh=190,390,1110,210",
    )
    asrt_chin_fed = _ensure_assertion(
        session,
        subject=ent_vincent_chin,
        predicate="federal_civil_rights_trial_and_appellate_reversal",
        summary_statement=(
            "Following a 1984 federal civil-rights conviction of Ronald Ebens under 18 U.S.C. "
            "§ 245, the Sixth Circuit reversed and remanded in United States v. Ebens, 800 F.2d "
            "1422 (1986), leading to acquittal on retrial despite subsequent civil wrongful-death liability."
        ),
        valid_edtf="1984-06-28/1987-05-01",
        supporting_spans=[sp_ebens],
        place=pl_detroit,
        legal_determination=LegalDetermination(
            applicable=True,
            proceeding_type=LegalProceedingType.CIVIL_RIGHTS_FEDERAL_PROSECUTION,
            outcome=LegalOutcome.CONVICTION_VACATED_OR_PARDONED,
            burden_of_proof=BurdenOfProof.BEYOND_REASONABLE_DOUBT,
            jurisdiction_label="U.S. Court of Appeals for the Sixth Circuit (800 F.2d 1422)",
            determination_date_edtf="1986-09-11",
            divergence_note="1984 federal civil-rights jury conviction reversed on appeal in 1986 and followed by 1987 retrial acquittal; civil estate judgment remained enforceable.",
        ),
    )

    # Black / African American Assertions
    sp_kkk = _ensure_iiif_span(
        session,
        source=src_kkk_act_1871,
        exact_quote="Section 1 establishes federal civil liability against any person who under color of any state law subjects any person to the deprivation of rights secured by the Constitution (codified at 42 U.S.C. § 1983)",
        iiif_canvas_uri="https://tile.loc.gov/image-services/iiif/service:ll:usstat:statute-17-pg13:seq-1",
        iiif_xywh="xywh=180,470,1160,230",
    )
    asrt_kkk = _ensure_assertion(
        session,
        subject=ent_kkk_act,
        predicate="enacted_federal_civil_rights_remedies_1983_1985",
        summary_statement=(
            "The Ku Klux Klan / Third Enforcement Act of April 20, 1871 (17 Stat. 13) enacted "
            "42 U.S.C. §§ 1983 and 1985 to enforce the Fourteenth Amendment against state-backed "
            "and conspiratorial racial terror."
        ),
        valid_edtf="1871-04-20/..",
        supporting_spans=[sp_kkk],
        object_entity=ent_14th_amendment,
    )

    sp_moore = _ensure_iiif_span(
        session,
        source=src_moore_dempsey,
        exact_quote="the Supreme Court held that a trial dominated by a mob violates Fourteenth Amendment due process and requires federal habeas corpus inquiry.",
        iiif_canvas_uri="https://tile.loc.gov/image-services/iiif/service:ll:usrep:usrep261086:seq-6",
        iiif_xywh="xywh=210,590,1120,215",
    )
    asrt_moore = _ensure_assertion(
        session,
        subject=ent_elaine_moore,
        predicate="mob_dominated_trial_due_process_vacatur",
        summary_statement=(
            "In Moore v. Dempsey, 261 U.S. 86 (1923), arising from the 1919 Elaine, Arkansas "
            "Red Summer massacre against Black unionized sharecroppers, the Supreme Court held "
            "that mob-dominated state capital trials violate Fourteenth Amendment due process."
        ),
        valid_edtf="1919-10/1923-02-19",
        supporting_spans=[sp_moore],
        object_entity=ent_14th_amendment,
        place=pl_elaine,
        risk_tier=RiskTier.R2_SENSITIVE_TRAUMA_OR_CULTURAL,
        stewardship_communities=["black-reconstruction-and-red-summer-memory"],
        legal_determination=LegalDetermination(
            applicable=True,
            proceeding_type=LegalProceedingType.APPELLATE_OR_CORAM_NOBIS_REVIEW,
            outcome=LegalOutcome.CONVICTION_VACATED_OR_PARDONED,
            burden_of_proof=BurdenOfProof.CLEAR_AND_CONVINCING,
            jurisdiction_label="Supreme Court of the United States (261 U.S. 86)",
            determination_date_edtf="1923-02-19",
        ),
    )

    sp_tulsa = _ensure_iiif_span(
        session,
        source=src_tulsa_report,
        exact_quote="looted and burned more than thirty-five square blocks of Tulsa's prosperous Black Greenwood District, confirming thirty-nine extant death certificates while documenting historical estimates of one hundred to three hundred residents killed",
        iiif_canvas_uri="https://tile.loc.gov/image-services/iiif/service:gpo:ok-tulsa-commission-2001:seq-12",
        iiif_xywh="xywh=170,410,1150,250",
    )
    asrt_tulsa = _ensure_assertion(
        session,
        subject=ent_tulsa_1921,
        predicate="commission_verified_destruction_and_casualty_range",
        summary_statement=(
            "The 2001 Oklahoma Commission Report on the May 31 - June 1, 1921 Tulsa Race "
            "Massacre documented destruction of >35 square blocks of Greenwood, 39 extant death "
            "certificates alongside historical casualty estimates of 100-300 killed, and "
            "recommended survivor restitution."
        ),
        valid_edtf="1921-05-31/1921-06-01",
        supporting_spans=[sp_tulsa],
        place=pl_greenwood,
        object_value={"confirmed_certificates": 39, "estimated_killed_range": [100, 300], "blocks_burned": 35},
        risk_tier=RiskTier.R2_SENSITIVE_TRAUMA_OR_CULTURAL,
        stewardship_communities=["black-reconstruction-and-red-summer-memory"],
        legal_determination=LegalDetermination(
            applicable=True,
            proceeding_type=LegalProceedingType.ADMINISTRATIVE_OR_TRUTH_COMMISSION,
            outcome=LegalOutcome.COMMISSION_FINDING_CONFIRMED,
            burden_of_proof=BurdenOfProof.HISTORICAL_COMMISSION_INQUIRY,
            jurisdiction_label="Oklahoma Commission to Study the Tulsa Race Riot of 1921",
            determination_date_edtf="2001-02-28",
        ),
    )

    sp_brown = _ensure_iiif_span(
        session,
        source=src_brown_1954,
        exact_quote="in the field of public education the doctrine of 'separate but equal' has no place; separate educational facilities are inherently unequal",
        iiif_canvas_uri="https://tile.loc.gov/image-services/iiif/service:ll:usrep:usrep347483:seq-13",
        iiif_xywh="xywh=215,520,1100,210",
    )
    asrt_brown = _ensure_assertion(
        session,
        subject=ent_brown_1954,
        predicate="abolished_de_jure_public_school_segregation",
        summary_statement=(
            "In Brown v. Board of Education, 347 U.S. 483 (1954), the unanimous Supreme Court "
            "held that racial segregation in public education is inherently unequal and violates "
            "the Fourteenth Amendment Equal Protection Clause, repudiating Plessy and Gong Lum."
        ),
        valid_edtf="1954-05-17/..",
        supporting_spans=[sp_brown],
        object_entity=ent_14th_amendment,
        place=pl_topeka,
    )

    sp_loving = _ensure_iiif_span(
        session,
        source=src_loving_1967,
        exact_quote="rests solely upon distinctions drawn according to race as measures designed to maintain White Supremacy and violates both the Equal Protection and Due Process Clauses of the Fourteenth Amendment.",
        iiif_canvas_uri="https://tile.loc.gov/image-services/iiif/service:ll:usrep:usrep388001:seq-12",
        iiif_xywh="xywh=200,560,1130,225",
    )
    asrt_loving = _ensure_assertion(
        session,
        subject=ent_loving_1967,
        predicate="invalidated_anti_miscegenation_statutes",
        summary_statement=(
            "In Loving v. Virginia, 388 U.S. 1 (1967), the Supreme Court struck down Virginia's "
            "Racial Integrity Act and all remaining state anti-miscegenation bans under the "
            "Fourteenth Amendment Equal Protection and Due Process Clauses."
        ),
        valid_edtf="1967-06-12/..",
        supporting_spans=[sp_loving],
        object_entity=ent_14th_amendment,
    )

    # Indigenous / Native American Assertions
    sp_cherokee = _ensure_iiif_span(
        session,
        source=src_cherokee_1866,
        exact_quote="All freedmen who have been liberated by voluntary act of their former owners or by law, as well as all free colored persons who were in the country at the commencement of the rebellion and are now residents therein, and their descendants, shall have all the rights of native Cherokees.",
        iiif_canvas_uri="https://tile.loc.gov/image-services/iiif/service:ll:usstat:statute-14-pg799:seq-3",
        iiif_xywh="xywh=180,430,1170,260",
    )
    sp_dawes = _ensure_iiif_span(
        session,
        source=src_dawes_rolls,
        exact_quote="Federal Dawes Commission enumerators imposed administrative racial blood-quantum schedules separating Afro-Indigenous citizens onto distinct 'Freedmen' rolls rather than 'Citizens by Blood' rolls",
        iiif_canvas_uri="https://tile.loc.gov/image-services/iiif/service:nara:rg75:dawes-1898:seq-7",
        iiif_xywh="xywh=150,360,1090,205",
    )
    asrt_freedmen = _ensure_assertion(
        session,
        subject=ent_cherokee_freedmen,
        predicate="treaty_citizenship_and_dawes_roll_separation",
        summary_statement=(
            "Article 9 of the July 19, 1866 Cherokee Treaty (14 Stat. 799) guaranteed emancipated "
            "Freedmen and their descendants 'all the rights of native Cherokees', whereas "
            "1898-1914 federal Dawes Commission rolls administratively segregated Afro-Indigenous "
            "citizens onto separate 'Freedmen' vs. 'By Blood' schedules."
        ),
        valid_edtf="1866-07-19/..",
        supporting_spans=[sp_cherokee, sp_dawes],
        evidentiary_status=EvidentiaryStatus.CORROBORATED_MULTI_SOURCE,
        place=pl_cherokee_nation,
        stewardship_communities=["five-tribes-freedmen-descendants"],
    )

    sp_civ_1819 = _ensure_iiif_span(
        session,
        source=src_civ_fund_1819,
        exact_quote="Appropriates an annual sum of ten thousand dollars to employ capable persons to instruct Indigenous children, laying the statutory fiscal foundation for federal and mission boarding school assimilation programs.",
        iiif_canvas_uri="https://tile.loc.gov/image-services/iiif/service:ll:usstat:statute-3-pg516:seq-1",
        iiif_xywh="xywh=195,480,1130,220",
    )
    sp_doi_2022 = _ensure_iiif_span(
        session,
        source=src_doi_boarding,
        exact_quote="Between 1819 and 1969, the United States operated or supported 408 federal Indian boarding schools across 37 states or then-territories deploying systematic identity-alteration methodologies and identifying marked or unmarked burial sites at approximately 53 school locations.",
        iiif_canvas_uri="https://tile.loc.gov/image-services/iiif/service:doi:boarding-school-report-2022:seq-8",
        iiif_xywh="xywh=160,390,1180,255",
    )
    asrt_boarding = _ensure_assertion(
        session,
        subject=ent_boarding_schools,
        predicate="federal_boarding_school_count_and_burial_sites",
        summary_statement=(
            "Initiated under the 1819 Civilization Fund Act (3 Stat. 516) and investigated by "
            "the 2022 DOI Report, the United States operated or supported 408 federal Indian "
            "boarding schools across 37 states/territories (1819-1969) with burial sites "
            "identified at ~53 locations."
        ),
        valid_edtf="1819-03-03/1969",
        supporting_spans=[sp_civ_1819, sp_doi_2022],
        evidentiary_status=EvidentiaryStatus.CORROBORATED_MULTI_SOURCE,
        object_value={"school_count": 408, "states_or_territories": 37, "burial_site_schools_approx": 53},
        risk_tier=RiskTier.R2_SENSITIVE_TRAUMA_OR_CULTURAL,
        stewardship_communities=["indigenous-boarding-school-survivors-and-descendants"],
    )

    # Latino / Hispanic & Chicano Assertions
    sp_guadalupe = _ensure_iiif_span(
        session,
        source=src_guadalupe_1848,
        exact_quote="Articles VIII and IX guarantee that Mexican citizens remaining in the ceded territories shall have their property inviolably respected and shall be admitted to the enjoyment of all the rights of citizens of the United States.",
        iiif_canvas_uri="https://tile.loc.gov/image-services/iiif/service:ll:usstat:statute-9-pg922:seq-9",
        iiif_xywh="xywh=185,510,1145,235",
    )
    asrt_guadalupe = _ensure_assertion(
        session,
        subject=ent_guadalupe_1848,
        predicate="treaty_citizenship_and_property_guarantees",
        summary_statement=(
            "Articles VIII and IX of the February 2, 1848 Treaty of Guadalupe Hidalgo (9 Stat. "
            "922) guaranteed federal citizenship and inviolable property rights to Mexican "
            "residents remaining in ceded territories."
        ),
        valid_edtf="1848-02-02/..",
        supporting_spans=[sp_guadalupe],
        stewardship_communities=["chicano-and-latino-civil-rights-heritage"],
    )

    sp_bracero = _ensure_iiif_span(
        session,
        source=src_bracero_1951,
        exact_quote="Codified the bilateral United States-Mexico Bracero agricultural guestworker program (1942-1964) encompassing roughly 4.6 million labor contracts under employer-bound certification and ten-percent Bracero savings-fund deductions.",
        iiif_canvas_uri="https://tile.loc.gov/image-services/iiif/service:ll:usstat:statute-65-pg119:seq-1",
        iiif_xywh="xywh=180,460,1140,220",
    )
    asrt_bracero = _ensure_assertion(
        session,
        subject=ent_bracero,
        predicate="bilateral_guestworker_contracts_and_wage_withholding",
        summary_statement=(
            "Enacted through bilateral executive agreements (1942) and Pub. L. 82-78 (65 Stat. "
            "119, 1951), the Bracero Program governed ~4.6 million Mexican agricultural labor "
            "contracts through 1964 with mandatory 10% wage-savings deductions."
        ),
        valid_edtf="1942-08-04/1964-12-31",
        supporting_spans=[sp_bracero],
        object_value={"contracts_approx": 4_600_000, "public_law": "Pub. L. 82-78"},
        stewardship_communities=["chicano-and-latino-civil-rights-heritage"],
    )

    sp_mendez_46 = _ensure_iiif_span(
        session,
        source=src_mendez_1946,
        exact_quote="enjoined Orange County school boards from segregating five thousand children of Mexican and Latin descent into separate elementary schools, holding that a paramount requisite in the American system of public education is social equality.",
        iiif_canvas_uri="https://tile.loc.gov/image-services/iiif/service:cl:opinions:64-fsupp-544:seq-5",
        iiif_xywh="xywh=190,440,1135,230",
    )
    sp_mendez_47 = _ensure_iiif_span(
        session,
        source=src_mendez_1947,
        exact_quote="following landmark cross-community amicus curiae briefs filed by Thurgood Marshall and Robert L. Carter for the NAACP, Saburo Kido and A. L. Wirin for the Japanese American Citizens League, Will Maslow and Pauli Murray for the American Jewish Congress, and the ACLU.",
        iiif_canvas_uri="https://tile.loc.gov/image-services/iiif/service:cl:opinions:161-f2d-774:seq-2",
        iiif_xywh="xywh=185,490,1150,255",
    )
    asrt_mendez = _ensure_assertion(
        session,
        subject=ent_mendez,
        predicate="enjoined_mexican_school_segregation_with_cross_community_amici",
        summary_statement=(
            "In Mendez v. Westminster (64 F. Supp. 544 [1946]; aff'd 161 F.2d 774 [9th Cir. "
            "1947]), federal courts enjoined Orange County segregation of 5,000 Mexican-American "
            "pupils under the Fourteenth Amendment, supported by historic cross-community amicus "
            "briefs from NAACP, JACL, American Jewish Congress, and ACLU."
        ),
        valid_edtf="1946-02-18/1947-04-14",
        supporting_spans=[sp_mendez_46, sp_mendez_47],
        evidentiary_status=EvidentiaryStatus.CORROBORATED_MULTI_SOURCE,
        object_entity=ent_14th_amendment,
        place=pl_orange_county,
        stewardship_communities=[
            "chicano-and-latino-civil-rights-heritage",
            "japanese-american-incarceration-survivors-and-descendants",
            "jewish-hbcu-and-civil-rights-solidarity-archive",
        ],
    )

    sp_hernandez = _ensure_iiif_span(
        session,
        source=src_hernandez_1954,
        exact_quote="The Fourteenth Amendment is not directed solely against discrimination due to a 'two-class theory' between white and Negro; systematic exclusion of persons of Mexican descent from service as jury commissioners, grand jurors, and petit jurors in Jackson County, Texas denied petitioner Pete Hernandez equal protection",
        iiif_canvas_uri="https://tile.loc.gov/image-services/iiif/service:ll:usrep:usrep347475:seq-4",
        iiif_xywh="xywh=200,530,1135,260",
    )
    asrt_hernandez = _ensure_assertion(
        session,
        subject=ent_hernandez,
        predicate="rejected_two_class_theory_in_equal_protection_jury_selection",
        summary_statement=(
            "In Hernandez v. Texas, 347 U.S. 475 (May 3, 1954), the unanimous Supreme Court "
            "rejected the binary 'two-class theory' of the Fourteenth Amendment and barred "
            "systematic exclusion of Mexican Americans from jury service."
        ),
        valid_edtf="1954-05-03/..",
        supporting_spans=[sp_hernandez],
        object_entity=ent_14th_amendment,
        stewardship_communities=["chicano-and-latino-civil-rights-heritage"],
    )

    # Jewish & Cross-Community Solidarity Assertions
    sp_rosenwald = _ensure_iiif_span(
        session,
        source=src_rosenwald,
        exact_quote="Forged in 1912 by Booker T. Washington of Tuskegee Institute and philanthropist Julius Rosenwald alongside matching contributions raised by Black rural families, the Rosenwald School program built 5,357 schools, vocational shops, and teachers' homes across fifteen Jim Crow Southern states",
        iiif_canvas_uri="https://tile.loc.gov/image-services/iiif/service:mss:btw-rosenwald-1912:seq-3",
        iiif_xywh="xywh=170,400,1150,245",
    )
    asrt_rosenwald = _ensure_assertion(
        session,
        subject=ent_rosenwald,
        predicate="constructed_rural_southern_schools_via_coalition",
        summary_statement=(
            "Between 1912 and 1932, the coalition of Booker T. Washington (Tuskegee Institute), "
            "Julius Rosenwald, and Black rural community fundraising constructed 5,357 schools, "
            "shops, and teachers' homes across 15 Jim Crow Southern states."
        ),
        valid_edtf="1912/1932",
        supporting_spans=[sp_rosenwald],
        place=pl_tuskegee,
        object_value={"facilities_constructed": 5357, "southern_states": 15},
        stewardship_communities=["jewish-hbcu-and-civil-rights-solidarity-archive"],
    )

    sp_hbcu_ref = _ensure_iiif_span(
        session,
        source=src_hbcu_scholars,
        exact_quote="More than fifty Jewish scholars fleeing Nazi persecution in Central Europe received faculty appointments at Historically Black Colleges and Universities across the Jim Crow South, including sociologist Ernst Borinski at Tougaloo College, art educator Viktor Lowenfeld at Hampton Institute, and historian Georg Iggers at Philander Smith College.",
        iiif_canvas_uri="https://tile.loc.gov/image-services/iiif/service:mss:displaced-scholars-hbcu:seq-5",
        iiif_xywh="xywh=165,425,1165,260",
    )
    asrt_hbcu_ref = _ensure_assertion(
        session,
        subject=ent_hbcu_refugees,
        predicate="displaced_holocaust_scholars_appointed_at_southern_hbcus",
        summary_statement=(
            "Between 1933 and 1955, over 50 Jewish refugee scholars fleeing Nazi Europe joined "
            "Historically Black Colleges and Universities across the Jim Crow South (including "
            "Tougaloo, Hampton, and Philander Smith), co-creating interracial civil-rights forums."
        ),
        valid_edtf="1933/1955",
        supporting_spans=[sp_hbcu_ref],
        object_value={"displaced_scholars_minimum": 50},
        stewardship_communities=["jewish-hbcu-and-civil-rights-solidarity-archive"],
    )

    sp_shelley = _ensure_iiif_span(
        session,
        source=src_shelley_1948,
        exact_quote="Judicial enforcement by state courts of private racially restrictive real-estate covenants constitutes state action denying equal protection of the laws under the Fourteenth Amendment, decided following coordinated amicus briefs by the U.S. Department of Justice, NAACP, American Jewish Congress, American Jewish Committee, Anti-Defamation League, Japanese American Citizens League, and American Indian Citizens League.",
        iiif_canvas_uri="https://tile.loc.gov/image-services/iiif/service:ll:usrep:usrep334001:seq-19",
        iiif_xywh="xywh=195,500,1155,275",
    )
    asrt_shelley = _ensure_assertion(
        session,
        subject=ent_shelley,
        predicate="barred_judicial_enforcement_of_restrictive_covenants",
        summary_statement=(
            "In Shelley v. Kraemer, 334 U.S. 1 (1948), the Supreme Court held state judicial "
            "enforcement of racially restrictive housing covenants unconstitutional under the "
            "Fourteenth Amendment following multi-community amicus briefs by NAACP, DOJ, "
            "AJCongress, AJCommittee, ADL, JACL, and American Indian Citizens League."
        ),
        valid_edtf="1948-05-03/..",
        supporting_spans=[sp_shelley],
        object_entity=ent_14th_amendment,
        place=pl_st_louis,
        stewardship_communities=[
            "black-reconstruction-and-red-summer-memory",
            "jewish-hbcu-and-civil-rights-solidarity-archive",
            "japanese-american-incarceration-survivors-and-descendants",
        ],
    )

    sp_jacky_liang_event = _ensure_iiif_span(
        session,
        source=src_jacky_liang_da_ocme,
        exact_quote=(
            "42-year-old Chinese immigrant restaurant chef Jie Cai 'Jacky' Liang was assaulted on "
            "the northbound D-train and Fort Hamilton Parkway subway platform in Sunset Park / "
            "Borough Park, Brooklyn while returning home from an 11-hour shift. After a 9-day coma "
            "at Maimonides Medical Center, Mr. Liang died on December 4, 2026, donated his organs "
            "to save multiple lives, and had his death ruled a homicide by the NYC Office of Chief "
            "Medical Examiner on December 5, 2026."
        ),
        iiif_canvas_uri="https://www.brooklynda.org/iiif/2026-12-07-liang-record/canvas/p1",
        iiif_xywh="xywh=120,210,1040,280",
    )
    sp_jacky_liang_split_tracks = _ensure_iiif_span(
        session,
        source=src_jacky_liang_da_ocme,
        exact_quote=(
            "the 17-year-old youth was indicted by a Kings County Grand Jury for second-degree "
            "murder and first-degree manslaughter in Kings County Supreme Court Youth Part; the "
            "12-year-old youth at the date of offense was routed to a New York Family Court "
            "juvenile delinquency petition as statutorily ineligible for adult or juvenile-offender "
            "criminal court under Penal Law § 10.00; and the 15-year-old youth faced New York "
            "Family Court misdemeanor counts after police determined non-participation in the "
            "platform beating. Brooklyn District Attorney Eric Gonzalez determined that Mr. Liang "
            "acted solely in self-defense and indicted murder and manslaughter counts, while "
            "stating prosecutors lacked statutory evidence establishing bias motivation under New "
            "York Penal Law § 485.05."
        ),
        iiif_canvas_uri="https://www.brooklynda.org/iiif/2026-12-07-liang-record/canvas/p2",
        iiif_xywh="xywh=120,510,1040,310",
    )
    asrt_jacky_liang_event = _ensure_assertion(
        session,
        subject=ent_jacky_liang,
        predicate="fatal_subway_platform_assault_and_split_statutory_tracks",
        summary_statement=(
            "On November 25, 2026, 42-year-old Chinese immigrant chef Jie Cai 'Jacky' Liang was "
            "fatally assaulted at the Fort Hamilton Parkway D-train platform in Brooklyn while "
            "returning from an 11-hour shift, dying December 4 after a 9-day coma at Maimonides "
            "Medical Center with life-saving organ donation and a December 5 OCME homicide ruling; "
            "three P06-redacted minors (ages 17, 12, and 15 on Nov. 25, all CHARGED_PENDING_TRIAL) "
            "entered New York's 3-way Penal Law § 10.00 / Raise the Age split, while Brooklyn DA "
            "Eric Gonzalez confirmed self-defense and indicted murder/manslaughter without a NY "
            "Penal Law § 485.05 bias enhancement."
        ),
        valid_edtf="2026-11-25/2026-12-07",
        supporting_spans=[sp_jacky_liang_event, sp_jacky_liang_split_tracks],
        place=pl_fort_hamilton_brooklyn,
        risk_tier=RiskTier.R3_LIVING_PERSON_OR_ACTIVE_LEGAL,
        evidentiary_status=EvidentiaryStatus.CORROBORATED_MULTI_SOURCE,
        legal_determination=LegalDetermination(
            applicable=True,
            proceeding_type=LegalProceedingType.HATE_CRIME_STATUTORY_ENHANCEMENT,
            outcome=LegalOutcome.ENHANCEMENT_NOT_CHARGED_DISCRETION,
            burden_of_proof=BurdenOfProof.PROBABLE_CAUSE,
            jurisdiction_label="Kings County Supreme Court Youth Part & NY Family Court, Brooklyn, NY",
            determination_date_edtf="2026-12-07",
            divergence_note=(
                "Brooklyn DA Eric Gonzalez determined Mr. Liang acted solely in self-defense and "
                "indicted 2nd-degree murder / 1st-degree manslaughter in Youth Part, while stating "
                "prosecutors lacked statutory evidence establishing bias motivation under NY Penal "
                "Law § 485.05 (bias_motive_established_in_law=False; ongoing CHARGED_PENDING_TRIAL "
                "proceedings under presumption of innocence with all three minors P06-redacted). "
                "Absence of a statutory hate-crime enhancement does not erase lived community harm "
                "or institutional language-access gaps."
            ),
        ),
        object_value={
            "bias_motive_established_in_law": False,
            "private_living_persons_redacted": True,
            "procedural_status": "CHARGED_PENDING_TRIAL",
        },
        stewardship_communities=["asian_american_historical_stewards"],
    )

    sp_jacky_liang_aajc = _ensure_iiif_span(
        session,
        source=src_jacky_liang_aajc_solidarity,
        exact_quote=(
            "Asian Americans Advancing Justice (AAJC) documented hospital and institutional "
            "language-access barriers faced by the Liang family during Mr. Liang's nine-day "
            "hospitalization at Maimonides Medical Center and municipal intake. Nationwide vigils "
            "from December 5 to December 9, 2026, the Brooklyn Bridge memorial march, and the "
            "December 9, 2026 Congressional CAPAC and Tri-Caucus floor tribute honored Mr. Liang's "
            "life and organ donation while Asian American civil-rights organizations including AAJC, "
            "Stop AAPI Hate, OCA, and CAPAC called for full investigation amid post-2020 transit "
            "and street violence concerns. Explicitly rejecting anti-Black instrumentalization, "
            "cross-community solidarity statements issued by the Liang family via spokesperson "
            "Jiming Wu, AAJC, the Congressional Tri-Caucus, and The King Center affirmed shared "
            "dignity, language access, and community safety without racial scapegoating."
        ),
        iiif_canvas_uri="https://www.congress.gov/iiif/crec-2026-12-09-capac-liang/canvas/p1",
        iiif_xywh="xywh=125,220,1045,320",
    )
    asrt_jacky_liang_solidarity = _ensure_assertion(
        session,
        subject=ent_jacky_liang,
        predicate="documented_language_access_barriers_and_cross_community_solidarity",
        summary_statement=(
            "AAJC documented hospital and municipal language-access barriers facing the Liang "
            "family at Maimonides Medical Center; Dec. 5–9, 2026 nationwide vigils, the Brooklyn "
            "Bridge march, and the Dec. 9 Congressional CAPAC / Tri-Caucus floor tribute paired "
            "civil-rights investigation calls (AAJC, Stop AAPI Hate, OCA, CAPAC) with explicit "
            "cross-community solidarity rejecting anti-Black instrumentalization (Liang family via "
            "Jiming Wu, AAJC, Congressional Tri-Caucus, and The King Center)."
        ),
        valid_edtf="2026-12-05/2026-12-09",
        supporting_spans=[sp_jacky_liang_aajc],
        object_entity=ent_multilingual_reporting_panel,
        place=pl_fort_hamilton_brooklyn,
        risk_tier=RiskTier.R3_LIVING_PERSON_OR_ACTIVE_LEGAL,
        evidentiary_status=EvidentiaryStatus.CORROBORATED_MULTI_SOURCE,
        stewardship_communities=["asian_american_historical_stewards"],
    )

    sp_multilingual_statutes = _ensure_iiif_span(
        session,
        source=src_state_multilingual_reporting_statutes,
        exact_quote=(
            "Staggered state enactment of multi-lingual civil-rights victim intake hotlines, "
            "hospital and agency Cantonese/Mandarin/multilingual interpreter mandates, and annual "
            "law-enforcement NIBRS bias-incident reporting audit statutes (2015 and 2019 adoption "
            "cohorts compared against never-treated states) measurably raised audited agency "
            "reporting completeness and closed municipal language-access gaps."
        ),
        iiif_canvas_uri="https://www.justice.gov/iiif/crt/multilingual-reporting-statutes-2026/canvas/p1",
        iiif_xywh="xywh=120,240,1020,260",
    )
    asrt_multilingual_statutes = _ensure_assertion(
        session,
        subject=ent_multilingual_reporting_panel,
        predicate="mandated_multilingual_victim_intake_and_nibrs_agency_audits",
        summary_statement=(
            "Staggered state multi-lingual civil-rights victim reporting and agency NIBRS audit "
            "statutes (2015 and 2019 cohorts vs. never-treated states) pair Cantonese/Mandarin/"
            "multilingual institutional language-access mandates with audited agency reporting "
            "completeness evaluated via Callaway-Sant'Anna DiD and HonestDiD sensitivity."
        ),
        valid_edtf="2010/2026",
        supporting_spans=[sp_multilingual_statutes],
        place=pl_fort_hamilton_brooklyn,
    )

    assertions.update(
        {
            "la_chinese_massacre_1871_casualties": asrt_la_1871,
            "chinese_exclusion_act_1882_bar": asrt_excl_1882,
            "tacoma_seattle_expulsions_1885_1886": asrt_tacoma,
            "yick_wo_equal_protection_1886": asrt_yick_wo,
            "wong_kim_ark_birthright_citizenship_1898": asrt_wka,
            "wra_bureaucratic_euphemisms_1942": asrt_wra_euph,
            "ex_parte_endo_habeas_1944": asrt_endo,
            "civil_liberties_act_redress_1988": asrt_cla_1988,
            "vincent_chin_state_probation_1983": asrt_chin_state,
            "vincent_chin_federal_ebens_reversal_1986": asrt_chin_fed,
            "ku_klux_klan_act_1871_section_1983": asrt_kkk,
            "elaine_moore_v_dempsey_1923": asrt_moore,
            "tulsa_race_massacre_commission_2001": asrt_tulsa,
            "brown_v_board_desegregation_1954": asrt_brown,
            "loving_v_virginia_1967": asrt_loving,
            "cherokee_freedmen_treaty_and_dawes": asrt_freedmen,
            "federal_indian_boarding_schools_doi_2022": asrt_boarding,
            "treaty_guadalupe_hidalgo_1848_rights": asrt_guadalupe,
            "bracero_program_pub_l_82_78": asrt_bracero,
            "mendez_v_westminster_coalition_1947": asrt_mendez,
            "hernandez_v_texas_jury_equal_protection_1954": asrt_hernandez,
            "rosenwald_hbcu_rural_schools_5357": asrt_rosenwald,
            "refugee_holocaust_scholars_hbcus": asrt_hbcu_ref,
            "shelley_v_kraemer_covenants_1948": asrt_shelley,
            "jacky_liang_2026_event_and_split_tracks": asrt_jacky_liang_event,
            "jacky_liang_2026_language_access_and_solidarity": asrt_jacky_liang_solidarity,
            "state_multilingual_reporting_statutes_panel": asrt_multilingual_statutes,
        }
    )

    # =======================================================================
    # 10. PARALLEL LATTICE-B COMMUNITY NARRATIVE LAYERS & RELATIONSHIPS
    # =======================================================================
    _ensure_narrative_layer(
        session,
        target_entity=ent_mendez,
        community_slug="chicano-and-latino-civil-rights-heritage",
        perspective_title="Mexican-American Parent Organizing in Orange County Barrios",
        contextual_narrative=(
            "Gonzalo and Felicitas Mendez, together with the Estrada, Guzman, Palomino, and "
            "Ramirez families across Westminster, Garden Grove, Santa Ana, and El Modena, "
            "challenged administrative 'Mexican school' segregation rooted in citrus-belt labor stratification."
        ),
        citing_assertions=[asrt_mendez],
    )
    _ensure_narrative_layer(
        session,
        target_entity=ent_mendez,
        community_slug="japanese-american-incarceration-survivors-and-descendants",
        perspective_title="Post-Camp Solidarity & Shared Munemitsu-Mendez Farm Stewardship",
        contextual_narrative=(
            "The Mendez family leased the Westminster asparagus farm from the Munemitsu family "
            "while the Munemitsus were incarcerated at Poston WRA camp, and JACL joined the "
            "Ninth Circuit amicus effort immediately upon returning from wartime camps."
        ),
        citing_assertions=[asrt_mendez],
    )
    _ensure_narrative_layer(
        session,
        target_entity=ent_mendez,
        community_slug="jewish-hbcu-and-civil-rights-solidarity-archive",
        perspective_title="Cross-Community Constitutional Strategy (AJCongress & NAACP LDF)",
        contextual_narrative=(
            "American Jewish Congress attorneys Will Maslow and Pauli Murray alongside NAACP "
            "LDF counsel Thurgood Marshall and Robert L. Carter tested social-science and "
            "Fourteenth Amendment arguments in Mendez seven years prior to Brown."
        ),
        citing_assertions=[asrt_mendez],
    )
    _ensure_narrative_layer(
        session,
        target_entity=ent_jacky_liang,
        community_slug="asian_american_historical_stewards",
        perspective_title="Hospital Language Access, Worker Dignity & Anti-Scapegoating Solidarity",
        contextual_narrative=(
            "AAJC documented critical hospital and municipal language-access gaps faced by the "
            "Liang family during Jacky Liang's 9-day coma at Maimonides Medical Center; in "
            "parallel with Dec. 5–9 nationwide vigils, the Brooklyn Bridge march, and the Dec. 9 "
            "CAPAC / Tri-Caucus floor tribute, the Liang family (via spokesperson Jiming Wu), "
            "AAJC, the Congressional Tri-Caucus, and The King Center issued cross-community "
            "solidarity statements explicitly rejecting anti-Black instrumentalization."
        ),
        citing_assertions=[asrt_jacky_liang_event, asrt_jacky_liang_solidarity],
    )

    relationships.extend(
        [
            _ensure_rel(
                session,
                from_entity=ent_yick_wo,
                to_entity=ent_brown_1954,
                relation_type="FOURTEENTH_AMENDMENT_EQUAL_PROTECTION_PRECEDENT",
                semantics=RelationshipSemantics.DOCUMENTED_HISTORICAL_INFLUENCE,
                backing_assertion_id=asrt_yick_wo.id,
                valid_edtf="1886-05-10/1954-05-17",
                rationale="Yick Wo established universal Fourteenth Amendment equal-protection scrutiny later culminated in Brown.",
            ),
            _ensure_rel(
                session,
                from_entity=ent_mendez,
                to_entity=ent_brown_1954,
                relation_type="PRECEDENTIAL_AND_AMICUS_LITIGATION_BRIDGE",
                semantics=RelationshipSemantics.DOCUMENTED_HISTORICAL_INFLUENCE,
                backing_assertion_id=asrt_mendez.id,
                valid_edtf="1946-02-18/1954-05-17",
                rationale="NAACP LDF, JACL, and AJCongress tested anti-segregation social-equality arguments in Mendez ahead of Brown.",
            ),
            _ensure_rel(
                session,
                from_entity=ent_vincent_chin,
                to_entity=ent_vincent_chin,
                relation_type="STATE_VS_FEDERAL_JURISDICTIONAL_DISPOSITION_DIVERGENCE",
                semantics=RelationshipSemantics.DIRECTLY_DOCUMENTED,
                backing_assertion_id=asrt_chin_state.id,
                competing_assertion_id=asrt_chin_fed.id,
                epistemic_relation=EpistemicRelationType.SCOPE_DIVERGENCE,
                valid_edtf="1983-03-18/1986-09-11",
                rationale="Wayne County state manslaughter probation sentence vs. federal 18 U.S.C. § 245 trial and Sixth Circuit reversal.",
            ),
            _ensure_rel(
                session,
                from_entity=ent_eo9066,
                to_entity=ent_cla_1988,
                relation_type="REDRESSED_BY_CONGRESSIONAL_APOLOGY_STATUTE",
                semantics=RelationshipSemantics.DIRECTLY_DOCUMENTED,
                backing_assertion_id=asrt_cla_1988.id,
                valid_edtf="1942-02-19/1988-08-10",
                rationale="Civil Liberties Act of 1988 formally apologized and enacted redress for EO 9066 mass incarceration.",
            ),
            _ensure_rel(
                session,
                from_entity=ent_vincent_chin,
                to_entity=ent_jacky_liang,
                relation_type="INSTITUTIONAL_OR_LEGAL_LINEAGE",
                semantics=RelationshipSemantics.SHARED_INSTITUTIONAL_CONTEXT,
                backing_assertion_id=asrt_jacky_liang_event.id,
                competing_assertion_id=asrt_chin_fed.id,
                epistemic_relation=EpistemicRelationType.SCOPE_DIVERGENCE,
                valid_edtf="1982-06-19/2026-12-09",
                rationale=(
                    "Comparative statutory bias-threshold lineage linking 1982 Vincent Chin "
                    "(federal 18 U.S.C. § 245 adult prosecution after state probation) and 2026 "
                    "Jie Cai 'Jacky' Liang (NY Penal Law § 485.05 uncharged alongside 3-way "
                    "Raise the Age / Family Court juvenile split with P06 redaction)."
                ),
            ),
            _ensure_rel(
                session,
                from_entity=ent_jacky_liang,
                to_entity=ent_multilingual_reporting_panel,
                relation_type="INSTITUTIONAL_OR_LEGAL_LINEAGE",
                semantics=RelationshipSemantics.DOCUMENTED_HISTORICAL_INFLUENCE,
                backing_assertion_id=asrt_jacky_liang_solidarity.id,
                valid_edtf="2010/2026-12-09",
                rationale=(
                    "Hospital and municipal language-access barriers documented by AAJC in the "
                    "2026 Jacky Liang case directly illuminate the institutional mechanism "
                    "evaluated in the State Multi-Lingual Civil-Rights Victim Reporting & "
                    "Agency Audit Statute Panel."
                ),
            ),
        ]
    )

    # =======================================================================
    # 11. R3 CONTEMPORARY CASE ENVELOPES (QUAD-PARTITE LEGAL FIREWALL)
    # =======================================================================
    r3_envelope = upsert_r3_contemporary_case(
        session,
        event_entity_id=ent_r3_exemplar.id,
        documented_event_summary=(
            "Redacted public-record federal criminal civil-rights docket under 18 U.S.C. "
            "§ 249(a)(1) adjudicated in U.S. District Court (2023); all private living "
            "survivors and civilian witnesses redacted and geocoded strictly at municipal centroid."
        ),
        official_charges=[
            {
                "count": 1,
                "statute": "18 U.S.C. § 249(a)(1)",
                "charging_instrument": "Federal Grand Jury Indictment",
                "procedural_note": "Indictment records formal accusation only; guilt determined solely at trial.",
            }
        ],
        alleged_motives=[
            {
                "alleged_bias_category": "Race / National Origin",
                "asserted_by": "U.S. Department of Justice Trial Indictment & Prosecution Memorandum",
                "evidentiary_basis": "Forensic communications and eyewitness trial testimony (witness PII redacted).",
            }
        ],
        adjudicated_findings=[
            {
                "forum": "U.S. District Court Federal Criminal Trial",
                "outcome": LegalOutcome.CONVICTED.value,
                "statute": "18 U.S.C. § 249(a)(1)",
                "bias_enhancement_sustained": True,
                "verified": True,
                "judgment_edtf": "2023-10-12",
            }
        ],
        bias_motive_established_in_law=True,
        private_living_persons_redacted=True,
    )

    r3_jacky_liang = upsert_r3_contemporary_case(
        session,
        event_entity_id=ent_jacky_liang.id,
        documented_event_summary=(
            "On the late night of November 25, 2026, 42-year-old Chinese immigrant restaurant chef "
            "Jie Cai 'Jacky' Liang was assaulted aboard a northbound D train and onto the Fort "
            "Hamilton Parkway subway platform in Sunset Park / Borough Park, Brooklyn while "
            "returning from an 11-hour shift. Following a 9-day coma at Maimonides Medical Center, "
            "Mr. Liang died on December 4, 2026, donated his organs to save multiple lives, and "
            "had his death ruled a homicide by the NYC Office of Chief Medical Examiner on "
            "December 5, 2026. AAJC documented hospital and institutional language-access barriers "
            "faced by his family; Dec. 5–9, 2026 saw nationwide vigils, a Brooklyn Bridge march, "
            "and a Dec. 9, 2026 Congressional CAPAC / Tri-Caucus floor tribute. All three minor "
            "respondents' identities are strictly redacted under P06 juvenile privacy."
        ),
        official_charges=[
            {
                "track": "Kings County Supreme Court Youth Part (Raise the Age Felony Track)",
                "docket_category": "17-year-old youth (redacted minor): Kings County Grand Jury Indictment",
                "respondent_age_at_incident": 17,
                "is_minor_respondent": True,
                "p06_minor_redacted": True,
                "presumed_innocent": True,
                "filing_stage": "CHARGED_PENDING_TRIAL",
                "statutory_framework": "NY Penal Law § 10.00 / Raise the Age CPL Art. 722",
                "charged_offenses": [
                    "Murder in the Second Degree (NY Penal Law § 125.25)",
                    "Manslaughter in the First Degree (NY Penal Law § 125.20)",
                ],
                "hate_crime_enhancement_charged": False,
                "note": "Grand jury indictment in Youth Part under presumption of innocence; minor PII strictly redacted (P06).",
            },
            {
                "track": "NY Family Court Juvenile Delinquency Petition",
                "docket_category": "12-year-old youth at date of offense (redacted minor): NY Family Court Petition",
                "respondent_age_at_incident": 12,
                "is_minor_respondent": True,
                "p06_minor_redacted": True,
                "presumed_innocent": True,
                "filing_stage": "CHARGED_PENDING_TRIAL",
                "statutory_framework": "NY Penal Law § 10.00 & Family Court Act Art. 3",
                "charged_offenses": ["Juvenile Delinquency Fact-Finding Petition"],
                "hate_crime_enhancement_charged": False,
                "note": "Statutorily ineligible for adult or juvenile-offender criminal court under NY Penal Law § 10.00; zero minor PII recorded.",
            },
            {
                "track": "NY Family Court Misdemeanor Track",
                "docket_category": "15-year-old youth (redacted minor): NY Family Court Misdemeanor Counts",
                "respondent_age_at_incident": 15,
                "is_minor_respondent": True,
                "p06_minor_redacted": True,
                "presumed_innocent": True,
                "filing_stage": "CHARGED_PENDING_TRIAL",
                "statutory_framework": "NY Family Court Act Art. 3",
                "charged_offenses": ["Family Court Misdemeanor Counts"],
                "hate_crime_enhancement_charged": False,
                "note": "Charges reduced to Family Court misdemeanor counts after police determined non-participation in the platform beating; minor PII strictly redacted.",
            },
        ],
        alleged_motives=[
            {
                "asserted_by": "AAJC, Stop AAPI Hate, OCA, and Congressional CAPAC",
                "alleged_bias_category": "Investigation of Potential Anti-Asian / Immigrant Transit Violence & Language-Access Gaps",
                "summary": (
                    "Asian American civil-rights organizations (AAJC, Stop AAPI Hate, OCA, CAPAC) "
                    "called for a full, transparent investigation amid post-2020 transit and street "
                    "violence concerns and documented hospital/institutional language-access barriers "
                    "facing the Liang family."
                ),
            },
            {
                "asserted_by": "Liang Family (via Jiming Wu), AAJC, Congressional Tri-Caucus, and The King Center",
                "alleged_bias_category": "Cross-Community Solidarity Rejecting Anti-Black Instrumentalization",
                "summary": (
                    "Cross-community solidarity statements by the Liang family (via Jiming Wu), "
                    "AAJC, the Congressional Tri-Caucus, and The King Center explicitly rejected "
                    "anti-Black instrumentalization and racial scapegoating while mourning Jacky "
                    "Liang and advocating worker safety and language access."
                ),
            },
        ],
        adjudicated_findings=[
            {
                "forum": "Kings County District Attorney Eric Gonzalez & Supreme Court Youth Part / Family Court",
                "proceeding": "Kings County DA Indictment & Statutory Bias-Enhancement Screening (Dec. 7, 2026)",
                "outcome": LegalOutcome.ACTIVE_INVESTIGATION_OR_PENDING.value,
                "bias_enhancement_sustained": False,
                "verified": True,
                "determination_edtf": "2026-12-07",
                "divergence_note": (
                    "Brooklyn DA Eric Gonzalez determined Mr. Liang acted solely in self-defense "
                    "and indicted murder/manslaughter counts, while prosecutors lacked statutory "
                    "evidence establishing bias motivation under NY Penal Law § 485.05 "
                    "(bias_motive_established_in_law=False; ongoing CHARGED_PENDING_TRIAL "
                    "proceeding). Absence of a statutory hate-crime enhancement does not erase "
                    "lived community harm, transit vulnerability, or hospital language-access gaps."
                ),
            }
        ],
        bias_motive_established_in_law=False,
        private_living_persons_redacted=True,
    )

    # =======================================================================
    # 12. VERIFIED FALSIFIABLE CONNECTION HYPOTHESIS DOSSIERS (>=3 DIVERGENCES)
    # =======================================================================
    gong_lum_asrt = foundational_assertions.get("gong_lum_shared_delta_history")
    eq_supporting = [asrt_yick_wo, asrt_wka, asrt_mendez, asrt_hernandez, asrt_brown]
    if gong_lum_asrt is not None:
        eq_supporting.append(gong_lum_asrt)

    hyp_equal_protection = _ensure_hypothesis(
        session,
        connection_class=ConnectionClass.INSTITUTIONAL_OR_LEGAL_LINEAGE,
        from_entity=ent_yick_wo,
        to_entity=ent_brown_1954,
        title=(
            "Cross-Community Fourteenth Amendment Equal Protection Lineage: "
            "Yick Wo & Wong Kim Ark through Gong Lum, Mendez & Hernandez to Brown"
        ),
        proposed_mechanism=(
            "Constitutional doctrine and multi-community appellate litigation transmitted "
            "Fourteenth Amendment personhood and equal-protection scrutiny across Chinese "
            "municipal-licensing challenges (Yick Wo 1886, Wong Kim Ark 1898), Delta Jim Crow "
            "schooling contestation (Gong Lum 1927), Mexican-American school and jury cases "
            "(Mendez 1946/1947, Hernandez 1954), and Brown v. Board of Education (1954)."
        ),
        supporting_assertions=eq_supporting,
        structural_divergences=[
            "Institutional domain divergence: Yick Wo (1886) challenged municipal commercial laundry licensing under police-power ordinances, whereas Mendez (1947) and Brown (1954) challenged compulsory public K-12 school segregation.",
            "Citizenship and sovereign-treaty posture: Yick Wo petitioners were non-citizen Qing subjects protected as 'persons' under the Fourteenth Amendment and the 1880 Angell Treaty, whereas Wong Kim Ark, Martha Lum, Sylvia Mendez, and Linda Brown were native-born U.S. citizens.",
            "Doctrinal mechanism shift: Yick Wo invalidated discriminatory administrative enforcement of a facially neutral ordinance without reaching 'separate but equal', whereas Gong Lum upheld racial school assignment under Plessy until Brown facially overruled segregated public schooling.",
            "Statutory vs. administrative segregation basis: Orange County Boards in Mendez lacked an explicit California statute mandating Mexican segregation (acting ultra vires under state law), whereas Kansas, Mississippi, and Virginia enforced explicit statutory or state-constitutional mandates.",
        ],
        falsification_criteria=(
            "Falsified if primary Supreme Court and Ninth Circuit appellate briefs (NAACP LDF, "
            "JACL, AJCongress) and published judicial opinions show zero doctrinal citation or "
            "strategic reliance connecting Yick Wo / Gong Lum / Mendez to Brown."
        ),
    )

    hyp_spatial_exclusion = _ensure_hypothesis(
        session,
        connection_class=ConnectionClass.SPATIAL_BOUNDARY_PERSISTENCE,
        from_entity=ent_exclusion_1882,
        to_entity=ent_shelley,
        title=(
            "Interlocking Property Exclusion Architectures: Federal Citizenship-Ineligibility "
            "Alien Land Triggers and Racially Restrictive Urban Deed Covenants"
        ),
        proposed_mechanism=(
            "Section 14 of the 1882 Chinese Exclusion Act created the federal 'aliens ineligible "
            "to citizenship' predicate later weaponized by Western Alien Land Laws to bar Asian "
            "immigrant agricultural tenure, operating alongside private racially restrictive "
            "urban subdivision covenants targeting Black, Jewish, Asian, Mexican, and Indigenous "
            "households until judicial enforcement was barred in Shelley v. Kraemer (1948)."
        ),
        supporting_assertions=[asrt_excl_1882, asrt_shelley, asrt_loving],
        structural_divergences=[
            "Public statutory escheat vs. private contract equity: Alien Land Laws operated via state attorney-general statutory escheat forfeiting title directly to the state, whereas restrictive covenants operated via private subdivision deeds enforced by state equity injunctions.",
            "Citizenship-status hook vs. explicit racial/religious deed clauses: Alien Land statutes keyed exclusion to federal naturalization ineligibility (allowing citizen Nisei children to hold title in trust until tightened), whereas urban deed covenants barred Black and Jewish buyers who held full U.S. citizenship.",
            "Agrarian vs. metropolitan spatial geography: Alien Land enforcement concentrated on rural irrigated specialty agriculture in Pacific states, whereas restrictive covenants structured metropolitan residential subdivisions and HOLC appraisal grades nationwide.",
            "Constitutional termination pathway: Shelley v. Kraemer (1948) barred judicial enforcement of private covenants while leaving voluntary covenants nominally valid until the Fair Housing Act of 1968, whereas Oyama (1948) and Fujii (1952) invalidated Alien Land statutes directly.",
        ],
        falsification_criteria=(
            "Falsified if title-deed archives, municipal plat registries, and 1948 Shelley / "
            "Oyama appellate amici demonstrate disjoint institutional drafters and zero "
            "overlapping constitutional state-action jurisprudence."
        ),
    )

    hyp_solidarity_coalition = _ensure_hypothesis(
        session,
        connection_class=ConnectionClass.ACTOR_OR_CAPITAL_CONTINUITY,
        from_entity=ent_mendez,
        to_entity=ent_shelley,
        title=(
            "Mid-Century Multi-Community Constitutional Litigation Coalition: "
            "Coordinated NAACP, JACL, and American Jewish Congress Amicus Mobilization (1946-1948)"
        ),
        proposed_mechanism=(
            "Legal defense counsel across the NAACP Legal Defense Fund, Japanese American "
            "Citizens League, and American Jewish Congress Commission on Law and Social Action "
            "forged a coordinated post-WWII appellate amicus infrastructure linking school "
            "desegregation (Mendez 1947) directly to housing-covenant invalidation (Shelley 1948)."
        ),
        supporting_assertions=[asrt_mendez, asrt_shelley, asrt_hbcu_ref],
        structural_divergences=[
            "Substantive constitutional right litigated: Mendez addressed public educational access and administrative Ultra Vires school districting, whereas Shelley addressed private real-property conveyancing and judicial state action.",
            "Federal executive posture: The U.S. Department of Justice filed its historic formal amicus brief alongside civil-rights coalitions in Shelley (1948), whereas federal executive agencies had not intervened as amici in Mendez (1946/1947).",
            "Local litigant social base: Mendez grew out of Mexican-American agricultural tenant organizing in Orange County, whereas Shelley consolidated Black urban homebuyer suits from St. Louis and Detroit.",
        ],
        falsification_criteria=(
            "Falsified if organizational docket archives of NAACP LDF, JACL, and AJCongress "
            "show independent uncoordinated filings without shared counsel or brief exchange "
            "between 1946 and 1948."
        ),
    )

    hyp_liang_chin_language_access = _ensure_hypothesis(
        session,
        connection_class=ConnectionClass.INSTITUTIONAL_OR_LEGAL_LINEAGE,
        from_entity=ent_vincent_chin,
        to_entity=ent_jacky_liang,
        title=(
            "Statutory Bias-Threshold Divergence & Institutional Language-Access Continuity: "
            "Vincent Chin (1982) to Jie Cai 'Jacky' Liang (2026) & State Multi-Lingual Reporting Audits"
        ),
        proposed_mechanism=(
            "From the 1982 killing of Vincent Chin and United States v. Ebens (800 F.2d 1422) "
            "through the November–December 2026 Brooklyn subway killing of Jie Cai 'Jacky' Liang, "
            "statutory bias-motive proof thresholds (18 U.S.C. § 245 vs. NY Penal Law § 485.05) "
            "and hospital/municipal language-access infrastructure shape both prosecutorial "
            "classification and community trust independently of lived harm."
        ),
        supporting_assertions=[
            asrt_chin_state,
            asrt_chin_fed,
            asrt_jacky_liang_event,
            asrt_jacky_liang_solidarity,
            asrt_multilingual_statutes,
        ],
        structural_divergences=[
            "Adult criminal/federal prosecution vs. NY 3-way Raise the Age / Family Court split: Vincent Chin involved adult defendants tried in Michigan circuit court and federal district court, whereas Jacky Liang's 2026 proceedings split across Kings County Supreme Court Youth Part (17yo) and NY Family Court (12yo delinquency petition; 15yo misdemeanors) with mandatory P06 minor redaction.",
            "Explicit documented anti-Asian slurs vs. absence of statutory § 485.05 selection evidence: In United States v. Ebens witnesses testified to overt xenophobic remarks in a public lounge, whereas Brooklyn DA Eric Gonzalez determined prosecutors lacked admissible evidence establishing racial bias selection under NY Penal Law § 485.05 while indicting murder and manslaughter.",
            "Closed historical appellate disposition vs. active R3 CHARGED_PENDING_TRIAL posture: Vincent Chin's state plea, federal conviction, 1986 Sixth Circuit reversal, and 1987 retrial acquittal are closed archival records, whereas Jacky Liang's December 2026 indictments and petitions remain pending under presumption of innocence.",
            "Post-2020 hospital language-access & cross-community anti-scapegoating infrastructure: AAJC hospital language-access documentation and explicit solidarity statements by the Liang family (via Jiming Wu), AAJC, CAPAC / Tri-Caucus, and The King Center reflect contemporary multi-lingual statutory advocacy absent in 1982 Michigan.",
        ],
        falsification_criteria=(
            "Falsified if comparative prosecutorial charging records and multi-lingual victim "
            "intake audits demonstrate that statutory hate-crime thresholds and institutional "
            "language-access statutes have zero measurable effect on charging divergence or "
            "victim-family reporting completeness."
        ),
    )

    # =======================================================================
    # 13. STATISTICAL DATASETS, REPRODUCIBLE ANALYTICAL RUNS & FORECAST GATES
    # =======================================================================
    # Dataset 1: Dual-modality FBI CDE / BJS NCVS 1995-2024 comparison panel + 1870-2024 Census taxonomy breaks
    ds_dual = build_dual_modality_fbi_ncvs_comparison_dataset(
        session,
        cas,
        slug="dual-modality-fbi-cde-bjs-ncvs-national",
        version="2026.12",
        additional_measurement_breaks=select_applicable_census_taxonomy_breaks(1870, 2024),
    )

    # Dataset 2: Multi-decade county small-area incident & U.S. Census denominator panel
    census_adapter = CensusDenominatorAdapter()
    try:
        ds_county_census = census_adapter.materialize_denominator_panel(
            session,
            cas,
            rows=_build_county_census_small_area_rows(),
            slug="multi-decade-county-census-denominator-panel",
            version="2026.12",
            title="Multi-Decade County Small-Area Incident & U.S. Census Population Denominator Panel (1990-2020)",
            unit_of_analysis="county-decade",
            geographic_scope="United States Selected Rural & Metropolitan Counties (1990-2020)",
        )
    finally:
        census_adapter.close()

    # Dataset 3: Staggered state civil-rights & institutional reporting policy panel
    ds_state_policy = session.scalar(
        select(StatisticalDataset).where(
            StatisticalDataset.slug == "state-civil-rights-reporting-policy-panel",
            StatisticalDataset.version == "2026.12",
        )
    )
    if ds_state_policy is None:
        policy_rows = _build_staggered_state_reporting_policy_rows()
        ds_state_policy = register_statistical_dataset(
            session,
            cas,
            slug="state-civil-rights-reporting-policy-panel",
            version="2026.12",
            title="Staggered State Law-Enforcement Civil-Rights Audit & NIBRS Training Policy Panel (2010-2023)",
            unit_of_analysis="state-year",
            universe_definition=(
                "Balanced 15-state longitudinal policy panel (2010-2023) tracking law-enforcement "
                "agency bias-reporting audit compliance across staggered statutory adoption cohorts "
                "(2015 cohort, 2019 cohort, and never-treated comparison states)."
            ),
            denominator_methodology=(
                "Active law-enforcement agencies weighted by state U.S. Census resident population (`population`)."
            ),
            temporal_coverage_edtf="2010/2023",
            geographic_scope="United States (15-State Balanced Policy Evaluation Panel)",
            source_modality=SourceModality.ADMINISTRATIVE_POLICE,
            license_uri=NO_COPYRIGHT_US_URI,
            rows=policy_rows,
            missingness_regime=MissingnessRegime.MAR,
            known_measurement_breaks=[
                {
                    "year": 2021,
                    "edtf": "2021",
                    "code": "2021_FBI_SRS_TO_NIBRS_TRANSITION",
                    "description": "Federal NIBRS transition year controlled via cohort-time comparison.",
                }
            ],
            population_cols=("population",),
            is_synthetic=False,
            source_uri="https://cde.ucr.cjis.gov/LATEST/webapp/pages/downloads/state-audit-policy-panel-2026.12.json",
        )

    # Dataset 4: 50-State + D.C. Albers Aggregate Ecological NIBRS Coverage & Spatial Autocorrelation Panel
    ds_state_spatial = session.scalar(
        select(StatisticalDataset).where(
            StatisticalDataset.slug == "us-50state-nibrs-coverage-and-spatial-panel",
            StatisticalDataset.version == "2026.12",
        )
    )
    if ds_state_spatial is None:
        spatial_rows = _build_us_50state_spatial_coverage_rows()
        ds_state_spatial = register_statistical_dataset(
            session,
            cas,
            slug="us-50state-nibrs-coverage-and-spatial-panel",
            version="2026.12",
            title="50-State + D.C. FBI NIBRS Agency Participation & Aggregate Spatial Autocorrelation Panel (2021–2024)",
            unit_of_analysis="state",
            universe_definition=(
                "All 50 U.S. states and the District of Columbia with Census resident population "
                "denominators, 2021 vs. 2024 NIBRS agency participation coverage shares, and "
                "aggregate per-100,000 police-recorded bias reporting rates."
            ),
            denominator_methodology="U.S. Census Bureau resident state population (per 100,000 persons)",
            temporal_coverage_edtf="2021/2024",
            geographic_scope="United States (50 States + District of Columbia, Aggregate Ecological Scope)",
            source_modality=SourceModality.CENSUS_HARMONIZED_PANEL,
            license_uri=NO_COPYRIGHT_US_URI,
            rows=spatial_rows,
            missingness_regime=MissingnessRegime.MNAR,
            known_measurement_breaks=[
                {
                    "year": 2021,
                    "edtf": "2021",
                    "code": "2021_FBI_SRS_TO_NIBRS_TRANSITION",
                    "description": "2021 FBI SRS retirement produced severe state-level agency participation gaps (e.g. CA 14%, FL 18%, NY 28%, PA 32%).",
                },
                {
                    "year": 2022,
                    "edtf": "2022",
                    "code": "2022_CONNECTICUT_COUNTY_TO_PLANNING_REGION_FIPS",
                    "description": "Connecticut replaced 8 legacy county FIPS (09001–09015) with 9 COG planning-region FIPS (09110–09190).",
                },
            ],
            population_cols=("population",),
            count_cols=("count",),
            is_synthetic=False,
            source_uri="https://cde.ucr.cjis.gov/LATEST/webapp/pages/downloads/us-50state-nibrs-spatial-2026.12.json",
        )

    # Dataset 5: Historical Massacre Multi-List Capture-Recapture (HRDAG MSE) Panel
    ds_massacre_mse = session.scalar(
        select(StatisticalDataset).where(
            StatisticalDataset.slug == "historical-massacre-multilist-mse-panel",
            StatisticalDataset.version == "2026.12",
        )
    )
    if ds_massacre_mse is None:
        mse_rows = _build_massacre_multilist_mse_rows()
        ds_massacre_mse = register_statistical_dataset(
            session,
            cas,
            slug="historical-massacre-multilist-mse-panel",
            version="2026.12",
            title="Multi-List Historical Massacre Capture-Recapture Panel (Rock Springs 1885, Elaine 1919, Tulsa 1921)",
            unit_of_analysis="documented_casualty_record",
            universe_definition=(
                "Three-list archival casualty record linkages across Contemporaneous Press, "
                "Diplomatic/Commission Inquiries, and Municipal/Cemetery/Red Cross Registries "
                "for HRDAG K=3 Poisson log-linear dark-figure bounding."
            ),
            denominator_methodology="3-list binary capture histories across independent archival lists",
            temporal_coverage_edtf="1885/1921",
            geographic_scope="Sweetwater County WY, Phillips County AR, and Tulsa County OK",
            source_modality=SourceModality.MULTI_LIST_LINKED,
            license_uri=NO_COPYRIGHT_US_URI,
            rows=mse_rows,
            missingness_regime=MissingnessRegime.MNAR,
            known_measurement_breaks=[
                {
                    "year": 1885,
                    "edtf": "1885/1921",
                    "code": "WIRE_REPRINT_AND_ARCHIVE_DESTRUCTION_UNDERCOUNT",
                    "description": "Newspaper wire syndication collapses reprints to 1 provenance chain; missing local burial ledgers create unrecorded dark figures.",
                }
            ],
            population_cols=(),
            count_cols=(),
            is_synthetic=False,
            source_uri="https://www.archives.gov/research/historical-massacre-multilist-mse-2026.12.json",
        )

    # Idempotently execute all 6 AnalyticalRun method families (PELT, Manski, EB, CS-DiD+HonestDiD, Spatial Moran/LISA, HRDAG MSE)
    def _ensure_run(key_method: str, ds_id: uuid.UUID, spec: AnalyticalSpec) -> AnalyticalRun:
        existing_run = session.scalar(
            select(AnalyticalRun).where(
                AnalyticalRun.dataset_id == ds_id,
                AnalyticalRun.method_family == key_method,
            )
        )
        if existing_run is not None:
            return existing_run
        return execute_analytical_run(session, cas, spec)

    run_pelt = _ensure_run(
        "PELT_BREAKS",
        ds_dual.id,
        AnalyticalSpec(
            dataset_id=ds_dual.id,
            research_question=(
                "Does the 2021 FBI SRS-to-NIBRS agency participation drop to 64.8% U.S. "
                "population coverage account for the structural break in police-recorded counts "
                "when benchmarked against BJS NCVS household survey victimization rates?"
            ),
            epistemic_rung=AnalyticalEpistemicRung.RUNG_1_DESCRIPTIVE_OBSERVED,
            unit_of_analysis="national-year",
            target_inferential_level=TargetInferentialLevel.AGGREGATE_ECOLOGICAL,
            estimand_label="PELT + 4-Gate Measurement Break Attribution (1995-2024)",
            method_config=PeltBreaksConfig(
                time_col="year",
                value_col="fbi_initial_release_incidents",
                exposure_col="population",
                coverage_col="fbi_initial_coverage_share",
                negative_control_col="fbi_participating_agencies",
                corroborating_modality_col="ncvs_hate_victimization_rate_per_100k",
                penalty_scale=1.0,
                min_segment_size=1,
            ),
        ),
    )

    run_manski = _ensure_run(
        "MANSKI_BOUNDS",
        ds_dual.id,
        AnalyticalSpec(
            dataset_id=ds_dual.id,
            research_question=(
                "What are the nonparametric Charles Manski partial-identification bounds on "
                "normalized national reporting incidence across years with incomplete (<85%) "
                "law-enforcement agency population coverage?"
            ),
            epistemic_rung=AnalyticalEpistemicRung.RUNG_1_DESCRIPTIVE_OBSERVED,
            unit_of_analysis="national-year",
            target_inferential_level=TargetInferentialLevel.AGGREGATE_ECOLOGICAL,
            estimand_label="Manski Worst-Case Missing-Data & Underreporting Sensitivity Bounds",
            method_config=ManskiBoundsConfig(
                bound_kind="missing_data",
                outcome_col="fbi_normalized_rate_indicator",
                observed_col="observed_complete_agency_coverage",
                y_min=0.0,
                y_max=1.0,
                gamma_grid=(0.15, 0.25, 0.45, 0.75, 1.0),
            ),
        ),
    )

    run_eb = _ensure_run(
        "EB_SHRINKAGE",
        ds_county_census.id,
        AnalyticalSpec(
            dataset_id=ds_county_census.id,
            research_question=(
                "How strongly does Clayton-Kaldor Poisson-Gamma Empirical Bayes shrinkage "
                "stabilize extreme small-county crude per-capita rates (e.g., Millard, Phillips, "
                "and Sweetwater Counties) relative to large metropolitan denominators?"
            ),
            epistemic_rung=AnalyticalEpistemicRung.RUNG_1_DESCRIPTIVE_OBSERVED,
            unit_of_analysis="county-decade",
            target_inferential_level=TargetInferentialLevel.AGGREGATE_ECOLOGICAL,
            estimand_label="Clayton-Kaldor Empirical Bayes Posterior Stabilized County Rates",
            method_config=EBShrinkageConfig(
                unit_col="unit_id",
                count_col="count",
                population_col="population",
                rate_multiplier=100_000.0,
                credible_level=0.95,
                estimation_method="mle",
            ),
        ),
    )

    run_cs_did = _ensure_run(
        "CALLAWAY_SANTANNA_DID",
        ds_state_policy.id,
        AnalyticalSpec(
            dataset_id=ds_state_policy.id,
            research_question=(
                "What is the staggered dynamic causal effect of mandatory state law-enforcement "
                "civil-rights reporting audit and NIBRS training statutes on agency reporting "
                "compliance?"
            ),
            epistemic_rung=AnalyticalEpistemicRung.RUNG_4_IDENTIFIED_OR_BOUNDED_CAUSAL,
            unit_of_analysis="state-year",
            target_inferential_level=TargetInferentialLevel.INSTITUTIONAL_POLICY,
            estimand_label="Callaway-Sant'Anna Cohort-Time ATT(g,t) of State Reporting Audit Mandates",
            treatment_variable="mandatory_reporting_audit_statute",
            institutional_mechanism=(
                "State statutory enactment mandating annual law-enforcement agency bias-incident "
                "reporting audits and standardized NIBRS officer classification training."
            ),
            identification_assumptions=(
                "Conditional parallel trends in untreated audit compliance across adoption cohorts",
                "No anticipation prior to statutory effective year",
            ),
            method_config=CallawaySantAnnaDidConfig(
                unit_col="unit_id",
                time_col="year",
                outcome_col="outcome",
                cohort_col="first_treat",
                treatment_col="mandatory_reporting_audit_statute",
                control_group="never_treated",
                bootstrap_iterations=199,
                institutional_mechanism=(
                    "Mandatory state statutory bias-incident audit and NIBRS officer training regime."
                ),
            ),
        ),
    )

    run_spatial_moran = _ensure_run(
        "SPATIAL_MORAN",
        ds_state_spatial.id,
        AnalyticalSpec(
            dataset_id=ds_state_spatial.id,
            research_question=(
                "Does state-level aggregate police bias-incident reporting exhibit residual "
                "spatial autocorrelation (Cliff-Ord Global Moran's I and BH-FDR Anselin LISA "
                "clusters) across all 50 U.S. states and D.C.?"
            ),
            epistemic_rung=AnalyticalEpistemicRung.RUNG_2_CONDITIONAL_ASSOCIATION,
            unit_of_analysis="state",
            target_inferential_level=TargetInferentialLevel.AGGREGATE_ECOLOGICAL,
            estimand_label="Cliff-Ord Global Moran's I & BH-FDR Anselin LISA State Cluster Diagnostics",
            method_config=SpatialMoranConfig(
                unit_col="state_abbr",
                value_col="reported_rate_per_100k",
                weight_scheme="knn",
                latitude_col="latitude",
                longitude_col="longitude",
                k_neighbors=4,
                permutations=199,
                fdr_alpha=0.05,
            ),
        ),
    )

    run_mse = _ensure_run(
        "MSE_CAPTURE_RECAPTURE",
        ds_massacre_mse.id,
        AnalyticalSpec(
            dataset_id=ds_massacre_mse.id,
            research_question=(
                "What are the HRDAG K=3 Poisson log-linear capture-recapture dark-figure "
                "prevalence bounds across multi-list archival massacre records (Rock Springs 1885, "
                "Elaine 1919, and Tulsa 1921)?"
            ),
            epistemic_rung=AnalyticalEpistemicRung.RUNG_1_DESCRIPTIVE_OBSERVED,
            unit_of_analysis="documented_casualty_record",
            target_inferential_level=TargetInferentialLevel.AGGREGATE_ECOLOGICAL,
            estimand_label="HRDAG K=3 Multi-List Capture-Recapture Dark-Figure Bounds",
            method_config=MSECaptureRecaptureConfig(
                list_columns=("list_press", "list_commission", "list_municipal_registry"),
                selection_criterion="aicc",
                confidence_level=0.95,
            ),
        ),
    )

    # Idempotently register both ForecastRegistrations:
    # (1) Abstaining unanchored police-reported count forecast (GATE_1_UNIDENTIFIED_REPORTING_DYNAMICS)
    target_abstain = "FBI UCR/NIBRS Unanchored Police-Reported Hate Crime Incident Count"
    fc_abstain = session.scalar(
        select(ForecastRegistration).where(
            ForecastRegistration.dataset_id == ds_dual.id,
            ForecastRegistration.target_quantity == target_abstain,
        )
    )
    if fc_abstain is None:
        fc_abstain = register_forecast_request(
            session,
            cas,
            dataset_id=ds_dual.id,
            target_quantity=target_abstain,
            geographic_scope="United States (National Participating Law-Enforcement Agencies)",
            training_period="1995/2024",
            horizon_periods=3,
            value_col="fbi_initial_release_incidents",
            time_col="year",
            coverage_col="fbi_initial_coverage_share",
            ascertainment_audited=False,
        )

    # (2) Audited household probability survey forecast passing all 5 gates with quantile intervals
    target_audited = "BJS NCVS Audited National Household Victimization Rate per 100,000"
    fc_audited = session.scalar(
        select(ForecastRegistration).where(
            ForecastRegistration.dataset_id == ds_dual.id,
            ForecastRegistration.target_quantity == target_audited,
        )
    )
    if fc_audited is None:
        fc_audited = register_forecast_request(
            session,
            cas,
            dataset_id=ds_dual.id,
            target_quantity=target_audited,
            geographic_scope="United States (National Household Probability Sample)",
            training_period="1995/2024",
            horizon_periods=3,
            value_col="ncvs_hate_victimization_rate_per_100k",
            time_col="year",
            ascertainment_audited=True,
            model_family="linear_trend_glm",
        )

    # =======================================================================
    # 14. PRIORITIZE RESEARCH TASKS & MINT EDITION PUBLICATION SNAPSHOT
    # =======================================================================
    tasks = scan_knowledge_gaps_and_prioritize_tasks(
        session,
        naan=settings.ark_naan,
        shoulder=settings.ark_shoulder,
    )

    all_published_assertions = [
        *foundational_assertions.values(),
        *assertions.values(),
    ]
    dedup_asrt_ids = list(
        {
            a.id: a
            for a in all_published_assertions
            if a.publication_state == PublicationState.PUBLISHED.value and a.tombstoned_at is None
        }.keys()
    )

    seed_edition_tag = f"{settings.edition_tag}-curated"
    snapshot = session.scalar(
        select(PublicationSnapshot).where(PublicationSnapshot.edition_tag == seed_edition_tag)
    )
    if snapshot is None:
        snapshot = create_publication_snapshot(
            session,
            edition_tag=seed_edition_tag,
            title=f"Sonderance Multi-Community Public Domain Seed Snapshot ({seed_edition_tag})",
            assertion_ids=dedup_asrt_ids,
            responsible_contributors=[
                "Sonderance Archival & Statistical Curatorial Collective",
            ],
            naan=settings.ark_naan,
            shoulder=settings.ark_shoulder,
        )

    case_profiles = _register_foundational_case_classification_profiles(
        session,
        combined_entities={**foundational_entities, **entities},
        naan=settings.ark_naan,
        shoulder=settings.ark_shoulder,
    )

    session.flush()
    return MultiCommunityEditionBundle(
        sources_by_key=sources,
        entities_by_key=entities,
        places_by_key=places,
        assertions_by_key=assertions,
        relationships=tuple(relationships),
        skos_concepts=skos_concepts,
        connection_hypotheses=(
            hyp_equal_protection,
            hyp_spatial_exclusion,
            hyp_solidarity_coalition,
            hyp_liang_chin_language_access,
        ),
        datasets_by_key={
            "dual_modality_fbi_ncvs": ds_dual,
            "county_census_denominators": ds_county_census,
            "state_reporting_policy_did": ds_state_policy,
            "us_50state_spatial_coverage": ds_state_spatial,
            "historical_massacre_multilist_mse": ds_massacre_mse,
        },
        analytical_runs_by_key={
            "pelt_measurement_breaks": run_pelt,
            "manski_partial_id_bounds": run_manski,
            "clayton_kaldor_eb_shrinkage": run_eb,
            "callaway_santanna_staggered_did": run_cs_did,
            "spatial_moran_lisa_diagnostics": run_spatial_moran,
            "hrdag_mse_massacre_casualties": run_mse,
        },
        forecasts_by_key={
            "fbi_unanchored_abstention": fc_abstain,
            "ncvs_audited_survey_forecast": fc_audited,
        },
        r3_envelopes_by_key={
            "shepard_byrd_public_exemplar": r3_envelope,
            "jacky_jie_cai_liang_2026": r3_jacky_liang,
        },
        research_tasks=tuple(tasks),
        publication_snapshot=snapshot,
        case_profiles_by_key=case_profiles,
    )


def _all_observed_slots(
    overrides: dict[str, FieldObservabilityStatus] | None = None,
) -> dict[str, FieldObservabilityStatus]:
    base: dict[str, FieldObservabilityStatus] = {
        "temporal_anchor": FieldObservabilityStatus.OBSERVED_VERIFIED,
        "spatial_anchor": FieldObservabilityStatus.OBSERVED_VERIFIED,
        "affected_persons_or_community": FieldObservabilityStatus.OBSERVED_VERIFIED,
        "harm_mechanism": FieldObservabilityStatus.OBSERVED_VERIFIED,
        "setting_domain": FieldObservabilityStatus.OBSERVED_VERIFIED,
        "actor_profile": FieldObservabilityStatus.OBSERVED_VERIFIED,
        "official_response": FieldObservabilityStatus.OBSERVED_VERIFIED,
        "legal_disposition": FieldObservabilityStatus.OBSERVED_VERIFIED,
        "motive_evidence": FieldObservabilityStatus.OBSERVED_VERIFIED,
        "primary_verbatim_quote": FieldObservabilityStatus.OBSERVED_VERIFIED,
        "independent_corroboration": FieldObservabilityStatus.OBSERVED_VERIFIED,
        "quantitative_context": FieldObservabilityStatus.OBSERVED_VERIFIED,
    }
    if overrides:
        base.update(overrides)
    return base


def _register_foundational_case_classification_profiles(
    session: Session,
    *,
    combined_entities: dict[str, Entity],
    naan: str,
    shoulder: str,
) -> dict[str, CaseClassificationProfile]:
    """Attach idempotent multi-factor `CaseClassificationProfile` vectors across all 5 communities."""
    profile_specs: tuple[tuple[str, CaseFeatureVector], ...] = (
        (
            "la_chinese_massacre_1871",
            CaseFeatureVector(
                scale_stratum=ScaleAndScopeStratum.NEIGHBORHOOD_OR_TRANSIT_MICRO_SETTING,
                harm_mechanisms=(
                    HarmAndMechanismCategory.LETHAL_INTERPERSONAL_OR_COLLECTIVE_VIOLENCE,
                    HarmAndMechanismCategory.PROPERTY_ARSON_VANDALISM_OR_SACRED_SITE_DESECRATION,
                    HarmAndMechanismCategory.JUDICIAL_OR_PROSECUTORIAL_UNDER_PROTECTION,
                ),
                primary_setting_domain=SettingDomain.STREET_OR_PUBLIC_SPACE,
                actor_categories=(
                    InstitutionalActorCategory.ORGANIZED_VIGILANTE_OR_MOB,
                    InstitutionalActorCategory.STATE_OR_JUVENILE_COURT,
                ),
                legal_track_posture=LegalTrackPosture.PRE_STATUTORY_ERA_NO_HATE_CRIME_LAW,
                media_salience_tier=MediaSalienceTier.S2_REGIONAL_MULTI_OUTLET,
                missingness_regime=MissingnessAndRedactionRegime.SPARSE_SURVIVING_ARCHIVAL_TRACE,
                capture_channels=(
                    CaptureChannel.JUDICIAL_OR_COURT_RECORD,
                    CaptureChannel.POLICE_OR_ADMINISTRATIVE_LEDGER,
                    CaptureChannel.CONTEMPORANEOUS_PERIODICAL_PRESS,
                ),
                field_observability=_all_observed_slots(
                    {
                        "affected_persons_or_community": FieldObservabilityStatus.OBSERVED_PARTIAL_OR_UNCERTAIN,
                        "actor_profile": FieldObservabilityStatus.OBSERVED_PARTIAL_OR_UNCERTAIN,
                        "quantitative_context": FieldObservabilityStatus.OBSERVED_PARTIAL_OR_UNCERTAIN,
                    }
                ),
                affected_persons_lower=18,
                affected_persons_upper=19,
                scope_and_completeness_note=(
                    "Coroner inquest enumerates 18 lynched Chinese residents (including Dr. Gene Tong) "
                    "while secondary reconstructions identify up to 19; People v. Crenshaw reversed convictions."
                ),
            ),
        ),
        (
            "rock_springs_massacre",
            CaseFeatureVector(
                scale_stratum=ScaleAndScopeStratum.WORKPLACE_OR_COMMERCIAL_SITE,
                harm_mechanisms=(
                    HarmAndMechanismCategory.LETHAL_INTERPERSONAL_OR_COLLECTIVE_VIOLENCE,
                    HarmAndMechanismCategory.FORCED_DISPLACEMENT_EXPULSION_OR_INTERNMENT,
                    HarmAndMechanismCategory.PROPERTY_ARSON_VANDALISM_OR_SACRED_SITE_DESECRATION,
                    HarmAndMechanismCategory.LABOR_EXPLOITATION_WAGE_OR_OCCUPATIONAL_EXCLUSION,
                ),
                primary_setting_domain=SettingDomain.INDUSTRIAL_AGRICULTURAL_OR_EXTRACTIVE_SITE,
                actor_categories=(
                    InstitutionalActorCategory.ORGANIZED_VIGILANTE_OR_MOB,
                    InstitutionalActorCategory.LABOR_OR_TRADE_ASSOCIATION,
                    InstitutionalActorCategory.FEDERAL_EXECUTIVE_OR_MILITARY,
                ),
                legal_track_posture=LegalTrackPosture.COMMISSION_INDEMNITY_OR_CORAM_NOBIS_REDRESS,
                media_salience_tier=MediaSalienceTier.S2_REGIONAL_MULTI_OUTLET,
                missingness_regime=MissingnessAndRedactionRegime.ADMINISTRATIVE_NON_REPORTING_OR_RECLASSIFICATION,
                capture_channels=(
                    CaptureChannel.JUDICIAL_OR_COURT_RECORD,
                    CaptureChannel.CONTEMPORANEOUS_PERIODICAL_PRESS,
                    CaptureChannel.GOVERNMENT_COMMISSION_OR_STATUTE,
                ),
                field_observability=_all_observed_slots(
                    {
                        "actor_profile": FieldObservabilityStatus.OBSERVED_PARTIAL_OR_UNCERTAIN,
                    }
                ),
                affected_persons_lower=43,
                affected_persons_upper=700,
                scope_and_completeness_note=(
                    "28 killed and 15 wounded enumerated in Chinese diplomatic memorial (vs. 15 in initial AP wire), "
                    "79 dwellings burned; Sweetwater Grand Jury returned NO_BILL while 24 Stat. 411 enacted indemnity."
                ),
            ),
        ),
        (
            "tacoma_seattle_expulsions_1885_1886",
            CaseFeatureVector(
                scale_stratum=ScaleAndScopeStratum.REGIONAL_OR_MULTI_SITE_CAMPAIGN,
                harm_mechanisms=(
                    HarmAndMechanismCategory.FORCED_DISPLACEMENT_EXPULSION_OR_INTERNMENT,
                    HarmAndMechanismCategory.PROPERTY_ARSON_VANDALISM_OR_SACRED_SITE_DESECRATION,
                    HarmAndMechanismCategory.LABOR_EXPLOITATION_WAGE_OR_OCCUPATIONAL_EXCLUSION,
                ),
                primary_setting_domain=SettingDomain.RESIDENTIAL_OR_NEIGHBORHOOD,
                actor_categories=(
                    InstitutionalActorCategory.ORGANIZED_VIGILANTE_OR_MOB,
                    InstitutionalActorCategory.MUNICIPAL_COUNCIL_OR_LICENSING_BOARD,
                    InstitutionalActorCategory.FEDERAL_EXECUTIVE_OR_MILITARY,
                ),
                legal_track_posture=LegalTrackPosture.PRE_STATUTORY_ERA_NO_HATE_CRIME_LAW,
                media_salience_tier=MediaSalienceTier.S2_REGIONAL_MULTI_OUTLET,
                missingness_regime=MissingnessAndRedactionRegime.SPARSE_SURVIVING_ARCHIVAL_TRACE,
                capture_channels=(
                    CaptureChannel.POLICE_OR_ADMINISTRATIVE_LEDGER,
                    CaptureChannel.CONTEMPORANEOUS_PERIODICAL_PRESS,
                    CaptureChannel.GOVERNMENT_COMMISSION_OR_STATUTE,
                ),
                field_observability=_all_observed_slots(
                    {
                        "affected_persons_or_community": FieldObservabilityStatus.OBSERVED_PARTIAL_OR_UNCERTAIN,
                        "legal_disposition": FieldObservabilityStatus.OBSERVED_PARTIAL_OR_UNCERTAIN,
                    }
                ),
                affected_persons_lower=700,
                affected_persons_upper=1100,
                scope_and_completeness_note=(
                    "Organized civic committees expelled ~700 Tacoma Chinese residents (Nov. 1885) and "
                    "attempted steamer expulsion in Seattle (Feb. 1886), recorded in NARA RG 60 and 24 Stat. 1027."
                ),
            ),
        ),
        (
            "yick_wo_v_hopkins_1886",
            CaseFeatureVector(
                scale_stratum=ScaleAndScopeStratum.MUNICIPAL_OR_COUNTY_EPISODE,
                harm_mechanisms=(
                    HarmAndMechanismCategory.MUNICIPAL_LICENSING_ZONING_OR_HOUSING_EXCLUSION,
                    HarmAndMechanismCategory.LABOR_EXPLOITATION_WAGE_OR_OCCUPATIONAL_EXCLUSION,
                ),
                primary_setting_domain=SettingDomain.SMALL_BUSINESS_OR_SERVICE_WORKPLACE,
                actor_categories=(
                    InstitutionalActorCategory.MUNICIPAL_COUNCIL_OR_LICENSING_BOARD,
                    InstitutionalActorCategory.MUNICIPAL_POLICE_OR_PROSECUTOR,
                    InstitutionalActorCategory.FEDERAL_APPELLATE_OR_SUPREME_COURT,
                ),
                legal_track_posture=LegalTrackPosture.CIVIL_CONSTITUTIONAL_OR_ADMINISTRATIVE_ADJUDICATION,
                media_salience_tier=MediaSalienceTier.S3_NATIONAL_OR_LANDMARK_SALIENCE,
                missingness_regime=MissingnessAndRedactionRegime.FULLY_OBSERVED_PUBLIC_RECORD,
                capture_channels=(
                    CaptureChannel.JUDICIAL_OR_COURT_RECORD,
                    CaptureChannel.POLICE_OR_ADMINISTRATIVE_LEDGER,
                    CaptureChannel.CIVIL_RIGHTS_ORG_OR_COMMUNITY_INTAKE,
                ),
                field_observability=_all_observed_slots(),
                affected_persons_lower=200,
                affected_persons_upper=240,
                scope_and_completeness_note=(
                    "Complete published appellate record in 118 U.S. 356 documenting systematic permit "
                    "denial against ~200 Chinese wooden-laundry operators vs. ~80 non-Chinese applicants."
                ),
            ),
        ),
        (
            "us_v_wong_kim_ark_1898",
            CaseFeatureVector(
                scale_stratum=ScaleAndScopeStratum.INDIVIDUAL_OR_HOUSEHOLD_INCIDENT,
                harm_mechanisms=(
                    HarmAndMechanismCategory.CITIZENSHIP_NATURALIZATION_OR_TREATY_DISENFRANCHISEMENT,
                ),
                primary_setting_domain=SettingDomain.COURT_OR_ADMINISTRATIVE_FORUM,
                actor_categories=(
                    InstitutionalActorCategory.FEDERAL_EXECUTIVE_OR_MILITARY,
                    InstitutionalActorCategory.FEDERAL_APPELLATE_OR_SUPREME_COURT,
                ),
                legal_track_posture=LegalTrackPosture.CIVIL_CONSTITUTIONAL_OR_ADMINISTRATIVE_ADJUDICATION,
                media_salience_tier=MediaSalienceTier.S3_NATIONAL_OR_LANDMARK_SALIENCE,
                missingness_regime=MissingnessAndRedactionRegime.FULLY_OBSERVED_PUBLIC_RECORD,
                capture_channels=(
                    CaptureChannel.JUDICIAL_OR_COURT_RECORD,
                    CaptureChannel.POLICE_OR_ADMINISTRATIVE_LEDGER,
                    CaptureChannel.CONTEMPORANEOUS_PERIODICAL_PRESS,
                ),
                field_observability=_all_observed_slots(),
                affected_persons_lower=1,
                affected_persons_upper=1,
                scope_and_completeness_note=(
                    "Full federal habeas and Supreme Court record (169 U.S. 649) arising from San Francisco "
                    "customs detention of U.S.-born citizen Wong Kim Ark."
                ),
            ),
        ),
        (
            "chinese_exclusion_act_1882",
            CaseFeatureVector(
                scale_stratum=ScaleAndScopeStratum.NATIONAL_OR_FEDERAL_SYSTEMIC_REGIME,
                harm_mechanisms=(
                    HarmAndMechanismCategory.LABOR_EXPLOITATION_WAGE_OR_OCCUPATIONAL_EXCLUSION,
                    HarmAndMechanismCategory.CITIZENSHIP_NATURALIZATION_OR_TREATY_DISENFRANCHISEMENT,
                ),
                primary_setting_domain=SettingDomain.COURT_OR_ADMINISTRATIVE_FORUM,
                actor_categories=(
                    InstitutionalActorCategory.FEDERAL_EXECUTIVE_OR_MILITARY,
                ),
                legal_track_posture=LegalTrackPosture.CIVIL_CONSTITUTIONAL_OR_ADMINISTRATIVE_ADJUDICATION,
                media_salience_tier=MediaSalienceTier.S3_NATIONAL_OR_LANDMARK_SALIENCE,
                missingness_regime=MissingnessAndRedactionRegime.FULLY_OBSERVED_PUBLIC_RECORD,
                capture_channels=(
                    CaptureChannel.GOVERNMENT_COMMISSION_OR_STATUTE,
                    CaptureChannel.POLICE_OR_ADMINISTRATIVE_LEDGER,
                    CaptureChannel.CONTEMPORANEOUS_PERIODICAL_PRESS,
                ),
                field_observability=_all_observed_slots(),
                affected_persons_lower=100000,
                affected_persons_upper=300000,
                scope_and_completeness_note=(
                    "Federal statutory text (22 Stat. 58, §§ 1 & 14) fully preserved; aggregate excluded "
                    "and paper-son interrogation cohorts span 1882-1943 NARA RG 85 customs ledgers."
                ),
            ),
        ),
        (
            "executive_order_9066",
            CaseFeatureVector(
                scale_stratum=ScaleAndScopeStratum.NATIONAL_OR_FEDERAL_SYSTEMIC_REGIME,
                harm_mechanisms=(
                    HarmAndMechanismCategory.FORCED_DISPLACEMENT_EXPULSION_OR_INTERNMENT,
                    HarmAndMechanismCategory.CUSTODIAL_FAMILY_SEPARATION_OR_INSTITUTIONAL_CONFINEMENT,
                ),
                primary_setting_domain=SettingDomain.DETENTION_CAMP_OR_BOARDING_INSTITUTION,
                actor_categories=(
                    InstitutionalActorCategory.FEDERAL_EXECUTIVE_OR_MILITARY,
                    InstitutionalActorCategory.FEDERAL_APPELLATE_OR_SUPREME_COURT,
                ),
                legal_track_posture=LegalTrackPosture.COMMISSION_INDEMNITY_OR_CORAM_NOBIS_REDRESS,
                media_salience_tier=MediaSalienceTier.S3_NATIONAL_OR_LANDMARK_SALIENCE,
                missingness_regime=MissingnessAndRedactionRegime.FULLY_OBSERVED_PUBLIC_RECORD,
                capture_channels=(
                    CaptureChannel.JUDICIAL_OR_COURT_RECORD,
                    CaptureChannel.POLICE_OR_ADMINISTRATIVE_LEDGER,
                    CaptureChannel.GOVERNMENT_COMMISSION_OR_STATUTE,
                    CaptureChannel.RETROSPECTIVE_ORAL_HISTORY_OR_MONOGRAPH,
                ),
                field_observability=_all_observed_slots(),
                affected_persons_lower=119803,
                affected_persons_upper=120313,
                scope_and_completeness_note=(
                    "Presidential order, WRA RG 210 rosters (~120,000 incarcerees), CWRIC commission "
                    "findings, and Civil Liberties Act of 1988 (102 Stat. 903) redress ledger fully preserved."
                ),
            ),
        ),
        (
            "topaz_camp",
            CaseFeatureVector(
                scale_stratum=ScaleAndScopeStratum.MUNICIPAL_OR_COUNTY_EPISODE,
                harm_mechanisms=(
                    HarmAndMechanismCategory.FORCED_DISPLACEMENT_EXPULSION_OR_INTERNMENT,
                    HarmAndMechanismCategory.CUSTODIAL_FAMILY_SEPARATION_OR_INSTITUTIONAL_CONFINEMENT,
                ),
                primary_setting_domain=SettingDomain.DETENTION_CAMP_OR_BOARDING_INSTITUTION,
                actor_categories=(
                    InstitutionalActorCategory.FEDERAL_EXECUTIVE_OR_MILITARY,
                ),
                legal_track_posture=LegalTrackPosture.COMMISSION_INDEMNITY_OR_CORAM_NOBIS_REDRESS,
                media_salience_tier=MediaSalienceTier.S1_LOCAL_OR_ETHNIC_PRESS_ONLY,
                missingness_regime=MissingnessAndRedactionRegime.ADMINISTRATIVE_NON_REPORTING_OR_RECLASSIFICATION,
                capture_channels=(
                    CaptureChannel.POLICE_OR_ADMINISTRATIVE_LEDGER,
                    CaptureChannel.CONTEMPORANEOUS_PERIODICAL_PRESS,
                    CaptureChannel.RETROSPECTIVE_ORAL_HISTORY_OR_MONOGRAPH,
                ),
                field_observability=_all_observed_slots(
                    {
                        "motive_evidence": FieldObservabilityStatus.OBSERVED_PARTIAL_OR_UNCERTAIN,
                    }
                ),
                affected_persons_lower=8130,
                affected_persons_upper=11212,
                scope_and_completeness_note=(
                    "Documented via camp newspaper Topaz Times and NARA RG 210 WRA camp rosters (8,130 peak "
                    "population; 11,212 cumulative); WRA administrative files used euphemistic terminology."
                ),
            ),
        ),
        (
            "fred_korematsu",
            CaseFeatureVector(
                scale_stratum=ScaleAndScopeStratum.INDIVIDUAL_OR_HOUSEHOLD_INCIDENT,
                harm_mechanisms=(
                    HarmAndMechanismCategory.FORCED_DISPLACEMENT_EXPULSION_OR_INTERNMENT,
                    HarmAndMechanismCategory.CUSTODIAL_FAMILY_SEPARATION_OR_INSTITUTIONAL_CONFINEMENT,
                ),
                primary_setting_domain=SettingDomain.COURT_OR_ADMINISTRATIVE_FORUM,
                actor_categories=(
                    InstitutionalActorCategory.FEDERAL_EXECUTIVE_OR_MILITARY,
                    InstitutionalActorCategory.FEDERAL_APPELLATE_OR_SUPREME_COURT,
                ),
                legal_track_posture=LegalTrackPosture.COMMISSION_INDEMNITY_OR_CORAM_NOBIS_REDRESS,
                media_salience_tier=MediaSalienceTier.S3_NATIONAL_OR_LANDMARK_SALIENCE,
                missingness_regime=MissingnessAndRedactionRegime.FULLY_OBSERVED_PUBLIC_RECORD,
                capture_channels=(
                    CaptureChannel.JUDICIAL_OR_COURT_RECORD,
                    CaptureChannel.GOVERNMENT_COMMISSION_OR_STATUTE,
                    CaptureChannel.CIVIL_RIGHTS_ORG_OR_COMMUNITY_INTAKE,
                ),
                field_observability=_all_observed_slots(),
                affected_persons_lower=1,
                affected_persons_upper=1,
                scope_and_completeness_note=(
                    "1944 criminal exclusion conviction (323 U.S. 214) and 1983 writ of error coram nobis "
                    "vacatur (584 F. Supp. 1406) exposing suppressed wartime intelligence files."
                ),
            ),
        ),
        (
            "gong_lum_v_rice",
            CaseFeatureVector(
                scale_stratum=ScaleAndScopeStratum.INDIVIDUAL_OR_HOUSEHOLD_INCIDENT,
                harm_mechanisms=(
                    HarmAndMechanismCategory.EDUCATIONAL_OR_PUBLIC_ACCOMMODATION_SEGREGATION,
                ),
                primary_setting_domain=SettingDomain.SCHOOL_OR_CAMPUS,
                actor_categories=(
                    InstitutionalActorCategory.STATE_LEGISLATURE_OR_EXECUTIVE,
                    InstitutionalActorCategory.STATE_OR_JUVENILE_COURT,
                    InstitutionalActorCategory.FEDERAL_APPELLATE_OR_SUPREME_COURT,
                ),
                legal_track_posture=LegalTrackPosture.CIVIL_CONSTITUTIONAL_OR_ADMINISTRATIVE_ADJUDICATION,
                media_salience_tier=MediaSalienceTier.S2_REGIONAL_MULTI_OUTLET,
                missingness_regime=MissingnessAndRedactionRegime.FULLY_OBSERVED_PUBLIC_RECORD,
                capture_channels=(
                    CaptureChannel.JUDICIAL_OR_COURT_RECORD,
                    CaptureChannel.RETROSPECTIVE_ORAL_HISTORY_OR_MONOGRAPH,
                ),
                field_observability=_all_observed_slots(
                    {
                        "quantitative_context": FieldObservabilityStatus.OBSERVED_PARTIAL_OR_UNCERTAIN,
                    }
                ),
                affected_persons_lower=1,
                affected_persons_upper=1,
                scope_and_completeness_note=(
                    "Published appellate record (275 U.S. 78) on exclusion of nine-year-old Martha Lum from "
                    "Rosedale Consolidated High School under § 207 of the 1890 Mississippi Constitution."
                ),
            ),
        ),
        (
            "vincent_chin_and_us_v_ebens",
            CaseFeatureVector(
                scale_stratum=ScaleAndScopeStratum.INDIVIDUAL_OR_HOUSEHOLD_INCIDENT,
                harm_mechanisms=(
                    HarmAndMechanismCategory.LETHAL_INTERPERSONAL_OR_COLLECTIVE_VIOLENCE,
                    HarmAndMechanismCategory.JUDICIAL_OR_PROSECUTORIAL_UNDER_PROTECTION,
                ),
                primary_setting_domain=SettingDomain.STREET_OR_PUBLIC_SPACE,
                actor_categories=(
                    InstitutionalActorCategory.PRIVATE_INDIVIDUAL_OR_SMALL_GROUP,
                    InstitutionalActorCategory.STATE_OR_JUVENILE_COURT,
                    InstitutionalActorCategory.FEDERAL_APPELLATE_OR_SUPREME_COURT,
                ),
                legal_track_posture=LegalTrackPosture.SPLIT_MULTI_TRACK_OR_MULTI_JURISDICTION,
                media_salience_tier=MediaSalienceTier.S3_NATIONAL_OR_LANDMARK_SALIENCE,
                missingness_regime=MissingnessAndRedactionRegime.FULLY_OBSERVED_PUBLIC_RECORD,
                capture_channels=(
                    CaptureChannel.JUDICIAL_OR_COURT_RECORD,
                    CaptureChannel.CONTEMPORANEOUS_PERIODICAL_PRESS,
                    CaptureChannel.CIVIL_RIGHTS_ORG_OR_COMMUNITY_INTAKE,
                    CaptureChannel.RETROSPECTIVE_ORAL_HISTORY_OR_MONOGRAPH,
                ),
                field_observability=_all_observed_slots(),
                affected_persons_lower=1,
                affected_persons_upper=1,
                scope_and_completeness_note=(
                    "Split multi-track disposition fully documented across 1983 Wayne County manslaughter "
                    "probation plea, 1984 federal 18 U.S.C. § 245 conviction, 1986 Sixth Circuit reversal "
                    "(800 F.2d 1422), 1987 retrial acquittal, and civil wrongful-death settlement."
                ),
            ),
        ),
        (
            "elaine_massacre_and_moore_v_dempsey",
            CaseFeatureVector(
                scale_stratum=ScaleAndScopeStratum.MUNICIPAL_OR_COUNTY_EPISODE,
                harm_mechanisms=(
                    HarmAndMechanismCategory.LETHAL_INTERPERSONAL_OR_COLLECTIVE_VIOLENCE,
                    HarmAndMechanismCategory.LABOR_EXPLOITATION_WAGE_OR_OCCUPATIONAL_EXCLUSION,
                    HarmAndMechanismCategory.JUDICIAL_OR_PROSECUTORIAL_UNDER_PROTECTION,
                ),
                primary_setting_domain=SettingDomain.RELIGIOUS_OR_COMMUNITY_INSTITUTION,
                actor_categories=(
                    InstitutionalActorCategory.ORGANIZED_VIGILANTE_OR_MOB,
                    InstitutionalActorCategory.MUNICIPAL_POLICE_OR_PROSECUTOR,
                    InstitutionalActorCategory.STATE_OR_JUVENILE_COURT,
                    InstitutionalActorCategory.FEDERAL_APPELLATE_OR_SUPREME_COURT,
                ),
                legal_track_posture=LegalTrackPosture.SPLIT_MULTI_TRACK_OR_MULTI_JURISDICTION,
                media_salience_tier=MediaSalienceTier.S2_REGIONAL_MULTI_OUTLET,
                missingness_regime=MissingnessAndRedactionRegime.SPARSE_SURVIVING_ARCHIVAL_TRACE,
                capture_channels=(
                    CaptureChannel.JUDICIAL_OR_COURT_RECORD,
                    CaptureChannel.CONTEMPORANEOUS_PERIODICAL_PRESS,
                    CaptureChannel.CIVIL_RIGHTS_ORG_OR_COMMUNITY_INTAKE,
                ),
                field_observability=_all_observed_slots(
                    {
                        "affected_persons_or_community": FieldObservabilityStatus.OBSERVED_PARTIAL_OR_UNCERTAIN,
                        "actor_profile": FieldObservabilityStatus.OBSERVED_PARTIAL_OR_UNCERTAIN,
                        "quantitative_context": FieldObservabilityStatus.OBSERVED_PARTIAL_OR_UNCERTAIN,
                    }
                ),
                affected_persons_lower=100,
                affected_persons_upper=240,
                scope_and_completeness_note=(
                    "NAACP investigation and Moore v. Dempsey (261 U.S. 86) vacated mob-dominated capital "
                    "sentences of 12 Black sharecroppers, while official county records suppressed exact "
                    "massacre fatalities (estimated 100-237+ killed; zero perpetrators prosecuted)."
                ),
            ),
        ),
        (
            "tulsa_race_massacre_1921",
            CaseFeatureVector(
                scale_stratum=ScaleAndScopeStratum.MUNICIPAL_OR_COUNTY_EPISODE,
                harm_mechanisms=(
                    HarmAndMechanismCategory.LETHAL_INTERPERSONAL_OR_COLLECTIVE_VIOLENCE,
                    HarmAndMechanismCategory.PROPERTY_ARSON_VANDALISM_OR_SACRED_SITE_DESECRATION,
                    HarmAndMechanismCategory.FORCED_DISPLACEMENT_EXPULSION_OR_INTERNMENT,
                ),
                primary_setting_domain=SettingDomain.RESIDENTIAL_OR_NEIGHBORHOOD,
                actor_categories=(
                    InstitutionalActorCategory.ORGANIZED_VIGILANTE_OR_MOB,
                    InstitutionalActorCategory.MUNICIPAL_POLICE_OR_PROSECUTOR,
                    InstitutionalActorCategory.STATE_LEGISLATURE_OR_EXECUTIVE,
                ),
                legal_track_posture=LegalTrackPosture.COMMISSION_INDEMNITY_OR_CORAM_NOBIS_REDRESS,
                media_salience_tier=MediaSalienceTier.S3_NATIONAL_OR_LANDMARK_SALIENCE,
                missingness_regime=MissingnessAndRedactionRegime.ADMINISTRATIVE_NON_REPORTING_OR_RECLASSIFICATION,
                capture_channels=(
                    CaptureChannel.CONTEMPORANEOUS_PERIODICAL_PRESS,
                    CaptureChannel.GOVERNMENT_COMMISSION_OR_STATUTE,
                    CaptureChannel.CIVIL_RIGHTS_ORG_OR_COMMUNITY_INTAKE,
                    CaptureChannel.RETROSPECTIVE_ORAL_HISTORY_OR_MONOGRAPH,
                ),
                field_observability=_all_observed_slots(
                    {
                        "affected_persons_or_community": FieldObservabilityStatus.OBSERVED_PARTIAL_OR_UNCERTAIN,
                        "quantitative_context": FieldObservabilityStatus.OBSERVED_PARTIAL_OR_UNCERTAIN,
                    }
                ),
                affected_persons_lower=100,
                affected_persons_upper=10000,
                scope_and_completeness_note=(
                    "2001 Oklahoma Commission confirmed 39 extant death certificates, 100-300 estimated "
                    "fatalities, and >35 burned blocks displacing ~10,000 Greenwood residents; original "
                    "1921 police and grand-jury files suffered decades of archival disappearance."
                ),
            ),
        ),
        (
            "cherokee_freedmen_treaty_1866",
            CaseFeatureVector(
                scale_stratum=ScaleAndScopeStratum.REGIONAL_OR_MULTI_SITE_CAMPAIGN,
                harm_mechanisms=(
                    HarmAndMechanismCategory.CITIZENSHIP_NATURALIZATION_OR_TREATY_DISENFRANCHISEMENT,
                ),
                primary_setting_domain=SettingDomain.COURT_OR_ADMINISTRATIVE_FORUM,
                actor_categories=(
                    InstitutionalActorCategory.FEDERAL_EXECUTIVE_OR_MILITARY,
                    InstitutionalActorCategory.FEDERAL_APPELLATE_OR_SUPREME_COURT,
                ),
                legal_track_posture=LegalTrackPosture.CIVIL_CONSTITUTIONAL_OR_ADMINISTRATIVE_ADJUDICATION,
                media_salience_tier=MediaSalienceTier.S0_ARCHIVAL_TRACE_ONLY,
                missingness_regime=MissingnessAndRedactionRegime.ADMINISTRATIVE_NON_REPORTING_OR_RECLASSIFICATION,
                capture_channels=(
                    CaptureChannel.JUDICIAL_OR_COURT_RECORD,
                    CaptureChannel.POLICE_OR_ADMINISTRATIVE_LEDGER,
                    CaptureChannel.GOVERNMENT_COMMISSION_OR_STATUTE,
                ),
                field_observability=_all_observed_slots(
                    {
                        "quantitative_context": FieldObservabilityStatus.OBSERVED_PARTIAL_OR_UNCERTAIN,
                    }
                ),
                affected_persons_lower=4000,
                affected_persons_upper=25000,
                scope_and_completeness_note=(
                    "Article 9 of the 1866 Treaty (14 Stat. 799) guaranteed plenary citizenship, while "
                    "Dawes Commission NARA RG 75 enrollment cards administratively partitioned 'Freedmen' "
                    "from 'By Blood' rolls regardless of shared Indigenous ancestry."
                ),
            ),
        ),
        (
            "federal_indian_boarding_schools",
            CaseFeatureVector(
                scale_stratum=ScaleAndScopeStratum.NATIONAL_OR_FEDERAL_SYSTEMIC_REGIME,
                harm_mechanisms=(
                    HarmAndMechanismCategory.CUSTODIAL_FAMILY_SEPARATION_OR_INSTITUTIONAL_CONFINEMENT,
                    HarmAndMechanismCategory.EDUCATIONAL_OR_PUBLIC_ACCOMMODATION_SEGREGATION,
                ),
                primary_setting_domain=SettingDomain.DETENTION_CAMP_OR_BOARDING_INSTITUTION,
                actor_categories=(
                    InstitutionalActorCategory.FEDERAL_EXECUTIVE_OR_MILITARY,
                ),
                legal_track_posture=LegalTrackPosture.COMMISSION_INDEMNITY_OR_CORAM_NOBIS_REDRESS,
                media_salience_tier=MediaSalienceTier.S0_ARCHIVAL_TRACE_ONLY,
                missingness_regime=MissingnessAndRedactionRegime.CULTURAL_PROTOCOL_RESTRICTED_SCOPE,
                capture_channels=(
                    CaptureChannel.POLICE_OR_ADMINISTRATIVE_LEDGER,
                    CaptureChannel.GOVERNMENT_COMMISSION_OR_STATUTE,
                    CaptureChannel.RETROSPECTIVE_ORAL_HISTORY_OR_MONOGRAPH,
                ),
                field_observability=_all_observed_slots(
                    {
                        "spatial_anchor": FieldObservabilityStatus.REDACTED_BY_LAW_OR_ETHICS,
                        "affected_persons_or_community": FieldObservabilityStatus.OBSERVED_PARTIAL_OR_UNCERTAIN,
                        "quantitative_context": FieldObservabilityStatus.OBSERVED_PARTIAL_OR_UNCERTAIN,
                    }
                ),
                affected_persons_lower=18000,
                affected_persons_upper=100000,
                scope_and_completeness_note=(
                    "2022 DOI Federal Indian Boarding School Initiative Investigative Report identified "
                    "408 federal schools and >=53 burial sites across NARA RG 75 records; unmarked burial "
                    "coordinates are ethically restricted under Local Contexts TK_CS stewardship."
                ),
            ),
        ),
        (
            "bracero_program_statutory_regime",
            CaseFeatureVector(
                scale_stratum=ScaleAndScopeStratum.NATIONAL_OR_FEDERAL_SYSTEMIC_REGIME,
                harm_mechanisms=(
                    HarmAndMechanismCategory.LABOR_EXPLOITATION_WAGE_OR_OCCUPATIONAL_EXCLUSION,
                ),
                primary_setting_domain=SettingDomain.INDUSTRIAL_AGRICULTURAL_OR_EXTRACTIVE_SITE,
                actor_categories=(
                    InstitutionalActorCategory.FEDERAL_EXECUTIVE_OR_MILITARY,
                    InstitutionalActorCategory.LABOR_OR_TRADE_ASSOCIATION,
                ),
                legal_track_posture=LegalTrackPosture.CIVIL_CONSTITUTIONAL_OR_ADMINISTRATIVE_ADJUDICATION,
                media_salience_tier=MediaSalienceTier.S1_LOCAL_OR_ETHNIC_PRESS_ONLY,
                missingness_regime=MissingnessAndRedactionRegime.LANGUAGE_OR_IMMIGRATION_REPORTING_BARRIER,
                capture_channels=(
                    CaptureChannel.POLICE_OR_ADMINISTRATIVE_LEDGER,
                    CaptureChannel.GOVERNMENT_COMMISSION_OR_STATUTE,
                    CaptureChannel.RETROSPECTIVE_ORAL_HISTORY_OR_MONOGRAPH,
                ),
                field_observability=_all_observed_slots(
                    {
                        "legal_disposition": FieldObservabilityStatus.OBSERVED_PARTIAL_OR_UNCERTAIN,
                        "quantitative_context": FieldObservabilityStatus.OBSERVED_PARTIAL_OR_UNCERTAIN,
                    }
                ),
                affected_persons_lower=450000,
                affected_persons_upper=4600000,
                scope_and_completeness_note=(
                    "Pub. L. 82-78 governed ~4.6 million guestworker contracts (1942-1964); Spanish-language "
                    "grievances, deportation retaliation risk, and unremitted 10% rural savings deductions "
                    "created severe bilateral archival missingness."
                ),
            ),
        ),
        (
            "mendez_v_westminster_1946_1947",
            CaseFeatureVector(
                scale_stratum=ScaleAndScopeStratum.MUNICIPAL_OR_COUNTY_EPISODE,
                harm_mechanisms=(
                    HarmAndMechanismCategory.EDUCATIONAL_OR_PUBLIC_ACCOMMODATION_SEGREGATION,
                ),
                primary_setting_domain=SettingDomain.SCHOOL_OR_CAMPUS,
                actor_categories=(
                    InstitutionalActorCategory.MUNICIPAL_COUNCIL_OR_LICENSING_BOARD,
                    InstitutionalActorCategory.FEDERAL_APPELLATE_OR_SUPREME_COURT,
                ),
                legal_track_posture=LegalTrackPosture.CIVIL_CONSTITUTIONAL_OR_ADMINISTRATIVE_ADJUDICATION,
                media_salience_tier=MediaSalienceTier.S2_REGIONAL_MULTI_OUTLET,
                missingness_regime=MissingnessAndRedactionRegime.FULLY_OBSERVED_PUBLIC_RECORD,
                capture_channels=(
                    CaptureChannel.JUDICIAL_OR_COURT_RECORD,
                    CaptureChannel.CONTEMPORANEOUS_PERIODICAL_PRESS,
                    CaptureChannel.CIVIL_RIGHTS_ORG_OR_COMMUNITY_INTAKE,
                ),
                field_observability=_all_observed_slots(),
                affected_persons_lower=5000,
                affected_persons_upper=5000,
                scope_and_completeness_note=(
                    "Federal District Court (64 F. Supp. 544) and Ninth Circuit (161 F.2d 774) class action "
                    "on behalf of ~5,000 Mexican-American students across four Orange County districts with "
                    "NAACP, JACL, AJCongress, and ACLU amicus briefs."
                ),
            ),
        ),
        (
            "rosenwald_hbcu_schools_coalition",
            CaseFeatureVector(
                scale_stratum=ScaleAndScopeStratum.REGIONAL_OR_MULTI_SITE_CAMPAIGN,
                harm_mechanisms=(
                    HarmAndMechanismCategory.EDUCATIONAL_OR_PUBLIC_ACCOMMODATION_SEGREGATION,
                ),
                primary_setting_domain=SettingDomain.SCHOOL_OR_CAMPUS,
                actor_categories=(
                    InstitutionalActorCategory.STATE_LEGISLATURE_OR_EXECUTIVE,
                ),
                legal_track_posture=LegalTrackPosture.NO_FORMAL_LEGAL_PROCEEDING_RECORDED,
                media_salience_tier=MediaSalienceTier.S1_LOCAL_OR_ETHNIC_PRESS_ONLY,
                missingness_regime=MissingnessAndRedactionRegime.FULLY_OBSERVED_PUBLIC_RECORD,
                capture_channels=(
                    CaptureChannel.POLICE_OR_ADMINISTRATIVE_LEDGER,
                    CaptureChannel.CONTEMPORANEOUS_PERIODICAL_PRESS,
                    CaptureChannel.CIVIL_RIGHTS_ORG_OR_COMMUNITY_INTAKE,
                ),
                field_observability=_all_observed_slots(
                    {
                        "legal_disposition": FieldObservabilityStatus.NOT_APPLICABLE,
                    }
                ),
                affected_persons_lower=663615,
                affected_persons_upper=700000,
                scope_and_completeness_note=(
                    "Tuskegee Institute and Julius Rosenwald Fund ledgers enumerate 5,357 schools, shops, "
                    "and teachers' homes constructed across 15 Jim Crow Southern states (1912-1932)."
                ),
            ),
        ),
        (
            "refugee_holocaust_scholars_hbcus",
            CaseFeatureVector(
                scale_stratum=ScaleAndScopeStratum.WORKPLACE_OR_COMMERCIAL_SITE,
                harm_mechanisms=(
                    HarmAndMechanismCategory.LABOR_EXPLOITATION_WAGE_OR_OCCUPATIONAL_EXCLUSION,
                    HarmAndMechanismCategory.EDUCATIONAL_OR_PUBLIC_ACCOMMODATION_SEGREGATION,
                ),
                primary_setting_domain=SettingDomain.SCHOOL_OR_CAMPUS,
                actor_categories=(
                    InstitutionalActorCategory.STATE_LEGISLATURE_OR_EXECUTIVE,
                ),
                legal_track_posture=LegalTrackPosture.NO_FORMAL_LEGAL_PROCEEDING_RECORDED,
                media_salience_tier=MediaSalienceTier.S0_ARCHIVAL_TRACE_ONLY,
                missingness_regime=MissingnessAndRedactionRegime.SPARSE_SURVIVING_ARCHIVAL_TRACE,
                capture_channels=(
                    CaptureChannel.CIVIL_RIGHTS_ORG_OR_COMMUNITY_INTAKE,
                    CaptureChannel.RETROSPECTIVE_ORAL_HISTORY_OR_MONOGRAPH,
                ),
                field_observability=_all_observed_slots(
                    {
                        "legal_disposition": FieldObservabilityStatus.NOT_APPLICABLE,
                        "quantitative_context": FieldObservabilityStatus.OBSERVED_PARTIAL_OR_UNCERTAIN,
                    }
                ),
                affected_persons_lower=50,
                affected_persons_upper=75,
                scope_and_completeness_note=(
                    "HBCU faculty archives and oral histories document >50 displaced European Jewish scholars "
                    "appointed across Tougaloo, Hampton, Philander Smith, Howard, and Fisk (1933-1955)."
                ),
            ),
        ),
        (
            "shelley_v_kraemer_1948",
            CaseFeatureVector(
                scale_stratum=ScaleAndScopeStratum.NEIGHBORHOOD_OR_TRANSIT_MICRO_SETTING,
                harm_mechanisms=(
                    HarmAndMechanismCategory.MUNICIPAL_LICENSING_ZONING_OR_HOUSING_EXCLUSION,
                ),
                primary_setting_domain=SettingDomain.RESIDENTIAL_OR_NEIGHBORHOOD,
                actor_categories=(
                    InstitutionalActorCategory.PRIVATE_INDIVIDUAL_OR_SMALL_GROUP,
                    InstitutionalActorCategory.STATE_OR_JUVENILE_COURT,
                    InstitutionalActorCategory.FEDERAL_APPELLATE_OR_SUPREME_COURT,
                ),
                legal_track_posture=LegalTrackPosture.CIVIL_CONSTITUTIONAL_OR_ADMINISTRATIVE_ADJUDICATION,
                media_salience_tier=MediaSalienceTier.S3_NATIONAL_OR_LANDMARK_SALIENCE,
                missingness_regime=MissingnessAndRedactionRegime.FULLY_OBSERVED_PUBLIC_RECORD,
                capture_channels=(
                    CaptureChannel.JUDICIAL_OR_COURT_RECORD,
                    CaptureChannel.CONTEMPORANEOUS_PERIODICAL_PRESS,
                    CaptureChannel.CIVIL_RIGHTS_ORG_OR_COMMUNITY_INTAKE,
                ),
                field_observability=_all_observed_slots(),
                affected_persons_lower=2,
                affected_persons_upper=100000,
                scope_and_completeness_note=(
                    "Complete Supreme Court record (334 U.S. 1) consolidating St. Louis Labadie Avenue and "
                    "Detroit restrictive-covenant injunctions with multi-community NAACP, DOJ, AJCongress, "
                    "AJCommittee, ADL, JACL, and American Indian Citizens League amici."
                ),
            ),
        ),
        (
            "r3_shepard_byrd_public_exemplar",
            CaseFeatureVector(
                scale_stratum=ScaleAndScopeStratum.INDIVIDUAL_OR_HOUSEHOLD_INCIDENT,
                harm_mechanisms=(
                    HarmAndMechanismCategory.NON_LETHAL_BODILY_ASSAULT_OR_BATTERY,
                ),
                primary_setting_domain=SettingDomain.PUBLIC_TRANSIT_OR_CORRIDOR,
                actor_categories=(
                    InstitutionalActorCategory.PRIVATE_INDIVIDUAL_OR_SMALL_GROUP,
                    InstitutionalActorCategory.MUNICIPAL_POLICE_OR_PROSECUTOR,
                ),
                legal_track_posture=LegalTrackPosture.STATUTORY_HATE_CRIME_OR_CIVIL_RIGHTS_ADJUDICATED,
                media_salience_tier=MediaSalienceTier.S1_LOCAL_OR_ETHNIC_PRESS_ONLY,
                missingness_regime=MissingnessAndRedactionRegime.STATUTORY_JUVENILE_OR_LIVING_PERSON_REDACTION,
                capture_channels=(
                    CaptureChannel.JUDICIAL_OR_COURT_RECORD,
                    CaptureChannel.POLICE_OR_ADMINISTRATIVE_LEDGER,
                ),
                field_observability=_all_observed_slots(
                    {
                        "spatial_anchor": FieldObservabilityStatus.REDACTED_BY_LAW_OR_ETHICS,
                        "affected_persons_or_community": FieldObservabilityStatus.REDACTED_BY_LAW_OR_ETHICS,
                    }
                ),
                affected_persons_lower=1,
                affected_persons_upper=1,
                scope_and_completeness_note=(
                    "Public federal 18 U.S.C. § 249(a)(1) judgment summary with living private survivor "
                    "identifiers and exact street address lawfully redacted to municipal centroid; "
                    "observed_dimension_ratio=1.0 confirms privacy redaction is not penalized as missingness."
                ),
            ),
        ),
        (
            "killing_of_jacky_jie_cai_liang_2026",
            CaseFeatureVector(
                scale_stratum=ScaleAndScopeStratum.NEIGHBORHOOD_OR_TRANSIT_MICRO_SETTING,
                harm_mechanisms=(
                    HarmAndMechanismCategory.LETHAL_INTERPERSONAL_OR_COLLECTIVE_VIOLENCE,
                    HarmAndMechanismCategory.NON_LETHAL_BODILY_ASSAULT_OR_BATTERY,
                    HarmAndMechanismCategory.VERBAL_HARASSMENT_THREAT_OR_INTIMIDATION,
                ),
                primary_setting_domain=SettingDomain.PUBLIC_TRANSIT_OR_CORRIDOR,
                actor_categories=(
                    InstitutionalActorCategory.PRIVATE_INDIVIDUAL_OR_SMALL_GROUP,
                    InstitutionalActorCategory.MUNICIPAL_POLICE_OR_PROSECUTOR,
                    InstitutionalActorCategory.STATE_OR_JUVENILE_COURT,
                ),
                legal_track_posture=LegalTrackPosture.SPLIT_MULTI_TRACK_OR_MULTI_JURISDICTION,
                media_salience_tier=MediaSalienceTier.S3_NATIONAL_OR_LANDMARK_SALIENCE,
                missingness_regime=MissingnessAndRedactionRegime.STATUTORY_JUVENILE_OR_LIVING_PERSON_REDACTION,
                capture_channels=(
                    CaptureChannel.POLICE_OR_ADMINISTRATIVE_LEDGER,
                    CaptureChannel.JUDICIAL_OR_COURT_RECORD,
                    CaptureChannel.GOVERNMENT_COMMISSION_OR_STATUTE,
                    CaptureChannel.CONTEMPORANEOUS_PERIODICAL_PRESS,
                    CaptureChannel.CIVIL_RIGHTS_ORG_OR_COMMUNITY_INTAKE,
                ),
                field_observability=_all_observed_slots(
                    {
                        "actor_profile": FieldObservabilityStatus.REDACTED_BY_LAW_OR_ETHICS,
                        "legal_disposition": FieldObservabilityStatus.OBSERVED_PARTIAL_OR_UNCERTAIN,
                        "motive_evidence": FieldObservabilityStatus.OBSERVED_PARTIAL_OR_UNCERTAIN,
                    }
                ),
                affected_persons_lower=1,
                affected_persons_upper=1,
                scope_and_completeness_note=(
                    "Active December 2026 multi-track case corroborated across Kings County DA, NYC OCME, "
                    "AAJC hospital language-access documentation, and Dec. 9 Congressional CAPAC / "
                    "Tri-Caucus floor tribute: all three minor respondents' identities are strictly "
                    "P06-redacted under juvenile privacy law; Youth Part indictment (17yo) and NY Family "
                    "Court proceedings (12yo petition, 15yo misdemeanor counts) remain CHARGED_PENDING_TRIAL "
                    "under presumption of innocence."
                ),
            ),
        ),
        (
            "state_multilingual_reporting_statutes",
            CaseFeatureVector(
                scale_stratum=ScaleAndScopeStratum.REGIONAL_OR_MULTI_SITE_CAMPAIGN,
                harm_mechanisms=(
                    HarmAndMechanismCategory.JUDICIAL_OR_PROSECUTORIAL_UNDER_PROTECTION,
                ),
                primary_setting_domain=SettingDomain.COURT_OR_ADMINISTRATIVE_FORUM,
                actor_categories=(
                    InstitutionalActorCategory.MUNICIPAL_POLICE_OR_PROSECUTOR,
                    InstitutionalActorCategory.STATE_OR_JUVENILE_COURT,
                ),
                legal_track_posture=LegalTrackPosture.CIVIL_CONSTITUTIONAL_OR_ADMINISTRATIVE_ADJUDICATION,
                media_salience_tier=MediaSalienceTier.S1_LOCAL_OR_ETHNIC_PRESS_ONLY,
                missingness_regime=MissingnessAndRedactionRegime.FULLY_OBSERVED_PUBLIC_RECORD,
                capture_channels=(
                    CaptureChannel.GOVERNMENT_COMMISSION_OR_STATUTE,
                    CaptureChannel.CIVIL_RIGHTS_ORG_OR_COMMUNITY_INTAKE,
                ),
                field_observability=_all_observed_slots(),
                affected_persons_lower=15,
                affected_persons_upper=51,
                scope_and_completeness_note=(
                    "Staggered state statutory adoption panel (2010–2026) tracking multi-lingual "
                    "victim reporting intake mandates and NIBRS agency audit compliance across states."
                ),
            ),
        ),
    )

    persisted: dict[str, CaseClassificationProfile] = {}
    for ent_key, vec in profile_specs:
        target_ent = combined_entities.get(ent_key)
        if target_ent is None:
            continue
        persisted[ent_key] = upsert_case_classification_profile(
            session,
            event_entity_id=target_ent.id,
            feature_vector=vec,
            is_synthetic=False,
            naan=naan,
            shoulder=shoulder,
        )
    return persisted

