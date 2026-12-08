"""FastAPI v1 Application Factory for Project SONDERANCE."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from sonderance import __version__
from sonderance.api.deps import (
    AppStateContainer,
    CallerStewardshipContext,
    get_caller_context,
    get_cas,
    get_container,
    get_db_session,
    register_exception_handlers,
)
from sonderance.api.schemas import (
    AdjudicateContributionRequest,
    CreateEntityRequest,
    CreateSnapshotRequest,
    CreateSourceRequest,
    CreateStewardshipPolicyRequest,
    EnqueueJobRequest,
    ExtractCandidatesRequest,
    PublishAssertionRequest,
    PublishConnectionRequest,
    RegisterDatasetRequest,
    RegisterForecastRequest,
    ResolveEntitiesRequest,
    ReviseAssertionRequest,
    ScoreForecastRequest,
    SubmitContributionRequest,
    SubmitReviewRequest,
    TombstoneRequest,
    UnderstandApiRequest,
    UpsertR3CaseRequest,
)
from sonderance.community import (
    adjudicate_and_incorporate_contribution,
    get_assertion_revision,
    publish_assertion_from_review,
    revise_assertion_version,
    submit_contribution,
    submit_contribution_review,
    upsert_r3_contemporary_case,
)
from sonderance.config import Settings, get_settings
from sonderance.discovery import (
    AllenFilterMode,
    SpatialBoundingBox,
    discover_candidate_connections,
    explore_entity_subgraph,
    hybrid_search,
    scan_knowledge_gaps_and_prioritize_tasks,
    validate_and_publish_connection_hypothesis,
)
from sonderance.dynamics import (
    AnalyticalSpec,
    execute_analytical_run,
    register_forecast_request,
    register_statistical_dataset,
    score_realized_forecast,
)
from sonderance.ingestion import (
    ingest_extracted_candidates,
    load_foundational_public_domain_corpus,
    persist_source_artifact,
    resolve_persona_clusters,
)
from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.citations import (
    create_publication_snapshot,
    execute_assertion_tombstone,
    generate_citation_bundle,
)
from sonderance.kernel.db import Base, build_engine, build_session_factory, init_fts5_if_sqlite
from sonderance.kernel.edtf import parse_edtf, possibly_overlaps_or_cooccurs
from sonderance.kernel.epistemic import PublicationState, RiskTier
from sonderance.kernel.ids import (
    ArkObjectKind,
    assert_synthetic_allowed,
    mint_ark,
    new_uuid7,
    synthetic_uuid,
)
from sonderance.kernel.jobs import (
    enqueue_job,
    request_job_cancellation,
)
from sonderance.kernel.models import (
    AnalyticalRun,
    Assertion,
    AssertionEvidenceLink,
    AssertionRevision,
    CommunityStewardshipPolicy,
    DurableJob,
    Entity,
    EntityAlias,
    EvidenceSpan,
    ForecastRegistration,
    ResearchTask,
    SourceArtifact,
    StatisticalDataset,
)
from sonderance.kernel.stewardship import (
    evaluate_two_lattice_stewardship,
    get_joined_community_narratives,
)
from sonderance.understanding import (
    DeterministicUnderstandingCompiler,
    UnderstandingQuery,
    resolve_understanding_plan,
)


def _serialize_assertion_detail(
    session: Session,
    asrt: Assertion,
    rev: AssertionRevision,
    *,
    stewardship_notices: tuple[str, ...] = (),
) -> dict[str, Any]:
    links = session.scalars(
        select(AssertionEvidenceLink).where(
            AssertionEvidenceLink.assertion_revision_id == rev.id
        )
    ).all()
    evidence_items: list[dict[str, Any]] = []
    for lnk in links:
        sp = session.get(EvidenceSpan, lnk.evidence_span_id)
        if sp is not None:
            evidence_items.append(
                {
                    "span_id": str(sp.id),
                    "span_ark": sp.ark_id,
                    "source_id": str(sp.source_id),
                    "stance": lnk.stance,
                    "exact_quote": sp.exact_quote,
                    "char_start": sp.char_start,
                    "char_end": sp.char_end,
                    "iiif_canvas_uri": sp.iiif_canvas_uri,
                    "iiif_xywh": sp.iiif_xywh,
                }
            )
    return {
        "id": str(asrt.id),
        "ark_id": asrt.ark_id,
        "revision_ark_id": rev.ark_id,
        "version_number": rev.version_number,
        "latest_version_number": asrt.latest_version_number,
        "publication_state": asrt.publication_state,
        "risk_tier": asrt.risk_tier,
        "subject_entity_id": str(asrt.subject_entity_id),
        "predicate": asrt.predicate,
        "object_entity_id": str(asrt.object_entity_id) if asrt.object_entity_id else None,
        "object_value": asrt.object_value_json,
        "summary_statement": rev.summary_statement,
        "valid_edtf": rev.valid_edtf,
        "valid_bounds": {
            "min_start": rev.valid_min_start,
            "max_start": rev.valid_max_start,
            "min_end": rev.valid_min_end,
            "max_end": rev.valid_max_end,
            "precision": rev.valid_precision,
            "set_semantics": rev.valid_set_semantics,
        },
        "epistemic_state": rev.epistemic_vector_json,
        "evidence_links": evidence_items,
        "created_by": rev.created_by,
        "reviewed_by": rev.reviewed_by,
        "change_rationale": rev.change_rationale,
        "canonical_sha256": rev.canonical_sha256,
        "stewardship_attribution_notices": list(stewardship_notices),
        "is_synthetic": asrt.is_synthetic,
    }


def create_app(
    settings: Settings | None = None,
    *,
    auto_create_schema: bool = True,
) -> FastAPI:
    """Instantiate the Sonderance FastAPI v1 modular-monolith backend."""
    cfg = settings or get_settings()
    engine = build_engine(cfg.database_url)
    if auto_create_schema:
        Base.metadata.create_all(engine)
        init_fts5_if_sqlite(engine)
    session_factory = build_session_factory(engine)
    cas = ContentAddressedStore(cfg.cas_dir)

    app = FastAPI(
        title="Sonderance Public Historical Intelligence & Societal Dynamics API",
        version=__version__,
        description=(
            "Versioned, evidence-grounded historical knowledge, societal dynamics, "
            "partial-identification econometrics, and polycentric community stewardship."
        ),
    )
    app.state.container = AppStateContainer(
        settings=cfg,
        engine=engine,
        session_factory=session_factory,
        cas=cas,
    )
    register_exception_handlers(app)

    # -----------------------------------------------------------------------
    # 1. Operational & Readiness
    # -----------------------------------------------------------------------
    @app.get("/api/v1/health")
    def health_check(container: AppStateContainer = Depends(get_container)) -> dict[str, Any]:
        return {
            "status": "ok",
            "version": __version__,
            "env": container.settings.env,
            "edition_tag": container.settings.edition_tag,
            "database_dialect": container.engine.dialect.name,
            "llm_provider": container.settings.llm_provider,
            "zero_llm_read_path": True,
            "allow_synthetic_records": container.settings.allow_synthetic_records,
        }

    # -----------------------------------------------------------------------
    # 2. Sources, Curated Seed & Candidate Extraction
    # -----------------------------------------------------------------------
    @app.post("/api/v1/sources", status_code=201)
    def register_source(
        req: CreateSourceRequest,
        session: Session = Depends(get_db_session),
        cas_store: ContentAddressedStore = Depends(get_cas),
        container: AppStateContainer = Depends(get_container),
    ) -> dict[str, Any]:
        src = persist_source_artifact(
            session,
            cas_store,
            uri=req.uri,
            title=req.title,
            source_type=req.source_type,
            raw_text=req.raw_text,
            holding_institution=req.holding_institution,
            reported_edtf=req.reported_edtf,
            copyright_status_uri=req.copyright_status_uri,
            tk_bc_labels=req.tk_bc_labels,
            stewardship_communities=req.stewardship_communities,
            risk_tier=req.risk_tier,
            language_code=req.language_code,
            ocr_legibility_score=req.ocr_legibility_score,
            provenance_chain_root_id=req.provenance_chain_root_id,
            metadata=req.metadata,
            is_synthetic=req.is_synthetic,
            allow_synthetic=container.settings.allow_synthetic_records,
            naan=container.settings.ark_naan,
            shoulder=container.settings.ark_shoulder,
        )
        return {
            "id": str(src.id),
            "ark_id": src.ark_id,
            "uri": src.uri,
            "title": src.title,
            "source_type": src.source_type,
            "content_sha256": src.content_sha256,
            "reported_edtf": src.reported_edtf,
            "risk_tier": src.risk_tier,
            "is_synthetic": src.is_synthetic,
        }

    @app.post("/api/v1/sources/seed-curated")
    def seed_curated_corpus(
        session: Session = Depends(get_db_session),
        cas_store: ContentAddressedStore = Depends(get_cas),
    ) -> dict[str, Any]:
        manifest = load_foundational_public_domain_corpus(session, cas_store)
        return {
            "sources_loaded": len(manifest.sources_by_key),
            "entities_loaded": len(manifest.entities_by_key),
            "assertions_loaded": len(manifest.assertions_by_key),
            "places_loaded": len(manifest.places_by_key),
        }

    @app.get("/api/v1/sources")
    def list_sources(
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        session: Session = Depends(get_db_session),
        caller: CallerStewardshipContext = Depends(get_caller_context),
    ) -> dict[str, Any]:
        rows = session.scalars(
            select(SourceArtifact)
            .where(SourceArtifact.tombstoned_at.is_(None))
            .order_by(SourceArtifact.ingested_at.desc())
            .offset(offset)
            .limit(limit)
        ).all()
        items: list[dict[str, Any]] = []
        for s in rows:
            dec = evaluate_two_lattice_stewardship(
                session,
                stewardship_communities=s.stewardship_communities_json,
                tk_bc_labels=s.tk_bc_labels_json,
                risk_tier=s.risk_tier,
                source_type=s.source_type,
                caller_communities=set(caller.communities),
                caller_roles=set(caller.roles),
                caller_acknowledged_trauma_gate=caller.acknowledged_trauma_gate,
            )
            if not dec.allowed_for_caller:
                continue
            items.append(
                {
                    "id": str(s.id),
                    "ark_id": s.ark_id,
                    "uri": s.uri,
                    "title": s.title,
                    "source_type": s.source_type,
                    "reported_edtf": s.reported_edtf,
                    "content_sha256": s.content_sha256,
                    "effective_access_level": dec.effective_access_level,
                    "attribution_notices": list(dec.combined_attribution_notices),
                }
            )
        return {"items": items, "count": len(items), "offset": offset, "limit": limit}

    @app.get("/api/v1/sources/{source_id}")
    def get_source(
        source_id: uuid.UUID,
        session: Session = Depends(get_db_session),
        caller: CallerStewardshipContext = Depends(get_caller_context),
    ) -> dict[str, Any]:
        src = session.get(SourceArtifact, source_id)
        if src is None:
            raise HTTPException(status_code=404, detail="SourceArtifact not found")
        if src.tombstoned_at is not None:
            return {
                "id": str(src.id),
                "ark_id": src.ark_id,
                "status": "TOMBSTONED_REDACTED",
                "tombstoned_at": src.tombstoned_at.isoformat(),
                "reason": src.tombstone_reason,
            }
        dec = evaluate_two_lattice_stewardship(
            session,
            stewardship_communities=src.stewardship_communities_json,
            tk_bc_labels=src.tk_bc_labels_json,
            risk_tier=src.risk_tier,
            source_type=src.source_type,
            caller_communities=set(caller.communities),
            caller_roles=set(caller.roles),
            caller_acknowledged_trauma_gate=caller.acknowledged_trauma_gate,
        )
        if not dec.allowed_for_caller:
            raise HTTPException(status_code=403, detail=dec.denial_reason)

        spans = session.scalars(
            select(EvidenceSpan).where(EvidenceSpan.source_id == src.id)
        ).all()
        return {
            "id": str(src.id),
            "ark_id": src.ark_id,
            "uri": src.uri,
            "title": src.title,
            "source_type": src.source_type,
            "holding_institution": src.holding_institution,
            "reported_edtf": src.reported_edtf,
            "copyright_status_uri": src.copyright_status_uri,
            "tk_bc_labels": src.tk_bc_labels_json,
            "content_sha256": src.content_sha256,
            "raw_text": src.raw_text,
            "attribution_notices": list(dec.combined_attribution_notices),
            "public_accountability_floor_applied": dec.public_accountability_floor_applied,
            "evidence_spans": [
                {
                    "id": str(sp.id),
                    "ark_id": sp.ark_id,
                    "exact_quote": sp.exact_quote,
                    "char_start": sp.char_start,
                    "char_end": sp.char_end,
                }
                for sp in spans
            ],
        }

    @app.post("/api/v1/sources/{source_id}/extract")
    def extract_source_candidates(
        source_id: uuid.UUID,
        req: ExtractCandidatesRequest,
        session: Session = Depends(get_db_session),
    ) -> dict[str, Any]:
        src = session.get(SourceArtifact, source_id)
        if src is None:
            raise HTTPException(status_code=404, detail="SourceArtifact not found")
        subj = session.get(Entity, req.subject_entity_id) if req.subject_entity_id else None
        batch = ingest_extracted_candidates(
            session,
            src,
            subject_entity=subj,
            default_subject_label=req.default_subject_label,
            default_valid_edtf=req.default_valid_edtf,
            detect_relations=req.detect_relations,
        )
        return {
            "source_id": str(batch.source_id),
            "extracted_span_count": len(batch.evidence_spans),
            "candidate_assertions": [
                {
                    "assertion_id": str(a.id),
                    "ark_id": a.ark_id,
                    "publication_state": a.publication_state,
                    "predicate": a.predicate,
                    "object_value": a.object_value_json,
                }
                for a in batch.assertions
            ],
            "detected_epistemic_relations": [
                {
                    "left_assertion_id": str(r.left_assertion_id),
                    "right_assertion_id": str(r.right_assertion_id),
                    "epistemic_relation_type": r.epistemic_relation_type.value,
                    "rationale": r.rationale,
                }
                for r in batch.detected_relations
            ],
            "security_scan": {
                "injection_detected": batch.security_scan.injection_detected,
                "matched_patterns": list(batch.security_scan.matched_patterns),
                "living_pii_detected": batch.security_scan.living_pii_detected,
            },
        }

    # -----------------------------------------------------------------------
    # 3. Historical Entities & Non-Destructive Entity Resolution
    # -----------------------------------------------------------------------
    @app.post("/api/v1/entities", status_code=201)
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

    @app.get("/api/v1/entities")
    def list_entities(
        entity_type: str | None = None,
        limit: int = Query(default=50, ge=1, le=200),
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

    @app.get("/api/v1/entities/{entity_id}")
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

    @app.post("/api/v1/entities/resolve")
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

    # -----------------------------------------------------------------------
    # 4. Assertions, Revisions, Publication, Snapshots, Tombstones & Citations
    # -----------------------------------------------------------------------
    @app.get("/api/v1/assertions")
    def list_assertions(
        publication_state: str = Query(default=PublicationState.PUBLISHED.value),
        subject_entity_id: uuid.UUID | None = None,
        temporal_edtf: str | None = None,
        limit: int = Query(default=50, ge=1, le=200),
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

        items: list[dict[str, Any]] = []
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
            rev = session.get(AssertionRevision, asrt.current_revision_id)
            if rev is None:
                continue
            if q_bounds is not None:
                r_bounds = parse_edtf(rev.valid_edtf)
                if not possibly_overlaps_or_cooccurs(r_bounds, q_bounds):
                    continue
            items.append(
                _serialize_assertion_detail(
                    session, asrt, rev, stewardship_notices=dec.combined_attribution_notices
                )
            )
        return {"items": items, "count": len(items), "offset": offset, "limit": limit}

    @app.get("/api/v1/assertions/{assertion_id}")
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
        return _serialize_assertion_detail(
            session, asrt, rev, stewardship_notices=dec.combined_attribution_notices
        )

    @app.get("/api/v1/assertions/{assertion_id}/versions/{version_number}")
    def get_assertion_pinned_version(
        assertion_id: uuid.UUID,
        version_number: int,
        response: Response,
        session: Session = Depends(get_db_session),
        caller: CallerStewardshipContext = Depends(get_caller_context),
    ) -> dict[str, Any]:
        asrt = session.get(Assertion, assertion_id)
        if asrt is None:
            raise HTTPException(status_code=404, detail="Assertion not found")
        if asrt.tombstoned_at is not None:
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
        response.headers["ETag"] = f'"{rev.canonical_sha256}"'
        return _serialize_assertion_detail(
            session, asrt, rev, stewardship_notices=dec.combined_attribution_notices
        )

    @app.post("/api/v1/assertions/{assertion_id}/publish")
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

    @app.post("/api/v1/assertions/{assertion_id}/revise")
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

    @app.post("/api/v1/assertions/{assertion_id}/tombstone")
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

    @app.post("/api/v1/snapshots", status_code=201)
    def create_snapshot_endpoint(
        req: CreateSnapshotRequest,
        session: Session = Depends(get_db_session),
        container: AppStateContainer = Depends(get_container),
    ) -> dict[str, Any]:
        snap = create_publication_snapshot(
            session,
            edition_tag=req.edition_tag,
            title=req.title,
            assertion_ids=req.assertion_ids,
            responsible_contributors=req.responsible_contributors,
            naan=container.settings.ark_naan,
            shoulder=container.settings.ark_shoulder,
        )
        return {
            "id": str(snap.id),
            "ark_id": snap.ark_id,
            "edition_tag": snap.edition_tag,
            "merkle_root_sha256": snap.merkle_root_sha256,
            "leaf_count": len(snap.leaf_commitments_json),
            "published_at": snap.published_at.isoformat(),
        }

    @app.get("/api/v1/citations")
    def get_citation(
        ark: str = Query(..., min_length=8),
        session: Session = Depends(get_db_session),
    ) -> dict[str, Any]:
        return generate_citation_bundle(session, ark_id=ark)

    # -----------------------------------------------------------------------
    # 5. Discovery, Hybrid Search, Subgraph, Connections & Research Tasks
    # -----------------------------------------------------------------------
    @app.get("/api/v1/search")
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

    @app.get("/api/v1/graph/subgraph/{entity_id}")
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

    @app.post("/api/v1/connections/discover")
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

    @app.post("/api/v1/connections/publish", status_code=201)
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

    @app.post("/api/v1/research-tasks/prioritize")
    def prioritize_research_tasks(
        session: Session = Depends(get_db_session),
    ) -> dict[str, Any]:
        tasks = scan_knowledge_gaps_and_prioritize_tasks(session)
        return {
            "count": len(tasks),
            "tasks": [
                {
                    "id": str(t.id),
                    "ark_id": t.ark_id,
                    "gap_category": t.gap_category,
                    "title": t.title,
                    "priority_score": t.priority_score,
                    "priority_breakdown": t.priority_breakdown_json,
                    "status": t.status,
                }
                for t in tasks
            ],
        }

    @app.get("/api/v1/research-tasks")
    def list_research_tasks(
        status: str = "OPEN",
        session: Session = Depends(get_db_session),
    ) -> dict[str, Any]:
        tasks = session.scalars(
            select(ResearchTask)
            .where(ResearchTask.status == status)
            .order_by(ResearchTask.priority_score.desc())
        ).all()
        return {
            "count": len(tasks),
            "tasks": [
                {
                    "id": str(t.id),
                    "ark_id": t.ark_id,
                    "gap_category": t.gap_category,
                    "title": t.title,
                    "description": t.description,
                    "priority_score": t.priority_score,
                    "priority_breakdown": t.priority_breakdown_json,
                    "required_expertise_tags": t.required_expertise_tags_json,
                    "status": t.status,
                }
                for t in tasks
            ],
        }

    # -----------------------------------------------------------------------
    # 6. Societal Dynamics: Datasets, Reproducible Runs & Gated Forecasts
    # -----------------------------------------------------------------------
    @app.post("/api/v1/dynamics/datasets", status_code=201)
    def create_dataset_endpoint(
        req: RegisterDatasetRequest,
        session: Session = Depends(get_db_session),
        cas_store: ContentAddressedStore = Depends(get_cas),
        container: AppStateContainer = Depends(get_container),
    ) -> dict[str, Any]:
        ds = register_statistical_dataset(
            session,
            cas_store,
            slug=req.slug,
            version=req.version,
            title=req.title,
            unit_of_analysis=req.unit_of_analysis,
            universe_definition=req.universe_definition,
            denominator_methodology=req.denominator_methodology,
            temporal_coverage_edtf=req.temporal_coverage_edtf,
            geographic_scope=req.geographic_scope,
            source_modality=req.source_modality,
            missingness_regime=req.missingness_regime,
            known_measurement_breaks=req.known_measurement_breaks,
            license_uri=req.license_uri,
            rows=req.rows,
            is_synthetic=req.is_synthetic,
            source_uri=req.source_uri,
            allow_synthetic=container.settings.allow_synthetic_records,
        )
        return {
            "id": str(ds.id),
            "ark_id": ds.ark_id,
            "slug": ds.slug,
            "version": ds.version,
            "row_count": ds.row_count,
            "parquet_sha256": ds.parquet_sha256,
            "schema": ds.schema_json,
            "missingness_regime": ds.missingness_regime,
            "is_synthetic": ds.is_synthetic,
        }

    @app.get("/api/v1/dynamics/datasets")
    def list_datasets(session: Session = Depends(get_db_session)) -> dict[str, Any]:
        rows = session.scalars(
            select(StatisticalDataset).order_by(StatisticalDataset.created_at.desc())
        ).all()
        return {
            "count": len(rows),
            "items": [
                {
                    "id": str(d.id),
                    "ark_id": d.ark_id,
                    "slug": d.slug,
                    "version": d.version,
                    "title": d.title,
                    "unit_of_analysis": d.unit_of_analysis,
                    "row_count": d.row_count,
                    "parquet_sha256": d.parquet_sha256,
                    "is_synthetic": d.is_synthetic,
                }
                for d in rows
            ],
        }

    @app.get("/api/v1/dynamics/datasets/{dataset_id}")
    def get_dataset(
        dataset_id: uuid.UUID,
        session: Session = Depends(get_db_session),
    ) -> dict[str, Any]:
        ds = session.get(StatisticalDataset, dataset_id)
        if ds is None:
            raise HTTPException(status_code=404, detail="StatisticalDataset not found")
        return {
            "id": str(ds.id),
            "ark_id": ds.ark_id,
            "slug": ds.slug,
            "version": ds.version,
            "title": ds.title,
            "unit_of_analysis": ds.unit_of_analysis,
            "universe_definition": ds.universe_definition,
            "denominator_methodology": ds.denominator_methodology,
            "temporal_coverage_edtf": ds.temporal_coverage_edtf,
            "geographic_scope": ds.geographic_scope,
            "source_modality": ds.source_modality,
            "missingness_regime": ds.missingness_regime,
            "parquet_sha256": ds.parquet_sha256,
            "row_count": ds.row_count,
            "schema": ds.schema_json,
            "is_synthetic": ds.is_synthetic,
        }

    @app.post("/api/v1/dynamics/runs", status_code=201)
    def run_analysis_endpoint(
        spec: AnalyticalSpec,
        session: Session = Depends(get_db_session),
        cas_store: ContentAddressedStore = Depends(get_cas),
    ) -> dict[str, Any]:
        run = execute_analytical_run(session, cas_store, spec)
        return {
            "id": str(run.id),
            "ark_id": run.ark_id,
            "dataset_id": str(run.dataset_id),
            "method_family": run.method_family,
            "epistemic_rung": run.epistemic_rung,
            "spec_sha256": run.spec_sha256,
            "canonical_sha256": run.canonical_sha256,
            "freshness_status": run.freshness_status,
            "estimates": run.estimates_json,
            "uncertainty": run.uncertainty_json,
            "sensitivity": run.sensitivity_json,
            "diagnostics": run.diagnostics_json,
            "limitations": run.limitations_json,
        }

    @app.get("/api/v1/dynamics/runs/{run_id}")
    def get_analysis_run(
        run_id: uuid.UUID,
        session: Session = Depends(get_db_session),
    ) -> dict[str, Any]:
        run = session.get(AnalyticalRun, run_id)
        if run is None:
            raise HTTPException(status_code=404, detail="AnalyticalRun not found")
        return {
            "id": str(run.id),
            "ark_id": run.ark_id,
            "dataset_id": str(run.dataset_id),
            "research_question": run.research_question,
            "method_family": run.method_family,
            "epistemic_rung": run.epistemic_rung,
            "spec_sha256": run.spec_sha256,
            "canonical_sha256": run.canonical_sha256,
            "freshness_status": run.freshness_status,
            "stale_reason": run.stale_reason_json,
            "estimates": run.estimates_json,
            "uncertainty": run.uncertainty_json,
            "sensitivity": run.sensitivity_json,
            "diagnostics": run.diagnostics_json,
            "limitations": run.limitations_json,
        }

    @app.post("/api/v1/dynamics/forecasts", status_code=201)
    def create_forecast_endpoint(
        req: RegisterForecastRequest,
        session: Session = Depends(get_db_session),
        cas_store: ContentAddressedStore = Depends(get_cas),
    ) -> dict[str, Any]:
        rec = register_forecast_request(
            session,
            cas_store,
            dataset_id=req.dataset_id,
            target_quantity=req.target_quantity,
            geographic_scope=req.geographic_scope,
            training_period=req.training_period,
            horizon_periods=req.horizon_periods,
            value_col=req.value_col,
            time_col=req.time_col,
            coverage_col=req.coverage_col,
            ascertainment_audited=req.ascertainment_audited,
            reporting_rate_bounds=req.reporting_rate_bounds,
            seasonal_period=req.seasonal_period,
            model_family=req.model_family,
            has_unbridged_regime_break=req.has_unbridged_regime_break,
        )
        return {
            "id": str(rec.id),
            "ark_id": rec.ark_id,
            "eligibility_gate_passed": rec.eligibility_gate_passed,
            "failed_gate_code": rec.failed_gate_code,
            "abstention_rationale": rec.abstention_rationale,
            "preregistration_sha256": rec.preregistration_sha256,
            "backtest_metrics": rec.backtest_metrics_json,
            "forecast_intervals": rec.forecast_intervals_json,
            "manski_bounds_fallback": rec.manski_bounds_fallback_json,
            "invalidation_conditions": rec.invalidation_conditions_json,
            "limitations": rec.limitations_json,
            "freshness_status": rec.freshness_status,
        }

    @app.get("/api/v1/dynamics/forecasts/{forecast_id}")
    def get_forecast_endpoint(
        forecast_id: uuid.UUID,
        session: Session = Depends(get_db_session),
    ) -> dict[str, Any]:
        rec = session.get(ForecastRegistration, forecast_id)
        if rec is None:
            raise HTTPException(status_code=404, detail="ForecastRegistration not found")
        return {
            "id": str(rec.id),
            "ark_id": rec.ark_id,
            "dataset_id": str(rec.dataset_id),
            "target_quantity": rec.target_quantity,
            "geographic_scope": rec.geographic_scope,
            "eligibility_gate_passed": rec.eligibility_gate_passed,
            "failed_gate_code": rec.failed_gate_code,
            "abstention_rationale": rec.abstention_rationale,
            "preregistration_sha256": rec.preregistration_sha256,
            "backtest_metrics": rec.backtest_metrics_json,
            "forecast_intervals": rec.forecast_intervals_json,
            "manski_bounds_fallback": rec.manski_bounds_fallback_json,
            "realized_evaluation": rec.realized_evaluation_json,
            "freshness_status": rec.freshness_status,
        }

    @app.post("/api/v1/dynamics/forecasts/{forecast_id}/score")
    def score_forecast_endpoint(
        forecast_id: uuid.UUID,
        req: ScoreForecastRequest,
        session: Session = Depends(get_db_session),
    ) -> dict[str, Any]:
        rec = score_realized_forecast(
            session,
            forecast_id=forecast_id,
            realized_values=req.realized_values,
        )
        return {
            "id": str(rec.id),
            "ark_id": rec.ark_id,
            "realized_evaluation": rec.realized_evaluation_json,
        }

    # -----------------------------------------------------------------------
    # 7. Collective Intelligence, Reviews, Stewardship & R3 Case Envelopes
    # -----------------------------------------------------------------------
    @app.post("/api/v1/community/contributions", status_code=201)
    def submit_contribution_endpoint(
        req: SubmitContributionRequest,
        session: Session = Depends(get_db_session),
        container: AppStateContainer = Depends(get_container),
    ) -> dict[str, Any]:
        rec = submit_contribution(
            session,
            contribution_type=req.contribution_type,
            contributor_id=req.contributor_id,
            payload=req.payload,
            contributor_affiliation=req.contributor_affiliation,
            conflict_of_interest_declaration=req.conflict_of_interest_declaration,
            research_task_id=req.research_task_id,
            risk_tier=req.risk_tier,
            naan=container.settings.ark_naan,
            shoulder=container.settings.ark_shoulder,
        )
        return {
            "id": str(rec.id),
            "ark_id": rec.ark_id,
            "contribution_type": rec.contribution_type,
            "risk_tier": rec.risk_tier,
            "status": rec.status,
        }

    @app.post("/api/v1/community/contributions/{contribution_id}/reviews", status_code=201)
    def submit_review_endpoint(
        contribution_id: uuid.UUID,
        req: SubmitReviewRequest,
        session: Session = Depends(get_db_session),
    ) -> dict[str, Any]:
        rev = submit_contribution_review(
            session,
            contribution_id=contribution_id,
            reviewer_id=req.reviewer_id,
            decision=req.decision,
            evidentiary_rationale=req.evidentiary_rationale,
            reviewer_expertise_tags=req.reviewer_expertise_tags,
            conflict_of_interest_declaration=req.conflict_of_interest_declaration,
            has_coi_conflict=req.has_coi_conflict,
            preserve_as_plural_disagreement=req.preserve_as_plural_disagreement,
        )
        return {
            "id": str(rev.id),
            "contribution_id": str(rev.contribution_id),
            "reviewer_id": rev.reviewer_id,
            "decision": rev.decision,
        }

    @app.post("/api/v1/community/contributions/{contribution_id}/adjudicate")
    def adjudicate_contribution_endpoint(
        contribution_id: uuid.UUID,
        req: AdjudicateContributionRequest,
        session: Session = Depends(get_db_session),
        container: AppStateContainer = Depends(get_container),
    ) -> dict[str, Any]:
        out = adjudicate_and_incorporate_contribution(
            session,
            contribution_id=contribution_id,
            preserve_as_plural_disagreement=req.preserve_as_plural_disagreement,
            epistemic_relation_type=req.epistemic_relation_type,
            naan=container.settings.ark_naan,
            shoulder=container.settings.ark_shoulder,
        )
        return {
            "contribution_id": str(out.contribution_id),
            "contribution_ark": out.contribution_ark,
            "status": out.status,
            "effective_risk_tier": out.effective_risk_tier,
            "required_approvals": out.required_approvals,
            "qualified_approval_count": out.qualified_approval_count,
            "incorporated_object_ark": out.incorporated_object_ark,
            "plural_disagreement_preserved": out.plural_disagreement_preserved,
            "dispute_relationship_ark": out.dispute_relationship_ark,
            "stale_downstream_ids": [str(u) for u in out.stale_downstream_ids],
        }

    @app.post("/api/v1/community/stewardship-policies", status_code=201)
    def create_stewardship_policy_endpoint(
        req: CreateStewardshipPolicyRequest,
        session: Session = Depends(get_db_session),
    ) -> dict[str, Any]:
        pol = CommunityStewardshipPolicy(
            community_slug=req.community_slug,
            community_name=req.community_name,
            access_level=req.access_level,
            require_trauma_content_gate=req.require_trauma_content_gate,
            forbid_generative_training=req.forbid_generative_training,
            required_attribution_notice=req.required_attribution_notice,
            preferred_terminology_scheme=req.preferred_terminology_scheme,
        )
        session.add(pol)
        session.flush()
        return {
            "id": str(pol.id),
            "community_slug": pol.community_slug,
            "access_level": pol.access_level,
        }

    @app.post("/api/v1/community/r3-cases", status_code=201)
    def upsert_r3_case_endpoint(
        req: UpsertR3CaseRequest,
        session: Session = Depends(get_db_session),
    ) -> dict[str, Any]:
        env = upsert_r3_contemporary_case(
            session,
            event_entity_id=req.event_entity_id,
            documented_event_summary=req.documented_event_summary,
            official_charges=req.official_charges,
            alleged_motives=req.alleged_motives,
            adjudicated_findings=req.adjudicated_findings,
            bias_motive_established_in_law=req.bias_motive_established_in_law,
            private_living_persons_redacted=req.private_living_persons_redacted,
        )
        return {
            "id": str(env.id),
            "event_entity_id": str(env.event_entity_id),
            "bias_motive_established_in_law": env.bias_motive_established_in_law,
            "private_living_persons_redacted": env.private_living_persons_redacted,
        }

    # -----------------------------------------------------------------------
    # 8. Public Understanding Contracts (`UnderstandingPlan` v1) & Jobs
    # -----------------------------------------------------------------------
    @app.post("/api/v1/understand")
    def compile_and_resolve_understanding(
        req: UnderstandApiRequest,
        session: Session = Depends(get_db_session),
        cas_store: ContentAddressedStore = Depends(get_cas),
        container: AppStateContainer = Depends(get_container),
        caller: CallerStewardshipContext = Depends(get_caller_context),
    ) -> dict[str, Any]:
        compiler = DeterministicUnderstandingCompiler(settings=container.settings)
        u_query = UnderstandingQuery(
            query_text=req.query_text,
            modality_hint=req.modality_hint,
            disclosure_depth=req.disclosure_depth,
            focal_entity_id=req.focal_entity_id,
            focal_dataset_id=req.focal_dataset_id,
            focal_analytical_run_id=req.focal_analytical_run_id,
            focal_forecast_id=req.focal_forecast_id,
            competing_assertion_ids=tuple(req.competing_assertion_ids),
            parameter_bindings=req.parameter_bindings,
            caller_communities=caller.communities,
            caller_roles=caller.roles,
        )
        plan = compiler.compile_plan(session, u_query, cas=cas_store)
        resolved = resolve_understanding_plan(
            session,
            plan,
            cas=cas_store,
            requested_depth=req.disclosure_depth,
            parameter_bindings=req.parameter_bindings,
            caller_communities=caller.communities,
            caller_roles=caller.roles,
            allow_synthetic=container.settings.allow_synthetic_records,
        )
        return resolved.model_dump(mode="json")

    @app.post("/api/v1/jobs", status_code=202)
    def enqueue_job_endpoint(
        req: EnqueueJobRequest,
        session: Session = Depends(get_db_session),
    ) -> dict[str, Any]:
        job = enqueue_job(
            session,
            job_type=req.job_type,
            payload=req.payload,
            dedup_key=req.dedup_key,
        )
        return {
            "id": str(job.id),
            "job_type": job.job_type,
            "status": job.status,
            "progress_pct": job.progress_pct,
        }

    @app.get("/api/v1/jobs/{job_id}")
    def get_job_endpoint(
        job_id: uuid.UUID,
        session: Session = Depends(get_db_session),
    ) -> dict[str, Any]:
        job = session.get(DurableJob, job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Job not found")
        return {
            "id": str(job.id),
            "job_type": job.job_type,
            "status": job.status,
            "progress_pct": job.progress_pct,
            "progress_message": job.progress_message,
            "result": job.result_json,
            "error_message": job.error_message,
            "cancel_requested": job.cancel_requested,
        }

    @app.post("/api/v1/jobs/{job_id}/cancel")
    def cancel_job_endpoint(
        job_id: uuid.UUID,
        session: Session = Depends(get_db_session),
    ) -> dict[str, Any]:
        job = request_job_cancellation(session, job_id=job_id)
        return {
            "id": str(job.id),
            "status": job.status,
            "cancel_requested": job.cancel_requested,
        }

    return app
