"""FastAPI domain router: sources ingestion."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from sonderance.api.deps import (
    AppStateContainer,
    CallerStewardshipContext,
    get_caller_context,
    get_cas,
    get_container,
    get_db_session,
    get_request_principal,
)
from sonderance.api.schemas import (
    CreateSourceRequest,
    EnqueueJobRequest,
    ExecuteBatchManifestRequest,
    ExtractCandidatesRequest,
    TombstoneRequest,
)
from sonderance.api.security import AccessRole, AuthenticatedPrincipal
from sonderance.discovery import (
    sync_fts5_knowledge_index,
)
from sonderance.ingestion import (
    BatchCollectionManifest,
    BatchIngestionReport,
    BatchManifestValidationError,
    execute_batch_manifest,
    ingest_extracted_candidates,
    ingest_quarantined_multimodal_candidates,
    list_bundled_manifests,
    load_bundled_manifest,
    load_foundational_public_domain_corpus,
    load_manifest_file,
    persist_source_artifact,
)
from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.citations import (
    execute_source_tombstone,
)
from sonderance.kernel.jobs import (
    enqueue_job,
    request_job_cancellation,
)
from sonderance.kernel.models import (
    DurableJob,
    Entity,
    EvidenceSpan,
    SourceArtifact,
)
from sonderance.kernel.stewardship import (
    evaluate_two_lattice_stewardship,
)

router = APIRouter()


@router.post("/api/v1/sources", status_code=201)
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


@router.post("/api/v1/sources/seed-curated")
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


@router.get("/api/v1/sources")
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


@router.get("/api/v1/sources/{source_id}")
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


@router.post("/api/v1/sources/{source_id}/extract")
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


@router.post("/api/v1/sources/{source_id}/extract-multimodal")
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


@router.post("/api/v1/sources/{source_id}/tombstone")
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


@router.get("/api/v1/ingestion/manifests")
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


@router.post("/api/v1/ingestion/manifests/execute")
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


@router.post("/api/v1/ingestion/seed-full-catalog")
def seed_full_catalog_endpoint(
    include_curated: bool = Query(default=True),
    mint_snapshot: bool = Query(default=True),
    session: Session = Depends(get_db_session),
    cas_store: ContentAddressedStore = Depends(get_cas),
    container: AppStateContainer = Depends(get_container),
) -> dict[str, Any]:
    """Idempotently execute curated corpus + all 11 offline manifests + catalog analyses/hypotheses + Merkle snapshot."""
    from sonderance.ingestion.full_catalog import seed_full_catalog

    report = seed_full_catalog(
        session,
        cas_store,
        settings=container.settings,
        include_curated=include_curated,
        mint_snapshot=mint_snapshot,
    )
    return report.to_dict()


_ADMIN_ONLY_JOB_TYPES = frozenset(
    {
        "seed_curated_corpus",
        "seed_full_catalog",
        "ingest_batch_manifest",
        "materialize_catalog_intelligence",
        "run_verified_backup",
        "export_archival_edition",
    }
)


@router.post("/api/v1/jobs", status_code=202, response_model=dict[str, Any])
def enqueue_job_endpoint(
    req: EnqueueJobRequest,
    session: Session = Depends(get_db_session),
    container: AppStateContainer = Depends(get_container),
    principal: AuthenticatedPrincipal = Depends(get_request_principal),
) -> Any:
    if (
        container.settings.effective_auth_mode == "enforced"
        and req.job_type in _ADMIN_ONLY_JOB_TYPES
        and principal.role != AccessRole.ADMIN
    ):
        return JSONResponse(
            status_code=403,
            content={
                "error": {
                    "code": "INSUFFICIENT_ROLE",
                    "message": (
                        f"Job type {req.job_type!r} requires ADMIN role; "
                        f"authenticated principal {principal.actor_id!r} holds {principal.role.value}."
                    ),
                }
            },
        )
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


@router.get("/api/v1/jobs")
def list_jobs_endpoint(
    status: str | None = None,
    limit: int = Query(default=25, ge=1, le=200),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    stmt = select(DurableJob).order_by(DurableJob.created_at.desc())
    if status:
        stmt = stmt.where(DurableJob.status == status)
    jobs = session.scalars(stmt.limit(limit)).all()
    return {
        "count": len(jobs),
        "items": [
            {
                "id": str(j.id),
                "job_type": j.job_type,
                "status": j.status,
                "progress_pct": j.progress_pct,
                "progress_message": j.progress_message,
                "cancel_requested": j.cancel_requested,
                "attempts": j.attempts,
                "error_message": j.error_message,
                "created_at": j.created_at.isoformat(),
                "updated_at": j.updated_at.isoformat(),
            }
            for j in jobs
        ],
    }


@router.get("/api/v1/jobs/{job_id}")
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


@router.post("/api/v1/jobs/{job_id}/cancel")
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

