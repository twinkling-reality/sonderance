"""Falsifiable 5-Class ConnectionHypothesis Discovery & Validation Engine.

Explicitly defeats ungrounded GraphRAG cosine-similarity apophenia by requiring:
1. Formal 5-class connection ontology (`ConnectionClass`),
2. Zero raw `cosine_similarity` / embedding-similarity evidentiary claims,
3. >= 1 PUBLISHED, non-tombstoned supporting Assertion(s),
4. >= 3 explicit structural divergences between Episode/Entity A and Episode/Entity B,
5. Automated `negative_control_query` against comparable database entities/events where the
   hypothesized link or outcome was NOT observed,
6. Explicit `falsification_criteria` and `required_assumptions`.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from sonderance.kernel.edtf import parse_edtf, possibly_overlaps_or_cooccurs
from sonderance.kernel.epistemic import PublicationState, RelationshipSemantics
from sonderance.kernel.ids import ArkObjectKind, canonical_sha256, mint_ark, new_uuid7
from sonderance.kernel.lineage import add_lineage_dependency, register_lineage_node
from sonderance.kernel.models import (
    Assertion,
    AssertionRevision,
    ConnectionHypothesisRecord,
    Entity,
    HistoricalRelationship,
    Place,
    PlaceRelation,
)


class ConnectionClass(StrEnum):
    """Formal 5-class ontology for falsifiable historical connection hypotheses."""

    INSTITUTIONAL_OR_LEGAL_LINEAGE = "INSTITUTIONAL_OR_LEGAL_LINEAGE"
    ACTOR_OR_CAPITAL_CONTINUITY = "ACTOR_OR_CAPITAL_CONTINUITY"
    SPATIAL_BOUNDARY_PERSISTENCE = "SPATIAL_BOUNDARY_PERSISTENCE"
    SHARED_CAUSAL_MECHANISM_HYPOTHESIS = "SHARED_CAUSAL_MECHANISM_HYPOTHESIS"
    COMPARATIVE_HISTORICAL_ANALOGY = "COMPARATIVE_HISTORICAL_ANALOGY"


class ConnectionEpistemicViolationError(ValueError):
    """Raised when a proposed connection hypothesis violates Sonderance's falsifiability invariants."""


_FORBIDDEN_APOPHENIA_KEYS = frozenset(
    {
        "cosine_similarity",
        "embedding_similarity",
        "vector_similarity",
        "embedding_cosine",
        "dot_product_similarity",
        "graphrag_community_similarity",
    }
)

_COSINE_EVIDENCE_RE = re.compile(
    r"\b(?:cosine[_\s-]+similarity|embedding[_\s-]+similarity|vector[_\s-]+cosine)\b",
    flags=re.IGNORECASE,
)

_INSTITUTIONAL_ENTITY_TYPES = frozenset(
    {
        "INSTITUTION",
        "STATUTE",
        "COURT_CASE",
        "LEGAL_PROCEEDING",
        "GOVERNMENT_AGENCY",
        "ORGANIZATION",
        "TREATY",
        "MUNICIPAL_BODY",
    }
)

_ACTOR_CAPITAL_ENTITY_TYPES = frozenset(
    {
        "PERSON",
        "CORPORATION",
        "COMPANY",
        "LABOR_UNION",
        "MERCHANT_ASSOCIATION",
        "BANK_OR_FINANCIER",
        "ACTOR",
    }
)

_DEFAULT_ASSUMPTIONS_BY_CLASS: dict[ConnectionClass, list[str]] = {
    ConnectionClass.INSTITUTIONAL_OR_LEGAL_LINEAGE: [
        "Cited statutory, judicial, or administrative precedent was actively invoked rather than independently drafted from a third upstream model code.",
        "Surviving institutional docket records accurately reflect operative enforcement authority across both episodes.",
    ],
    ConnectionClass.ACTOR_OR_CAPITAL_CONTINUITY: [
        "Probabilistic entity linkage across the two historical intervals refers to the same natural person or legal corporate entity rather than a homonym.",
        "Documented participation carried material decision-making or capital-allocation influence in both contexts.",
    ],
    ConnectionClass.SPATIAL_BOUNDARY_PERSISTENCE: [
        "Geocoded parcel, ward, or territorial polygons share continuous legal or physical boundary governance across the compared eras.",
        "Observed persistence is not an artifact of coarse county-centroid geocoding.",
    ],
    ConnectionClass.SHARED_CAUSAL_MECHANISM_HYPOTHESIS: [
        "Structural institutional exposures are comparably measured across both archival coverage regimes.",
        "No unobserved macro-level shock simultaneously drove both episodes independently of the proposed mechanism.",
    ],
    ConnectionClass.COMPARATIVE_HISTORICAL_ANALOGY: [
        "Analogical comparison is heuristic and bounded by documented legal, demographic, and institutional divergences.",
        "Archival survival rates in both periods permit non-distorted comparison of primary-source accounts.",
    ],
}


