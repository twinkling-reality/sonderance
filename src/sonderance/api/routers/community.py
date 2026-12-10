"""FastAPI domain router: community."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from sonderance.api.deps import (
    AppStateContainer,
    get_container,
    get_db_session,
)
from sonderance.api.routers._shared import check_immutable_etag, make_strong_etag
from sonderance.api.schemas import (
    AdjudicateContributionRequest,
    CreateSnapshotRequest,
    CreateStewardshipPolicyRequest,
    RegisterStewardIdentityRequest,
    RevokeStewardIdentityRequest,
    SubmitContributionRequest,
    SubmitReviewRequest,
    UpsertR3CaseRequest,
)
from sonderance.community import (
    adjudicate_and_incorporate_contribution,
    register_steward_identity,
    revoke_steward_identity,
    submit_contribution,
    submit_contribution_review,
    upsert_r3_contemporary_case,
    verify_governance_audit_chain,
)
from sonderance.discovery import (
    scan_knowledge_gaps_and_prioritize_tasks,
)
from sonderance.kernel.citations import (
    compute_merkle_root_and_proofs,
    create_publication_snapshot,
)
from sonderance.kernel.models import (
    CommunityStewardshipPolicy,
    ContributionRecord,
    ContributionReview,
    Entity,
    GovernanceAuditEvent,
    PublicationSnapshot,
    R3ContemporaryCaseEnvelope,
    ResearchTask,
    StewardIdentity,
)

router = APIRouter()


@router.post("/api/v1/community/contributions", status_code=201)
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


@router.post("/api/v1/community/contributions/{contribution_id}/reviews", status_code=201)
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


@router.post("/api/v1/community/contributions/{contribution_id}/adjudicate")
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


@router.get("/api/v1/community/contributions")
def list_contributions(
    status: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    stmt = select(ContributionRecord).order_by(ContributionRecord.submitted_at.desc())
    if status:
        stmt = stmt.where(ContributionRecord.status == status)
    rows = session.scalars(stmt.limit(limit)).all()
    contrib_ids = [rec.id for rec in rows]
    reviews_by_contrib: dict[uuid.UUID, list[ContributionReview]] = {}
    if contrib_ids:
        all_revs = session.scalars(
            select(ContributionReview)
            .where(ContributionReview.contribution_id.in_(contrib_ids))
            .order_by(ContributionReview.reviewed_at.asc())
        ).all()
        for rv in all_revs:
            reviews_by_contrib.setdefault(rv.contribution_id, []).append(rv)
    items: list[dict[str, Any]] = []
    for rec in rows:
        revs = reviews_by_contrib.get(rec.id, [])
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


@router.post("/api/v1/community/stewardship-policies", status_code=201)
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


@router.get("/api/v1/community/stewardship-policies")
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


@router.post("/api/v1/community/r3-cases", status_code=201)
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


@router.get("/api/v1/community/r3-cases")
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


@router.get("/api/v1/community/stewards")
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


@router.post("/api/v1/community/stewards", status_code=201)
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


@router.post("/api/v1/community/stewards/{actor_id}/revoke")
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


@router.get("/api/v1/community/audit-chain")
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


@router.get("/api/v1/community/audit-chain/verify")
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


@router.post("/api/v1/snapshots", status_code=201)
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


@router.get("/api/v1/snapshots")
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


@router.get("/api/v1/snapshots/{snapshot_id}/verify", response_model=dict[str, Any])
def verify_snapshot_merkle_endpoint(
    snapshot_id: uuid.UUID,
    request: Request,
    response: Response,
    session: Session = Depends(get_db_session),
) -> Any:
    snap = session.get(PublicationSnapshot, snapshot_id)
    if snap is None:
        raise HTTPException(status_code=404, detail="PublicationSnapshot not found")
    commitments = [
        str(item.get("salted_commitment_hex") or item["commitment_hex"])
        for item in snap.leaf_commitments_json
    ]
    recomputed_root, _ = compute_merkle_root_and_proofs(commitments)
    verified = recomputed_root == snap.merkle_root_sha256
    if verified:
        etag = make_strong_etag(snap.merkle_root_sha256, suffix=":verified")
        not_modified = check_immutable_etag(request, response, etag=etag)
        if not_modified is not None:
            return not_modified
    else:
        response.headers["Cache-Control"] = "no-store"
    return {
        "id": str(snap.id),
        "ark_id": snap.ark_id,
        "edition_tag": snap.edition_tag,
        "stored_merkle_root_sha256": snap.merkle_root_sha256,
        "recomputed_merkle_root_sha256": recomputed_root,
        "verified": verified,
        "leaf_count": len(commitments),
    }


@router.post("/api/v1/research-tasks/prioritize")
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


@router.get("/api/v1/research-tasks")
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

