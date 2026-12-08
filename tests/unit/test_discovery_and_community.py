"""Comprehensive unit tests for Discovery, Falsifiable Connections & Collective Intelligence:
- Hybrid Knowledge Search (`hybrid_search`), Deterministic Char N-Gram Embeddings,
  Quad-Temporal EDTF Allen Filtering, Spatial Precision Filtering & Two-Lattice Stewardship
- Bounded Cycle-Safe Subgraph Exploration (`explore_entity_subgraph`, 1..4 hops)
- Falsifiable 5-Class `ConnectionHypothesis` Engine (`discover_candidate_connections`,
  `validate_and_publish_connection_hypothesis`, cosine-similarity ban, >=3 divergences,
  live DB negative controls)
- Missing Knowledge Detector & EPIG + Burt Structural Hole Task Prioritization
  (`scan_knowledge_gaps_and_prioritize_tasks` + `PriorityEthicsViolationError`)
- 19-Type Collective Intelligence Workflows, Self-Review & COI Blocks, R0-R3 Quorums,
  Assertion `v1` -> `v2` Versioning + Downstream `STALE_DEPENDENCY` Propagation,
  Plural Scholarly Disagreement Preservation, and R3 Contemporary Case Firewall.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from sonderance.community import (
    ConflictOfInterestError,
    ContributionType,
    DuplicateReviewError,
    FabricationBlockedError,
    QuorumNotMetError,
    R3FirewallViolationError,
    ReviewDecision,
    SelfReviewForbiddenError,
    adjudicate_and_incorporate_contribution,
    get_assertion_revision,
    publish_assertion_from_review,
    revise_assertion_version,
    submit_contribution,
    submit_contribution_review,
    upsert_r3_contemporary_case,
)
from sonderance.discovery import (
    ConnectionClass,
    ConnectionEpistemicViolationError,
    DeterministicCharNgramEmbedder,
    EmbeddingAdapterProtocol,
    KnowledgeGapCategory,
    PriorityEthicsViolationError,
    SpatialBoundingBox,
    cosine_similarity_unit_vectors,
    discover_candidate_connections,
    explore_entity_subgraph,
    hybrid_search,
    scan_knowledge_gaps_and_prioritize_tasks,
    sync_fts5_knowledge_index,
    validate_and_publish_connection_hypothesis,
)
from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.citations import TombstoneReasonCode, execute_assertion_tombstone
from sonderance.kernel.db import Base, build_engine, build_session_factory, init_fts5_if_sqlite
from sonderance.kernel.edtf import parse_edtf
from sonderance.kernel.epistemic import (
    CorroborationProfile,
    EpistemicRelationType,
    EpistemicStateVector,
    EvidenceStance,
    EvidentiaryStatus,
    ExtractionCalibration,
    ExtractionOriginMode,
    HumanReviewStatus,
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
from sonderance.kernel.lineage import add_lineage_dependency, register_lineage_node
from sonderance.kernel.models import (
    AnalyticalRun,
    Assertion,
    AssertionEvidenceLink,
    AssertionRevision,
    CommunityStewardshipPolicy,
    Entity,
    EntityAlias,
    EvidenceSpan,
    HistoricalRelationship,
    IdentityAssertion,
    Place,
    PlaceLocation,
    PlaceRelation,
    ResearchTask,
    SourceArtifact,
    StatisticalDataset,
    SynthesisArtifact,
)


def _make_session() -> Session:
    engine = build_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    init_fts5_if_sqlite(engine)
    factory = build_session_factory(engine)
    return factory()


def _seed_assertion(
    session: Session,
    *,
    subject_entity: Entity,
    predicate: str,
    summary: str,
    valid_edtf: str,
    publication_state: PublicationState = PublicationState.PUBLISHED,
    object_entity: Entity | None = None,
    place: Place | None = None,
    risk_tier: RiskTier = RiskTier.R0_PUBLIC_ARCHIVAL,
    stewardship_communities: list[str] | None = None,
    epistemic_vector: EpistemicStateVector | None = None,
    created_by: str = "archivist_alpha",
    supporting_spans: list[EvidenceSpan] | None = None,
    contradicting_spans: list[EvidenceSpan] | None = None,
) -> tuple[Assertion, AssertionRevision]:
    asrt_id = new_uuid7()
    salt = generate_record_salt()
    bounds = parse_edtf(valid_edtf)
    vec = epistemic_vector or EpistemicStateVector(
        evidentiary_status=EvidentiaryStatus.PRIMARY_CONTEMPORANEOUS,
        corroboration_profile=CorroborationProfile(
            supporting_evidence_span_count=len(supporting_spans or []),
            independent_provenance_chain_count=min(1, len(supporting_spans or [])),
        ),
    )
    vec_json = vec.model_dump(mode="json")
    payload = {
        "assertion_id": str(asrt_id),
        "version_number": 1,
        "summary_statement": summary,
        "valid_edtf": valid_edtf,
        "epistemic_vector": vec_json,
    }
    digest = canonical_sha256(payload)
    commit = salted_envelope_commitment(salt, payload)

    asrt = Assertion(
        id=asrt_id,
        ark_id=mint_ark(ArkObjectKind.ASSERTION, asrt_id),
        subject_entity_id=subject_entity.id,
        predicate=predicate,
        object_entity_id=object_entity.id if object_entity else None,
        place_id=place.id if place else None,
        latest_version_number=1,
        publication_state=publication_state.value,
        risk_tier=risk_tier.value,
        stewardship_communities_json=list(stewardship_communities or []),
        record_salt_hex=salt,
    )
    session.add(asrt)
    session.flush()

    rev = AssertionRevision(
        ark_id=mint_ark(ArkObjectKind.ASSERTION, asrt_id, version=1),
        assertion_id=asrt.id,
        version_number=1,
        summary_statement=summary,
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
        epistemic_vector_json=vec_json,
        created_by=created_by,
        change_rationale="Seeded revision",
        canonical_sha256=digest,
        salted_commitment_hex=commit,
    )
    session.add(rev)
    session.flush()

    for sp in supporting_spans or ():
        session.add(
            AssertionEvidenceLink(
                assertion_revision_id=rev.id,
                evidence_span_id=sp.id,
                stance=EvidenceStance.SUPPORTS.value,
            )
        )
    for csp in contradicting_spans or ():
        session.add(
            AssertionEvidenceLink(
                assertion_revision_id=rev.id,
                evidence_span_id=csp.id,
                stance=EvidenceStance.CONTRADICTS.value,
            )
        )

    asrt.current_revision_id = rev.id
    session.flush()
    return asrt, rev


# ===========================================================================
# 1. Embedder, Hybrid Search, EDTF Allen Modes, Spatial & Stewardship Gating
# ===========================================================================


def test_deterministic_char_ngram_embedder_protocol_and_ocr_recall() -> None:
    embedder = DeterministicCharNgramEmbedder(dimension=256)
    assert isinstance(embedder, EmbeddingAdapterProtocol)
    assert embedder.dimension == 256

    v1 = embedder.embed_text("Rock Springs Massacre 1885")
    v1_repeat = embedder.embed_text("Rock Springs Massacre 1885")
    v_ocr_noisy = embedder.embed_text("Rock Sprlngs Massacrc 1885")
    v_unrelated = embedder.embed_text("Municipal waterworks bond schedule")
    v_cjk = embedder.embed_text("中西日報")

    assert v1.shape == (256,)
    assert v1.dtype == np.float32
    assert np.allclose(v1, v1_repeat)
    assert np.isclose(float(np.linalg.norm(v1)), 1.0, atol=1e-5)
    assert np.isclose(float(np.linalg.norm(v_cjk)), 1.0, atol=1e-5)

    sim_ocr = cosine_similarity_unit_vectors(v1, v_ocr_noisy)
    sim_unrelated = cosine_similarity_unit_vectors(v1, v_unrelated)
    assert sim_ocr > 0.55
    assert sim_ocr > sim_unrelated + 0.35

    batch = embedder.embed_batch(["Alpha", "Beta"])
    assert batch.shape == (2, 256)


def test_hybrid_search_edtf_allen_spatial_publication_tombstone_and_stewardship() -> None:
    with _make_session() as session:
        # Places with exact vs coarse spatial precision
        pl_manzanar = Place(
            ark_id=mint_ark(ArkObjectKind.PLACE, "manzanar"),
            canonical_name="Manzanar War Relocation Center",
        )
        pl_rock_springs = Place(
            ark_id=mint_ark(ArkObjectKind.PLACE, "rock-springs"),
            canonical_name="Rock Springs, Wyoming Territory",
        )
        pl_unlocated = Place(
            ark_id=mint_ark(ArkObjectKind.PLACE, "unlocated-camp"),
            canonical_name="Unlocated Mining Camp",
        )
        session.add_all([pl_manzanar, pl_rock_springs, pl_unlocated])
        session.flush()

        session.add_all(
            [
                PlaceLocation(
                    place_id=pl_manzanar.id,
                    spatial_precision=SpatialPrecision.EXACT_PARCEL_OR_STRUCTURE.value,
                    uncertainty_radius_meters=120.0,
                    latitude=36.7278,
                    longitude=-118.1545,
                ),
                PlaceLocation(
                    place_id=pl_rock_springs.id,
                    spatial_precision=SpatialPrecision.SETTLEMENT_OR_MUNICIPALITY_CENTROID.value,
                    uncertainty_radius_meters=2500.0,
                    latitude=41.5875,
                    longitude=-109.2029,
                ),
                PlaceLocation(
                    place_id=pl_unlocated.id,
                    spatial_precision=SpatialPrecision.UNLOCATED_ATTESTED_TOPONYM.value,
                    uncertainty_radius_meters=80_000.0,
                    latitude=None,
                    longitude=None,
                ),
            ]
        )
        session.flush()

        ent_manzanar = Entity(
            ark_id=mint_ark(ArkObjectKind.ENTITY, "manzanar-press"),
            entity_type="NEWSPAPER_ORGANIZATION",
            canonical_label="Manzanar Free Press",
            description="Camp newspaper published by incarcerated Japanese Americans",
        )
        ent_rock = Entity(
            ark_id=mint_ark(ArkObjectKind.ENTITY, "rock-springs-1885"),
            entity_type="HISTORICAL_EVENT",
            canonical_label="Rock Springs Massacre",
        )
        ent_sacred = Entity(
            ark_id=mint_ark(ArkObjectKind.ENTITY, "sacred-ceremony"),
            entity_type="CULTURAL_HERITAGE",
            canonical_label="Winter Ceremonial Song Cycle",
            risk_tier=RiskTier.R2_SENSITIVE_TRAUMA_OR_CULTURAL.value,
            stewardship_communities_json=["tribal-council-alpha"],
        )
        ent_living_private = Entity(
            ark_id=mint_ark(ArkObjectKind.ENTITY, "living-witness"),
            entity_type="PERSON",
            canonical_label="Private Witness Jane Roe",
            is_living_person=True,
            risk_tier=RiskTier.R3_LIVING_PERSON_OR_ACTIVE_LEGAL.value,
        )
        session.add_all([ent_manzanar, ent_rock, ent_sacred, ent_living_private])
        session.flush()

        session.add(
            EntityAlias(
                entity_id=ent_manzanar.id,
                name_variant="マンザナー・フリー・プレス",
                language_code="ja",
            )
        )
        session.add(
            CommunityStewardshipPolicy(
                community_slug="tribal-council-alpha",
                community_name="Tribal Council Alpha",
                access_level="COMMUNITY_STEWARD_GATED",
                forbid_generative_training=True,
                required_attribution_notice="Stewarded under Tribal Council Alpha CARE Protocol.",
            )
        )
        session.flush()

        src_camp = SourceArtifact(
            ark_id=mint_ark(ArkObjectKind.SOURCE, "mfp-1943"),
            uri="https://www.loc.gov/item/mfp-1943-06-15",
            title="Manzanar Free Press Issue June 15, 1943",
            source_type="NEWSPAPER",
            reported_edtf="1943-06-15",
            content_sha256="1" * 64,
        )
        session.add(src_camp)
        session.flush()

        sp_camp = EvidenceSpan(
            ark_id=mint_ark(ArkObjectKind.SPAN, "sp-mfp-1"),
            source_id=src_camp.id,
            exact_quote="Editorial on Block 14 cooperative store governance at Manzanar.",
            span_sha256="2" * 64,
        )
        session.add(sp_camp)
        session.flush()

        # 1. Published Manzanar assertion (exact day inside WWII camp interval)
        asrt_manzanar, _ = _seed_assertion(
            session,
            subject_entity=ent_manzanar,
            predicate="published_editorial",
            summary="Manzanar Free Press documented cooperative governance on June 15, 1943.",
            valid_edtf="1943-06-15",
            place=pl_manzanar,
            supporting_spans=[sp_camp],
        )
        # 2. Published Rock Springs 1885 assertion (definitely before 20th century)
        asrt_rock, _ = _seed_assertion(
            session,
            subject_entity=ent_rock,
            predicate="occurred_at",
            summary="Anti-Chinese labor violence occurred in Rock Springs on September 2, 1885.",
            valid_edtf="1885-09-02",
            place=pl_rock_springs,
        )
        # 3. Published Level 2 One-of-a-set assertion [1942-02..1945-09]
        asrt_one_of_set, _ = _seed_assertion(
            session,
            subject_entity=ent_manzanar,
            predicate="printed_pamphlet",
            summary="Manzanar special pamphlet printed in one uncertain month [1942-02..1945-09].",
            valid_edtf="[1942-02..1945-09]",
            place=pl_manzanar,
        )
        # 4. Quarantined machine candidate (MUST NEVER leak into default search!)
        asrt_quarantine, _ = _seed_assertion(
            session,
            subject_entity=ent_manzanar,
            predicate="unverified_machine_claim",
            summary="Manzanar Free Press unverified machine candidate hallucination check.",
            valid_edtf="1943-06-15",
            publication_state=PublicationState.DRAFT_QUARANTINE,
            epistemic_vector=EpistemicStateVector(
                evidentiary_status=EvidentiaryStatus.ALLEGED_UNVERIFIED,
                extraction_calibration=ExtractionCalibration(
                    origin_mode=ExtractionOriginMode.UNVERIFIED_MACHINE_CANDIDATE,
                    human_review_status=HumanReviewStatus.UNREVIEWED,
                ),
            ),
        )
        # 5. Community steward-gated assertion
        asrt_gated, _ = _seed_assertion(
            session,
            subject_entity=ent_sacred,
            predicate="documented_ceremony",
            summary="Winter Ceremonial Song Cycle recorded under community protocol.",
            valid_edtf="1935",
            risk_tier=RiskTier.R2_SENSITIVE_TRAUMA_OR_CULTURAL,
            stewardship_communities=["tribal-council-alpha"],
        )
        # 6. Living private person assertion (protected)
        _seed_assertion(
            session,
            subject_entity=ent_living_private,
            predicate="resided_in",
            summary="Private Witness Jane Roe contemporary address record.",
            valid_edtf="2025-04-01",
            risk_tier=RiskTier.R3_LIVING_PERSON_OR_ACTIVE_LEGAL,
        )

        indexed_count = sync_fts5_knowledge_index(session)
        assert indexed_count >= 5

        # A. Default hybrid search excludes DRAFT_QUARANTINE & living private PII
        res_default = hybrid_search(session, query="Manzanar Free Press")
        hit_ids = {h.object_id for h in res_default.hits}
        assert asrt_manzanar.id in hit_ids
        assert sp_camp.id in hit_ids
        assert ent_manzanar.id in hit_ids
        assert asrt_quarantine.id not in hit_ids

        # B. OCR-noisy query succeeds via DeterministicCharNgramEmbedder recall
        res_ocr = hybrid_search(
            session,
            query="Manzanar Frec Prcss cooperatlve",
            doc_kinds=("ASSERTION",),
            enable_vector_recall=True,
        )
        assert any(h.object_id == asrt_manzanar.id for h in res_ocr.hits)

        # C. Quad-Temporal EDTF Allen Filtering: DEFINITELY_DURING vs OVERLAPS vs DEFINITELY_BEFORE
        res_during = hybrid_search(
            session,
            query="Manzanar",
            doc_kinds=("ASSERTION",),
            temporal_edtf="1942-02/1945-09",
            allen_mode="DEFINITELY_DURING",
        )
        during_ids = {h.object_id for h in res_during.hits}
        assert asrt_manzanar.id in during_ids
        # Level-2 One-of-a-set [1942-02..1945-09] can occur on boundary day 1942-02-01, so NOT definitely strictly inside!
        assert asrt_one_of_set.id not in during_ids

        res_overlaps = hybrid_search(
            session,
            query="Manzanar",
            doc_kinds=("ASSERTION",),
            temporal_edtf="1942-02/1945-09",
            allen_mode="OVERLAPS",
        )
        overlap_ids = {h.object_id for h in res_overlaps.hits}
        assert asrt_manzanar.id in overlap_ids
        assert asrt_one_of_set.id in overlap_ids

        res_before = hybrid_search(
            session,
            query="",
            doc_kinds=("ASSERTION",),
            temporal_edtf="1900-01-01",
            allen_mode="DEFINITELY_BEFORE",
        )
        before_ids = {h.object_id for h in res_before.hits}
        assert asrt_rock.id in before_ids
        assert asrt_manzanar.id not in before_ids

        # D. Spatial Bounding Box + SpatialPrecision filter (California Owens Valley bbox)
        owens_bbox = SpatialBoundingBox(min_lon=-119.0, min_lat=36.0, max_lon=-117.0, max_lat=37.5)
        res_spatial = hybrid_search(
            session,
            query="",
            doc_kinds=("ASSERTION",),
            bbox=owens_bbox,
            allowed_spatial_precisions=[SpatialPrecision.EXACT_PARCEL_OR_STRUCTURE],
        )
        spatial_ids = {h.object_id for h in res_spatial.hits}
        assert asrt_manzanar.id in spatial_ids
        assert asrt_rock.id not in spatial_ids

        # E. Two-Lattice Stewardship Gating: public caller blocked; community steward receives hit + Lattice B attribution!
        res_unauth = hybrid_search(
            session,
            query="Winter Ceremonial Song Cycle",
            doc_kinds=("ASSERTION",),
            caller_communities=set(),
        )
        assert res_unauth.hits == []
        assert res_unauth.filtered_by_stewardship_count >= 1

        res_steward = hybrid_search(
            session,
            query="Winter Ceremonial Song Cycle",
            doc_kinds=("ASSERTION",),
            caller_communities={"tribal-council-alpha"},
            caller_acknowledged_trauma_gate=True,
        )
        assert len(res_steward.hits) == 1
        assert res_steward.hits[0].object_id == asrt_gated.id
        assert any(
            "Tribal Council Alpha" in notice
            for notice in res_steward.hits[0].attribution_notices
        )

        # F. Tombstone exclusion: tombstoning Rock Springs assertion removes it from search immediately
        execute_assertion_tombstone(
            session,
            assertion_id=asrt_rock.id,
            reason_code=TombstoneReasonCode.CULTURAL_PROTOCOL_RESTRICTION,
            public_tombstone_note="Redacted for test verification.",
        )
        res_after_tombstone = hybrid_search(
            session,
            query="Rock Springs",
            doc_kinds=("ASSERTION",),
        )
        assert all(h.object_id != asrt_rock.id for h in res_after_tombstone.hits)


# ===========================================================================
# 2. Bounded Cycle-Safe Graph Explorer (`explore_entity_subgraph`)
# ===========================================================================


def test_four_hop_cycle_safe_subgraph_explorer_and_competing_assertions() -> None:
    with _make_session() as session:
        with pytest.raises(ValueError):
            explore_entity_subgraph(session, seed_entity_id=new_uuid7(), max_hops=0)
        with pytest.raises(ValueError):
            explore_entity_subgraph(session, seed_entity_id=new_uuid7(), max_hops=5)

        entities = [
            Entity(
                ark_id=mint_ark(ArkObjectKind.ENTITY, f"node-{idx}"),
                entity_type="HISTORICAL_ACTOR" if idx % 2 == 0 else "INSTITUTION",
                canonical_label=f"Graph Node {idx}",
            )
            for idx in range(5)
        ]
        session.add_all(entities)
        session.flush()

        src = SourceArtifact(
            ark_id=mint_ark(ArkObjectKind.SOURCE, "graph-src"),
            uri="https://www.loc.gov/item/graph-src",
            title="Primary Ledger",
            source_type="LEDGER",
            content_sha256="a" * 64,
        )
        session.add(src)
        session.flush()

        sp_sup = EvidenceSpan(
            ark_id=mint_ark(ArkObjectKind.SPAN, "sp-sup"),
            source_id=src.id,
            exact_quote="Supporting entry",
            span_sha256="b" * 64,
        )
        sp_con = EvidenceSpan(
            ark_id=mint_ark(ArkObjectKind.SPAN, "sp-con"),
            source_id=src.id,
            exact_quote="Contradicting entry",
            span_sha256="c" * 64,
        )
        session.add_all([sp_sup, sp_con])
        session.flush()

        # Build 4-hop chain E0 -> E1 -> E2 -> E3 -> E4 PLUS cyclic back-edges E2 -> E0 and E4 -> E1
        a01, _ = _seed_assertion(
            session,
            subject_entity=entities[0],
            object_entity=entities[1],
            predicate="affiliated_with",
            summary="Node 0 affiliated with Node 1",
            valid_edtf="1919-05",
            supporting_spans=[sp_sup],
            contradicting_spans=[sp_con],
        )
        a_competing, _ = _seed_assertion(
            session,
            subject_entity=entities[0],
            object_entity=entities[1],
            predicate="affiliated_with",
            summary="Competing account disputing Node 0 affiliation date",
            valid_edtf="1920-01",
            epistemic_vector=EpistemicStateVector(
                evidentiary_status=EvidentiaryStatus.CONTESTED_MULTI_PERSPECTIVE
            ),
            supporting_spans=[sp_con],
        )

        # Chain edges E0-E1-E2-E3-E4 + cyclic back-edges (1->0) and (4->3)
        rel_pairs = [
            (0, 1, a01.id, a_competing.id, EpistemicRelationType.GENUINE_FACTUAL_CONTRADICTION.value),
            (1, 2, None, None, None),
            (2, 3, None, None, None),
            (3, 4, None, None, None),
            (1, 0, None, None, None),  # Cycle back to seed E0!
            (4, 3, None, None, None),  # Cycle between hop 4 and hop 3!
        ]
        for idx, (u_i, v_i, back_id, comp_id, ep_rel) in enumerate(rel_pairs):
            session.add(
                HistoricalRelationship(
                    ark_id=mint_ark(ArkObjectKind.RELATIONSHIP, f"rel-{idx}"),
                    from_entity_id=entities[u_i].id,
                    to_entity_id=entities[v_i].id,
                    relationship_semantics=(
                        RelationshipSemantics.DISPUTED_RELATIONSHIP.value
                        if comp_id
                        else RelationshipSemantics.DIRECTLY_DOCUMENTED.value
                    ),
                    relation_type="linked_to",
                    backing_assertion_id=back_id,
                    competing_assertion_id=comp_id,
                    epistemic_relation_type=ep_rel,
                    rationale=f"Edge {u_i}->{v_i}",
                )
            )
        session.flush()

        # 2-hop bounded exploration reaches E0, E1, E2 only
        sub2 = explore_entity_subgraph(session, seed_entity_id=entities[0].id, max_hops=2)
        assert {n.entity_id for n in sub2.nodes} == {
            entities[0].id,
            entities[1].id,
            entities[2].id,
        }

        # 4-hop exploration reaches all 5 nodes cleanly without infinite loops!
        sub4 = explore_entity_subgraph(session, seed_entity_id=entities[0].id, max_hops=4)
        assert len(sub4.nodes) == 5
        assert sub4.cycles_prevented_count >= 2
        hop_by_id = {n.entity_id: n.hop_distance for n in sub4.nodes}
        assert hop_by_id[entities[0].id] == 0
        assert hop_by_id[entities[1].id] == 1
        assert hop_by_id[entities[3].id] == 3

        # Verify span counts and competing disputed assertions surfaced
        seed_node = next(n for n in sub4.nodes if n.entity_id == entities[0].id)
        assert seed_node.supporting_span_count >= 1
        assert seed_node.contradicting_span_count >= 1
        competing_ids = {c.assertion_id for c in sub4.competing_assertions}
        assert a01.id in competing_ids
        assert a_competing.id in competing_ids


# ===========================================================================
# 3. Falsifiable 5-Class `ConnectionHypothesis` Engine
# ===========================================================================


def test_five_class_connection_engine_rejects_apophenia_and_runs_negative_controls() -> None:
    assert len(list(ConnectionClass)) == 5

    with _make_session() as session:
        pl_wy_terr = Place(
            ark_id=mint_ark(ArkObjectKind.PLACE, "wy-territory"),
            canonical_name="Sweetwater County, Wyoming Territory",
        )
        pl_wy_state = Place(
            ark_id=mint_ark(ArkObjectKind.PLACE, "wy-state"),
            canonical_name="Sweetwater County, State of Wyoming",
        )
        session.add_all([pl_wy_terr, pl_wy_state])
        session.flush()

        session.add(
            PlaceRelation(
                child_place_id=pl_wy_terr.id,
                parent_place_id=pl_wy_state.id,
                relation_type="SUCCEEDED_BY_STATEHOOD",
                valid_edtf="1890-07-10",
            )
        )

        ep_a = Entity(
            ark_id=mint_ark(ArkObjectKind.ENTITY, "episode-1885"),
            entity_type="HISTORICAL_EVENT",
            canonical_label="1885 Rock Springs Labor Expulsion",
        )
        ep_b = Entity(
            ark_id=mint_ark(ArkObjectKind.ENTITY, "episode-1895"),
            entity_type="HISTORICAL_EVENT",
            canonical_label="1895 Sweetwater Mine Contract Dispute",
        )
        statute_bridge = Entity(
            ark_id=mint_ark(ArkObjectKind.ENTITY, "geary-act-1892"),
            entity_type="STATUTE",
            canonical_label="Chinese Exclusion & Geary Act Statutory Framework",
        )
        # Comparable cohort events where the statutory mechanism / predicate was NOT observed
        neg_ctrl_1 = Entity(
            ark_id=mint_ark(ArkObjectKind.ENTITY, "neg-event-1"),
            entity_type="HISTORICAL_EVENT",
            canonical_label="1888 Cheyenne Railroad Timetable Revision",
        )
        neg_ctrl_2 = Entity(
            ark_id=mint_ark(ArkObjectKind.ENTITY, "neg-event-2"),
            entity_type="HISTORICAL_EVENT",
            canonical_label="1892 Laramie Agricultural Fair",
        )
        session.add_all([ep_a, ep_b, statute_bridge, neg_ctrl_1, neg_ctrl_2])
        session.flush()

        asrt_a, _ = _seed_assertion(
            session,
            subject_entity=ep_a,
            object_entity=statute_bridge,
            place=pl_wy_terr,
            predicate="governed_by_statutory_regime",
            summary="1885 expulsion indemnity claims adjudicated under federal Exclusion-era treaty/statutory rules.",
            valid_edtf="1885-09-02",
        )
        asrt_b, _ = _seed_assertion(
            session,
            subject_entity=ep_b,
            object_entity=statute_bridge,
            place=pl_wy_state,
            predicate="governed_by_statutory_regime",
            summary="1895 contract dispute invoked amended federal registration requirements.",
            valid_edtf="1895-04",
        )
        # Unrelated predicate on negative control entities
        _seed_assertion(
            session,
            subject_entity=neg_ctrl_1,
            predicate="municipal_schedule_change",
            summary="Routine railroad timetable adjustment.",
            valid_edtf="1888-06",
        )
        _seed_assertion(
            session,
            subject_entity=neg_ctrl_2,
            predicate="civic_exhibition",
            summary="County agricultural exhibition.",
            valid_edtf="1892-09",
        )
        asrt_draft, _ = _seed_assertion(
            session,
            subject_entity=ep_a,
            predicate="draft_unverified",
            summary="Unpublished machine draft.",
            valid_edtf="1885-09",
            publication_state=PublicationState.DRAFT_QUARANTINE,
        )

        # 1. Automated candidate discovery finds institutional lineage & spatial persistence leads
        leads = discover_candidate_connections(session)
        assert len(leads) >= 1
        lead_classes = {ld.connection_class for ld in leads}
        assert ConnectionClass.INSTITUTIONAL_OR_LEGAL_LINEAGE.value in lead_classes
        assert all(len(ld.structural_divergences_json) >= 3 for ld in leads)
        assert all(
            ld.negative_control_summary_json["negative_unobserved_count"] >= 2 for ld in leads
        )

        valid_divergences = [
            " Wyoming transitioned from federal territorial governance (1885) to statehood constitutional jurisdiction (1890/1895).",
            "1885 involved lethal mass expulsion and diplomatic indemnity under the 1880 Angell Treaty, whereas 1895 centered on civil contract/registration compliance.",
            "Union Pacific Coal Department labor contracting structure reorganized between 1885 Knights of Labor strike and 1895 post-Panic depression.",
        ]

        # 2. Hard Invariant: Rejects cosine_similarity kwarg or extra_payload or prose apophenia!
        with pytest.raises(ConnectionEpistemicViolationError, match="cosine_similarity"):
            validate_and_publish_connection_hypothesis(
                session,
                connection_class=ConnectionClass.INSTITUTIONAL_OR_LEGAL_LINEAGE,
                from_entity_id=ep_a.id,
                to_entity_id=ep_b.id,
                title="Invalid Cosine Claim",
                proposed_mechanism="Statutory link",
                supporting_assertion_ids=[asrt_a.id],
                structural_divergences=valid_divergences,
                falsification_criteria="Disproved if statute was repealed.",
                cosine_similarity=0.93,
            )

        with pytest.raises(ConnectionEpistemicViolationError, match="cosine_similarity"):
            validate_and_publish_connection_hypothesis(
                session,
                connection_class=ConnectionClass.COMPARATIVE_HISTORICAL_ANALOGY,
                from_entity_id=ep_a.id,
                to_entity_id=ep_b.id,
                title="Invalid Payload Cosine Claim",
                proposed_mechanism="Analogy",
                supporting_assertion_ids=[asrt_a.id],
                structural_divergences=valid_divergences,
                falsification_criteria="Disproved by archival docket.",
                extra_payload={"metrics": {"cosine_similarity": 0.89}},
            )

        # 3. Hard Invariant: Rejects < 3 distinct structural divergences
        with pytest.raises(ConnectionEpistemicViolationError, match="structural_divergences"):
            validate_and_publish_connection_hypothesis(
                session,
                connection_class=ConnectionClass.INSTITUTIONAL_OR_LEGAL_LINEAGE,
                from_entity_id=ep_a.id,
                to_entity_id=ep_b.id,
                title="Too Few Divergences",
                proposed_mechanism="Statutory link",
                supporting_assertion_ids=[asrt_a.id],
                structural_divergences=["Only difference 1", "Only difference 2"],
                falsification_criteria="Disproved if statute was unreferenced.",
            )

        # 4. Hard Invariant: Rejects DRAFT_QUARANTINE supporting assertions & empty falsification
        with pytest.raises(ConnectionEpistemicViolationError, match="PUBLISHED"):
            validate_and_publish_connection_hypothesis(
                session,
                connection_class=ConnectionClass.INSTITUTIONAL_OR_LEGAL_LINEAGE,
                from_entity_id=ep_a.id,
                to_entity_id=ep_b.id,
                title="Unpublished Backing",
                proposed_mechanism="Statutory link",
                supporting_assertion_ids=[asrt_draft.id],
                structural_divergences=valid_divergences,
                falsification_criteria="Disproved if statute was unreferenced.",
            )

        with pytest.raises(ConnectionEpistemicViolationError, match="falsification_criteria"):
            validate_and_publish_connection_hypothesis(
                session,
                connection_class=ConnectionClass.INSTITUTIONAL_OR_LEGAL_LINEAGE,
                from_entity_id=ep_a.id,
                to_entity_id=ep_b.id,
                title="Missing Falsification",
                proposed_mechanism="Statutory link",
                supporting_assertion_ids=[asrt_a.id],
                structural_divergences=valid_divergences,
                falsification_criteria="   ",
            )

        # 5. Valid publication succeeds and executes live negative-control DB audit
        published_hyp = validate_and_publish_connection_hypothesis(
            session,
            connection_class=ConnectionClass.INSTITUTIONAL_OR_LEGAL_LINEAGE,
            from_entity_id=ep_a.id,
            to_entity_id=ep_b.id,
            title="Sweetwater Exclusion-Era Statutory Lineage (1885 -> 1895)",
            proposed_mechanism="Federal Exclusion statutory registration rules structured local labor dockets.",
            supporting_assertion_ids=[asrt_a.id, asrt_b.id],
            structural_divergences=valid_divergences,
            falsification_criteria="Falsified if county court dockets show zero federal statutory citations in 1895.",
        )
        assert published_hyp.status == "PUBLISHED_HYPOTHESIS"
        neg_summary = published_hyp.negative_control_summary_json
        assert neg_summary["executed_against_live_db"] is True
        assert neg_summary["comparable_cohort_size"] == 2
        assert neg_summary["positive_observed_count"] == 0
        assert neg_summary["negative_unobserved_count"] == 2
        assert set(neg_summary["sample_negative_control_arks"]) == {
            neg_ctrl_1.ark_id,
            neg_ctrl_2.ark_id,
        }


# ===========================================================================
# 4. Missing Knowledge Detector & EPIG Task Prioritization + Ethical Guard
# ===========================================================================


def test_epig_knowledge_gap_scanner_all_five_categories_idempotency_and_ethics(
    tmp_path: Path,
) -> None:
    cas = ContentAddressedStore(tmp_path / "cas")
    with _make_session() as session:
        # Ethical invariant: demographic group weights or victim-count weights MUST fail!
        with pytest.raises(PriorityEthicsViolationError):
            scan_knowledge_gaps_and_prioritize_tasks(
                session, scoring_weights={"demographic_group_weight": 0.5}
            )
        with pytest.raises(PriorityEthicsViolationError):
            scan_knowledge_gaps_and_prioritize_tasks(
                session, scoring_weights={"victim_count_importance": 0.9}
            )
        with pytest.raises(PriorityEthicsViolationError):
            scan_knowledge_gaps_and_prioritize_tasks(
                session, scoring_weights={"racial_priority": 0.3}
            )

        # Seed entities bridging two subgraphs (Burt structural hole bridge on `ent_bridge`)
        ent_bridge = Entity(
            ark_id=mint_ark(ArkObjectKind.ENTITY, "bridge-interpreter"),
            entity_type="PERSON",
            canonical_label="Interpreter Wong",
        )
        ent_cluster_a = Entity(
            ark_id=mint_ark(ArkObjectKind.ENTITY, "cluster-a"),
            entity_type="INSTITUTION",
            canonical_label="Chinese Six Companies",
        )
        ent_cluster_b = Entity(
            ark_id=mint_ark(ArkObjectKind.ENTITY, "cluster-b"),
            entity_type="INSTITUTION",
            canonical_label="Federal Circuit Court",
        )
        ent_ambig_2 = Entity(
            ark_id=mint_ark(ArkObjectKind.ENTITY, "wong-mention-2"),
            entity_type="PERSON",
            canonical_label="W. Ah Wong (1892 Manifest)",
        )
        session.add_all([ent_bridge, ent_cluster_a, ent_cluster_b, ent_ambig_2])
        session.flush()

        # Connect ent_bridge between disconnected cluster_a and cluster_b (zero closed triad -> low Burt constraint!)
        session.add_all(
            [
                HistoricalRelationship(
                    ark_id=mint_ark(ArkObjectKind.RELATIONSHIP, "bridge-a"),
                    from_entity_id=ent_bridge.id,
                    to_entity_id=ent_cluster_a.id,
                    relation_type="represented",
                    rationale="Represented association",
                ),
                HistoricalRelationship(
                    ark_id=mint_ark(ArkObjectKind.RELATIONSHIP, "bridge-b"),
                    from_entity_id=ent_bridge.id,
                    to_entity_id=ent_cluster_b.id,
                    relation_type="testified_before",
                    rationale="Testified in habeas corpus hearing",
                ),
            ]
        )

        # Sources & spans (including wire-reprint single provenance root!)
        wire_root = SourceArtifact(
            ark_id=mint_ark(ArkObjectKind.SOURCE, "wire-root"),
            uri="https://www.loc.gov/item/wire-root",
            title="AP Telegraph Dispatch",
            source_type="NEWSPAPER",
            content_sha256="1" * 64,
        )
        session.add(wire_root)
        session.flush()
        wire_reprint = SourceArtifact(
            ark_id=mint_ark(ArkObjectKind.SOURCE, "wire-reprint"),
            uri="https://www.loc.gov/item/wire-reprint",
            title="Territorial Gazette Reprint",
            source_type="NEWSPAPER",
            provenance_chain_root_id=wire_root.id,
            content_sha256="2" * 64,
        )
        session.add(wire_reprint)
        session.flush()

        sp1 = EvidenceSpan(
            ark_id=mint_ark(ArkObjectKind.SPAN, "sp-1"),
            source_id=wire_root.id,
            exact_quote="Quote 1",
            span_sha256="3" * 64,
        )
        sp2 = EvidenceSpan(
            ark_id=mint_ark(ArkObjectKind.SPAN, "sp-2"),
            source_id=wire_reprint.id,
            exact_quote="Quote 2",
            span_sha256="4" * 64,
        )
        session.add_all([sp1, sp2])
        session.flush()

        # Gap 1: UNRESOLVED_FACTUAL_CONTRADICTION (assertion with contradicting span + downstream run!)
        asrt_contradicted, rev_contra = _seed_assertion(
            session,
            subject_entity=ent_bridge,
            predicate="hearing_attendance_count",
            summary="Court clerk recorded 14 petitioners present; press reported 22.",
            valid_edtf="1892-10-12",
            supporting_spans=[sp1],
            contradicting_spans=[sp2],
        )

        # Attach downstream AnalyticalRun to `asrt_contradicted` to test `downstream_lineage_impact`
        pq_sha, pq_rel, pq_schema = cas.put_parquet_rows([{"year": 1892, "cases": 14}])
        ds = StatisticalDataset(
            ark_id=mint_ark(ArkObjectKind.DATASET, "habeas-panel"),
            slug="habeas-1892",
            version="1.0.0",
            title="Habeas Corpus Docket Panel",
            unit_of_analysis="case-year",
            universe_definition="Federal habeas corpus petitions",
            denominator_methodology="Complete Northern District docket index",
            temporal_coverage_edtf="1882/1905",
            geographic_scope="California & Ninth Circuit",
            source_modality="COURT_DOCKET",
            license_uri="https://creativecommons.org/publicdomain/zero/1.0/",
            parquet_sha256=pq_sha,
            parquet_cas_relpath=pq_rel,
            row_count=1,
            schema_json=pq_schema,
        )
        session.add(ds)
        session.flush()
        run = AnalyticalRun(
            ark_id=mint_ark(ArkObjectKind.ANALYTICAL_RUN, "run-habeas"),
            dataset_id=ds.id,
            research_question="Habeas petition volume",
            method_family="DESCRIPTIVE_SUMMARY",
            spec_ast_json={"op": "mean"},
            spec_sha256="9" * 64,
            code_version="0.1.0",
            estimates_json={"mean": 14.0},
            uncertainty_json={"se": 1.2},
            canonical_sha256="8" * 64,
        )
        session.add(run)
        session.flush()
        ln_asrt = register_lineage_node(
            session,
            node_kind="ASSERTION",
            object_id=asrt_contradicted.id,
            ark_id=asrt_contradicted.ark_id,
            content_sha256=rev_contra.canonical_sha256,
        )
        ln_run = register_lineage_node(
            session,
            node_kind="ANALYTICAL_RUN",
            object_id=run.id,
            ark_id=run.ark_id,
            content_sha256=run.canonical_sha256,
        )
        add_lineage_dependency(
            session,
            upstream_node_id=ln_asrt.id,
            downstream_node_id=ln_run.id,
            derivation_role="INPUT_ASSERTION",
        )

        # Gap 2: SINGLE_SOURCE_UNCORROBORATED_CLAIM (2 spans, but both from 1 wire chain!)
        _seed_assertion(
            session,
            subject_entity=ent_cluster_a,
            predicate="submitted_memorial",
            summary="Memorial telegraphed to Washington (attested only via single AP wire root).",
            valid_edtf="1892-05-10",
            epistemic_vector=EpistemicStateVector(
                evidentiary_status=EvidentiaryStatus.SINGLE_SOURCE_UNCORROBORATED,
                corroboration_profile=CorroborationProfile(
                    supporting_evidence_span_count=2,
                    independent_provenance_chain_count=1,
                ),
            ),
            supporting_spans=[sp1, sp2],
        )

        # Gap 3: AMBIGUOUS_ENTITY_LINKAGE (`PROBABLE_MATCH` awaiting human review)
        session.add(
            IdentityAssertion(
                left_entity_id=ent_bridge.id,
                right_entity_id=ent_ambig_2.id,
                link_status="PROBABLE_MATCH",
                fellegi_sunter_weight=4.2,
                posterior_probability=0.54,
                rationale="Matching Taishanese surname romanization and port, 2-year age gap.",
                reviewed_by=None,
            )
        )

        # Gap 4: UNLOCATED_OR_COARSE_GEOGRAPHY (`UNLOCATED_ATTESTED_TOPONYM`)
        pl_lost = Place(
            ark_id=mint_ark(ArkObjectKind.PLACE, "bitter-creek-camp-4"),
            canonical_name="Bitter Creek Section Camp No. 4",
        )
        session.add(pl_lost)
        session.flush()
        session.add(
            PlaceLocation(
                place_id=pl_lost.id,
                spatial_precision=SpatialPrecision.UNLOCATED_ATTESTED_TOPONYM.value,
                latitude=None,
                longitude=None,
            )
        )

        # Gap 5: DOCUMENTED_ARCHIVAL_SILENCE_FOLLOWUP (`Polarity.DOCUMENTED_ABSENCE_OF_EVIDENCE`)
        _seed_assertion(
            session,
            subject_entity=ent_cluster_b,
            predicate="indictment_returned",
            summary="No indictment returned in October 1885 territorial grand jury docket.",
            valid_edtf="1885-10",
            epistemic_vector=EpistemicStateVector(
                polarity=Polarity.DOCUMENTED_ABSENCE_OF_EVIDENCE,
                evidentiary_status=EvidentiaryStatus.PRIMARY_CONTEMPORANEOUS,
                corroboration_profile=CorroborationProfile(
                    absence_of_evidence_scope="Sweetwater County District Court Grand Jury Journal Oct 1885"
                ),
            ),
        )
        session.flush()

        tasks = scan_knowledge_gaps_and_prioritize_tasks(session)
        found_categories = {t.gap_category for t in tasks}
        assert found_categories == {c.value for c in KnowledgeGapCategory}

        # Verify descending priority order & transparent multi-factor breakdown
        scores = [t.priority_score for t in tasks]
        assert scores == sorted(scores, reverse=True)

        contra_task = next(
            t
            for t in tasks
            if t.gap_category == KnowledgeGapCategory.UNRESOLVED_FACTUAL_CONTRADICTION.value
        )
        bd = contra_task.priority_breakdown_json
        assert bd["epistemic_entropy_reduction"] >= 0.80
        assert bd["structural_hole_bridge_score"] > 0.40  # Burt structural bridge!
        assert bd["downstream_dependent_count"] == 1.0
        assert bd["downstream_lineage_impact"] == 0.5

        # Idempotency check: re-running does not create duplicate ResearchTask rows!
        tasks_second_run = scan_knowledge_gaps_and_prioritize_tasks(session)
        total_in_db = len(session.scalars(select(ResearchTask)).all())
        assert len(tasks_second_run) == len(tasks) == total_in_db


# ===========================================================================
# 5. Community Workflows: 19 Types, Quorums, v1->v2 Lineage, Plurality & R3
# ===========================================================================


def test_community_19_types_quorum_self_review_versioning_plurality_and_r3(
    tmp_path: Path,
) -> None:
    # 1. Verify all 19 canonical contribution types are present
    expected_19 = {
        "EVIDENCE_SUBMISSION",
        "SOURCE_DISCOVERY",
        "TRANSCRIPTION",
        "TRANSLATION",
        "ENTITY_CORRECTION",
        "HISTORICAL_CONTEXTUALIZATION",
        "RELATIONSHIP_PROPOSAL",
        "CONTRADICTION_REPORT",
        "TESTIMONY_SUBMISSION",
        "FAMILY_HISTORY_PRESERVATION",
        "RESEARCH_QUESTION_SUBMISSION",
        "DATASET_CONTRIBUTION",
        "STATISTICAL_INVESTIGATION",
        "REPRODUCIBILITY_REVIEW",
        "METHODOLOGICAL_CRITICISM",
        "HISTORICAL_INTERPRETATION",
        "EXPERT_VERIFICATION",
        "APPEAL",
        "CORRECTION_REQUEST",
    }
    assert {ct.value for ct in ContributionType} == expected_19
    assert len(ContributionType) == 19

    cas = ContentAddressedStore(tmp_path / "cas_comm")
    with _make_session() as session:
        ent_delta = Entity(
            ark_id=mint_ark(ArkObjectKind.ENTITY, "delta-grocer-history"),
            entity_type="HISTORICAL_TOPIC",
            canonical_label="Mississippi Delta Grocery Credit Networks (1920-1950)",
        )
        ent_contemporary = Entity(
            ark_id=mint_ark(ArkObjectKind.ENTITY, "incident-2026-04"),
            entity_type="CONTEMPORARY_INCIDENT",
            canonical_label="April 2026 Community Center Vandalism Case",
            risk_tier=RiskTier.R3_LIVING_PERSON_OR_ACTIVE_LEGAL.value,
        )
        session.add_all([ent_delta, ent_contemporary])
        session.flush()

        src_1 = SourceArtifact(
            ark_id=mint_ark(ArkObjectKind.SOURCE, "ledger-1932"),
            uri="https://www.loc.gov/item/bolivar-ledger-1932",
            title="Bolivar County Store Credit Ledger (1932)",
            source_type="LEDGER",
            content_sha256="a" * 64,
        )
        src_2 = SourceArtifact(
            ark_id=mint_ark(ArkObjectKind.SOURCE, "oral-hist-1978"),
            uri="https://www.loc.gov/item/delta-oral-history-1978",
            title="Delta Family Oral History Interview (1978)",
            source_type="ORAL_HISTORY",
            content_sha256="b" * 64,
        )
        session.add_all([src_1, src_2])
        session.flush()

        sp_1 = EvidenceSpan(
            ark_id=mint_ark(ArkObjectKind.SPAN, "sp-ledger-1"),
            source_id=src_1.id,
            exact_quote="Seasonal crop-lien credit advances recorded across 42 households.",
            span_sha256="c" * 64,
        )
        sp_2 = EvidenceSpan(
            ark_id=mint_ark(ArkObjectKind.SPAN, "sp-oral-2"),
            source_id=src_2.id,
            exact_quote="Oral history recalls mutual neighborhood solidarity and Afro-Chinese kinship.",
            span_sha256="d" * 64,
        )
        session.add_all([sp_1, sp_2])
        session.flush()

        # -------------------------------------------------------------------
        # A. Draft Machine Candidate -> publish_assertion_from_review -> v1 -> v2 + STALE_DEPENDENCY
        # -------------------------------------------------------------------
        machine_asrt, machine_rev_v1 = _seed_assertion(
            session,
            subject_entity=ent_delta,
            predicate="credit_network_structure",
            summary="Draft machine extraction: 38 households held seasonal credit accounts in 1932.",
            valid_edtf="1932",
            publication_state=PublicationState.DRAFT_QUARANTINE,
            created_by="extractor_vlm_v1",
            epistemic_vector=EpistemicStateVector(
                evidentiary_status=EvidentiaryStatus.ALLEGED_UNVERIFIED,
                extraction_calibration=ExtractionCalibration(
                    origin_mode=ExtractionOriginMode.UNVERIFIED_MACHINE_CANDIDATE,
                    extractor_id="extractor_vlm_v1",
                    human_review_status=HumanReviewStatus.UNREVIEWED,
                ),
            ),
            supporting_spans=[sp_1],
        )

        # Self-review on publish_assertion_from_review is hard-blocked
        with pytest.raises(SelfReviewForbiddenError):
            publish_assertion_from_review(
                session,
                assertion_id=machine_asrt.id,
                reviewer_id="extractor_vlm_v1",
            )

        pub_outcome = publish_assertion_from_review(
            session,
            assertion_id=machine_asrt.id,
            reviewer_id="prof_loewen",
            review_rationale="Verified against Bolivar County ledger scan.",
        )
        assert pub_outcome.transition_path == (
            PublicationState.DRAFT_QUARANTINE.value,
            PublicationState.IN_REVIEW.value,
            PublicationState.PUBLISHED.value,
        )
        assert machine_asrt.publication_state == PublicationState.PUBLISHED.value
        verified_vec = EpistemicStateVector.model_validate(pub_outcome.revision.epistemic_vector_json)
        assert (
            verified_vec.extraction_calibration.origin_mode
            == ExtractionOriginMode.HYBRID_MODEL_HUMAN_VERIFIED
        )
        assert (
            verified_vec.extraction_calibration.human_review_status
            == HumanReviewStatus.VERIFIED_BY_REVIEWER
        )
        v1_ark = pub_outcome.revision.ark_id
        v1_commitment = pub_outcome.revision.salted_commitment_hex
        assert v1_ark.endswith("/v1")

        # Register downstream AnalyticalRun AND SynthesisArtifact depending on `machine_asrt`
        pq_sha, pq_rel, pq_schema = cas.put_parquet_rows([{"year": 1932, "accounts": 38}])
        ds = StatisticalDataset(
            ark_id=mint_ark(ArkObjectKind.DATASET, "delta-credit-1932"),
            slug="delta-credit",
            version="1.0.0",
            title="Delta Credit Accounts",
            unit_of_analysis="store-year",
            universe_definition="Bolivar County stores",
            denominator_methodology="Tax roll store enumeration",
            temporal_coverage_edtf="1920/1940",
            geographic_scope="Bolivar County, MS",
            source_modality="ARCHIVAL_LEDGER",
            license_uri="https://creativecommons.org/licenses/by/4.0/",
            parquet_sha256=pq_sha,
            parquet_cas_relpath=pq_rel,
            row_count=1,
            schema_json=pq_schema,
        )
        session.add(ds)
        session.flush()

        downstream_run = AnalyticalRun(
            ark_id=mint_ark(ArkObjectKind.ANALYTICAL_RUN, "run-delta-1"),
            dataset_id=ds.id,
            research_question="Mean household accounts per store",
            method_family="DESCRIPTIVE_SUMMARY",
            spec_ast_json={"op": "mean"},
            spec_sha256="7" * 64,
            code_version="0.1.0",
            estimates_json={"mean": 38.0},
            uncertainty_json={"se": 2.0},
            canonical_sha256="6" * 64,
        )
        downstream_syn = SynthesisArtifact(
            ark_id=mint_ark(ArkObjectKind.PLAN, "syn-delta-1"),
            title="Delta Commercial & Kinship Synthesis",
            modality="UNDERSTANDING_PLAN",
            plan_payload_json={"assertions": [machine_asrt.ark_id]},
            canonical_sha256="5" * 64,
        )
        session.add_all([downstream_run, downstream_syn])
        session.flush()

        ln_asrt = register_lineage_node(
            session,
            node_kind="ASSERTION",
            object_id=machine_asrt.id,
            ark_id=machine_asrt.ark_id,
            content_sha256=pub_outcome.revision.canonical_sha256,
        )
        ln_run = register_lineage_node(
            session,
            node_kind="ANALYTICAL_RUN",
            object_id=downstream_run.id,
            ark_id=downstream_run.ark_id,
            content_sha256=downstream_run.canonical_sha256,
        )
        ln_syn = register_lineage_node(
            session,
            node_kind="SYNTHESIS",
            object_id=downstream_syn.id,
            ark_id=downstream_syn.ark_id,
            content_sha256=downstream_syn.canonical_sha256,
        )
        add_lineage_dependency(
            session,
            upstream_node_id=ln_asrt.id,
            downstream_node_id=ln_run.id,
            derivation_role="EVIDENTIARY_INPUT",
        )
        add_lineage_dependency(
            session,
            upstream_node_id=ln_asrt.id,
            downstream_node_id=ln_syn.id,
            derivation_role="CITED_ASSERTION",
        )
        assert downstream_run.freshness_status == "FRESH"
        assert downstream_syn.freshness_status == "FRESH"

        # Now revise `machine_asrt` to v2!
        rev_v2_outcome = revise_assertion_version(
            session,
            assertion_id=machine_asrt.id,
            updated_summary_statement="Corrected paleographic count: 42 households held seasonal credit accounts in 1932.",
            revised_by="dr_chen",
            reviewed_by="prof_loewen",
            change_rationale="Folio 14B carried 4 additional household lines previously clipped.",
            supporting_evidence_span_ids=[sp_1.id],
        )
        assert rev_v2_outcome.revision.version_number == 2
        assert rev_v2_outcome.revision.ark_id.endswith("/v2")
        assert rev_v2_outcome.revision.salted_commitment_hex != v1_commitment
        assert machine_asrt.current_revision_id == rev_v2_outcome.revision.id
        assert machine_asrt.latest_version_number == 2

        # Version-pinned v1 retrieval remains intact alongside v2!
        pinned_v1 = get_assertion_revision(session, assertion_id=machine_asrt.id, version_number=1)
        pinned_v2 = get_assertion_revision(session, assertion_id=machine_asrt.id, version_number=2)
        assert "38 households" in pinned_v1.summary_statement
        assert "42 households" in pinned_v2.summary_statement

        # Downstream AnalyticalRun & SynthesisArtifact automatically marked STALE_DEPENDENCY!
        assert downstream_run.freshness_status == "STALE_DEPENDENCY"
        assert downstream_syn.freshness_status == "STALE_DEPENDENCY"
        assert set(rev_v2_outcome.stale_downstream_object_ids) == {
            downstream_run.id,
            downstream_syn.id,
        }

        # -------------------------------------------------------------------
        # B. Reviewer Independence, Self-Review, Duplicate, COI & R2/R3 Multi-Reviewer Quorum
        # -------------------------------------------------------------------
        r2_contrib = submit_contribution(
            session,
            contribution_type=ContributionType.TESTIMONY_SUBMISSION,
            contributor_id="narrator_descendant_1",
            risk_tier=RiskTier.R2_SENSITIVE_TRAUMA_OR_CULTURAL,
            payload={
                "subject_entity_id": str(ent_delta.id),
                "predicate": "oral_history_testimony",
                "summary_statement": "Descendant oral history foregrounds Afro-Chinese family kinship ties.",
                "valid_edtf": "1932/1948",
                "evidence_span_ids": [str(sp_2.id)],
            },
        )
        assert r2_contrib.risk_tier == RiskTier.R2_SENSITIVE_TRAUMA_OR_CULTURAL.value

        # 1. Self-review hard-blocked!
        with pytest.raises(SelfReviewForbiddenError):
            submit_contribution_review(
                session,
                contribution_id=r2_contrib.id,
                reviewer_id="narrator_descendant_1",
                decision=ReviewDecision.APPROVE,
                evidentiary_rationale="Approving my own submission.",
            )

        # 2. Disqualifying COI blocked!
        with pytest.raises(ConflictOfInterestError):
            submit_contribution_review(
                session,
                contribution_id=r2_contrib.id,
                reviewer_id="conflicted_reviewer",
                decision=ReviewDecision.APPROVE,
                conflict_of_interest_declaration="CONFLICT: Direct financial conflict in dispute",
                evidentiary_rationale="Looks fine.",
            )

        # 3. Unqualified R0 crowd reviewer does NOT satisfy R2 quorum!
        submit_contribution_review(
            session,
            contribution_id=r2_contrib.id,
            reviewer_id="crowd_volunteer_r0",
            reviewer_expertise_tags=["R0_CROWD_ONLY"],
            decision=ReviewDecision.APPROVE,
            evidentiary_rationale="Checked spelling.",
        )

        # 4. First qualified independent steward approves -> still only 1 of 2 required for R2!
        submit_contribution_review(
            session,
            contribution_id=r2_contrib.id,
            reviewer_id="steward_delta_1",
            reviewer_expertise_tags=["oral_history_steward"],
            decision=ReviewDecision.APPROVE,
            evidentiary_rationale="Rolling consent & archival span verified.",
        )

        # Duplicate review by same reviewer blocked!
        with pytest.raises(DuplicateReviewError):
            submit_contribution_review(
                session,
                contribution_id=r2_contrib.id,
                reviewer_id="steward_delta_1",
                decision=ReviewDecision.APPROVE,
                evidentiary_rationale="Second vote by same person.",
            )

        # Quorum check fails with 1 approval on R2!
        with pytest.raises(QuorumNotMetError):
            adjudicate_and_incorporate_contribution(
                session, contribution_id=r2_contrib.id
            )

        # 5. Second independent qualified reviewer approves -> R2 quorum (>=2) met!
        submit_contribution_review(
            session,
            contribution_id=r2_contrib.id,
            reviewer_id="historian_delta_2",
            reviewer_expertise_tags=["southern_social_history"],
            decision=ReviewDecision.APPROVE,
            evidentiary_rationale="Corroborated with oral history repository transcript.",
        )
        adj_r2 = adjudicate_and_incorporate_contribution(
            session, contribution_id=r2_contrib.id
        )
        assert adj_r2.status == "INCORPORATED"
        assert adj_r2.qualified_approval_count == 2
        assert adj_r2.incorporated_object_ark is not None

        # Fabrication block test
        fab_contrib = submit_contribution(
            session,
            contribution_type=ContributionType.EVIDENCE_SUBMISSION,
            contributor_id="anon_uploader",
            payload={"note": "Alleged 1919 memo set in Arial font"},
        )
        submit_contribution_review(
            session,
            contribution_id=fab_contrib.id,
            reviewer_id="forensic_archivist",
            decision=ReviewDecision.REJECT_FABRICATION,
            evidentiary_rationale="Anachronistic digital typeface (Arial 1982) proves synthetic forgery.",
        )
        with pytest.raises(FabricationBlockedError):
            adjudicate_and_incorporate_contribution(
                session, contribution_id=fab_contrib.id
            )
        assert fab_contrib.status == "REJECTED"

        # -------------------------------------------------------------------
        # C. Plural Scholarly Disagreement Preservation (Non-Overwriting!)
        # -------------------------------------------------------------------
        plural_contrib = submit_contribution(
            session,
            contribution_type=ContributionType.HISTORICAL_INTERPRETATION,
            contributor_id="scholar_kinship_lens",
            risk_tier=RiskTier.R1_HISTORICAL_INTERPRETATION,
            payload={
                "competing_with_assertion_id": str(machine_asrt.id),
                "subject_entity_id": str(ent_delta.id),
                "predicate": "credit_network_structure",
                "summary_statement": (
                    "Oral histories show Delta store credit functioned through reciprocal kinship "
                    "and shared neighborhood vulnerability rather than purely commercial debt."
                ),
                "valid_edtf": "1932",
                "evidence_span_ids": [str(sp_2.id)],
                "epistemic_relation_type": EpistemicRelationType.INTERPRETIVE_FRAMING_DIVERGENCE.value,
            },
        )
        submit_contribution_review(
            session,
            contribution_id=plural_contrib.id,
            reviewer_id="independent_peer_reviewer",
            decision=ReviewDecision.APPROVE,
            evidentiary_rationale="Primary oral-history span verified; preserve alongside ledger analysis.",
            preserve_as_plural_disagreement=True,
        )
        plural_outcome = adjudicate_and_incorporate_contribution(
            session, contribution_id=plural_contrib.id
        )
        assert plural_outcome.plural_disagreement_preserved is True
        assert plural_outcome.dispute_relationship_ark is not None

        # Verify BOTH competing assertions are PUBLISHED with CONTESTED_MULTI_PERSPECTIVE and neither overwrote the other!
        new_plural_asrt = session.scalar(
            select(Assertion).where(Assertion.ark_id == plural_outcome.incorporated_object_ark)
        )
        assert new_plural_asrt is not None
        assert machine_asrt.publication_state == PublicationState.PUBLISHED.value
        assert new_plural_asrt.publication_state == PublicationState.PUBLISHED.value

        rev_orig_latest = get_assertion_revision(session, assertion_id=machine_asrt.id)
        rev_plural_latest = get_assertion_revision(session, assertion_id=new_plural_asrt.id)
        assert "42 households" in rev_orig_latest.summary_statement
        assert "reciprocal kinship" in rev_plural_latest.summary_statement
        assert (
            rev_orig_latest.evidentiary_status
            == EvidentiaryStatus.CONTESTED_MULTI_PERSPECTIVE.value
        )
        assert (
            rev_plural_latest.evidentiary_status
            == EvidentiaryStatus.CONTESTED_MULTI_PERSPECTIVE.value
        )

        dispute_rel = session.scalar(
            select(HistoricalRelationship).where(
                HistoricalRelationship.ark_id == plural_outcome.dispute_relationship_ark
            )
        )
        assert dispute_rel is not None
        assert (
            dispute_rel.epistemic_relation_type
            == EpistemicRelationType.INTERPRETIVE_FRAMING_DIVERGENCE.value
        )

        # -------------------------------------------------------------------
        # D. R3 Contemporary Case Quadripartite Firewall (`upsert_r3_contemporary_case`)
        # -------------------------------------------------------------------
        # 1. Forbids unredacted private living persons
        with pytest.raises(R3FirewallViolationError, match="private_living_persons_redacted"):
            upsert_r3_contemporary_case(
                session,
                event_entity_id=ent_contemporary.id,
                documented_event_summary="Arson damage to community center entrance.",
                private_living_persons_redacted=False,
            )

        # 2. Forbids bias_motive_established_in_law=True when adjudicated_findings is empty!
        with pytest.raises(R3FirewallViolationError, match="bias_motive_established_in_law"):
            upsert_r3_contemporary_case(
                session,
                event_entity_id=ent_contemporary.id,
                documented_event_summary="Arson damage to community center entrance.",
                official_charges=[
                    {"jurisdiction": "State Superior Court", "charge": "Arson 2nd Degree", "status": "PENDING"}
                ],
                alleged_motives=[
                    {"asserted_by": "Prosecutor bail memorandum", "allegation": "Bias enhancement under review"}
                ],
                adjudicated_findings=[],
                bias_motive_established_in_law=True,
            )

        # 3. Forbids bias_motive_established_in_law=True when acquitted or enhancement dropped!
        with pytest.raises(R3FirewallViolationError, match="bias_motive_established_in_law"):
            upsert_r3_contemporary_case(
                session,
                event_entity_id=ent_contemporary.id,
                documented_event_summary="Arson damage to community center entrance.",
                adjudicated_findings=[
                    {"outcome": "ENHANCEMENT_DROPPED_IN_PLEA", "court": "State Superior Court"}
                ],
                bias_motive_established_in_law=True,
            )

        # 4. Valid pending case (bias_motive_established_in_law=False) succeeds cleanly
        pending_env = upsert_r3_contemporary_case(
            session,
            event_entity_id=ent_contemporary.id,
            documented_event_summary="Documented arson damage to community center entrance on April 4, 2026.",
            official_charges=[
                {"jurisdiction": "State Superior Court", "charge": "Arson + Statutory Bias Enhancement", "status": "PENDING"}
            ],
            alleged_motives=[
                {"asserted_by": "District Attorney criminal complaint", "motive_category": "Religious/ethnic bias"}
            ],
            adjudicated_findings=[],
            bias_motive_established_in_law=False,
            private_living_persons_redacted=True,
        )
        assert pending_env.bias_motive_established_in_law is False

        # 5. Subsequent verified hate-crime enhancement conviction permits bias_motive_established_in_law=True!
        convicted_env = upsert_r3_contemporary_case(
            session,
            event_entity_id=ent_contemporary.id,
            documented_event_summary="Documented arson damage to community center entrance on April 4, 2026.",
            official_charges=pending_env.official_charges_json,
            alleged_motives=pending_env.alleged_motives_json,
            adjudicated_findings=[
                {
                    "outcome": "CONVICTED_HATE_ENHANCEMENT",
                    "adjudicating_body": "State Superior Court",
                    "judgment_sha256": "f" * 64,
                    "verified": True,
                }
            ],
            bias_motive_established_in_law=True,
            private_living_persons_redacted=True,
        )
        assert convicted_env.id == pending_env.id
        assert convicted_env.bias_motive_established_in_law is True


def test_appeal_recusal_community_narratives_task_resolution_and_r3_escalation() -> None:
    with _make_session() as session:
        ent_topic = Entity(
            ark_id=mint_ark(ArkObjectKind.ENTITY, "punjabi-mexican-valley"),
            entity_type="HISTORICAL_TOPIC",
            canonical_label="Punjabi-Mexican Imperial Valley Homesteads",
        )
        ent_living = Entity(
            ark_id=mint_ark(ArkObjectKind.ENTITY, "living-person-subject"),
            entity_type="PERSON",
            canonical_label="Living Subject",
            is_living_person=True,
        )
        session.add_all([ent_topic, ent_living])
        session.flush()

        # 1. Living person reference escalates R0 submission to R3 requiring >=2 approvals
        escalated = submit_contribution(
            session,
            contribution_type=ContributionType.SOURCE_DISCOVERY,
            contributor_id="researcher_1",
            risk_tier=RiskTier.R0_PUBLIC_ARCHIVAL,
            payload={"target_entity_id": str(ent_living.id), "url": "https://archive.org/details/doc"},
        )
        assert escalated.risk_tier == RiskTier.R3_LIVING_PERSON_OR_ACTIVE_LEGAL.value
        submit_contribution_review(
            session,
            contribution_id=escalated.id,
            reviewer_id="senior_steward_1",
            decision=ReviewDecision.APPROVE,
            evidentiary_rationale="Checked redaction compliance.",
        )
        with pytest.raises(QuorumNotMetError):
            adjudicate_and_incorporate_contribution(session, contribution_id=escalated.id)

        submit_contribution_review(
            session,
            contribution_id=escalated.id,
            reviewer_id="senior_steward_2",
            decision=ReviewDecision.APPROVE,
            evidentiary_rationale="Second forensic & privacy steward sign-off.",
        )
        out_r3 = adjudicate_and_incorporate_contribution(session, contribution_id=escalated.id)
        assert out_r3.status == "INCORPORATED"
        assert out_r3.qualified_approval_count == 2

        # 2. ResearchQuestionSubmission -> creates ResearchTask -> resolved by subsequent contribution!
        rq_contrib = submit_contribution(
            session,
            contribution_type=ContributionType.RESEARCH_QUESTION_SUBMISSION,
            contributor_id="community_historian",
            payload={
                "title": "Locate Imperial County probate deeds (1918-1935)",
                "description": "Audit trustee land deeds under California Alien Land Law.",
                "required_expertise_tags": ["county_deeds"],
            },
        )
        submit_contribution_review(
            session,
            contribution_id=rq_contrib.id,
            reviewer_id="archivist_reviewer",
            decision=ReviewDecision.APPROVE,
            evidentiary_rationale="Well-scoped archival research question.",
        )
        rq_out = adjudicate_and_incorporate_contribution(session, contribution_id=rq_contrib.id)
        created_task = session.scalar(
            select(ResearchTask).where(ResearchTask.ark_id == rq_out.incorporated_object_ark)
        )
        assert created_task is not None
        assert created_task.status == "OPEN"

        # Incorporate CommunityNarrativeLayer linked to `created_task` -> resolves task!
        ctx_contrib = submit_contribution(
            session,
            contribution_type=ContributionType.HISTORICAL_CONTEXTUALIZATION,
            contributor_id="saada_steward",
            research_task_id=created_task.id,
            payload={
                "target_entity_id": str(ent_topic.id),
                "community_slug": "punjabi-mexican-descendants",
                "perspective_title": "Bi-Ethnic Kinship & Land Stewardship",
                "contextual_narrative": "Families placed deeds in citizen children's names to navigate the 1913/1920 Alien Land Laws.",
            },
        )
        submit_contribution_review(
            session,
            contribution_id=ctx_contrib.id,
            reviewer_id="chicana_history_reviewer",
            decision=ReviewDecision.APPROVE,
            evidentiary_rationale="Verified against SAADA & UC Davis oral history collections.",
        )
        adjudicate_and_incorporate_contribution(session, contribution_id=ctx_contrib.id)
        assert created_task.status == "RESOLVED"

        sub = explore_entity_subgraph(session, seed_entity_id=ent_topic.id, max_hops=1)
        assert len(sub.nodes) == 1
        assert len(sub.nodes[0].community_narratives) == 1
        assert (
            sub.nodes[0].community_narratives[0]["community_slug"]
            == "punjabi-mexican-descendants"
        )

        # 3. Appeal recusal: first-instance reviewer cannot adjudicate appeal of their own decision!
        appeal = submit_contribution(
            session,
            contribution_type=ContributionType.APPEAL,
            contributor_id="appellant_scholar",
            payload={
                "appealed_contribution_id": str(ctx_contrib.id),
                "grounds": "Request additional cross-reference to 1923 Thind ruling.",
            },
        )
        with pytest.raises(ConflictOfInterestError, match="recuse"):
            submit_contribution_review(
                session,
                contribution_id=appeal.id,
                reviewer_id="chicana_history_reviewer",
                decision=ReviewDecision.APPROVE,
                evidentiary_rationale="Reviewing appeal of my own prior review.",
            )
        submit_contribution_review(
            session,
            contribution_id=appeal.id,
            reviewer_id="ombuds_panel_member",
            decision=ReviewDecision.APPROVE,
            evidentiary_rationale="Independent ombuds review verified cross-reference.",
        )
        appeal_out = adjudicate_and_incorporate_contribution(session, contribution_id=appeal.id)
        assert appeal_out.status == "INCORPORATED"


def test_public_accountability_floor_in_search_and_all_five_connection_classes() -> None:
    with _make_session() as session:
        session.add(
            CommunityStewardshipPolicy(
                community_slug="attempt-lock",
                community_name="Pretextual Lock Group",
                access_level="EMBARGOED_OR_SACRED",
                required_attribution_notice="Treaty stewardship note.",
            )
        )
        src_treaty = SourceArtifact(
            ark_id=mint_ark(ArkObjectKind.SOURCE, "treaty-1866"),
            uri="https://www.loc.gov/item/treaty-1866",
            title="Cherokee Treaty of July 19, 1866",
            source_type="TREATY",
            stewardship_communities_json=["attempt-lock"],
            content_sha256="e" * 64,
        )
        session.add(src_treaty)
        session.flush()

        sp_treaty = EvidenceSpan(
            ark_id=mint_ark(ArkObjectKind.SPAN, "sp-treaty-art9"),
            source_id=src_treaty.id,
            exact_quote="All freedmen and free colored persons shall have all the rights of native Cherokees.",
            span_sha256="f" * 64,
        )
        session.add(sp_treaty)

        ent_a = Entity(
            ark_id=mint_ark(ArkObjectKind.ENTITY, "ep-1866"),
            entity_type="HISTORICAL_EVENT",
            canonical_label="1866 Treaty Citizenship Guarantee",
        )
        ent_b = Entity(
            ark_id=mint_ark(ArkObjectKind.ENTITY, "ep-2017"),
            entity_type="HISTORICAL_EVENT",
            canonical_label="2017 Cherokee Nation v. Nash Ruling",
        )
        session.add_all([ent_a, ent_b])
        session.flush()

        asrt_treaty, _ = _seed_assertion(
            session,
            subject_entity=ent_a,
            predicate="guaranteed_citizenship",
            summary="Article 9 of the 1866 Treaty guaranteed Freedmen full citizenship rights.",
            valid_edtf="1866-07-19",
            stewardship_communities=["attempt-lock"],
            supporting_spans=[sp_treaty],
        )

        # Public accountability floor ensures TREATY cannot be hidden by EMBARGOED_OR_SACRED lock!
        res = hybrid_search(session, query="Freedmen citizenship 1866", caller_communities=set())
        found_asrt = next((h for h in res.hits if h.object_id == asrt_treaty.id), None)
        assert found_asrt is not None
        assert found_asrt.stewardship_decision is not None
        assert found_asrt.stewardship_decision.public_accountability_floor_applied is True

        # Validate all 5 formal ConnectionClass values & prose cosine-similarity rejection
        divs = [
            "1866 post-Civil War Reconstruction treaty negotiation vs. 2017 federal declaratory judgment.",
            "Sovereign diplomatic treaty ratification vs. modern federal/tribal judicial review.",
            "19th-century territorial jurisdiction vs. 21st-century constitutional citizenship rolls.",
        ]
        with pytest.raises(ConnectionEpistemicViolationError, match="apophenia"):
            validate_and_publish_connection_hypothesis(
                session,
                connection_class=ConnectionClass.COMPARATIVE_HISTORICAL_ANALOGY,
                from_entity_id=ent_a.id,
                to_entity_id=ent_b.id,
                title="Prose Cosine Claim",
                proposed_mechanism="High embedding similarity between passages proves causal link.",
                supporting_assertion_ids=[asrt_treaty.id],
                structural_divergences=divs,
                falsification_criteria="Falsified if unrelated.",
            )

        for conn_cls in ConnectionClass:
            hyp = validate_and_publish_connection_hypothesis(
                session,
                connection_class=conn_cls,
                from_entity_id=ent_a.id,
                to_entity_id=ent_b.id,
                title=f"Validated {conn_cls.value}",
                proposed_mechanism="Direct judicial enforcement of Article 9 treaty text.",
                supporting_assertion_ids=[asrt_treaty.id],
                structural_divergences=divs,
                falsification_criteria="Falsified if court ruling rested on an independent statute.",
            )
            assert hyp.connection_class == conn_cls.value