@dataclass(frozen=True, slots=True)
class NegativeControlQuerySpec:
    """Parameters governing the automated database negative-control audit."""

    comparable_entity_type: str | None = None
    target_predicate: str | None = None
    target_relation_type: str | None = None
    temporal_window_edtf: str | None = None


def _assert_no_cosine_similarity_claims(value: Any, *, field_path: str = "payload") -> None:
    """Recursively reject any raw `cosine_similarity` or embedding-similarity evidentiary claim."""
    if isinstance(value, Mapping):
        for k, v in value.items():
            key_norm = str(k).strip().lower()
            if key_norm in _FORBIDDEN_APOPHENIA_KEYS:
                raise ConnectionEpistemicViolationError(
                    f"Raw '{k}' is strictly forbidden as an evidentiary claim in connection "
                    f"hypotheses (found at {field_path}.{k}). Anchor connections to verified "
                    "PUBLISHED assertions and explicit historical mechanisms."
                )
            _assert_no_cosine_similarity_claims(v, field_path=f"{field_path}.{k}")
    elif isinstance(value, (list, tuple)):
        for idx, item in enumerate(value):
            _assert_no_cosine_similarity_claims(item, field_path=f"{field_path}[{idx}]")
    elif isinstance(value, str) and _COSINE_EVIDENCE_RE.search(value):
        raise ConnectionEpistemicViolationError(
            f"Text in '{field_path}' invokes raw cosine/embedding similarity as evidence, "
            "which is forbidden to prevent GraphRAG apophenia."
        )


