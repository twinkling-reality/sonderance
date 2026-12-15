"""FastAPI domain router: knowledge graph."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from sonderance.api.deps import (
    AppStateContainer,
    CallerStewardshipContext,
    get_caller_context,
    get_container,
    get_db_session,
)
from sonderance.api.routers._shared import (
    _serialize_assertion_detail,
    check_immutable_etag,
    make_strong_etag,
)
from sonderance.api.schemas import (
    CreateEntityRequest,
    PublishAssertionRequest,
    PublishConnectionRequest,
    ResolveEntitiesRequest,
    ReviseAssertionRequest,
    TombstoneRequest,
    UpsertCaseProfileRequest,
)
from sonderance.community import (
    get_assertion_revision,
    publish_assertion_from_review,
    revise_assertion_version,
)
from sonderance.discovery import (
    AllenFilterMode,
    SpatialBoundingBox,
    discover_candidate_connections,
    explore_entity_subgraph,
    hybrid_search,
    materialize_cross_community_hypotheses,
    validate_and_publish_connection_hypothesis,
)
from sonderance.dynamics.measurement import (
    MSEUnidentifiableSparsityError,
    estimate_mse_dark_figure,
)
from sonderance.ingestion import (
    resolve_persona_clusters,
)
from sonderance.kernel.case_taxonomy import (
    CaptureChannel,
    CaseFeatureVector,
    case_feature_vector_from_profile,
    extract_mse_capture_matrix,
    summarize_case_profiles,
    upsert_case_classification_profile,
)
from sonderance.kernel.citations import (
    build_fair_signposting_links,
    execute_assertion_tombstone,
    generate_citation_bundle,
    resolve_ark_representation,
)
from sonderance.kernel.edtf import parse_edtf, possibly_overlaps_or_cooccurs
from sonderance.kernel.epistemic import PublicationState, RiskTier
from sonderance.kernel.ids import (
    ArkObjectKind,
    assert_synthetic_allowed,
    mint_ark,
    new_uuid7,
    synthetic_uuid,
)
from sonderance.kernel.models import (
    Assertion,
    AssertionEvidenceLink,
    AssertionRevision,
    CaseClassificationProfile,
    ConnectionHypothesisRecord,
    Entity,
    EntityAlias,
    EvidenceSpan,
    Place,
    PlaceLocation,
    PlaceRelation,
    R3ContemporaryCaseEnvelope,
    SkosConcept,
)
from sonderance.kernel.stewardship import (
    evaluate_two_lattice_stewardship,
    get_joined_community_narratives,
)

router = APIRouter()


@router.post("/api/v1/entities", status_code=201)
def create_entity(
    req: CreateEntityRequest,
    session: Session = Depends(get_db_session),
    container: AppStateContainer = Depends(get_container),
) -> dict[str, Any]:
    eid = synthetic_uuid(req.canonical_label) if req.is_synthetic else new_uuid7()
    assert_synthetic_allowed(
        is_synthetic=req.is_synthetic,
        uri="SYNTHETIC://entity/" + req.canonical_label if req.is_synthetic else None,
        record_id=eid,
        allow_synthetic=container.settings.allow_synthetic_records,
    )
    ent = Entity(
        id=eid,
        ark_id=mint_ark(
            ArkObjectKind.ENTITY,
            eid,
            naan=container.settings.ark_naan,
            shoulder=container.settings.ark_shoulder,
        ),
        entity_type=req.entity_type,
        canonical_label=req.canonical_label,
        description=req.description,
        wikidata_qid=req.wikidata_qid,
        is_living_person=req.is_living_person,
        risk_tier=(
            RiskTier.R3_LIVING_PERSON_OR_ACTIVE_LEGAL.value
            if req.is_living_person
            else req.risk_tier.value
        ),
        stewardship_communities_json=req.stewardship_communities,
        is_synthetic=req.is_synthetic,
    )
    session.add(ent)
    session.flush()
    for al in req.aliases:
        session.add(
            EntityAlias(
                entity_id=ent.id,
                name_variant=al.get("name_variant", ""),
                language_code=al.get("language_code", "en"),
                alias_kind=al.get("alias_kind", "VARIANT"),
                valid_edtf=al.get("valid_edtf"),
            )
        )
    session.flush()
    return {
        "id": str(ent.id),
        "ark_id": ent.ark_id,
        "entity_type": ent.entity_type,
        "canonical_label": ent.canonical_label,
        "risk_tier": ent.risk_tier,
    }


@router.get("/api/v1/entities")
def list_entities(
    entity_type: str | None = None,
    limit: int = Query(default=50, ge=1, le=500),
    session: Session = Depends(get_db_session),
    caller: CallerStewardshipContext = Depends(get_caller_context),
) -> dict[str, Any]:
    stmt = select(Entity).where(Entity.tombstoned_at.is_(None))
    if entity_type:
        stmt = stmt.where(Entity.entity_type == entity_type)
    ents = session.scalars(stmt.limit(limit)).all()
    visible = []
    for e in ents:
        dec = evaluate_two_lattice_stewardship(
            session,
            stewardship_communities=e.stewardship_communities_json,
            risk_tier=e.risk_tier,
            is_living_private_person=e.is_living_person,
            caller_communities=set(caller.communities),
            caller_roles=set(caller.roles),
            caller_acknowledged_trauma_gate=caller.acknowledged_trauma_gate,
        )
        if dec.allowed_for_caller:
            visible.append(
                {
                    "id": str(e.id),
                    "ark_id": e.ark_id,
                    "entity_type": e.entity_type,
                    "canonical_label": e.canonical_label,
                    "persona_cluster_id": str(e.persona_cluster_id)
                    if e.persona_cluster_id
                    else None,
                }
            )
    return {"items": visible, "count": len(visible)}


@router.get("/api/v1/entities/{entity_id}")
def get_entity(
    entity_id: uuid.UUID,
    session: Session = Depends(get_db_session),
    caller: CallerStewardshipContext = Depends(get_caller_context),
) -> dict[str, Any]:
    ent = session.get(Entity, entity_id)
    if ent is None or ent.tombstoned_at is not None:
        raise HTTPException(status_code=404, detail="Entity not found or tombstoned")
    dec = evaluate_two_lattice_stewardship(
        session,
        stewardship_communities=ent.stewardship_communities_json,
        risk_tier=ent.risk_tier,
        is_living_private_person=ent.is_living_person,
        caller_communities=set(caller.communities),
        caller_roles=set(caller.roles),
        caller_acknowledged_trauma_gate=caller.acknowledged_trauma_gate,
    )
    if not dec.allowed_for_caller:
        raise HTTPException(status_code=403, detail=dec.denial_reason)
    aliases = session.scalars(
        select(EntityAlias).where(EntityAlias.entity_id == ent.id)
    ).all()
    narratives = get_joined_community_narratives(session, target_entity_id=ent.id)
    return {
        "id": str(ent.id),
        "ark_id": ent.ark_id,
        "entity_type": ent.entity_type,
        "canonical_label": ent.canonical_label,
        "description": ent.description,
        "wikidata_qid": ent.wikidata_qid,
        "persona_cluster_id": str(ent.persona_cluster_id) if ent.persona_cluster_id else None,
        "aliases": [
            {
                "name_variant": a.name_variant,
                "language_code": a.language_code,
                "alias_kind": a.alias_kind,
            }
            for a in aliases
        ],
        "community_narratives": narratives,
        "attribution_notices": list(dec.combined_attribution_notices),
    }


@router.post("/api/v1/entities/resolve")
def resolve_entities_endpoint(
    req: ResolveEntitiesRequest,
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    target_ents: list[Entity] | None = None
    if req.entity_ids is not None:
        target_ents = list(
            session.scalars(select(Entity).where(Entity.id.in_(req.entity_ids))).all()
        )
    result = resolve_persona_clusters(
        session,
        entities=target_ents,
        cannot_link_pairs=req.cannot_link_pairs,
        merge_threshold=req.match_threshold,
    )
    return {
        "clusters_formed": len(result.clusters),
        "clusters": {
            str(cid): [str(eid) for eid in eids] for cid, eids in result.clusters.items()
        },
        "identity_assertions_recorded": result.identity_assertions_written,
        "cannot_link_constraints_enforced": result.cannot_link_constraints_enforced,
    }


@router.get("/api/v1/assertions")
def list_assertions(
    publication_state: str = Query(default=PublicationState.PUBLISHED.value),
    subject_entity_id: uuid.UUID | None = None,
    temporal_edtf: str | None = None,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_db_session),
    caller: CallerStewardshipContext = Depends(get_caller_context),
) -> dict[str, Any]:
    stmt = select(Assertion).where(
        Assertion.publication_state == publication_state,
        Assertion.tombstoned_at.is_(None),
    )
    if subject_entity_id is not None:
        stmt = stmt.where(Assertion.subject_entity_id == subject_entity_id)
    rows = session.scalars(stmt.offset(offset).limit(limit)).all()
    q_bounds = parse_edtf(temporal_edtf) if temporal_edtf else None

    allowed_rows: list[tuple[Assertion, tuple[str, ...]]] = []
    rev_ids: list[uuid.UUID] = []
    for asrt in rows:
        if asrt.current_revision_id is None:
            continue
        dec = evaluate_two_lattice_stewardship(
            session,
            stewardship_communities=asrt.stewardship_communities_json,
            risk_tier=asrt.risk_tier,
            caller_communities=set(caller.communities),
            caller_roles=set(caller.roles),
            caller_acknowledged_trauma_gate=caller.acknowledged_trauma_gate,
        )
        if not dec.allowed_for_caller:
            continue
        allowed_rows.append((asrt, dec.combined_attribution_notices))
        rev_ids.append(asrt.current_revision_id)

    revs_by_id: dict[uuid.UUID, AssertionRevision] = {}
    links_by_rev_id: dict[uuid.UUID, list[AssertionEvidenceLink]] = {}
    spans_by_id: dict[uuid.UUID, EvidenceSpan] = {}
    if rev_ids:
        revs_by_id = {
            r.id: r
            for r in session.scalars(
                select(AssertionRevision).where(AssertionRevision.id.in_(rev_ids))
            ).all()
        }
        all_links = session.scalars(
            select(AssertionEvidenceLink).where(
                AssertionEvidenceLink.assertion_revision_id.in_(list(revs_by_id.keys()))
            )
        ).all()
        span_ids: set[uuid.UUID] = set()
        for lnk in all_links:
            links_by_rev_id.setdefault(lnk.assertion_revision_id, []).append(lnk)
            span_ids.add(lnk.evidence_span_id)
        if span_ids:
            spans_by_id = {
                sp.id: sp
                for sp in session.scalars(
                    select(EvidenceSpan).where(EvidenceSpan.id.in_(list(span_ids)))
                ).all()
            }

    items: list[dict[str, Any]] = []
    for asrt, notices in allowed_rows:
        assert asrt.current_revision_id is not None
        rev = revs_by_id.get(asrt.current_revision_id)
        if rev is None:
            continue
        if q_bounds is not None:
            r_bounds = parse_edtf(rev.valid_edtf)
            if not possibly_overlaps_or_cooccurs(r_bounds, q_bounds):
                continue
        items.append(
            _serialize_assertion_detail(
                session,
                asrt,
                rev,
                stewardship_notices=notices,
                preloaded_links=links_by_rev_id.get(rev.id, ()),
                preloaded_spans=spans_by_id,
            )
        )
    return {"items": items, "count": len(items), "offset": offset, "limit": limit}


@router.get("/api/v1/assertions/{assertion_id}")
def get_assertion(
    assertion_id: uuid.UUID,
    response: Response,
    session: Session = Depends(get_db_session),
    caller: CallerStewardshipContext = Depends(get_caller_context),
) -> dict[str, Any]:
    asrt = session.get(Assertion, assertion_id)
    if asrt is None:
        raise HTTPException(status_code=404, detail="Assertion not found")
    if asrt.tombstoned_at is not None:
        response.headers["Cache-Control"] = "no-store"
        return generate_citation_bundle(session, ark_id=asrt.ark_id)

    dec = evaluate_two_lattice_stewardship(
        session,
        stewardship_communities=asrt.stewardship_communities_json,
        risk_tier=asrt.risk_tier,
        caller_communities=set(caller.communities),
        caller_roles=set(caller.roles),
        caller_acknowledged_trauma_gate=caller.acknowledged_trauma_gate,
    )
    if not dec.allowed_for_caller:
        raise HTTPException(status_code=403, detail=dec.denial_reason)

    rev = get_assertion_revision(session, assertion_id=assertion_id)
    response.headers["ETag"] = f'"{rev.canonical_sha256}"'
    response.headers["Cache-Control"] = "no-cache"
    return _serialize_assertion_detail(
        session, asrt, rev, stewardship_notices=dec.combined_attribution_notices
    )


@router.get(
    "/api/v1/assertions/{assertion_id}/versions/{version_number}",
    response_model=dict[str, Any],
)
def get_assertion_pinned_version(
    assertion_id: uuid.UUID,
    version_number: int,
    request: Request,
    response: Response,
    session: Session = Depends(get_db_session),
    caller: CallerStewardshipContext = Depends(get_caller_context),
) -> Any:
    asrt = session.get(Assertion, assertion_id)
    if asrt is None:
        raise HTTPException(status_code=404, detail="Assertion not found")
    if asrt.tombstoned_at is not None:
        response.headers["Cache-Control"] = "no-store"
        return generate_citation_bundle(session, ark_id=asrt.ark_id)

    dec = evaluate_two_lattice_stewardship(
        session,
        stewardship_communities=asrt.stewardship_communities_json,
        risk_tier=asrt.risk_tier,
        caller_communities=set(caller.communities),
        caller_roles=set(caller.roles),
        caller_acknowledged_trauma_gate=caller.acknowledged_trauma_gate,
    )
    if not dec.allowed_for_caller:
        raise HTTPException(status_code=403, detail=dec.denial_reason)

    rev = get_assertion_revision(
        session, assertion_id=assertion_id, version_number=version_number
    )
    etag = make_strong_etag(rev.canonical_sha256)
    not_modified = check_immutable_etag(
        request,
        response,
        etag=etag,
        private=True,
        vary="X-Steward-Communities, X-Steward-Roles, X-Acknowledge-Trauma-Gate",
    )
    if not_modified is not None:
        return not_modified
    return _serialize_assertion_detail(
        session, asrt, rev, stewardship_notices=dec.combined_attribution_notices
    )


@router.post("/api/v1/assertions/{assertion_id}/publish")
def publish_assertion_endpoint(
    assertion_id: uuid.UUID,
    req: PublishAssertionRequest,
    session: Session = Depends(get_db_session),
    container: AppStateContainer = Depends(get_container),
) -> dict[str, Any]:
    outcome = publish_assertion_from_review(
        session,
        assertion_id=assertion_id,
        reviewer_id=req.reviewer_id,
        evidentiary_status=req.evidentiary_status,
        review_rationale=req.review_rationale,
        preserve_as_plural_disagreement=req.preserve_as_plural_disagreement,
        competing_with_assertion_id=req.competing_with_assertion_id,
        epistemic_relation_type=req.epistemic_relation_type,
        naan=container.settings.ark_naan,
        shoulder=container.settings.ark_shoulder,
    )
    return {
        "assertion_id": str(outcome.assertion.id),
        "ark_id": outcome.assertion.ark_id,
        "revision_ark_id": outcome.revision.ark_id,
        "publication_state": outcome.assertion.publication_state,
        "version_number": outcome.revision.version_number,
        "transition_path": list(outcome.transition_path),
        "dispute_relationship_ark": outcome.dispute_relationship.ark_id
        if outcome.dispute_relationship
        else None,
    }


@router.post("/api/v1/assertions/{assertion_id}/revise")
def revise_assertion_endpoint(
    assertion_id: uuid.UUID,
    req: ReviseAssertionRequest,
    session: Session = Depends(get_db_session),
    container: AppStateContainer = Depends(get_container),
) -> dict[str, Any]:
    outcome = revise_assertion_version(
        session,
        assertion_id=assertion_id,
        updated_summary_statement=req.updated_summary_statement,
        revised_by=req.revised_by,
        reviewed_by=req.reviewed_by,
        change_rationale=req.change_rationale,
        updated_valid_edtf=req.updated_valid_edtf,
        supporting_evidence_span_ids=req.supporting_evidence_span_ids,
        epistemic_effective_edtf=req.epistemic_effective_edtf,
        attestation=req.attestation,
        settings=container.settings,
        naan=container.settings.ark_naan,
        shoulder=container.settings.ark_shoulder,
    )
    return {
        "assertion_id": str(outcome.assertion.id),
        "ark_id": outcome.assertion.ark_id,
        "revision_ark_id": outcome.revision.ark_id,
        "version_number": outcome.revision.version_number,
        "stale_downstream_object_ids": [str(u) for u in outcome.stale_downstream_object_ids],
    }


@router.post("/api/v1/assertions/{assertion_id}/tombstone")
def tombstone_assertion_endpoint(
    assertion_id: uuid.UUID,
    req: TombstoneRequest,
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    return execute_assertion_tombstone(
        session,
        assertion_id=assertion_id,
        reason_code=req.reason_code,
        public_tombstone_note=req.public_tombstone_note,
    )


@router.get("/api/v1/citations")
def get_citation(
    response: Response,
    ark: str = Query(..., min_length=8),
    session: Session = Depends(get_db_session),
    container: AppStateContainer = Depends(get_container),
) -> dict[str, Any]:
    bundle = generate_citation_bundle(
        session,
        ark_id=ark,
        base_url=container.settings.public_base_url,
    )
    if bundle.get("status") != "TOMBSTONED_REDACTED":
        link_hdr, _ = build_fair_signposting_links(
            bundle,
            base_url=container.settings.public_base_url,
        )
        response.headers["Link"] = link_hdr
    return bundle


def _build_ark_http_response(
    *,
    naan: str,
    shoulder: str,
    ark_tail: str,
    request: Request,
    format_override: str | None,
    session: Session,
    container: AppStateContainer,
    caller: CallerStewardshipContext,
    head_only: bool = False,
) -> Response:
    full_ark = f"ark:/{naan.strip('/')}/{shoulder.strip('/')}/{ark_tail.lstrip('/')}"
    resolved = resolve_ark_representation(
        session,
        ark_id=full_ark,
        accept_header=request.headers.get("accept"),
        format_override=format_override,
        base_url=container.settings.public_base_url,
        caller_communities=caller.communities,
        caller_roles=caller.roles,
        acknowledged_trauma_gate=caller.acknowledged_trauma_gate,
        allow_synthetic=container.settings.allow_synthetic_records,
    )
    if head_only:
        return Response(
            content=b"",
            status_code=resolved.status_code,
            media_type=resolved.media_type,
            headers=resolved.headers,
        )
    if isinstance(resolved.body, dict):
        return JSONResponse(
            content=resolved.body,
            status_code=resolved.status_code,
            media_type=resolved.media_type,
            headers=resolved.headers,
        )
    return Response(
        content=resolved.body,
        status_code=resolved.status_code,
        media_type=resolved.media_type,
        headers=resolved.headers,
    )


@router.get("/ark:/{naan}/{shoulder}/{ark_tail:path}")
def resolve_ark_endpoint(
    naan: str,
    shoulder: str,
    ark_tail: str,
    request: Request,
    format: str | None = Query(default=None),
    session: Session = Depends(get_db_session),
    container: AppStateContainer = Depends(get_container),
    caller: CallerStewardshipContext = Depends(get_caller_context),
) -> Response:
    return _build_ark_http_response(
        naan=naan,
        shoulder=shoulder,
        ark_tail=ark_tail,
        request=request,
        format_override=format,
        session=session,
        container=container,
        caller=caller,
        head_only=False,
    )


@router.head("/ark:/{naan}/{shoulder}/{ark_tail:path}")
def head_ark_endpoint(
    naan: str,
    shoulder: str,
    ark_tail: str,
    request: Request,
    format: str | None = Query(default=None),
    session: Session = Depends(get_db_session),
    container: AppStateContainer = Depends(get_container),
    caller: CallerStewardshipContext = Depends(get_caller_context),
) -> Response:
    return _build_ark_http_response(
        naan=naan,
        shoulder=shoulder,
        ark_tail=ark_tail,
        request=request,
        format_override=format,
        session=session,
        container=container,
        caller=caller,
        head_only=True,
    )


@router.get("/api/v1/search")
def search_knowledge(
    q: str = Query(..., min_length=1),
    temporal_edtf: str | None = None,
    allen_mode: AllenFilterMode = "OVERLAPS",
    min_lat: float | None = None,
    max_lat: float | None = None,
    min_lon: float | None = None,
    max_lon: float | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    session: Session = Depends(get_db_session),
    caller: CallerStewardshipContext = Depends(get_caller_context),
) -> dict[str, Any]:
    bbox = (
        SpatialBoundingBox(
            min_lat=min_lat, max_lat=max_lat, min_lon=min_lon, max_lon=max_lon
        )
        if None not in (min_lat, max_lat, min_lon, max_lon)
        and min_lat is not None
        and max_lat is not None
        and min_lon is not None
        and max_lon is not None
        else None
    )
    res = hybrid_search(
        session,
        query=q,
        temporal_edtf=temporal_edtf,
        allen_mode=allen_mode,
        bbox=bbox,
        caller_communities=set(caller.communities),
        caller_roles=set(caller.roles),
        caller_acknowledged_trauma_gate=caller.acknowledged_trauma_gate,
        limit=limit,
    )
    return {
        "total_hits": res.total_hits,
        "filtered_by_stewardship_count": res.filtered_by_stewardship_count,
        "hits": [
            {
                "doc_kind": h.doc_kind,
                "object_id": str(h.object_id),
                "ark_id": h.ark_id,
                "title_or_predicate": h.title_or_predicate,
                "snippet": h.snippet,
                "combined_score": h.score,
                "valid_edtf": h.valid_edtf,
                "evidentiary_status": h.evidentiary_status,
            }
            for h in res.hits
        ],
    }


@router.get("/api/v1/graph/subgraph/{entity_id}")
def get_entity_subgraph(
    entity_id: uuid.UUID,
    max_hops: int = Query(default=2, ge=1, le=4),
    session: Session = Depends(get_db_session),
    caller: CallerStewardshipContext = Depends(get_caller_context),
) -> dict[str, Any]:
    sub = explore_entity_subgraph(
        session,
        seed_entity_id=entity_id,
        max_hops=max_hops,
        caller_communities=set(caller.communities),
        caller_roles=set(caller.roles),
        caller_acknowledged_trauma_gate=caller.acknowledged_trauma_gate,
    )
    return {
        "seed_entity_id": str(entity_id),
        "max_hops": max_hops,
        "cycles_prevented_count": sub.cycles_prevented_count,
        "nodes": [
            {
                "entity_id": str(n.entity_id),
                "ark_id": n.ark_id,
                "canonical_label": n.canonical_label,
                "entity_type": n.entity_type,
                "hop_distance": n.hop_distance,
                "community_narratives": n.community_narratives,
            }
            for n in sub.nodes
        ],
        "edges": [
            {
                "edge_id": str(e.edge_id),
                "ark_id": e.ark_id,
                "from_entity_id": str(e.from_entity_id),
                "to_entity_id": str(e.to_entity_id),
                "relation_type": e.relation_type,
                "relationship_semantics": e.relationship_semantics,
                "supporting_span_count": e.supporting_span_count,
                "contradicting_span_count": e.contradicting_span_count,
            }
            for e in sub.edges
        ],
        "competing_assertions": [
            {
                "assertion_id": str(c.assertion_id),
                "paired_assertion_id": str(c.paired_assertion_id)
                if c.paired_assertion_id
                else None,
                "epistemic_relation_type": c.epistemic_relation_type,
                "summary_statement": c.summary_statement,
            }
            for c in sub.competing_assertions
        ],
    }


@router.post("/api/v1/connections/discover")
def discover_connections_endpoint(
    seed_entity_id: uuid.UUID | None = None,
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    leads = discover_candidate_connections(session, seed_entity_id=seed_entity_id)
    return {
        "count": len(leads),
        "leads": [
            {
                "id": str(ld.id),
                "ark_id": ld.ark_id,
                "connection_class": ld.connection_class,
                "title": ld.title,
                "status": ld.status,
                "structural_divergences": ld.structural_divergences_json,
                "negative_control_summary": ld.negative_control_summary_json,
                "falsification_criteria": ld.falsification_criteria,
            }
            for ld in leads
        ],
    }


@router.post("/api/v1/connections/publish", status_code=201)
def publish_connection_endpoint(
    req: PublishConnectionRequest,
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rec = validate_and_publish_connection_hypothesis(
        session,
        connection_class=req.connection_class,
        from_entity_id=req.from_entity_id,
        to_entity_id=req.to_entity_id,
        title=req.title,
        proposed_mechanism=req.proposed_mechanism,
        supporting_assertion_ids=req.supporting_assertion_ids,
        contradicting_assertion_ids=req.contradicting_assertion_ids,
        structural_divergences=req.structural_divergences,
        falsification_criteria=req.falsification_criteria,
        required_assumptions=req.required_assumptions,
    )
    return {
        "id": str(rec.id),
        "ark_id": rec.ark_id,
        "status": rec.status,
        "connection_class": rec.connection_class,
        "negative_control_summary": rec.negative_control_summary_json,
    }


@router.post("/api/v1/connections/materialize-catalog-hypotheses")
def materialize_catalog_hypotheses_endpoint(
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    report = materialize_cross_community_hypotheses(session)
    return {
        "total_blueprints": report.total_blueprints,
        "created_count": report.created_count,
        "reused_count": report.reused_count,
        "skipped_missing_grounding_count": report.skipped_missing_grounding_count,
        "created_arks": list(report.created_arks),
        "reused_arks": list(report.reused_arks),
        "skipped_titles": list(report.skipped_titles),
        "items": [
            {
                "id": str(h.id),
                "ark_id": h.ark_id,
                "title": h.title,
                "connection_class": h.connection_class,
                "status": h.status,
                "supporting_assertion_count": len(h.supporting_assertion_ids_json),
                "structural_divergence_count": len(h.structural_divergences_json),
            }
            for h in report.hypotheses
        ],
    }


@router.get("/api/v1/places")
def list_places(
    limit: int = Query(default=100, ge=1, le=500),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    places = session.scalars(
        select(Place).order_by(Place.canonical_name.asc()).limit(limit)
    ).all()
    place_ids = [p.id for p in places]
    place_by_id = {p.id: p for p in places}

    locs_by_place: dict[uuid.UUID, list[PlaceLocation]] = {}
    rels_by_place: dict[uuid.UUID, list[PlaceRelation]] = {}
    if place_ids:
        for loc in session.scalars(
            select(PlaceLocation).where(PlaceLocation.place_id.in_(place_ids))
        ).all():
            locs_by_place.setdefault(loc.place_id, []).append(loc)
        all_rels = session.scalars(
            select(PlaceRelation).where(
                PlaceRelation.child_place_id.in_(place_ids)
                | PlaceRelation.parent_place_id.in_(place_ids)
            )
        ).all()
        for rel in all_rels:
            if rel.child_place_id in place_by_id:
                rels_by_place.setdefault(rel.child_place_id, []).append(rel)
            if rel.parent_place_id in place_by_id and rel.parent_place_id != rel.child_place_id:
                rels_by_place.setdefault(rel.parent_place_id, []).append(rel)

    items: list[dict[str, Any]] = []
    for pl in places:
        locs = locs_by_place.get(pl.id, ())
        rels = rels_by_place.get(pl.id, ())
        items.append(
            {
                "id": str(pl.id),
                "ark_id": pl.ark_id,
                "canonical_name": pl.canonical_name,
                "feature_class": pl.feature_class,
                "attested_names": pl.attested_names_json,
                "locations": [
                    {
                        "id": str(loc.id),
                        "spatial_precision": loc.spatial_precision,
                        "uncertainty_radius_meters": loc.uncertainty_radius_meters,
                        "latitude": loc.latitude,
                        "longitude": loc.longitude,
                        "geojson_geometry": loc.geojson_geometry,
                        "valid_edtf": loc.valid_edtf,
                    }
                    for loc in locs
                ],
                "relations": [
                    {
                        "id": str(rel.id),
                        "child_place_id": str(rel.child_place_id),
                        "child_name": (
                            place_by_id[rel.child_place_id].canonical_name
                            if rel.child_place_id in place_by_id
                            else None
                        ),
                        "parent_place_id": str(rel.parent_place_id),
                        "parent_name": (
                            place_by_id[rel.parent_place_id].canonical_name
                            if rel.parent_place_id in place_by_id
                            else None
                        ),
                        "relation_type": rel.relation_type,
                        "valid_edtf": rel.valid_edtf,
                    }
                    for rel in rels
                ],
            }
        )
    return {"items": items, "count": len(items)}


@router.get("/api/v1/vocabulary")
def list_vocabulary_concepts(
    scheme_code: str | None = None,
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    stmt = select(SkosConcept).order_by(SkosConcept.pref_label_en.asc())
    if scheme_code:
        stmt = stmt.where(SkosConcept.scheme_code == scheme_code)
    concepts = session.scalars(stmt).all()
    items: list[dict[str, Any]] = []
    for sc in concepts:
        safe_labels = [
            lbl
            for lbl in (sc.labels_xl_json or [])
            if lbl.get("lexical_role") != "DEROGATORY_HISTORICAL_SLUR"
        ]
        has_hidden_slur = any(
            lbl.get("lexical_role") == "DEROGATORY_HISTORICAL_SLUR"
            for lbl in (sc.labels_xl_json or [])
        )
        items.append(
            {
                "id": str(sc.id),
                "ark_id": sc.ark_id,
                "scheme_code": sc.scheme_code,
                "concept_slug": sc.concept_slug,
                "pref_label_en": sc.pref_label_en,
                "scope_note": sc.scope_note,
                "labels_xl": safe_labels,
                "indexes_hidden_archival_exonyms": has_hidden_slur,
            }
        )
    return {"items": items, "count": len(items)}


@router.get("/api/v1/connections")
def list_connections(
    status: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    stmt = select(ConnectionHypothesisRecord).order_by(
        ConnectionHypothesisRecord.created_at.desc()
    )
    if status:
        stmt = stmt.where(ConnectionHypothesisRecord.status == status)
    rows = session.scalars(stmt.limit(limit)).all()
    items: list[dict[str, Any]] = []
    for rec in rows:
        from_ent = session.get(Entity, rec.from_entity_id)
        to_ent = session.get(Entity, rec.to_entity_id)
        sup_arks: list[str] = []
        for aid_str in rec.supporting_assertion_ids_json or []:
            try:
                a_obj = session.get(Assertion, uuid.UUID(str(aid_str)))
                if a_obj is not None:
                    sup_arks.append(a_obj.ark_id)
            except ValueError:
                continue
        con_arks: list[str] = []
        for cid_str in rec.contradicting_assertion_ids_json or []:
            try:
                c_obj = session.get(Assertion, uuid.UUID(str(cid_str)))
                if c_obj is not None:
                    con_arks.append(c_obj.ark_id)
            except ValueError:
                continue
        items.append(
            {
                "id": str(rec.id),
                "ark_id": rec.ark_id,
                "connection_class": rec.connection_class,
                "from_entity_id": str(rec.from_entity_id),
                "from_entity_label": from_ent.canonical_label if from_ent else "Unknown",
                "to_entity_id": str(rec.to_entity_id),
                "to_entity_label": to_ent.canonical_label if to_ent else "Unknown",
                "title": rec.title,
                "proposed_mechanism": rec.proposed_mechanism,
                "supporting_assertion_ids": rec.supporting_assertion_ids_json,
                "supporting_assertion_arks": sup_arks,
                "contradicting_assertion_ids": rec.contradicting_assertion_ids_json,
                "contradicting_assertion_arks": con_arks,
                "structural_divergences": rec.structural_divergences_json,
                "negative_control_summary": rec.negative_control_summary_json,
                "falsification_criteria": rec.falsification_criteria,
                "required_assumptions": rec.required_assumptions_json,
                "status": rec.status,
                "created_at": rec.created_at.isoformat(),
            }
        )
    return {"items": items, "count": len(items)}


def _serialize_case_profile(
    profile: CaseClassificationProfile,
    ent: Entity,
    r3_env: R3ContemporaryCaseEnvelope | None,
    *,
    include_r3_envelope: bool = False,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "id": str(profile.id),
        "ark_id": profile.ark_id,
        "event_entity_id": str(profile.event_entity_id),
        "event_ark_id": ent.ark_id,
        "event_label": ent.canonical_label,
        "entity_type": ent.entity_type,
        "risk_tier": ent.risk_tier,
        "scale_stratum": profile.scale_stratum,
        "harm_mechanisms": list(profile.harm_mechanisms_json or []),
        "primary_setting_domain": profile.primary_setting_domain,
        "actor_categories": list(profile.actor_categories_json or []),
        "legal_track_posture": profile.legal_track_posture,
        "media_salience_tier": profile.media_salience_tier,
        "missingness_regime": profile.missingness_regime,
        "capture_channels": list(profile.capture_channels_json or []),
        "capture_signature": profile.capture_signature,
        "field_observability": dict(profile.field_observability_json or {}),
        "observed_dimension_ratio": profile.observed_dimension_ratio,
        "record_uncertainty_entropy_bits": profile.record_uncertainty_entropy_bits,
        "unobserved_dimension_count": profile.unobserved_dimension_count,
        "redacted_dimension_count": profile.redacted_dimension_count,
        "affected_persons_lower": profile.affected_persons_lower,
        "affected_persons_upper": profile.affected_persons_upper,
        "scope_and_completeness_note": profile.scope_and_completeness_note,
        "canonical_sha256": profile.canonical_sha256,
        "is_synthetic": profile.is_synthetic,
        "has_r3_envelope": r3_env is not None,
        "bias_motive_established_in_law": (
            r3_env.bias_motive_established_in_law if r3_env is not None else None
        ),
        "created_at": profile.created_at.isoformat(),
        "updated_at": profile.updated_at.isoformat(),
    }
    if include_r3_envelope:
        payload["r3_case_envelope"] = (
            {
                "id": str(r3_env.id),
                "event_entity_id": str(r3_env.event_entity_id),
                "event_ark_id": ent.ark_id,
                "event_label": ent.canonical_label,
                "documented_event_summary": r3_env.documented_event_summary,
                "official_charges": list(r3_env.official_charges_json or []),
                "alleged_motives": list(r3_env.alleged_motives_json or []),
                "adjudicated_findings": list(r3_env.adjudicated_findings_json or []),
                "bias_motive_established_in_law": r3_env.bias_motive_established_in_law,
                "private_living_persons_redacted": r3_env.private_living_persons_redacted,
                "disposition_last_verified_at": r3_env.disposition_last_verified_at.isoformat(),
            }
            if r3_env is not None
            else None
        )
    return payload


@router.get("/api/v1/cases/profiles")
def list_case_classification_profiles(
    scale_stratum: str | None = None,
    harm_mechanism: str | None = None,
    setting_domain: str | None = None,
    actor_category: str | None = None,
    legal_track_posture: str | None = None,
    media_salience_tier: str | None = None,
    missingness_regime: str | None = None,
    capture_channel: str | None = None,
    min_observed_ratio: float | None = Query(default=None, ge=0.0, le=1.0),
    max_observed_ratio: float | None = Query(default=None, ge=0.0, le=1.0),
    has_r3_envelope: bool | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    stmt = (
        select(CaseClassificationProfile, Entity)
        .join(Entity, Entity.id == CaseClassificationProfile.event_entity_id)
        .where(Entity.tombstoned_at.is_(None))
        .order_by(Entity.canonical_label.asc(), CaseClassificationProfile.ark_id.asc())
    )
    if scale_stratum is not None:
        stmt = stmt.where(CaseClassificationProfile.scale_stratum == scale_stratum.strip())
    if setting_domain is not None:
        stmt = stmt.where(
            CaseClassificationProfile.primary_setting_domain == setting_domain.strip()
        )
    if legal_track_posture is not None:
        stmt = stmt.where(
            CaseClassificationProfile.legal_track_posture == legal_track_posture.strip()
        )
    if media_salience_tier is not None:
        stmt = stmt.where(
            CaseClassificationProfile.media_salience_tier == media_salience_tier.strip()
        )
    if missingness_regime is not None:
        stmt = stmt.where(
            CaseClassificationProfile.missingness_regime == missingness_regime.strip()
        )
    if min_observed_ratio is not None:
        stmt = stmt.where(
            CaseClassificationProfile.observed_dimension_ratio >= min_observed_ratio
        )
    if max_observed_ratio is not None:
        stmt = stmt.where(
            CaseClassificationProfile.observed_dimension_ratio <= max_observed_ratio
        )

    rows = session.execute(stmt).all()
    entity_ids = [ent.id for _, ent in rows]
    r3_by_entity_id: dict[uuid.UUID, R3ContemporaryCaseEnvelope] = {}
    if entity_ids:
        for env in session.scalars(
            select(R3ContemporaryCaseEnvelope).where(
                R3ContemporaryCaseEnvelope.event_entity_id.in_(entity_ids)
            )
        ).all():
            r3_by_entity_id[env.event_entity_id] = env

    hm_filter = harm_mechanism.strip() if harm_mechanism else None
    ac_filter = actor_category.strip() if actor_category else None
    ch_filter = capture_channel.strip() if capture_channel else None

    matched_items: list[dict[str, Any]] = []
    for prof, ent in rows:
        if hm_filter and hm_filter not in (prof.harm_mechanisms_json or []):
            continue
        if ac_filter and ac_filter not in (prof.actor_categories_json or []):
            continue
        if ch_filter and ch_filter not in (prof.capture_channels_json or []):
            continue
        r3_env = r3_by_entity_id.get(ent.id)
        if has_r3_envelope is not None and (r3_env is not None) != has_r3_envelope:
            continue
        matched_items.append(_serialize_case_profile(prof, ent, r3_env))

    total_matching = len(matched_items)
    paged = matched_items[offset : offset + limit]
    return {
        "total_matching": total_matching,
        "count": len(paged),
        "offset": offset,
        "limit": limit,
        "items": paged,
    }


@router.get("/api/v1/cases/profiles/{entity_id}")
def get_case_classification_profile(
    entity_id: uuid.UUID,
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    ent = session.get(Entity, entity_id)
    if ent is None or ent.tombstoned_at is not None:
        raise HTTPException(status_code=404, detail="Event Entity not found or tombstoned")
    prof = session.scalar(
        select(CaseClassificationProfile).where(
            CaseClassificationProfile.event_entity_id == entity_id
        )
    )
    if prof is None:
        raise HTTPException(
            status_code=404,
            detail=f"CaseClassificationProfile not found for entity {entity_id}",
        )
    r3_env = session.scalar(
        select(R3ContemporaryCaseEnvelope).where(
            R3ContemporaryCaseEnvelope.event_entity_id == entity_id
        )
    )
    return _serialize_case_profile(prof, ent, r3_env, include_r3_envelope=True)


@router.post("/api/v1/cases/profiles", status_code=201)
def upsert_case_classification_profile_endpoint(
    req: UpsertCaseProfileRequest,
    session: Session = Depends(get_db_session),
    container: AppStateContainer = Depends(get_container),
) -> dict[str, Any]:
    ent = session.get(Entity, req.event_entity_id)
    if ent is None or ent.tombstoned_at is not None:
        raise HTTPException(status_code=404, detail="Event Entity not found or tombstoned")
    try:
        feature_vec = CaseFeatureVector(
            scale_stratum=req.scale_stratum,
            harm_mechanisms=tuple(req.harm_mechanisms),
            primary_setting_domain=req.primary_setting_domain,
            actor_categories=tuple(req.actor_categories),
            legal_track_posture=req.legal_track_posture,
            media_salience_tier=req.media_salience_tier,
            missingness_regime=req.missingness_regime,
            capture_channels=tuple(req.capture_channels),
            field_observability=dict(req.field_observability),
            affected_persons_lower=req.affected_persons_lower,
            affected_persons_upper=req.affected_persons_upper,
            scope_and_completeness_note=req.scope_and_completeness_note,
        )
    except (ValidationError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    prof = upsert_case_classification_profile(
        session,
        event_entity_id=req.event_entity_id,
        feature_vector=feature_vec,
        is_synthetic=req.is_synthetic,
        allow_synthetic=container.settings.allow_synthetic_records,
        naan=container.settings.ark_naan,
        shoulder=container.settings.ark_shoulder,
    )
    r3_env = session.scalar(
        select(R3ContemporaryCaseEnvelope).where(
            R3ContemporaryCaseEnvelope.event_entity_id == req.event_entity_id
        )
    )
    return _serialize_case_profile(prof, ent, r3_env, include_r3_envelope=True)


@router.get("/api/v1/cases/stratification")
def get_case_corpus_stratification(
    mse_channels: str | None = Query(
        default="JUDICIAL_OR_COURT_RECORD,CONTEMPORANEOUS_PERIODICAL_PRESS,GOVERNMENT_COMMISSION_OR_STATUTE"
    ),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    active_profiles = session.scalars(
        select(CaseClassificationProfile)
        .join(Entity, Entity.id == CaseClassificationProfile.event_entity_id)
        .where(Entity.tombstoned_at.is_(None))
        .order_by(CaseClassificationProfile.ark_id.asc())
    ).all()
    summary = summarize_case_profiles(active_profiles)

    mse_projection: dict[str, Any] | None = None
    if mse_channels is not None:
        raw_tokens = [tok.strip() for tok in mse_channels.split(",") if tok.strip()]
        if len(raw_tokens) not in (2, 3):
            raise HTTPException(
                status_code=422,
                detail=(
                    f"mse_channels must specify 2 or 3 distinct CaptureChannels; "
                    f"got {len(raw_tokens)}."
                ),
            )
        parsed_channels: list[CaptureChannel] = []
        for tok in raw_tokens:
            try:
                parsed_channels.append(CaptureChannel(tok))
            except ValueError as exc:
                valid_names = [c.value for c in CaptureChannel]
                raise HTTPException(
                    status_code=422,
                    detail=f"Invalid CaptureChannel {tok!r}; valid values are {valid_names}.",
                ) from exc
        if len(set(parsed_channels)) != len(parsed_channels):
            raise HTTPException(
                status_code=422,
                detail=(
                    f"mse_channels must contain distinct CaptureChannels; "
                    f"got duplicates in {raw_tokens!r}."
                ),
            )

        vectors = [case_feature_vector_from_profile(p) for p in active_profiles]
        matrix = extract_mse_capture_matrix(vectors, parsed_channels)
        channel_names = [c.value for c in parsed_channels]
        if not matrix:
            mse_projection = {
                "identifiable": False,
                "channels": channel_names,
                "reason": "Empty capture matrix: zero active cases captured across requested channels.",
            }
        else:
            try:
                mse_res = estimate_mse_dark_figure(incident_matrix=matrix)
                mse_projection = {
                    "identifiable": True,
                    "channels": channel_names,
                    "result": mse_res.model_dump(mode="json"),
                }
            except (MSEUnidentifiableSparsityError, ValueError) as exc:
                mse_projection = {
                    "identifiable": False,
                    "channels": channel_names,
                    "reason": str(exc),
                }

    return {
        **summary.model_dump(mode="json"),
        "mse_dark_figure_projection": mse_projection,
    }

