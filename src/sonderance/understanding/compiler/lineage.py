"""Universal Lineage DAG registration and SynthesisArtifact persistence for compiled plans."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from sonderance.config import Settings
from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.ids import canonical_sha256
from sonderance.kernel.lineage import add_lineage_dependency, register_lineage_node
from sonderance.kernel.models import LineageNode, SynthesisArtifact
from sonderance.understanding.compiler.types import ModalityBuildContext, UnderstandingQuery
from sonderance.understanding.compiler.verifier import verify_understanding_plan
from sonderance.understanding.contracts import (
    FreshnessStatus,
    LineageFreshnessManifest,
    QueryModality,
    UnderstandingPlan,
)


def _ensure_existing_or_new_lineage_node(
    session: Session,
    *,
    node_kind: str,
    object_id: UUID,
    ark_id: str,
    content_sha256: str,
) -> LineageNode:
    """Fetch existing `LineageNode` without clobbering `STALE_DEPENDENCY`, or create a new node."""
    existing = session.scalar(
        select(LineageNode).where(
            LineageNode.node_kind == node_kind,
            LineageNode.object_id == object_id,
        )
    )
    if existing is not None:
        return existing
    return register_lineage_node(
        session,
        node_kind=node_kind,
        object_id=object_id,
        ark_id=ark_id,
        content_sha256=content_sha256,
    )



def finalize_and_persist_plan(
    session: Session,
    *,
    q: UnderstandingQuery,
    modality: QueryModality,
    ctx: ModalityBuildContext,
    plan_id: UUID,
    plan_ark: str,
    now: datetime,
    planner_mode: Literal["llm_verified_compiler", "deterministic_template_compiler"],
    settings: Settings,
    comms: set[str],
    roles: set[str],
    syn_ok: bool,
    cas: ContentAddressedStore | None,
    persist_synthesis: bool,
) -> UnderstandingPlan:
    """Register upstream lineage, verify via Ring-0 verifier, and persist `SynthesisArtifact`."""
    upstream_nodes: list[tuple[LineageNode, str]] = []
    seen_up: set[tuple[str, UUID]] = set()
    for kind, obj_id, ark_id, sha, role in ctx.upstream_specs:
        if (kind, obj_id) in seen_up:
            continue
        seen_up.add((kind, obj_id))
        lnode = _ensure_existing_or_new_lineage_node(
            session,
            node_kind=kind,
            object_id=obj_id,
            ark_id=ark_id,
            content_sha256=sha,
        )
        upstream_nodes.append((lnode, role))

    stale_arks = tuple(
        ln.ark_id
        for ln, _ in upstream_nodes
        if ln.freshness_status != FreshnessStatus.FRESH.value
    )
    initial_freshness = (
        FreshnessStatus.STALE_DEPENDENCY if stale_arks else FreshnessStatus.FRESH
    )
    merkle_lineage_sha = canonical_sha256(
        sorted(
            (
                {
                    "ark_id": ln.ark_id,
                    "content_sha256": ln.content_sha256,
                }
                for ln, _ in upstream_nodes
            ),
            key=lambda item: item["ark_id"],
        )
    )

    candidate_plan = UnderstandingPlan(
        plan_id=plan_id,
        edition_tag=settings.edition_tag,
        generated_at=now,
        planner_mode=planner_mode,
        primary_modality=modality,
        active_disclosure_depth=q.disclosure_depth,
        epistemic_headline_badge=ctx.badge,
        layout_intent=ctx.layout_intent,
        lineage_manifest=LineageFreshnessManifest(
            merkle_lineage_sha256=merkle_lineage_sha,
            overall_freshness=initial_freshness,
            stale_upstream_triggers=stale_arks,
        ),
        data_bindings=tuple(ctx.bindings),
        narrative_runs=tuple(ctx.narrative_runs),
        view_blocks=tuple(ctx.view_blocks),
        interactions=tuple(ctx.interactions),
        query_text=q.query_text,
        synthesis_ark_id=plan_ark,
    )

    verified = verify_understanding_plan(
        session,
        candidate_plan,
        cas=cas,
        caller_communities=comms,
        caller_roles=roles,
        allow_synthetic=syn_ok,
    )

    if persist_synthesis:
        payload_json = verified.model_dump(mode="json")
        plan_sha = canonical_sha256(payload_json)
        syn = SynthesisArtifact(
            id=verified.plan_id,
            ark_id=plan_ark,
            title=f"UnderstandingPlan ({modality.value}): {q.query_text[:120]}",
            modality=modality.value,
            plan_payload_json=payload_json,
            freshness_status=initial_freshness.value,
            stale_reason_json=(
                {"stale_upstream_triggers": list(stale_arks)} if stale_arks else None
            ),
            canonical_sha256=plan_sha,
        )
        session.add(syn)
        session.flush()

        syn_node = register_lineage_node(
            session,
            node_kind="SYNTHESIS",
            object_id=syn.id,
            ark_id=syn.ark_id,
            content_sha256=plan_sha,
        )
        if initial_freshness != FreshnessStatus.FRESH:
            syn_node.freshness_status = initial_freshness.value
            syn_node.stale_reason_json = {"stale_upstream_triggers": list(stale_arks)}
            session.flush()

        for up_node, role in upstream_nodes:
            add_lineage_dependency(
                session,
                upstream_node_id=up_node.id,
                downstream_node_id=syn_node.id,
                derivation_role=role,
            )

    return verified