def execute_negative_control_query(
    session: Session,
    *,
    from_entity_id: uuid.UUID,
    to_entity_id: uuid.UUID,
    connection_class: ConnectionClass,
    supporting_assertions: Sequence[Assertion],
    spec: NegativeControlQuerySpec | Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Execute an automated negative-control query against the live database.

    Counts comparable entities/events in the same entity-type cohort (and optional EDTF window)
    where the hypothesized predicate, institutional lineage, or relationship was NOT observed.
    """
    if isinstance(spec, Mapping):
        _assert_no_cosine_similarity_claims(spec, field_path="negative_control_query")
        parsed_spec = NegativeControlQuerySpec(
            comparable_entity_type=spec.get("comparable_entity_type"),
            target_predicate=spec.get("target_predicate"),
            target_relation_type=spec.get("target_relation_type"),
            temporal_window_edtf=spec.get("temporal_window_edtf"),
        )
    else:
        parsed_spec = spec or NegativeControlQuerySpec()

    from_ent = session.get(Entity, from_entity_id)
    to_ent = session.get(Entity, to_entity_id)
    cohort_type = (
        parsed_spec.comparable_entity_type
        or (to_ent.entity_type if to_ent is not None else None)
        or (from_ent.entity_type if from_ent is not None else "HISTORICAL_EVENT")
    )

    target_predicates: set[str] = (
        {parsed_spec.target_predicate}
        if parsed_spec.target_predicate
        else {a.predicate for a in supporting_assertions}
    )
    target_rel_types: set[str] = (
        {parsed_spec.target_relation_type} if parsed_spec.target_relation_type else set()
    )
    if not target_rel_types:
        direct_rels = session.scalars(
            select(HistoricalRelationship.relation_type).where(
                (
                    (HistoricalRelationship.from_entity_id == from_entity_id)
                    & (HistoricalRelationship.to_entity_id == to_entity_id)
                )
                | (
                    (HistoricalRelationship.from_entity_id == to_entity_id)
                    & (HistoricalRelationship.to_entity_id == from_entity_id)
                )
            )
        ).all()
        target_rel_types = set(direct_rels)

    window_bounds = (
        parse_edtf(parsed_spec.temporal_window_edtf)
        if parsed_spec.temporal_window_edtf
        else None
    )

    cohort_entities = session.scalars(
        select(Entity).where(
            Entity.entity_type == cohort_type,
            Entity.tombstoned_at.is_(None),
            Entity.id.not_in([from_entity_id, to_entity_id]),
        )
    ).all()

    comparable_entities: list[Entity] = []
    positive_observed_ids: set[uuid.UUID] = set()
    negative_control_arks: list[str] = []

    for cand in cohort_entities:
        cand_assertions = session.scalars(
            select(Assertion).where(
                (Assertion.subject_entity_id == cand.id)
                | (Assertion.object_entity_id == cand.id),
                Assertion.publication_state == PublicationState.PUBLISHED.value,
                Assertion.tombstoned_at.is_(None),
            )
        ).all()

        if window_bounds is not None:
            in_window = False
            for ca in cand_assertions:
                if ca.current_revision_id is None:
                    continue
                crev = session.get(AssertionRevision, ca.current_revision_id)
                if crev is not None and possibly_overlaps_or_cooccurs(
                    parse_edtf(crev.valid_edtf), window_bounds
                ):
                    in_window = True
                    break
            if not in_window:
                continue

        comparable_entities.append(cand)

        has_predicate_match = any(ca.predicate in target_predicates for ca in cand_assertions)
        has_rel_match = False
        if target_rel_types:
            rel_hit = session.scalar(
                select(HistoricalRelationship.id)
                .where(
                    (HistoricalRelationship.from_entity_id == cand.id)
                    | (HistoricalRelationship.to_entity_id == cand.id),
                    HistoricalRelationship.relation_type.in_(target_rel_types),
                )
                .limit(1)
            )
            has_rel_match = rel_hit is not None

        # Also check direct link to from_entity_id
        linked_to_origin = session.scalar(
            select(HistoricalRelationship.id)
            .where(
                (
                    (HistoricalRelationship.from_entity_id == from_entity_id)
                    & (HistoricalRelationship.to_entity_id == cand.id)
                )
                | (
                    (HistoricalRelationship.from_entity_id == cand.id)
                    & (HistoricalRelationship.to_entity_id == from_entity_id)
                )
            )
            .limit(1)
        )

        if has_predicate_match or has_rel_match or linked_to_origin is not None:
            positive_observed_ids.add(cand.id)
        elif len(negative_control_arks) < 5:
            negative_control_arks.append(cand.ark_id)

    cohort_size = len(comparable_entities)
    pos_count = len(positive_observed_ids)
    neg_count = cohort_size - pos_count

    return {
        "executed_against_live_db": True,
        "connection_class": connection_class.value,
        "comparable_entity_type": cohort_type,
        "audited_predicates": sorted(target_predicates),
        "audited_relation_types": sorted(target_rel_types),
        "temporal_window_edtf": parsed_spec.temporal_window_edtf,
        "comparable_cohort_size": cohort_size,
        "positive_observed_count": pos_count,
        "negative_unobserved_count": neg_count,
        "sample_negative_control_arks": sorted(negative_control_arks),
    }


def validate_and_publish_connection_hypothesis(
    session: Session,
    *,
    connection_class: ConnectionClass | str,
    from_entity_id: uuid.UUID,
    to_entity_id: uuid.UUID,
    title: str,
    proposed_mechanism: str,
    supporting_assertion_ids: Sequence[uuid.UUID | str],
    structural_divergences: Sequence[str],
    falsification_criteria: str,
    contradicting_assertion_ids: Sequence[uuid.UUID | str] | None = None,
    required_assumptions: Sequence[str] | None = None,
    negative_control_query: NegativeControlQuerySpec | Mapping[str, Any] | None = None,
    extra_payload: Mapping[str, Any] | None = None,
    cosine_similarity: float | None = None,
    naan: str = "99999",
    shoulder: str = "sond",
) -> ConnectionHypothesisRecord:
    """Validate all hard epistemic invariants and persist a published `ConnectionHypothesisRecord`."""
    if cosine_similarity is not None:
        raise ConnectionEpistemicViolationError(
            "cosine_similarity is strictly forbidden as an evidentiary input for ConnectionHypothesis."
        )
    if extra_payload is not None:
        _assert_no_cosine_similarity_claims(extra_payload, field_path="extra_payload")

    _assert_no_cosine_similarity_claims(title, field_path="title")
    _assert_no_cosine_similarity_claims(proposed_mechanism, field_path="proposed_mechanism")
    _assert_no_cosine_similarity_claims(structural_divergences, field_path="structural_divergences")
    _assert_no_cosine_similarity_claims(falsification_criteria, field_path="falsification_criteria")

    try:
        conn_cls = (
            connection_class
            if isinstance(connection_class, ConnectionClass)
            else ConnectionClass(str(connection_class))
        )
    except ValueError as exc:
        raise ConnectionEpistemicViolationError(
            f"Unsupported connection_class {connection_class!r}; must be one of "
            f"{[c.value for c in ConnectionClass]}."
        ) from exc

    if from_entity_id == to_entity_id:
        raise ConnectionEpistemicViolationError(
            "ConnectionHypothesis must link two distinct entities (from_entity_id != to_entity_id)."
        )

    from_ent = session.get(Entity, from_entity_id)
    to_ent = session.get(Entity, to_entity_id)
    if from_ent is None or from_ent.tombstoned_at is not None:
        raise ConnectionEpistemicViolationError(
            f"Origin entity {from_entity_id} is missing or tombstoned."
        )
    if to_ent is None or to_ent.tombstoned_at is not None:
        raise ConnectionEpistemicViolationError(
            f"Target entity {to_entity_id} is missing or tombstoned."
        )

    if not title.strip():
        raise ConnectionEpistemicViolationError("Hypothesis title cannot be empty.")
    if not proposed_mechanism.strip():
        raise ConnectionEpistemicViolationError("proposed_mechanism cannot be empty.")
    if not falsification_criteria.strip():
        raise ConnectionEpistemicViolationError(
            "falsification_criteria must be non-empty so the hypothesis is empirically refutable."
        )

    # Validate >= 3 distinct non-empty structural divergences
    cleaned_divergences: list[str] = []
    seen_div_norm: set[str] = set()
    for div in structural_divergences:
        stripped = div.strip()
        norm_key = stripped.casefold()
        if stripped and norm_key not in seen_div_norm:
            seen_div_norm.add(norm_key)
            cleaned_divergences.append(stripped)

    if len(cleaned_divergences) < 3:
        raise ConnectionEpistemicViolationError(
            f"ConnectionHypothesis requires >= 3 distinct structural_divergences between "
            f"Episode A and Episode B to prevent false historical equivalence (got {len(cleaned_divergences)})."
        )

    # Validate >= 1 PUBLISHED supporting assertions
    if not supporting_assertion_ids:
        raise ConnectionEpistemicViolationError(
            "ConnectionHypothesis requires len(supporting_assertion_ids) >= 1 (all PUBLISHED)."
        )

    verified_supporting: list[Assertion] = []
    supporting_id_strs: list[str] = []
    seen_sup_ids: set[uuid.UUID] = set()
    for raw_aid in supporting_assertion_ids:
        aid = raw_aid if isinstance(raw_aid, uuid.UUID) else uuid.UUID(str(raw_aid))
        if aid in seen_sup_ids:
            continue
        seen_sup_ids.add(aid)
        asrt = session.get(Assertion, aid)
        if asrt is None:
            raise ConnectionEpistemicViolationError(
                f"Supporting Assertion {aid} does not exist in the knowledge kernel."
            )
        if asrt.tombstoned_at is not None:
            raise ConnectionEpistemicViolationError(
                f"Supporting Assertion {asrt.ark_id} is tombstoned and cannot ground a hypothesis."
            )
        if asrt.publication_state != PublicationState.PUBLISHED.value:
            raise ConnectionEpistemicViolationError(
                f"Supporting Assertion {asrt.ark_id} must have publication_state='PUBLISHED' "
                f"(got {asrt.publication_state!r})."
            )
        verified_supporting.append(asrt)
        supporting_id_strs.append(str(aid))

    contradicting_id_strs: list[str] = []
    for raw_cid in contradicting_assertion_ids or ():
        cid = raw_cid if isinstance(raw_cid, uuid.UUID) else uuid.UUID(str(raw_cid))
        c_asrt = session.get(Assertion, cid)
        if c_asrt is None or c_asrt.tombstoned_at is not None:
            raise ConnectionEpistemicViolationError(
                f"Contradicting Assertion {cid} is missing or tombstoned."
            )
        contradicting_id_strs.append(str(cid))

    if required_assumptions is None:
        cleaned_assumptions = list(_DEFAULT_ASSUMPTIONS_BY_CLASS[conn_cls])
    else:
        cleaned_assumptions = [a.strip() for a in required_assumptions if a.strip()]
        if not cleaned_assumptions:
            raise ConnectionEpistemicViolationError(
                "required_assumptions cannot be empty when explicitly provided."
            )

    neg_control_summary = execute_negative_control_query(
        session,
        from_entity_id=from_entity_id,
        to_entity_id=to_entity_id,
        connection_class=conn_cls,
        supporting_assertions=verified_supporting,
        spec=negative_control_query,
    )

    hyp_id = new_uuid7()
    ark = mint_ark(ArkObjectKind.HYPOTHESIS, hyp_id, naan=naan, shoulder=shoulder)
    record = ConnectionHypothesisRecord(
        id=hyp_id,
        ark_id=ark,
        connection_class=conn_cls.value,
        from_entity_id=from_entity_id,
        to_entity_id=to_entity_id,
        title=title.strip(),
        proposed_mechanism=proposed_mechanism.strip(),
        supporting_assertion_ids_json=supporting_id_strs,
        contradicting_assertion_ids_json=contradicting_id_strs,
        structural_divergences_json=cleaned_divergences,
        negative_control_summary_json=neg_control_summary,
        falsification_criteria=falsification_criteria.strip(),
        required_assumptions_json=cleaned_assumptions,
        status="PUBLISHED_HYPOTHESIS",
    )
    session.add(record)
    session.flush()

    # Register hypothesis in Universal Lineage DAG anchored to supporting assertions
    hyp_digest = canonical_sha256(
        {
            "ark_id": record.ark_id,
            "connection_class": record.connection_class,
            "supporting_assertion_ids": supporting_id_strs,
            "structural_divergences": cleaned_divergences,
            "falsification_criteria": record.falsification_criteria,
        }
    )
    hyp_lnode = register_lineage_node(
        session,
        node_kind="HYPOTHESIS",
        object_id=record.id,
        ark_id=record.ark_id,
        content_sha256=hyp_digest,
    )
    for sup_asrt in verified_supporting:
        sup_rev = (
            session.get(AssertionRevision, sup_asrt.current_revision_id)
            if sup_asrt.current_revision_id
            else None
        )
        sup_sha = sup_rev.canonical_sha256 if sup_rev else canonical_sha256({"ark": sup_asrt.ark_id})
        sup_lnode = register_lineage_node(
            session,
            node_kind="ASSERTION",
            object_id=sup_asrt.id,
            ark_id=sup_asrt.ark_id,
            content_sha256=sup_sha,
        )
        add_lineage_dependency(
            session,
            upstream_node_id=sup_lnode.id,
            downstream_node_id=hyp_lnode.id,
            derivation_role="SUPPORTS_HYPOTHESIS",
        )

    return record


def _build_default_divergences(
    session: Session,
    left_ent: Entity,
    right_ent: Entity,
    left_edtf: str | None,
    right_edtf: str | None,
    left_place_name: str | None,
    right_place_name: str | None,
) -> list[str]:
    """Construct >= 3 structured, fact-grounded baseline divergences for candidate leads."""
    return [
        (
            f"Temporal regime divergence: {left_ent.canonical_label} is attested in "
            f"{left_edtf or 'unspecified period'} whereas {right_ent.canonical_label} "
            f"is attested in {right_edtf or 'distinct period'}, spanning distinct statutory and political conditions."
        ),
        (
            f"Entity and institutional classification difference: {left_ent.canonical_label} "
            f"({left_ent.entity_type}) vs. {right_ent.canonical_label} ({right_ent.entity_type})."
        ),
        (
            f"Geographic and jurisdictional context: {left_place_name or 'unassigned jurisdiction'} "
            f"vs. {right_place_name or 'comparative jurisdiction'}, requiring separate local demographic and archival survival controls."
        ),
    ]


def _upsert_candidate_lead(
    session: Session,
    *,
    conn_class: ConnectionClass,
    from_ent: Entity,
    to_ent: Entity,
    title: str,
    proposed_mechanism: str,
    supporting_assertions: list[Assertion],
    contradicting_assertions: list[Assertion],
    divergences: list[str],
    falsification_criteria: str,
    persist: bool,
) -> ConnectionHypothesisRecord:
    existing = session.scalar(
        select(ConnectionHypothesisRecord).where(
            ConnectionHypothesisRecord.connection_class == conn_class.value,
            ConnectionHypothesisRecord.from_entity_id == from_ent.id,
            ConnectionHypothesisRecord.to_entity_id == to_ent.id,
        )
    )
    if existing is not None:
        return existing

    neg_summary = execute_negative_control_query(
        session,
        from_entity_id=from_ent.id,
        to_entity_id=to_ent.id,
        connection_class=conn_class,
        supporting_assertions=supporting_assertions,
    )
    lead_id = new_uuid7()
    record = ConnectionHypothesisRecord(
        id=lead_id,
        ark_id=mint_ark(ArkObjectKind.HYPOTHESIS, lead_id),
        connection_class=conn_class.value,
        from_entity_id=from_ent.id,
        to_entity_id=to_ent.id,
        title=title,
        proposed_mechanism=proposed_mechanism,
        supporting_assertion_ids_json=[str(a.id) for a in supporting_assertions],
        contradicting_assertion_ids_json=[str(a.id) for a in contradicting_assertions],
        structural_divergences_json=divergences,
        negative_control_summary_json=neg_summary,
        falsification_criteria=falsification_criteria,
        required_assumptions_json=list(_DEFAULT_ASSUMPTIONS_BY_CLASS[conn_class]),
        status="PROPOSED_LEAD",
    )
    if persist:
        session.add(record)
        session.flush()
    return record


def discover_candidate_connections(
    session: Session,
    *,
    seed_entity_id: uuid.UUID | None = None,
    persist: bool = True,
    limit: int = 25,
) -> list[ConnectionHypothesisRecord]:
    """Inspect verified multi-hop institutional/statutory links, shared actors/clusters across eras,
    and overlapping spatial/territorial place lineages to propose structured `ConnectionHypothesisRecord` leads.

    Never uses embedding cosine similarity to invent edges; every proposed lead is anchored to >= 1
    PUBLISHED `Assertion` and carries >= 3 baseline structural divergences plus a negative-control summary.
    """
    if limit < 1:
        raise ValueError(f"limit must be >= 1, got {limit}")

    pub_assertions = session.scalars(
        select(Assertion).where(
            Assertion.publication_state == PublicationState.PUBLISHED.value,
            Assertion.tombstoned_at.is_(None),
        )
    ).all()
    if not pub_assertions:
        return []

    rev_by_asrt: dict[uuid.UUID, AssertionRevision] = {}
    assertions_by_entity: dict[uuid.UUID, list[Assertion]] = {}
    for asrt in pub_assertions:
        if asrt.current_revision_id is None:
            continue
        rev = session.get(AssertionRevision, asrt.current_revision_id)
        if rev is None:
            continue
        rev_by_asrt[asrt.id] = rev
        assertions_by_entity.setdefault(asrt.subject_entity_id, []).append(asrt)
        if asrt.object_entity_id is not None:
            assertions_by_entity.setdefault(asrt.object_entity_id, []).append(asrt)

    leads: list[ConnectionHypothesisRecord] = []
    seen_pairs: set[tuple[str, uuid.UUID, uuid.UUID]] = set()

    def _matches_seed(e1: uuid.UUID, e2: uuid.UUID) -> bool:
        if seed_entity_id is None:
            return True
        return seed_entity_id in (e1, e2)

    def _first_edtf_and_place(ent_id: uuid.UUID) -> tuple[str | None, str | None]:
        asrts = assertions_by_entity.get(ent_id, [])
        edtf_val: str | None = None
        place_name: str | None = None
        for a in asrts:
            if edtf_val is None and a.id in rev_by_asrt:
                edtf_val = rev_by_asrt[a.id].valid_edtf
            if place_name is None and a.place_id is not None:
                pl = session.get(Place, a.place_id)
                if pl is not None:
                    place_name = pl.canonical_name
        return edtf_val, place_name

    # -----------------------------------------------------------------------
    # Detector 1 & 2: Multi-Hop Institutional/Legal Bridges & Actor/Capital Continuity
    # -----------------------------------------------------------------------
    # Build incident entity -> [(neighbor_entity_id, supporting_assertion)] from PUBLISHED assertions & relationships
    incident_links: dict[uuid.UUID, list[tuple[uuid.UUID, Assertion]]] = {}
    for asrt in pub_assertions:
        if asrt.object_entity_id is not None and asrt.id in rev_by_asrt:
            incident_links.setdefault(asrt.subject_entity_id, []).append(
                (asrt.object_entity_id, asrt)
            )
            incident_links.setdefault(asrt.object_entity_id, []).append(
                (asrt.subject_entity_id, asrt)
            )

    doc_rels = session.scalars(
        select(HistoricalRelationship).where(
            HistoricalRelationship.relationship_semantics.not_in(
                [
                    RelationshipSemantics.REJECTED_RELATIONSHIP.value,
                    RelationshipSemantics.DISPUTED_RELATIONSHIP.value,
                ]
            )
        )
    ).all()
    for rel in doc_rels:
        backing: Assertion | None = None
        if rel.backing_assertion_id is not None and rel.backing_assertion_id in rev_by_asrt:
            backing = session.get(Assertion, rel.backing_assertion_id)
        if backing is None:
            # Anchor to any published assertion on from_entity or to_entity if available
            cand_asrts = assertions_by_entity.get(
                rel.from_entity_id, assertions_by_entity.get(rel.to_entity_id, [])
            )
            backing = cand_asrts[0] if cand_asrts else None
        if backing is not None:
            incident_links.setdefault(rel.from_entity_id, []).append((rel.to_entity_id, backing))
            incident_links.setdefault(rel.to_entity_id, []).append((rel.from_entity_id, backing))

    for bridge_id, neighbors in incident_links.items():
        if len(neighbors) < 2:
            continue
        bridge_ent = session.get(Entity, bridge_id)
        if bridge_ent is None or bridge_ent.tombstoned_at is not None:
            continue

        if bridge_ent.entity_type in _INSTITUTIONAL_ENTITY_TYPES:
            conn_cls = ConnectionClass.INSTITUTIONAL_OR_LEGAL_LINEAGE
        elif bridge_ent.entity_type in _ACTOR_CAPITAL_ENTITY_TYPES:
            conn_cls = ConnectionClass.ACTOR_OR_CAPITAL_CONTINUITY
        else:
            conn_cls = ConnectionClass.SHARED_CAUSAL_MECHANISM_HYPOTHESIS

        # Deduplicate distinct neighbor entities
        distinct_neighbors: dict[uuid.UUID, Assertion] = {}
        for nid, nasrt in neighbors:
            if nid != bridge_id and nid not in distinct_neighbors:
                distinct_neighbors[nid] = nasrt

        neighbor_ids = sorted(distinct_neighbors.keys(), key=str)
        for i in range(len(neighbor_ids)):
            for j in range(i + 1, len(neighbor_ids)):
                left_id, right_id = neighbor_ids[i], neighbor_ids[j]
                if not _matches_seed(left_id, right_id):
                    continue
                left_ent = session.get(Entity, left_id)
                right_ent = session.get(Entity, right_id)
                if (
                    left_ent is None
                    or right_ent is None
                    or left_ent.tombstoned_at is not None
                    or right_ent.tombstoned_at is not None
                ):
                    continue

                left_edtf, left_place = _first_edtf_and_place(left_id)
                right_edtf, right_place = _first_edtf_and_place(right_id)
                # Order chronologically when EDTF bounds are available
                if (
                    left_edtf
                    and right_edtf
                    and parse_edtf(right_edtf).min_start < parse_edtf(left_edtf).min_start
                ):
                    left_id, right_id = right_id, left_id
                    left_ent, right_ent = right_ent, left_ent
                    left_edtf, right_edtf = right_edtf, left_edtf
                    left_place, right_place = right_place, left_place

                pair_key = (conn_cls.value, left_id, right_id)
                if pair_key in seen_pairs:
                    continue
                seen_pairs.add(pair_key)

                sup_list: list[Assertion] = []
                for a in (distinct_neighbors[neighbor_ids[i]], distinct_neighbors[neighbor_ids[j]]):
                    if a.id not in {x.id for x in sup_list}:
                        sup_list.append(a)

                divergences = _build_default_divergences(
                    session, left_ent, right_ent, left_edtf, right_edtf, left_place, right_place
                )
                falsification = (
                    f"Falsified if primary archival dockets, census/directory identifiers, or statutory "
                    f"histories demonstrate that {bridge_ent.canonical_label} operated under "
                    f"independent legal authority or refers to distinct homonymous entities (`CANNOT_LINK`) "
                    f"between {left_ent.canonical_label} and {right_ent.canonical_label}."
                )
                lead = _upsert_candidate_lead(
                    session,
                    conn_class=conn_cls,
                    from_ent=left_ent,
                    to_ent=right_ent,
                    title=(
                        f"{conn_cls.value}: {left_ent.canonical_label} -> "
                        f"{right_ent.canonical_label} via {bridge_ent.canonical_label}"
                    ),
                    proposed_mechanism=(
                        f"Verified two-hop documentary connection through {bridge_ent.canonical_label} "
                        f"({bridge_ent.entity_type}) linking {left_ent.canonical_label} and "
                        f"{right_ent.canonical_label}."
                    ),
                    supporting_assertions=sup_list,
                    contradicting_assertions=[],
                    divergences=divergences,
                    falsification_criteria=falsification,
                    persist=persist,
                )
                leads.append(lead)
                if len(leads) >= limit:
                    return leads

    # -----------------------------------------------------------------------
    # Detector 2b: Shared PersonaCluster Continuity Across Eras
    # -----------------------------------------------------------------------
    clustered_entities = session.scalars(
        select(Entity).where(
            Entity.persona_cluster_id.is_not(None),
            Entity.tombstoned_at.is_(None),
        )
    ).all()
    by_cluster: dict[uuid.UUID, list[Entity]] = {}
    for cent in clustered_entities:
        if cent.persona_cluster_id is not None and cent.id in assertions_by_entity:
            by_cluster.setdefault(cent.persona_cluster_id, []).append(cent)

    for cluster_id, members in by_cluster.items():
        if len(members) < 2:
            continue
        members_sorted = sorted(members, key=lambda m: str(m.id))
        for i in range(len(members_sorted)):
            for j in range(i + 1, len(members_sorted)):
                e1, e2 = members_sorted[i], members_sorted[j]
                if not _matches_seed(e1.id, e2.id):
                    continue
                pair_key = (ConnectionClass.ACTOR_OR_CAPITAL_CONTINUITY.value, e1.id, e2.id)
                if pair_key in seen_pairs:
                    continue
                seen_pairs.add(pair_key)
                sup_list = [assertions_by_entity[e1.id][0]]
                if assertions_by_entity[e2.id][0].id != sup_list[0].id:
                    sup_list.append(assertions_by_entity[e2.id][0])
                ed1, pl1 = _first_edtf_and_place(e1.id)
                ed2, pl2 = _first_edtf_and_place(e2.id)
                lead = _upsert_candidate_lead(
                    session,
                    conn_class=ConnectionClass.ACTOR_OR_CAPITAL_CONTINUITY,
                    from_ent=e1,
                    to_ent=e2,
                    title=(
                        f"PersonaCluster Continuity: {e1.canonical_label} <-> {e2.canonical_label}"
                    ),
                    proposed_mechanism=(
                        f"Shared non-destructive PersonaCluster ({cluster_id}) links archival "
                        f"mentions of {e1.canonical_label} and {e2.canonical_label} across records."
                    ),
                    supporting_assertions=sup_list,
                    contradicting_assertions=[],
                    divergences=_build_default_divergences(
                        session, e1, e2, ed1, ed2, pl1, pl2
                    ),
                    falsification_criteria=(
                        f"Falsified if vital records, WRA/INS case identifiers, or simultaneous "
                        f"distant presence establish a hard CANNOT_LINK between {e1.ark_id} and {e2.ark_id}."
                    ),
                    persist=persist,
                )
                leads.append(lead)
                if len(leads) >= limit:
                    return leads

    # -----------------------------------------------------------------------
    # Detector 3: Spatial / Territorial Boundary Persistence Across Place Lineages
    # -----------------------------------------------------------------------
    assertions_by_place: dict[uuid.UUID, list[Assertion]] = {}
    for asrt in pub_assertions:
        if asrt.place_id is not None and asrt.id in rev_by_asrt:
            assertions_by_place.setdefault(asrt.place_id, []).append(asrt)

    # Group places connected directly or via PlaceRelation (diachronic territorial lineage)
    place_neighbors: dict[uuid.UUID, set[uuid.UUID]] = {
        pid: {pid} for pid in assertions_by_place
    }
    for prel in session.scalars(select(PlaceRelation)).all():
        place_neighbors.setdefault(prel.child_place_id, {prel.child_place_id}).add(
            prel.parent_place_id
        )
        place_neighbors.setdefault(prel.parent_place_id, {prel.parent_place_id}).add(
            prel.child_place_id
        )

    place_ids_sorted = sorted(assertions_by_place.keys(), key=str)
    for pid in place_ids_sorted:
        related_pids = sorted(place_neighbors.get(pid, {pid}), key=str)
        pool_assertions: list[Assertion] = []
        seen_aid: set[uuid.UUID] = set()
        for rpid in related_pids:
            for pa in assertions_by_place.get(rpid, []):
                if pa.id not in seen_aid:
                    seen_aid.add(pa.id)
                    pool_assertions.append(pa)

        for i in range(len(pool_assertions)):
            for j in range(i + 1, len(pool_assertions)):
                a1, a2 = pool_assertions[i], pool_assertions[j]
                if a1.subject_entity_id == a2.subject_entity_id:
                    continue
                if not _matches_seed(a1.subject_entity_id, a2.subject_entity_id):
                    continue
                sp_e1 = session.get(Entity, a1.subject_entity_id)
                sp_e2 = session.get(Entity, a2.subject_entity_id)
                if (
                    sp_e1 is None
                    or sp_e2 is None
                    or sp_e1.tombstoned_at is not None
                    or sp_e2.tombstoned_at is not None
                ):
                    continue
                r1, r2 = rev_by_asrt[a1.id], rev_by_asrt[a2.id]
                if parse_edtf(r2.valid_edtf).min_start < parse_edtf(r1.valid_edtf).min_start:
                    a1, a2 = a2, a1
                    sp_e1, sp_e2 = sp_e2, sp_e1
                    r1, r2 = r2, r1

                pair_key = (
                    ConnectionClass.SPATIAL_BOUNDARY_PERSISTENCE.value,
                    sp_e1.id,
                    sp_e2.id,
                )
                if pair_key in seen_pairs:
                    continue
                seen_pairs.add(pair_key)

                place_obj_1 = session.get(Place, a1.place_id) if a1.place_id else None
                place_obj_2 = session.get(Place, a2.place_id) if a2.place_id else None
                pl1_name = place_obj_1.canonical_name if place_obj_1 else None
                pl2_name = place_obj_2.canonical_name if place_obj_2 else None

                lead = _upsert_candidate_lead(
                    session,
                    conn_class=ConnectionClass.SPATIAL_BOUNDARY_PERSISTENCE,
                    from_ent=sp_e1,
                    to_ent=sp_e2,
                    title=(
                        f"Spatial Lineage: {sp_e1.canonical_label} ({r1.valid_edtf}) -> "
                        f"{sp_e2.canonical_label} ({r2.valid_edtf})"
                    ),
                    proposed_mechanism=(
                        f"Overlapping or diachronically linked territorial lineage between "
                        f"{pl1_name or 'Place A'} and {pl2_name or 'Place B'} connecting "
                        f"{sp_e1.canonical_label} and {sp_e2.canonical_label}."
                    ),
                    supporting_assertions=[a1, a2],
                    contradicting_assertions=[],
                    divergences=_build_default_divergences(
                        session, sp_e1, sp_e2, r1.valid_edtf, r2.valid_edtf, pl1_name, pl2_name
                    ),
                    falsification_criteria=(
                        "Falsified if parcel-level cadastral maps or historical municipal annexations "
                        "demonstrate non-overlapping physical jurisdictions between the two events."
                    ),
                    persist=persist,
                )
                leads.append(lead)
                if len(leads) >= limit:
                    return leads

    return leads
