"""FastAPI domain router: understanding."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from sonderance.api.deps import (
    AppStateContainer,
    CallerStewardshipContext,
    get_caller_context,
    get_cas,
    get_container,
    get_db_session,
)
from sonderance.api.routers._shared import _serialize_assertion_detail
from sonderance.api.schemas import (
    UnderstandApiRequest,
)
from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.citations import (
    generate_citation_bundle,
)
from sonderance.kernel.epistemic import PublicationState, RiskTier
from sonderance.kernel.lineage import (
    count_independent_provenance_chains,
    resolve_provenance_root_id,
)
from sonderance.kernel.models import (
    Assertion,
    AssertionEvidenceLink,
    AssertionRevision,
    Entity,
    EvidenceSpan,
    Place,
    SourceArtifact,
    SynthesisArtifact,
)
from sonderance.kernel.stewardship import (
    evaluate_two_lattice_stewardship,
)
from sonderance.understanding import (
    DisclosureDepth,
    UnderstandingPlan,
    UnderstandingQuery,
    build_understanding_planner,
    resolve_understanding_plan,
)

router = APIRouter()


@router.post("/api/v1/understand")
def compile_and_resolve_understanding(
    req: UnderstandApiRequest,
    response: Response,
    session: Session = Depends(get_db_session),
    cas_store: ContentAddressedStore = Depends(get_cas),
    container: AppStateContainer = Depends(get_container),
    caller: CallerStewardshipContext = Depends(get_caller_context),
) -> dict[str, Any]:
    planner = build_understanding_planner(
        settings=container.settings,
        metrics=container.metrics,
    )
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
    persist_synthesis = container.settings.effective_auth_mode != "read_only"
    plan = planner.compile_plan(
        session,
        u_query,
        cas=cas_store,
        persist_synthesis=persist_synthesis,
    )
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
    response.headers["Cache-Control"] = "no-store"
    return resolved.model_dump(mode="json")


@router.get("/api/v1/understand/{plan_id}")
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
    response.headers["Cache-Control"] = "no-store"
    return resolved.model_dump(mode="json")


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


@router.get("/api/v1/spans/{span_id}")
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


@router.get("/api/v1/evidence/by-ark")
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

