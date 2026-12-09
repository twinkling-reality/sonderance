"""FastAPI v1 Application Factory for Project SONDERANCE."""

from __future__ import annotations

import uuid
from typing import Any

import httpx
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from sonderance import __version__
from sonderance.api.deps import (
    AppStateContainer,
    CallerStewardshipContext,
    get_caller_context,
    get_cas,
    get_container,
    get_db_session,
    get_request_principal,
    register_exception_handlers,
)
from sonderance.api.observability import (
    PROMETHEUS_CONTENT_TYPE,
    MetricsRegistry,
    ObservabilityMiddleware,
    run_deep_readiness_check,
)
from sonderance.api.schemas import (
    AdjudicateContributionRequest,
    CreateEntityRequest,
    CreateSnapshotRequest,
    CreateSourceRequest,
    CreateStewardshipPolicyRequest,
    EnqueueJobRequest,
    ExecuteBatchManifestRequest,
    ExtractCandidatesRequest,
    HarmonizeCrosswalkRequest,
    PublishAssertionRequest,
    PublishConnectionRequest,
    RegisterDatasetRequest,
    RegisterForecastRequest,
    RegisterSpatialCrosswalkRequest,
    RegisterStewardIdentityRequest,
    ResolveEntitiesRequest,
    ReviseAssertionRequest,
    RevokeStewardIdentityRequest,
    ScoreForecastRequest,
    SubmitContributionRequest,
    SubmitReviewRequest,
    TombstoneRequest,
    UnderstandApiRequest,
    UpsertCaseProfileRequest,
    UpsertR3CaseRequest,
)
from sonderance.api.security import (
    AuthenticatedPrincipal,
    InMemoryRateLimiter,
    ProductionSecurityMiddleware,
    build_orcid_authorize_url,
    clear_session_cookie,
    exchange_orcid_callback_code,
    set_session_cookie,
)
from sonderance.community import (
    adjudicate_and_incorporate_contribution,
    get_assertion_revision,
    publish_assertion_from_review,
    register_steward_identity,
    revise_assertion_version,
    revoke_steward_identity,
    submit_contribution,
    submit_contribution_review,
    upsert_r3_contemporary_case,
    verify_governance_audit_chain,
)
from sonderance.community.attestation import StewardAttestationError
from sonderance.config import Settings, get_settings
from sonderance.discovery import (
    AllenFilterMode,
    SpatialBoundingBox,
    discover_candidate_connections,
    explore_entity_subgraph,
    hybrid_search,
    materialize_cross_community_hypotheses,
    scan_knowledge_gaps_and_prioritize_tasks,
    sync_fts5_knowledge_index,
    validate_and_publish_connection_hypothesis,
)
from sonderance.dynamics import (
    AnalyticalSpec,
    execute_analytical_run,
    materialize_catalog_analytical_runs,
    register_forecast_request,
    register_statistical_dataset,
    score_realized_forecast,
)
from sonderance.dynamics.measurement import (
    MSEUnidentifiableSparsityError,
    estimate_mse_dark_figure,
)
from sonderance.ingestion import (
    BatchCollectionManifest,
    BatchIngestionReport,
    BatchManifestValidationError,
    execute_batch_manifest,
    harmonize_dataset_via_crosswalk,
    ingest_extracted_candidates,
    ingest_quarantined_multimodal_candidates,
    list_bundled_manifests,
    load_bundled_manifest,
    load_foundational_public_domain_corpus,
    load_manifest_file,
    persist_source_artifact,
    register_spatial_crosswalk,
    resolve_persona_clusters,
    select_applicable_census_taxonomy_breaks,
)
from sonderance.kernel.cas import ContentAddressedStore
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
    compute_merkle_root_and_proofs,
    create_publication_snapshot,
    execute_assertion_tombstone,
    execute_source_tombstone,
    generate_citation_bundle,
    resolve_ark_representation,
)
from sonderance.kernel.db import (
    Base,
    build_engine,
    build_session_factory,
    init_fts5_if_sqlite,
    init_postgres_search_if_postgresql,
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
from sonderance.kernel.jobs import (
    enqueue_job,
    request_job_cancellation,
)
from sonderance.kernel.lineage import (
    count_independent_provenance_chains,
    resolve_provenance_root_id,
)
from sonderance.kernel.models import (
    AnalyticalRun,
    Assertion,
    AssertionEvidenceLink,
    AssertionRevision,
    CaseClassificationProfile,
    CommunityStewardshipPolicy,
    ConnectionHypothesisRecord,
    ContributionRecord,
    ContributionReview,
    DurableJob,
    Entity,
    EntityAlias,
    EvidenceSpan,
    ForecastRegistration,
    GovernanceAuditEvent,
    Place,
    PlaceLocation,
    PlaceRelation,
    PublicationSnapshot,
    R3ContemporaryCaseEnvelope,
    ResearchTask,
    SkosConcept,
    SourceArtifact,
    SpatialCrosswalk,
    SpatialCrosswalkWeight,
    StatisticalDataset,
    StewardIdentity,
    SynthesisArtifact,
)
from sonderance.kernel.stewardship import (
    evaluate_two_lattice_stewardship,
    get_joined_community_narratives,
)
from sonderance.understanding import (
    DisclosureDepth,
    UnderstandingPlan,
    UnderstandingQuery,
    build_understanding_planner,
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
    orcid_http_client: httpx.Client | None = None,
) -> FastAPI:
    """Instantiate the Sonderance FastAPI v1 modular-monolith backend."""
    cfg = settings or get_settings()
    engine = build_engine(cfg.database_url)
    if auto_create_schema:
        Base.metadata.create_all(engine)
        init_fts5_if_sqlite(engine)
        init_postgres_search_if_postgresql(engine)
    session_factory = build_session_factory(engine)
    cas = ContentAddressedStore(cfg.cas_dir)
    metrics = MetricsRegistry()
    rate_limiter = InMemoryRateLimiter()

    app = FastAPI(
        title="Sonderance Public Historical Intelligence & Societal Dynamics API",
        version=__version__,
        description=(
            "Versioned, evidence-grounded historical knowledge, societal dynamics, "
            "partial-identification econometrics, and polycentric community stewardship."
        ),
    )
    # Middleware order (Starlette wraps LIFO: last added is outermost):
    # 1. ProductionSecurityMiddleware (innermost): body cap, rate limit, RBAC, security headers
    # 2. ObservabilityMiddleware (middle): X-Request-ID, Prometheus metrics, JSON access logs
    # 3. CORSMiddleware (outermost): preflight OPTIONS and browser CORS headers on all responses
    app.add_middleware(
        ProductionSecurityMiddleware,
        settings=cfg,
        rate_limiter=rate_limiter,
        metrics=metrics,
    )
    app.add_middleware(
        ObservabilityMiddleware,
        settings=cfg,
        metrics=metrics,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(cfg.cors_origins),
        allow_credentials="*" not in cfg.cors_origins,
        allow_methods=["GET", "HEAD", "POST", "OPTIONS"],
        allow_headers=[
            "*",
            "Authorization",
            "Content-Type",
            "X-Request-ID",
            "X-Steward-Communities",
            "X-Steward-Roles",
            "X-Acknowledge-Trauma-Gate",
        ],
        expose_headers=[
            "ETag",
            "Link",
            "Vary",
            "X-Request-ID",
            "X-RateLimit-Limit",
            "X-RateLimit-Remaining",
            "X-RateLimit-Reset",
            "Retry-After",
        ],
    )
    app.state.container = AppStateContainer(
        settings=cfg,
        engine=engine,
        session_factory=session_factory,
        cas=cas,
        metrics=metrics,
        rate_limiter=rate_limiter,
    )
    register_exception_handlers(app)

    # -----------------------------------------------------------------------
    # 1. Operational, Readiness, Metrics & Authentication
    # -----------------------------------------------------------------------
    @app.get("/api/v1/health")
    def health_check(container: AppStateContainer = Depends(get_container)) -> dict[str, Any]:
        return {
            "status": "ok",
            "version": __version__,
            "env": container.settings.env,
            "auth_mode": container.settings.effective_auth_mode,
            "edition_tag": container.settings.edition_tag,
            "database_dialect": container.engine.dialect.name,
            "llm_provider": container.settings.llm_provider,
            "zero_llm_read_path": True,
            "allow_synthetic_records": container.settings.allow_synthetic_records,
        }

    @app.get("/api/v1/ready")
    def readiness_check(container: AppStateContainer = Depends(get_container)) -> JSONResponse:
        is_ready, payload = run_deep_readiness_check(container.engine, container.cas)
        return JSONResponse(
            status_code=200 if is_ready else 503,
            content=payload,
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/api/v1/metrics", response_class=PlainTextResponse)
    def prometheus_metrics(container: AppStateContainer = Depends(get_container)) -> PlainTextResponse:
        if not container.settings.metrics_enabled:
            raise HTTPException(status_code=404, detail="Metrics endpoint is disabled.")
        return PlainTextResponse(
            content=container.metrics.render_prometheus_text(),
            media_type=PROMETHEUS_CONTENT_TYPE,
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/api/v1/auth/me")
    def auth_me(
        principal: AuthenticatedPrincipal = Depends(get_request_principal),
        container: AppStateContainer = Depends(get_container),
    ) -> dict[str, Any]:
        cfg_cur = container.settings
        return {
            **principal.to_dict(),
            "effective_auth_mode": cfg_cur.effective_auth_mode,
            "orcid_oauth_configured": bool(
                (cfg_cur.orcid_client_id or "").strip()
                and (cfg_cur.orcid_redirect_uri or "").strip()
                and (cfg_cur.session_signing_secret or "").strip()
            ),
        }

    @app.get("/api/v1/auth/orcid/login")
    def auth_orcid_login(container: AppStateContainer = Depends(get_container)) -> JSONResponse:
        try:
            authorize_url, state = build_orcid_authorize_url(container.settings)
        except ValueError as exc:
            return JSONResponse(
                status_code=503,
                content={
                    "error": {
                        "code": "ORCID_OAUTH_NOT_CONFIGURED",
                        "message": str(exc),
                    }
                },
                headers={"Cache-Control": "no-store"},
            )
        return JSONResponse(
            status_code=200,
            content={
                "authorize_url": authorize_url,
                "state": state,
            },
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/api/v1/auth/orcid/callback")
    def auth_orcid_callback(
        code: str = Query(..., min_length=1),
        state: str = Query(..., min_length=1),
        session: Session = Depends(get_db_session),
        container: AppStateContainer = Depends(get_container),
    ) -> JSONResponse:
        try:
            principal, signed_token = exchange_orcid_callback_code(
                session,
                container.settings,
                code=code,
                state=state,
                http_client=orcid_http_client,
            )
        except ValueError as exc:
            return JSONResponse(
                status_code=503,
                content={
                    "error": {
                        "code": "ORCID_OAUTH_NOT_CONFIGURED",
                        "message": str(exc),
                    }
                },
                headers={"Cache-Control": "no-store"},
            )
        except PermissionError as exc:
            return JSONResponse(
                status_code=403,
                content={
                    "error": {
                        "code": "ORCID_AUTH_DENIED",
                        "message": str(exc),
                    }
                },
                headers={"Cache-Control": "no-store"},
            )
        except StewardAttestationError as exc:
            return JSONResponse(
                status_code=401,
                content={
                    "error": {
                        "code": "ORCID_EXCHANGE_FAILED",
                        "message": str(exc),
                    }
                },
                headers={"Cache-Control": "no-store"},
            )

        resp = JSONResponse(
            status_code=200,
            content={
                "authenticated": True,
                "principal": principal.to_dict(),
                "session_token": signed_token,
            },
            headers={"Cache-Control": "no-store"},
        )
        set_session_cookie(resp, signed_token, container.settings)
        return resp

    @app.post("/api/v1/auth/logout")
    def auth_logout(container: AppStateContainer = Depends(get_container)) -> JSONResponse:
        resp = JSONResponse(
            status_code=200,
            content={"authenticated": False, "logged_out": True},
            headers={"Cache-Control": "no-store"},
        )
        clear_session_cookie(resp, container.settings)
        return resp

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

    @app.post("/api/v1/sources/{source_id}/extract-multimodal")
    def extract_source_multimodal_candidates(
        source_id: uuid.UUID,
        req: ExtractCandidatesRequest,
        session: Session = Depends(get_db_session),
    ) -> dict[str, Any]:
        src = session.get(SourceArtifact, source_id)
        if src is None:
            raise HTTPException(status_code=404, detail="SourceArtifact not found")
        subj = session.get(Entity, req.subject_entity_id) if req.subject_entity_id else None
        mm_res = ingest_quarantined_multimodal_candidates(
            session,
            src,
            subject_entity=subj,
            default_subject_label=req.default_subject_label,
            default_valid_edtf=req.default_valid_edtf,
            detect_relations=req.detect_relations,
        )
        return {
            "source_id": str(mm_res.source_id),
            "extracted_span_count": len(mm_res.evidence_spans),
            "rejected_ungrounded_count": mm_res.rejected_ungrounded_count,
            "ocr_degradation": {
                "ocr_legibility_score": mm_res.ocr_degradation.ocr_legibility_score,
                "glyph_confusion_anomaly_rate": mm_res.ocr_degradation.glyph_confusion_anomaly_rate,
                "broken_token_ratio": mm_res.ocr_degradation.broken_token_ratio,
                "requires_diplomatic_human_transcription": (
                    mm_res.ocr_degradation.requires_diplomatic_human_transcription
                ),
            },
            "span_alignments": [
                {
                    "iiif_xywh": al.iiif_xywh,
                    "iiif_region_crop_uri": al.iiif_region_crop_uri,
                    "line_iiif_xywhs": list(al.line_iiif_xywhs),
                    "char_start": al.char_start,
                    "char_end": al.char_end,
                    "mean_word_confidence": al.mean_word_confidence,
                    "matched_word_count": al.matched_word_count,
                }
                for al in mm_res.span_alignments
            ],
            "candidate_assertions": [
                {
                    "assertion_id": str(a.id),
                    "ark_id": a.ark_id,
                    "publication_state": a.publication_state,
                    "predicate": a.predicate,
                    "object_value": a.object_value_json,
                }
                for a in mm_res.assertions
            ],
            "security_scan": {
                "ocr_injection_detected": mm_res.ocr_security_scan.injection_detected,
                "vlm_quarantined_events": [
                    {
                        "channel": ev.channel,
                        "matched_patterns": list(ev.matched_patterns),
                        "detail": ev.detail,
                    }
                    for ev in mm_res.vlm_security_events
                ],
            },
        }

    @app.post("/api/v1/sources/{source_id}/tombstone")
    def tombstone_source_endpoint(
        source_id: uuid.UUID,
        req: TombstoneRequest,
        session: Session = Depends(get_db_session),
        cas_store: ContentAddressedStore = Depends(get_cas),
    ) -> dict[str, Any]:
        return execute_source_tombstone(
            session,
            cas_store,
            source_id=source_id,
            reason_code=req.reason_code,
            public_tombstone_note=req.public_tombstone_note,
        )

    def _serialize_batch_manifest_report(report: BatchIngestionReport) -> dict[str, Any]:
        return {
            "manifest_slug": report.manifest_slug,
            "manifest_version": report.manifest_version,
            "manifest_sha256": report.manifest_sha256,
            "dry_run": report.dry_run,
            "total_items": report.total_items,
            "ingested_count": report.ingested_count,
            "skipped_idempotent_count": report.skipped_idempotent_count,
            "quarantined_count": report.quarantined_count,
            "quarantined_items": [
                {
                    "item_key": q.item_key,
                    "reason": q.reason,
                    "matched_patterns": list(q.matched_patterns),
                }
                for q in report.quarantined_items
            ],
            "minted_arks_by_item_key": report.minted_arks_by_item_key,
            "counts_by_kind": report.counts_by_kind,
        }

    @app.get("/api/v1/ingestion/manifests")
    def list_bundled_manifests_endpoint() -> dict[str, Any]:
        items: list[dict[str, Any]] = []
        for path in list_bundled_manifests():
            manifest = load_manifest_file(path)
            items.append(
                {
                    "filename": path.name,
                    "manifest_slug": manifest.manifest_slug,
                    "manifest_version": manifest.manifest_version,
                    "title": manifest.title,
                    "description": manifest.description,
                    "counts": {
                        "skos_concepts": len(manifest.skos_concepts),
                        "places": len(manifest.places),
                        "sources": len(manifest.sources),
                        "entities": len(manifest.entities),
                        "assertions": len(manifest.assertions),
                        "relationships": len(manifest.relationships),
                        "spatial_crosswalks": len(manifest.spatial_crosswalks),
                        "case_profiles": len(manifest.case_profiles),
                        "r3_case_envelopes": len(manifest.r3_case_envelopes),
                        "statistical_datasets": len(manifest.statistical_datasets),
                    },
                }
            )
        return {"count": len(items), "items": items}

    @app.post("/api/v1/ingestion/manifests/execute")
    def execute_batch_manifest_endpoint(
        req: ExecuteBatchManifestRequest,
        session: Session = Depends(get_db_session),
        cas_store: ContentAddressedStore = Depends(get_cas),
        container: AppStateContainer = Depends(get_container),
    ) -> dict[str, Any]:
        if req.bundled_manifest and req.bundled_manifest.strip():
            requested_slug = req.bundled_manifest.strip()
            if requested_slug.lower() == "all":
                bundled_paths = list_bundled_manifests()
                reports = [
                    execute_batch_manifest(
                        session,
                        cas_store,
                        load_manifest_file(p),
                        resume=req.resume,
                        dry_run=req.dry_run,
                        allow_synthetic=container.settings.allow_synthetic_records,
                    )
                    for p in bundled_paths
                ]
                fts_indexed_count = 0
                if not req.dry_run:
                    fts_indexed_count = sync_fts5_knowledge_index(session)
                return {
                    "mode": "all_bundled",
                    "dry_run": req.dry_run,
                    "executed_count": len(reports),
                    "total_items": sum(r.total_items for r in reports),
                    "ingested_count": sum(r.ingested_count for r in reports),
                    "skipped_idempotent_count": sum(r.skipped_idempotent_count for r in reports),
                    "quarantined_count": sum(r.quarantined_count for r in reports),
                    "executed_manifests": [
                        _serialize_batch_manifest_report(r) for r in reports
                    ],
                    "fts_indexed_count": fts_indexed_count,
                }
            manifest = load_bundled_manifest(requested_slug)
        elif req.manifest is not None:
            try:
                manifest = BatchCollectionManifest.model_validate(req.manifest)
            except ValidationError as exc:
                raise BatchManifestValidationError(str(exc)) from exc
        else:
            raise BatchManifestValidationError(
                "ExecuteBatchManifestRequest requires either 'bundled_manifest' or inline 'manifest'."
            )

        report = execute_batch_manifest(
            session,
            cas_store,
            manifest,
            resume=req.resume,
            dry_run=req.dry_run,
            allow_synthetic=container.settings.allow_synthetic_records,
        )
        fts_indexed_count = 0
        if not req.dry_run:
            fts_indexed_count = sync_fts5_knowledge_index(session)
        return {
            **_serialize_batch_manifest_report(report),
            "fts_indexed_count": fts_indexed_count,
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

    @app.get("/ark:/{naan}/{shoulder}/{ark_tail:path}")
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

    @app.head("/ark:/{naan}/{shoulder}/{ark_tail:path}")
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

    @app.post("/api/v1/connections/materialize-catalog-hypotheses")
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
            "known_measurement_breaks": ds.known_measurement_breaks_json,
            "parquet_sha256": ds.parquet_sha256,
            "row_count": ds.row_count,
            "schema": ds.schema_json,
            "is_synthetic": ds.is_synthetic,
        }

    @app.get("/api/v1/dynamics/datasets/{dataset_id}/rows")
    def get_dataset_rows(
        dataset_id: uuid.UUID,
        limit: int = Query(default=500, ge=1, le=2000),
        session: Session = Depends(get_db_session),
        cas_store: ContentAddressedStore = Depends(get_cas),
    ) -> dict[str, Any]:
        ds = session.get(StatisticalDataset, dataset_id)
        if ds is None:
            raise HTTPException(status_code=404, detail="StatisticalDataset not found")
        arrow_table = cas_store.read_parquet_table(ds.parquet_sha256)
        all_rows = arrow_table.to_pylist()
        return {
            "dataset_id": str(ds.id),
            "ark_id": ds.ark_id,
            "slug": ds.slug,
            "version": ds.version,
            "title": ds.title,
            "parquet_sha256": ds.parquet_sha256,
            "row_count": len(all_rows),
            "rows": all_rows[:limit],
            "known_measurement_breaks": ds.known_measurement_breaks_json,
            "census_taxonomy_breaks": select_applicable_census_taxonomy_breaks(1870, 2024),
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

    @app.post("/api/v1/dynamics/materialize-catalog-analyses")
    def materialize_catalog_analyses_endpoint(
        session: Session = Depends(get_db_session),
        cas_store: ContentAddressedStore = Depends(get_cas),
    ) -> dict[str, Any]:
        report = materialize_catalog_analytical_runs(session, cas_store)
        return {
            "created_keys": list(report.created_keys),
            "reused_keys": list(report.reused_keys),
            "skipped_missing_datasets": list(report.skipped_missing_datasets),
            "count": len(report.runs_by_key),
            "runs_by_key": {
                key: {
                    "id": str(run.id),
                    "ark_id": run.ark_id,
                    "dataset_id": str(run.dataset_id),
                    "method_family": run.method_family,
                    "epistemic_rung": run.epistemic_rung,
                    "spec_sha256": run.spec_sha256,
                    "freshness_status": run.freshness_status,
                }
                for key, run in report.runs_by_key.items()
            },
            "created_forecast_keys": list(report.created_forecast_keys),
            "reused_forecast_keys": list(report.reused_forecast_keys),
            "skipped_forecast_keys": list(report.skipped_forecast_keys),
            "forecast_count": len(report.forecasts_by_key),
            "forecasts_by_key": {
                key: {
                    "id": str(fc.id),
                    "ark_id": fc.ark_id,
                    "dataset_id": str(fc.dataset_id),
                    "eligibility_gate_passed": fc.eligibility_gate_passed,
                    "failed_gate_code": fc.failed_gate_code,
                    "preregistration_sha256": fc.preregistration_sha256,
                    "freshness_status": fc.freshness_status,
                }
                for key, fc in report.forecasts_by_key.items()
            },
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

    @app.get("/api/v1/dynamics/crosswalks")
    def list_spatial_crosswalks_endpoint(
        session: Session = Depends(get_db_session),
    ) -> dict[str, Any]:
        rows = session.scalars(
            select(SpatialCrosswalk).order_by(
                SpatialCrosswalk.slug.asc(),
                SpatialCrosswalk.version.asc(),
            )
        ).all()
        items: list[dict[str, Any]] = []
        for xw in rows:
            weights = session.scalars(
                select(SpatialCrosswalkWeight)
                .where(SpatialCrosswalkWeight.crosswalk_id == xw.id)
                .order_by(
                    SpatialCrosswalkWeight.source_unit_code.asc(),
                    SpatialCrosswalkWeight.target_unit_code.asc(),
                )
            ).all()
            items.append(
                {
                    "id": str(xw.id),
                    "ark_id": xw.ark_id,
                    "slug": xw.slug,
                    "version": xw.version,
                    "title": xw.title,
                    "source_geography_regime": xw.source_geography_regime,
                    "target_geography_regime": xw.target_geography_regime,
                    "valid_edtf": xw.valid_edtf,
                    "weighting_method": xw.weighting_method,
                    "methodology_note": xw.methodology_note,
                    "source_uri": xw.source_uri,
                    "license_uri": xw.license_uri,
                    "canonical_sha256": xw.canonical_sha256,
                    "is_synthetic": xw.is_synthetic,
                    "weight_count": len(weights),
                    "weights": [
                        {
                            "source_unit_code": w.source_unit_code,
                            "source_unit_label": w.source_unit_label,
                            "target_unit_code": w.target_unit_code,
                            "target_unit_label": w.target_unit_label,
                            "allocation_weight": w.allocation_weight,
                            "overlap_area_sq_km": w.overlap_area_sq_km,
                        }
                        for w in weights
                    ],
                }
            )
        return {"count": len(items), "items": items}

    @app.post("/api/v1/dynamics/crosswalks", status_code=201)
    def register_spatial_crosswalk_endpoint(
        req: RegisterSpatialCrosswalkRequest,
        session: Session = Depends(get_db_session),
        container: AppStateContainer = Depends(get_container),
    ) -> dict[str, Any]:
        xw = register_spatial_crosswalk(
            session,
            req.crosswalk,
            allow_synthetic=container.settings.allow_synthetic_records,
        )
        return {
            "id": str(xw.id),
            "ark_id": xw.ark_id,
            "slug": xw.slug,
            "version": xw.version,
            "title": xw.title,
            "source_geography_regime": xw.source_geography_regime,
            "target_geography_regime": xw.target_geography_regime,
            "valid_edtf": xw.valid_edtf,
            "weighting_method": xw.weighting_method,
            "canonical_sha256": xw.canonical_sha256,
            "is_synthetic": xw.is_synthetic,
        }

    @app.post("/api/v1/dynamics/crosswalks/{crosswalk_id}/harmonize", status_code=201)
    def harmonize_spatial_crosswalk_endpoint(
        crosswalk_id: uuid.UUID,
        req: HarmonizeCrosswalkRequest,
        session: Session = Depends(get_db_session),
        cas_store: ContentAddressedStore = Depends(get_cas),
    ) -> dict[str, Any]:
        res = harmonize_dataset_via_crosswalk(
            session,
            cas_store,
            dataset_id=req.dataset_id,
            crosswalk_id=crosswalk_id,
            unit_col=req.unit_col,
            time_col=req.time_col,
            extensive_count_cols=req.extensive_count_cols,
            intensive_rate_cols=req.intensive_rate_cols,
            population_col=req.population_col,
            output_slug=req.output_slug,
            output_version=req.output_version,
        )
        return {
            "dataset_id": str(res.dataset.id),
            "ark_id": res.dataset.ark_id,
            "slug": res.dataset.slug,
            "version": res.dataset.version,
            "parquet_sha256": res.dataset.parquet_sha256,
            "upstream_dataset_id": str(res.upstream_dataset_id),
            "crosswalk_id": str(res.crosswalk_id),
            "crosswalk_ark_id": res.crosswalk_ark_id,
            "source_units_matched": res.source_units_matched,
            "target_row_count": res.target_row_count,
            "upstream_extensive_totals": res.upstream_extensive_totals,
            "harmonized_extensive_totals": res.harmonized_extensive_totals,
            "mass_conservation_deltas": res.mass_conservation_deltas,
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
            attestation=req.attestation,
            settings=container.settings,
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
        container: AppStateContainer = Depends(get_container),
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
            attestation=req.attestation,
            settings=container.settings,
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
            attestation=req.attestation,
            settings=container.settings,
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

    @app.get("/api/v1/community/stewards")
    def list_steward_identities_endpoint(
        include_revoked: bool = Query(default=False),
        session: Session = Depends(get_db_session),
    ) -> dict[str, Any]:
        stmt = select(StewardIdentity).order_by(StewardIdentity.registered_at.asc())
        if not include_revoked:
            stmt = stmt.where(StewardIdentity.revoked_at.is_(None))
        rows = session.scalars(stmt).all()
        return {
            "count": len(rows),
            "items": [
                {
                    "id": str(row.id),
                    "actor_id": row.actor_id,
                    "display_label": row.display_label,
                    "attestation_mode": row.attestation_mode,
                    "orcid_id": row.orcid_id,
                    "orcid_verified_at": row.orcid_verified_at.isoformat()
                    if row.orcid_verified_at
                    else None,
                    "key_fingerprint_sha256": row.key_fingerprint_sha256,
                    "communities": list(row.communities_json or []),
                    "roles": list(row.roles_json or []),
                    "affiliation_institution": row.affiliation_institution,
                    "registered_at": row.registered_at.isoformat(),
                    "revoked_at": row.revoked_at.isoformat() if row.revoked_at else None,
                    "revocation_reason": row.revocation_reason,
                }
                for row in rows
            ],
        }

    @app.post("/api/v1/community/stewards", status_code=201)
    def register_steward_identity_endpoint(
        req: RegisterStewardIdentityRequest,
        session: Session = Depends(get_db_session),
    ) -> dict[str, Any]:
        identity = register_steward_identity(
            session,
            actor_id=req.actor_id,
            display_label=req.display_label,
            ed25519_public_key_hex=req.ed25519_public_key_hex,
            attestation_mode=req.attestation_mode,
            orcid_id=req.orcid_id,
            orcid_verified=req.orcid_verified,
            communities=req.communities,
            roles=req.roles,
            affiliation_institution=req.affiliation_institution,
        )
        return {
            "id": str(identity.id),
            "actor_id": identity.actor_id,
            "display_label": identity.display_label,
            "attestation_mode": identity.attestation_mode,
            "orcid_id": identity.orcid_id,
            "orcid_verified": identity.orcid_verified_at is not None,
            "key_fingerprint_sha256": identity.key_fingerprint_sha256,
            "registered_at": identity.registered_at.isoformat(),
        }

    @app.post("/api/v1/community/stewards/{actor_id}/revoke")
    def revoke_steward_identity_endpoint(
        actor_id: str,
        req: RevokeStewardIdentityRequest,
        session: Session = Depends(get_db_session),
    ) -> dict[str, Any]:
        identity = revoke_steward_identity(
            session,
            actor_id=actor_id,
            reason=req.reason,
            revoked_by=req.revoked_by,
        )
        return {
            "actor_id": identity.actor_id,
            "revoked": identity.revoked_at is not None,
            "revoked_at": identity.revoked_at.isoformat() if identity.revoked_at else None,
            "revocation_reason": identity.revocation_reason,
        }

    @app.get("/api/v1/community/audit-chain")
    def list_governance_audit_chain_endpoint(
        limit: int = Query(default=100, ge=1, le=500),
        offset: int = Query(default=0, ge=0),
        session: Session = Depends(get_db_session),
    ) -> dict[str, Any]:
        events = session.scalars(
            select(GovernanceAuditEvent)
            .order_by(GovernanceAuditEvent.sequence_number.asc())
            .offset(offset)
            .limit(limit)
        ).all()
        return {
            "count": len(events),
            "offset": offset,
            "limit": limit,
            "items": [
                {
                    "id": str(ev.id),
                    "sequence_number": ev.sequence_number,
                    "event_type": ev.event_type,
                    "actor_id": ev.actor_id,
                    "target_ark_id": ev.target_ark_id,
                    "attestation_mode": ev.attestation_mode,
                    "ed25519_signature_hex": ev.ed25519_signature_hex,
                    "signed_nonce": ev.signed_nonce,
                    "payload_sha256": ev.payload_sha256,
                    "event_metadata": ev.event_metadata_json,
                    "prev_event_sha256": ev.prev_event_sha256,
                    "event_sha256": ev.event_sha256,
                    "occurred_at": ev.occurred_at.isoformat(),
                }
                for ev in events
            ],
        }

    @app.get("/api/v1/community/audit-chain/verify")
    def verify_governance_audit_chain_endpoint(
        session: Session = Depends(get_db_session),
    ) -> dict[str, Any]:
        report = verify_governance_audit_chain(session)
        return {
            "is_valid": report.is_valid,
            "checked_event_count": report.checked_event_count,
            "head_event_sha256": report.head_event_sha256,
            "first_broken_sequence": report.first_broken_sequence,
            "violation_detail": report.violation_detail,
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
        planner = build_understanding_planner(settings=container.settings)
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
        plan = planner.compile_plan(session, u_query, cas=cas_store)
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

    @app.get("/api/v1/understand/{plan_id}")
    def get_persisted_understanding_plan(
        plan_id: uuid.UUID,
        response: Response,
        depth: DisclosureDepth = Query(default=DisclosureDepth.CONTEXTUAL),
        session: Session = Depends(get_db_session),
        cas_store: ContentAddressedStore = Depends(get_cas),
        container: AppStateContainer = Depends(get_container),
        caller: CallerStewardshipContext = Depends(get_caller_context),
    ) -> dict[str, Any]:
        syn = session.get(SynthesisArtifact, plan_id)
        if syn is None:
            raise HTTPException(status_code=404, detail="SynthesisArtifact not found")
        plan = UnderstandingPlan.model_validate(syn.plan_payload_json)
        resolved = resolve_understanding_plan(
            session,
            plan,
            cas=cas_store,
            requested_depth=depth,
            caller_communities=caller.communities,
            caller_roles=caller.roles,
            allow_synthetic=container.settings.allow_synthetic_records,
        )
        response.headers["ETag"] = f'"{resolved.response_sha256}"'
        return resolved.model_dump(mode="json")

    # -----------------------------------------------------------------------
    # 9. Primary-Source Witness Drawer, Gazetteer, Vocabulary & Edition Audit
    # -----------------------------------------------------------------------
    def _serialize_span_witness(
        session: Session,
        span: EvidenceSpan,
        src: SourceArtifact,
        *,
        stance: str = "SUPPORTS",
    ) -> dict[str, Any]:
        root_id = resolve_provenance_root_id(session, src.id)
        root_src = session.get(SourceArtifact, root_id) if root_id != src.id else None
        return {
            "span_id": str(span.id),
            "span_ark": span.ark_id,
            "stance": stance,
            "exact_quote": span.exact_quote,
            "prefix_context": span.prefix_context,
            "suffix_context": span.suffix_context,
            "char_start": span.char_start,
            "char_end": span.char_end,
            "iiif_canvas_uri": span.iiif_canvas_uri,
            "iiif_xywh": span.iiif_xywh,
            "is_uncertain_transcription": span.is_uncertain_transcription,
            "contains_harmful_historical_language": span.contains_harmful_historical_language,
            "translation_en": span.translation_en,
            "span_sha256": span.span_sha256,
            "source": {
                "id": str(src.id),
                "ark_id": src.ark_id,
                "uri": src.uri,
                "title": src.title,
                "source_type": src.source_type,
                "holding_institution": src.holding_institution,
                "reported_edtf": src.reported_edtf,
                "copyright_status_uri": src.copyright_status_uri,
                "tk_bc_labels": list(src.tk_bc_labels_json or []),
                "stewardship_communities": list(src.stewardship_communities_json or []),
                "risk_tier": src.risk_tier,
                "content_sha256": src.content_sha256,
                "language_code": src.language_code,
                "ocr_legibility_score": src.ocr_legibility_score,
                "provenance_chain_root_id": str(src.provenance_chain_root_id)
                if src.provenance_chain_root_id
                else None,
                "provenance_root_ark": root_src.ark_id if root_src is not None else src.ark_id,
                "provenance_root_title": root_src.title if root_src is not None else src.title,
                "metadata": src.metadata_json,
            },
        }

    def _trauma_or_stewardship_denial_response(
        *,
        ark_id: str,
        risk_tier: str,
        denial_reason: str | None,
        requires_trauma_gate: bool,
        acknowledged_trauma_gate: bool,
        attribution_notices: tuple[str, ...],
        active_tk_bc_labels: tuple[str, ...],
    ) -> JSONResponse:
        is_trauma_block = requires_trauma_gate and not acknowledged_trauma_gate
        code = "TRAUMA_CONTENT_GATE_REQUIRED" if is_trauma_block else "STEWARDSHIP_ACCESS_DENIED"
        return JSONResponse(
            status_code=403,
            content={
                "error": {
                    "code": code,
                    "message": denial_reason or "Access restricted by stewardship policy.",
                    "ark_id": ark_id,
                    "risk_tier": risk_tier,
                    "requires_trauma_content_gate": requires_trauma_gate,
                    "attribution_notices": list(attribution_notices),
                    "active_tk_bc_labels": list(active_tk_bc_labels),
                }
            },
        )

    @app.get("/api/v1/spans/{span_id}")
    def get_evidence_span_detail(
        span_id: uuid.UUID,
        session: Session = Depends(get_db_session),
        caller: CallerStewardshipContext = Depends(get_caller_context),
    ) -> Any:
        span = session.get(EvidenceSpan, span_id)
        if span is None:
            raise HTTPException(status_code=404, detail="EvidenceSpan not found")
        src = session.get(SourceArtifact, span.source_id)
        if src is None or src.tombstoned_at is not None:
            return generate_citation_bundle(session, ark_id=span.ark_id)

        dec = evaluate_two_lattice_stewardship(
            session,
            stewardship_communities=list(src.stewardship_communities_json or []),
            tk_bc_labels=list(src.tk_bc_labels_json or []),
            risk_tier=src.risk_tier,
            source_type=src.source_type,
            caller_communities=set(caller.communities),
            caller_roles=set(caller.roles),
            caller_acknowledged_trauma_gate=caller.acknowledged_trauma_gate,
        )
        if not dec.allowed_for_caller:
            return _trauma_or_stewardship_denial_response(
                ark_id=span.ark_id,
                risk_tier=src.risk_tier,
                denial_reason=dec.denial_reason,
                requires_trauma_gate=dec.requires_trauma_content_gate,
                acknowledged_trauma_gate=caller.acknowledged_trauma_gate,
                attribution_notices=dec.combined_attribution_notices,
                active_tk_bc_labels=dec.active_tk_bc_labels,
            )

        linked_revs = session.scalars(
            select(AssertionRevision)
            .join(
                AssertionEvidenceLink,
                AssertionEvidenceLink.assertion_revision_id == AssertionRevision.id,
            )
            .where(AssertionEvidenceLink.evidence_span_id == span.id)
        ).all()
        linked_assertions: list[dict[str, Any]] = []
        for r in linked_revs:
            a = session.get(Assertion, r.assertion_id)
            if (
                a is not None
                and a.tombstoned_at is None
                and a.publication_state == PublicationState.PUBLISHED.value
            ):
                linked_assertions.append(
                    {
                        "assertion_id": str(a.id),
                        "ark_id": a.ark_id,
                        "revision_ark_id": r.ark_id,
                        "predicate": a.predicate,
                        "summary_statement": r.summary_statement,
                        "valid_edtf": r.valid_edtf,
                        "epistemic_state": r.epistemic_vector_json,
                    }
                )

        return {
            "kind": "EVIDENCE_SPAN",
            "ark_id": span.ark_id,
            "witness": _serialize_span_witness(session, span, src),
            "linked_assertions": linked_assertions,
            "stewardship": {
                "effective_access_level": dec.effective_access_level,
                "requires_trauma_content_gate": dec.requires_trauma_content_gate,
                "public_accountability_floor_applied": dec.public_accountability_floor_applied,
                "attribution_notices": list(dec.combined_attribution_notices),
                "active_tk_bc_labels": list(dec.active_tk_bc_labels),
            },
            "citation_bundle": generate_citation_bundle(session, ark_id=src.ark_id),
        }

    @app.get("/api/v1/evidence/by-ark")
    def get_evidence_dossier_by_ark(
        ark: str = Query(..., min_length=8),
        session: Session = Depends(get_db_session),
        caller: CallerStewardshipContext = Depends(get_caller_context),
    ) -> Any:
        """Resolve any ARK (assertion, revision, span, source, entity, dataset, run, forecast)
        into a unified primary-source Evidence Drawer dossier + 5D epistemic badge + citations.
        """
        # 1. EvidenceSpan ARK
        span = session.scalar(select(EvidenceSpan).where(EvidenceSpan.ark_id == ark))
        if span is not None:
            return get_evidence_span_detail(span.id, session=session, caller=caller)

        # 2. Assertion or AssertionRevision ARK
        rev = session.scalar(select(AssertionRevision).where(AssertionRevision.ark_id == ark))
        asrt = (
            session.get(Assertion, rev.assertion_id)
            if rev is not None
            else session.scalar(select(Assertion).where(Assertion.ark_id == ark))
        )
        if asrt is not None:
            if asrt.tombstoned_at is not None:
                return {
                    "kind": "TOMBSTONED_ASSERTION",
                    "ark_id": ark,
                    "citation_bundle": generate_citation_bundle(session, ark_id=asrt.ark_id),
                }
            target_rev = (
                rev
                if rev is not None
                else (
                    session.get(AssertionRevision, asrt.current_revision_id)
                    if asrt.current_revision_id is not None
                    else None
                )
            )
            if target_rev is None:
                raise HTTPException(status_code=404, detail="AssertionRevision not found")

            links = session.scalars(
                select(AssertionEvidenceLink).where(
                    AssertionEvidenceLink.assertion_revision_id == target_rev.id
                )
            ).all()
            tk_labels: list[str] = []
            communities: list[str] = list(asrt.stewardship_communities_json or [])
            risk_tiers: list[str] = [asrt.risk_tier]
            source_types: set[str] = set()
            witnesses: list[dict[str, Any]] = []
            span_ids: list[uuid.UUID] = []

            for lnk in links:
                sp = session.get(EvidenceSpan, lnk.evidence_span_id)
                if sp is None:
                    continue
                src = session.get(SourceArtifact, sp.source_id)
                if src is None or src.tombstoned_at is not None:
                    continue
                span_ids.append(sp.id)
                risk_tiers.append(src.risk_tier)
                source_types.add(src.source_type)
                for lbl in src.tk_bc_labels_json or []:
                    if lbl not in tk_labels:
                        tk_labels.append(lbl)
                for comm in src.stewardship_communities_json or []:
                    if comm not in communities:
                        communities.append(comm)
                witnesses.append(_serialize_span_witness(session, sp, src, stance=lnk.stance))

            rank_map = {
                RiskTier.R0_PUBLIC_ARCHIVAL.value: 0,
                RiskTier.R1_HISTORICAL_INTERPRETATION.value: 1,
                RiskTier.R2_SENSITIVE_TRAUMA_OR_CULTURAL.value: 2,
                RiskTier.R3_LIVING_PERSON_OR_ACTIVE_LEGAL.value: 3,
            }
            eff_risk = max(risk_tiers, key=lambda r: rank_map.get(r, 0))
            eff_src_type = next(iter(source_types)) if len(source_types) == 1 else None
            dec = evaluate_two_lattice_stewardship(
                session,
                stewardship_communities=communities,
                tk_bc_labels=tk_labels,
                risk_tier=eff_risk,
                source_type=eff_src_type,
                caller_communities=set(caller.communities),
                caller_roles=set(caller.roles),
                caller_acknowledged_trauma_gate=caller.acknowledged_trauma_gate,
            )
            if not dec.allowed_for_caller:
                return _trauma_or_stewardship_denial_response(
                    ark_id=ark,
                    risk_tier=eff_risk,
                    denial_reason=dec.denial_reason,
                    requires_trauma_gate=dec.requires_trauma_content_gate,
                    acknowledged_trauma_gate=caller.acknowledged_trauma_gate,
                    attribution_notices=dec.combined_attribution_notices,
                    active_tk_bc_labels=dec.active_tk_bc_labels,
                )

            subj = session.get(Entity, asrt.subject_entity_id)
            obj = session.get(Entity, asrt.object_entity_id) if asrt.object_entity_id else None
            place = session.get(Place, asrt.place_id) if asrt.place_id else None
            indep_chains = count_independent_provenance_chains(session, span_ids) if span_ids else 0

            return {
                "kind": "ASSERTION",
                "ark_id": ark,
                "assertion": {
                    **_serialize_assertion_detail(
                        session,
                        asrt,
                        target_rev,
                        stewardship_notices=dec.combined_attribution_notices,
                    ),
                    "subject_label": subj.canonical_label if subj else None,
                    "object_label": obj.canonical_label if obj else None,
                    "place_name": place.canonical_name if place else None,
                    "independent_provenance_chain_count": indep_chains,
                    "epistemic_effective_edtf": target_rev.epistemic_effective_edtf,
                },
                "witnesses": witnesses,
                "stewardship": {
                    "effective_access_level": dec.effective_access_level,
                    "requires_trauma_content_gate": dec.requires_trauma_content_gate,
                    "public_accountability_floor_applied": dec.public_accountability_floor_applied,
                    "attribution_notices": list(dec.combined_attribution_notices),
                    "active_tk_bc_labels": list(dec.active_tk_bc_labels),
                },
                "citation_bundle": generate_citation_bundle(session, ark_id=target_rev.ark_id),
            }

        # 3. SourceArtifact ARK
        src_obj = session.scalar(select(SourceArtifact).where(SourceArtifact.ark_id == ark))
        if src_obj is not None:
            if src_obj.tombstoned_at is not None:
                return {
                    "kind": "TOMBSTONED_SOURCE",
                    "ark_id": ark,
                    "citation_bundle": generate_citation_bundle(session, ark_id=src_obj.ark_id),
                }
            dec = evaluate_two_lattice_stewardship(
                session,
                stewardship_communities=list(src_obj.stewardship_communities_json or []),
                tk_bc_labels=list(src_obj.tk_bc_labels_json or []),
                risk_tier=src_obj.risk_tier,
                source_type=src_obj.source_type,
                caller_communities=set(caller.communities),
                caller_roles=set(caller.roles),
                caller_acknowledged_trauma_gate=caller.acknowledged_trauma_gate,
            )
            if not dec.allowed_for_caller:
                return _trauma_or_stewardship_denial_response(
                    ark_id=ark,
                    risk_tier=src_obj.risk_tier,
                    denial_reason=dec.denial_reason,
                    requires_trauma_gate=dec.requires_trauma_content_gate,
                    acknowledged_trauma_gate=caller.acknowledged_trauma_gate,
                    attribution_notices=dec.combined_attribution_notices,
                    active_tk_bc_labels=dec.active_tk_bc_labels,
                )
            src_spans = session.scalars(
                select(EvidenceSpan).where(EvidenceSpan.source_id == src_obj.id)
            ).all()
            return {
                "kind": "SOURCE",
                "ark_id": ark,
                "witnesses": [_serialize_span_witness(session, sp, src_obj) for sp in src_spans],
                "source": {
                    "id": str(src_obj.id),
                    "ark_id": src_obj.ark_id,
                    "uri": src_obj.uri,
                    "title": src_obj.title,
                    "source_type": src_obj.source_type,
                    "holding_institution": src_obj.holding_institution,
                    "reported_edtf": src_obj.reported_edtf,
                    "copyright_status_uri": src_obj.copyright_status_uri,
                    "tk_bc_labels": list(src_obj.tk_bc_labels_json or []),
                    "content_sha256": src_obj.content_sha256,
                    "raw_text": src_obj.raw_text,
                    "ocr_legibility_score": src_obj.ocr_legibility_score,
                },
                "stewardship": {
                    "effective_access_level": dec.effective_access_level,
                    "requires_trauma_content_gate": dec.requires_trauma_content_gate,
                    "public_accountability_floor_applied": dec.public_accountability_floor_applied,
                    "attribution_notices": list(dec.combined_attribution_notices),
                    "active_tk_bc_labels": list(dec.active_tk_bc_labels),
                },
                "citation_bundle": generate_citation_bundle(session, ark_id=src_obj.ark_id),
            }

        # 4. Fallback to any other citable ARK (Dataset, Run, Forecast, Snapshot, Entity)
        bundle = generate_citation_bundle(session, ark_id=ark)
        return {
            "kind": "CITABLE_ARTIFACT",
            "ark_id": ark,
            "witnesses": [],
            "citation_bundle": bundle,
        }

    @app.get("/api/v1/places")
    def list_places(
        limit: int = Query(default=100, ge=1, le=500),
        session: Session = Depends(get_db_session),
    ) -> dict[str, Any]:
        places = session.scalars(
            select(Place).order_by(Place.canonical_name.asc()).limit(limit)
        ).all()
        place_by_id = {p.id: p for p in places}
        items: list[dict[str, Any]] = []
        for pl in places:
            locs = session.scalars(
                select(PlaceLocation).where(PlaceLocation.place_id == pl.id)
            ).all()
            rels = session.scalars(
                select(PlaceRelation).where(
                    (PlaceRelation.child_place_id == pl.id)
                    | (PlaceRelation.parent_place_id == pl.id)
                )
            ).all()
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

    @app.get("/api/v1/vocabulary")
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

    @app.get("/api/v1/connections")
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

    @app.get("/api/v1/dynamics/runs")
    def list_analysis_runs(
        dataset_id: uuid.UUID | None = None,
        method_family: str | None = None,
        limit: int = Query(default=50, ge=1, le=200),
        session: Session = Depends(get_db_session),
    ) -> dict[str, Any]:
        stmt = select(AnalyticalRun).order_by(AnalyticalRun.created_at.desc())
        if dataset_id is not None:
            stmt = stmt.where(AnalyticalRun.dataset_id == dataset_id)
        if method_family is not None:
            stmt = stmt.where(AnalyticalRun.method_family == method_family.upper())
        runs = session.scalars(stmt.limit(limit)).all()
        return {
            "count": len(runs),
            "items": [
                {
                    "id": str(r.id),
                    "ark_id": r.ark_id,
                    "dataset_id": str(r.dataset_id),
                    "research_question": r.research_question,
                    "method_family": r.method_family,
                    "epistemic_rung": r.epistemic_rung,
                    "spec_sha256": r.spec_sha256,
                    "canonical_sha256": r.canonical_sha256,
                    "freshness_status": r.freshness_status,
                    "stale_reason": r.stale_reason_json,
                    "estimates": r.estimates_json,
                    "uncertainty": r.uncertainty_json,
                    "sensitivity": r.sensitivity_json,
                    "diagnostics": r.diagnostics_json,
                    "limitations": r.limitations_json,
                    "created_at": r.created_at.isoformat(),
                }
                for r in runs
            ],
        }

    @app.get("/api/v1/dynamics/forecasts")
    def list_forecasts(
        dataset_id: uuid.UUID | None = None,
        limit: int = Query(default=50, ge=1, le=200),
        session: Session = Depends(get_db_session),
    ) -> dict[str, Any]:
        stmt = select(ForecastRegistration).order_by(ForecastRegistration.preregistered_at.desc())
        if dataset_id is not None:
            stmt = stmt.where(ForecastRegistration.dataset_id == dataset_id)
        rows = session.scalars(stmt.limit(limit)).all()
        return {
            "count": len(rows),
            "items": [
                {
                    "id": str(fc.id),
                    "ark_id": fc.ark_id,
                    "dataset_id": str(fc.dataset_id),
                    "target_quantity": fc.target_quantity,
                    "geographic_scope": fc.geographic_scope,
                    "training_period": fc.training_period,
                    "horizon_periods": fc.horizon_periods,
                    "eligibility_gate_passed": fc.eligibility_gate_passed,
                    "failed_gate_code": fc.failed_gate_code,
                    "abstention_rationale": fc.abstention_rationale,
                    "preregistration_sha256": fc.preregistration_sha256,
                    "backtest_metrics": fc.backtest_metrics_json,
                    "forecast_intervals": fc.forecast_intervals_json,
                    "manski_bounds_fallback": fc.manski_bounds_fallback_json,
                    "invalidation_conditions": fc.invalidation_conditions_json,
                    "limitations": fc.limitations_json,
                    "freshness_status": fc.freshness_status,
                }
                for fc in rows
            ],
        }

    @app.get("/api/v1/community/contributions")
    def list_contributions(
        status: str | None = None,
        limit: int = Query(default=50, ge=1, le=200),
        session: Session = Depends(get_db_session),
    ) -> dict[str, Any]:
        stmt = select(ContributionRecord).order_by(ContributionRecord.submitted_at.desc())
        if status:
            stmt = stmt.where(ContributionRecord.status == status)
        rows = session.scalars(stmt.limit(limit)).all()
        items: list[dict[str, Any]] = []
        for rec in rows:
            revs = session.scalars(
                select(ContributionReview)
                .where(ContributionReview.contribution_id == rec.id)
                .order_by(ContributionReview.reviewed_at.asc())
            ).all()
            items.append(
                {
                    "id": str(rec.id),
                    "ark_id": rec.ark_id,
                    "contribution_type": rec.contribution_type,
                    "research_task_id": str(rec.research_task_id) if rec.research_task_id else None,
                    "contributor_id": rec.contributor_id,
                    "contributor_affiliation": rec.contributor_affiliation,
                    "risk_tier": rec.risk_tier,
                    "status": rec.status,
                    "incorporated_object_ark": rec.incorporated_object_ark,
                    "submitted_at": rec.submitted_at.isoformat(),
                    "reviews": [
                        {
                            "id": str(rv.id),
                            "reviewer_id": rv.reviewer_id,
                            "decision": rv.decision,
                            "evidentiary_rationale": rv.evidentiary_rationale,
                            "reviewer_expertise_tags": rv.reviewer_expertise_tags_json,
                            "preserve_as_plural_disagreement": rv.preserve_as_plural_disagreement,
                            "reviewed_at": rv.reviewed_at.isoformat(),
                        }
                        for rv in revs
                    ],
                }
            )
        return {"items": items, "count": len(items)}

    @app.get("/api/v1/community/r3-cases")
    def list_r3_cases(
        session: Session = Depends(get_db_session),
    ) -> dict[str, Any]:
        rows = session.scalars(
            select(R3ContemporaryCaseEnvelope).order_by(
                R3ContemporaryCaseEnvelope.disposition_last_verified_at.desc()
            )
        ).all()
        items: list[dict[str, Any]] = []
        for env in rows:
            ent = session.get(Entity, env.event_entity_id)
            items.append(
                {
                    "id": str(env.id),
                    "event_entity_id": str(env.event_entity_id),
                    "event_ark_id": ent.ark_id if ent else None,
                    "event_label": ent.canonical_label if ent else "Contemporary Case",
                    "documented_event_summary": env.documented_event_summary,
                    "official_charges": env.official_charges_json,
                    "alleged_motives": env.alleged_motives_json,
                    "adjudicated_findings": env.adjudicated_findings_json,
                    "bias_motive_established_in_law": env.bias_motive_established_in_law,
                    "private_living_persons_redacted": env.private_living_persons_redacted,
                    "disposition_last_verified_at": env.disposition_last_verified_at.isoformat(),
                }
            )
        return {"items": items, "count": len(items)}

    @app.get("/api/v1/community/stewardship-policies")
    def list_stewardship_policies(
        session: Session = Depends(get_db_session),
    ) -> dict[str, Any]:
        rows = session.scalars(
            select(CommunityStewardshipPolicy).order_by(
                CommunityStewardshipPolicy.community_slug.asc()
            )
        ).all()
        return {
            "count": len(rows),
            "items": [
                {
                    "id": str(p.id),
                    "community_slug": p.community_slug,
                    "community_name": p.community_name,
                    "access_level": p.access_level,
                    "require_trauma_content_gate": p.require_trauma_content_gate,
                    "forbid_generative_training": p.forbid_generative_training,
                    "required_attribution_notice": p.required_attribution_notice,
                    "preferred_terminology_scheme": p.preferred_terminology_scheme,
                }
                for p in rows
            ],
        }

    @app.get("/api/v1/snapshots")
    def list_snapshots(
        session: Session = Depends(get_db_session),
    ) -> dict[str, Any]:
        snaps = session.scalars(
            select(PublicationSnapshot).order_by(PublicationSnapshot.published_at.desc())
        ).all()
        return {
            "count": len(snaps),
            "items": [
                {
                    "id": str(s.id),
                    "ark_id": s.ark_id,
                    "edition_tag": s.edition_tag,
                    "title": s.title,
                    "merkle_root_sha256": s.merkle_root_sha256,
                    "leaf_count": len(s.leaf_commitments_json),
                    "responsible_contributors": s.responsible_contributors_json,
                    "license_uri": s.license_uri,
                    "published_at": s.published_at.isoformat(),
                }
                for s in snaps
            ],
        }

    @app.get("/api/v1/snapshots/{snapshot_id}/verify")
    def verify_snapshot_merkle_endpoint(
        snapshot_id: uuid.UUID,
        session: Session = Depends(get_db_session),
    ) -> dict[str, Any]:
        snap = session.get(PublicationSnapshot, snapshot_id)
        if snap is None:
            raise HTTPException(status_code=404, detail="PublicationSnapshot not found")
        commitments = [
            str(item.get("salted_commitment_hex") or item["commitment_hex"])
            for item in snap.leaf_commitments_json
        ]
        recomputed_root, _ = compute_merkle_root_and_proofs(commitments)
        return {
            "id": str(snap.id),
            "ark_id": snap.ark_id,
            "edition_tag": snap.edition_tag,
            "stored_merkle_root_sha256": snap.merkle_root_sha256,
            "recomputed_merkle_root_sha256": recomputed_root,
            "verified": recomputed_root == snap.merkle_root_sha256,
            "leaf_count": len(commitments),
        }

    # -----------------------------------------------------------------------
    # 10. Multi-Factor Case Taxonomy, Faceting & Corpus Stratification / MSE
    # -----------------------------------------------------------------------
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

    @app.get("/api/v1/cases/profiles")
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

    @app.get("/api/v1/cases/profiles/{entity_id}")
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

    @app.post("/api/v1/cases/profiles", status_code=201)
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

    @app.get("/api/v1/cases/stratification")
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

    @app.get("/api/v1/edition/summary")
    def get_edition_summary(
        session: Session = Depends(get_db_session),
        container: AppStateContainer = Depends(get_container),
    ) -> dict[str, Any]:
        pub_assertions = int(
            session.scalar(
                select(func.count(Assertion.id)).where(
                    Assertion.publication_state == PublicationState.PUBLISHED.value,
                    Assertion.tombstoned_at.is_(None),
                )
            )
            or 0
        )
        sources_count = int(
            session.scalar(
                select(func.count(SourceArtifact.id)).where(SourceArtifact.tombstoned_at.is_(None))
            )
            or 0
        )
        spans_count = int(session.scalar(select(func.count(EvidenceSpan.id))) or 0)
        entities_count = int(
            session.scalar(select(func.count(Entity.id)).where(Entity.tombstoned_at.is_(None)))
            or 0
        )
        places_count = int(session.scalar(select(func.count(Place.id))) or 0)
        case_profiles_count = int(
            session.scalar(
                select(func.count(CaseClassificationProfile.id))
                .join(Entity, Entity.id == CaseClassificationProfile.event_entity_id)
                .where(Entity.tombstoned_at.is_(None))
            )
            or 0
        )
        r3_envelopes_count = int(
            session.scalar(select(func.count(R3ContemporaryCaseEnvelope.id))) or 0
        )
        datasets_count = int(session.scalar(select(func.count(StatisticalDataset.id))) or 0)
        runs_count = int(session.scalar(select(func.count(AnalyticalRun.id))) or 0)
        forecasts_count = int(session.scalar(select(func.count(ForecastRegistration.id))) or 0)
        hypotheses_count = int(
            session.scalar(select(func.count(ConnectionHypothesisRecord.id))) or 0
        )
        open_tasks_count = int(
            session.scalar(
                select(func.count(ResearchTask.id)).where(ResearchTask.status == "OPEN")
            )
            or 0
        )
        crosswalks_count = int(session.scalar(select(func.count(SpatialCrosswalk.id))) or 0)
        stewards_count = int(
            session.scalar(
                select(func.count(StewardIdentity.id)).where(StewardIdentity.revoked_at.is_(None))
            )
            or 0
        )
        audit_events_count = int(
            session.scalar(select(func.count(GovernanceAuditEvent.id))) or 0
        )
        return {
            "edition_tag": container.settings.edition_tag,
            "llm_provider": container.settings.llm_provider,
            "database_dialect": container.engine.dialect.name,
            "counts": {
                "sources": sources_count,
                "evidence_spans": spans_count,
                "entities": entities_count,
                "places": places_count,
                "published_assertions": pub_assertions,
                "case_profiles": case_profiles_count,
                "r3_case_envelopes": r3_envelopes_count,
                "statistical_datasets": datasets_count,
                "spatial_crosswalks": crosswalks_count,
                "analytical_runs": runs_count,
                "forecast_registrations": forecasts_count,
                "connection_hypotheses": hypotheses_count,
                "open_research_tasks": open_tasks_count,
                "steward_identities": stewards_count,
                "governance_audit_events": audit_events_count,
            },
        }

    return app
