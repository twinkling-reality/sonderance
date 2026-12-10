"""Shared API serializers and immutable HTTP cache helpers across domain routers."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any
from uuid import UUID

from fastapi import Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from sonderance.kernel.models import (
    Assertion,
    AssertionEvidenceLink,
    AssertionRevision,
    EvidenceSpan,
)


def _serialize_assertion_detail(
    session: Session,
    asrt: Assertion,
    rev: AssertionRevision,
    *,
    stewardship_notices: tuple[str, ...] = (),
    preloaded_links: Sequence[AssertionEvidenceLink] | None = None,
    preloaded_spans: dict[UUID, EvidenceSpan] | None = None,
) -> dict[str, Any]:
    links = (
        preloaded_links
        if preloaded_links is not None
        else session.scalars(
            select(AssertionEvidenceLink).where(
                AssertionEvidenceLink.assertion_revision_id == rev.id
            )
        ).all()
    )
    evidence_items: list[dict[str, Any]] = []
    for lnk in links:
        sp = (
            preloaded_spans.get(lnk.evidence_span_id)
            if preloaded_spans is not None
            else session.get(EvidenceSpan, lnk.evidence_span_id)
        )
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


def make_strong_etag(content_sha256: str, *, suffix: str = "") -> str:
    """Build a strong RFC 9110 ETag derived from a content-addressed SHA-256 digest."""
    token = f"{content_sha256}{suffix}" if suffix else content_sha256
    return f'"{token}"'


def check_immutable_etag(
    request: Request,
    response: Response,
    *,
    etag: str,
    max_age: int = 31536000,
    private: bool = False,
    vary: str | None = None,
) -> Response | None:
    """Attach ETag + Cache-Control headers for content-addressed resources and handle 304."""
    scope = "private" if private else "public"
    cache_control = f"{scope}, max-age={max_age}, immutable"
    response.headers["ETag"] = etag
    response.headers["Cache-Control"] = cache_control
    if vary:
        response.headers["Vary"] = vary

    if_none_match = request.headers.get("if-none-match")
    if if_none_match:
        candidates = [tok.strip() for tok in if_none_match.split(",")]
        if "*" in candidates or etag in candidates or f"W/{etag}" in candidates:
            headers = {"ETag": etag, "Cache-Control": cache_control}
            if vary:
                headers["Vary"] = vary
            return Response(status_code=304, headers=headers)
    return None
