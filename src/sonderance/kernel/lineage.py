"""Universal Provenance & Dependency DAG + Genealogical Source Independence."""

from __future__ import annotations

import uuid
from collections import deque
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from sonderance.kernel.models import (
    AnalyticalRun,
    EvidenceSpan,
    ForecastRegistration,
    LineageEdge,
    LineageNode,
    SourceArtifact,
    SynthesisArtifact,
)


def register_lineage_node(
    session: Session,
    *,
    node_kind: str,
    object_id: uuid.UUID,
    ark_id: str,
    content_sha256: str,
) -> LineageNode:
    """Idempotently and concurrency-safely register or update a node in the Universal Lineage DAG."""
    existing = session.scalar(
        select(LineageNode).where(
            LineageNode.node_kind == node_kind,
            LineageNode.object_id == object_id,
        )
    )
    if existing is not None:
        existing.content_sha256 = content_sha256
        existing.ark_id = ark_id
        existing.freshness_status = "FRESH"
        existing.stale_reason_json = None
        existing.updated_at = datetime.now(UTC)
        session.flush()
        return existing

    node = LineageNode(
        node_kind=node_kind,
        object_id=object_id,
        ark_id=ark_id,
        content_sha256=content_sha256,
        freshness_status="FRESH",
    )
    try:
        with session.begin_nested():
            session.add(node)
            session.flush()
        return node
    except IntegrityError:
        concurrent = session.scalar(
            select(LineageNode).where(
                LineageNode.node_kind == node_kind,
                LineageNode.object_id == object_id,
            )
        )
        if concurrent is None:
            raise
        concurrent.content_sha256 = content_sha256
        concurrent.ark_id = ark_id
        concurrent.freshness_status = "FRESH"
        concurrent.stale_reason_json = None
        concurrent.updated_at = datetime.now(UTC)
        session.flush()
        return concurrent


def add_lineage_dependency(
    session: Session,
    *,
    upstream_node_id: uuid.UUID,
    downstream_node_id: uuid.UUID,
    derivation_role: str,
) -> LineageEdge:
    """Create a directed dependency edge (`upstream` -> `downstream`) preventing self-loops."""
    if upstream_node_id == downstream_node_id:
        raise ValueError("Self-referential lineage edge is forbidden.")

    existing = session.scalar(
        select(LineageEdge).where(
            LineageEdge.upstream_node_id == upstream_node_id,
            LineageEdge.downstream_node_id == downstream_node_id,
        )
    )
    if existing is not None:
        return existing

    edge = LineageEdge(
        upstream_node_id=upstream_node_id,
        downstream_node_id=downstream_node_id,
        derivation_role=derivation_role,
    )
    try:
        with session.begin_nested():
            session.add(edge)
            session.flush()
        return edge
    except IntegrityError:
        concurrent = session.scalar(
            select(LineageEdge).where(
                LineageEdge.upstream_node_id == upstream_node_id,
                LineageEdge.downstream_node_id == downstream_node_id,
            )
        )
        if concurrent is None:
            raise
        return concurrent


def propagate_stale_dependency(
    session: Session,
    *,
    trigger_node_id: uuid.UUID,
    reason_code: str,
    reason_detail: str,
    new_status: str = "STALE_DEPENDENCY",
) -> list[uuid.UUID]:
    """Transactionally traverse all transitive downstream dependents and flag them stale/invalidated."""
    if new_status not in {"STALE_DEPENDENCY", "INVALIDATED_RETRACTED"}:
        raise ValueError(f"Unsupported invalidation status: {new_status}")

    trigger = session.get(LineageNode, trigger_node_id)
    if trigger is None:
        return []

    visited: set[uuid.UUID] = {trigger_node_id}
    queue: deque[uuid.UUID] = deque([trigger_node_id])
    affected_downstream: list[LineageNode] = []

    while queue:
        curr_id = queue.popleft()
        out_edges = session.scalars(
            select(LineageEdge).where(LineageEdge.upstream_node_id == curr_id)
        ).all()
        for edge in out_edges:
            nxt_id = edge.downstream_node_id
            if nxt_id not in visited:
                visited.add(nxt_id)
                nxt_node = session.get(LineageNode, nxt_id)
                if nxt_node is not None:
                    affected_downstream.append(nxt_node)
                    queue.append(nxt_id)

    reason_payload: dict[str, Any] = {
        "trigger_ark": trigger.ark_id,
        "trigger_node_id": str(trigger.id),
        "reason_code": reason_code,
        "detail": reason_detail,
        "flagged_at": datetime.now(UTC).isoformat(),
    }

    affected_object_ids: list[uuid.UUID] = []
    for node in affected_downstream:
        # INVALIDATED_RETRACTED dominates STALE_DEPENDENCY monotonically
        if node.freshness_status != "INVALIDATED_RETRACTED" or new_status == "INVALIDATED_RETRACTED":
            node.freshness_status = new_status
        node.stale_reason_json = reason_payload
        node.updated_at = datetime.now(UTC)
        affected_object_ids.append(node.object_id)

        if node.node_kind == "ANALYTICAL_RUN":
            run = session.get(AnalyticalRun, node.object_id)
            if run is not None:
                run.freshness_status = node.freshness_status
                run.stale_reason_json = reason_payload
        elif node.node_kind == "FORECAST":
            fc = session.get(ForecastRegistration, node.object_id)
            if fc is not None:
                fc.freshness_status = node.freshness_status
        elif node.node_kind == "SYNTHESIS":
            syn = session.get(SynthesisArtifact, node.object_id)
            if syn is not None:
                syn.freshness_status = node.freshness_status
                syn.stale_reason_json = reason_payload

    session.flush()
    return affected_object_ids


def resolve_provenance_root_id(session: Session, source_id: uuid.UUID) -> uuid.UUID:
    """Walk `provenance_chain_root_id` with cycle protection to find genealogical root source."""
    seen: set[uuid.UUID] = set()
    curr_id = source_id
    while curr_id not in seen:
        seen.add(curr_id)
        src = session.get(SourceArtifact, curr_id)
        if src is None or src.provenance_chain_root_id is None:
            return curr_id
        if src.provenance_chain_root_id == curr_id:
            return curr_id
        curr_id = src.provenance_chain_root_id
    return curr_id


def count_independent_provenance_chains(
    session: Session, evidence_span_ids: list[uuid.UUID]
) -> int:
    """Count distinct genealogical source roots across supporting evidence spans.

    Prevents wire-service reprint amplification (e.g., 25 regional papers reprinting
    one Associated Press dispatch count as 25 spans for reach, but 1 independent chain).
    """
    if not evidence_span_ids:
        return 0
    roots: set[uuid.UUID] = set()
    for span_id in evidence_span_ids:
        span = session.get(EvidenceSpan, span_id)
        if span is not None:
            roots.add(resolve_provenance_root_id(session, span.source_id))
    return len(roots)
