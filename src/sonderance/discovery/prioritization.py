"""Missing Knowledge Detector & Expected Predictive Information Gain (EPIG) Research Prioritization.

Detects 5 concrete historical knowledge gap categories from the live database:
  1. UNRESOLVED_FACTUAL_CONTRADICTION
  2. SINGLE_SOURCE_UNCORROBORATED_CLAIM
  3. AMBIGUOUS_ENTITY_LINKAGE
  4. UNLOCATED_OR_COARSE_GEOGRAPHY
  5. DOCUMENTED_ARCHIVAL_SILENCE_FOLLOWUP

Scores tasks via transparent multi-factor priority:
  - `epistemic_entropy_reduction` (Expected Predictive Information Gain / Shannon entropy reduction)
  - `structural_hole_bridge_score` (Ronald Burt's network constraint reduction over entity graph)
  - `downstream_lineage_impact` (transitive dependent analytical runs, syntheses, and hypotheses)
  - `preservation_urgency` (fragility of witness media, oral histories, and degraded OCR)

Hard Ethical Invariant:
  Never accepts or uses demographic group weights or victim-count "importance" weights to rank
  human worth (`PriorityEthicsViolationError`).
"""

from __future__ import annotations

import hashlib
import math
import uuid
from collections import deque
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

from sqlalchemy import select
from sqlalchemy.orm import Session

from sonderance.kernel.epistemic import (
    EpistemicRelationType,
    EpistemicStateVector,
    EvidenceStance,
    EvidentiaryStatus,
    Polarity,
    PublicationState,
    RiskTier,
    SpatialPrecision,
)
from sonderance.kernel.ids import ArkObjectKind, mint_ark
from sonderance.kernel.lineage import count_independent_provenance_chains
from sonderance.kernel.models import (
    Assertion,
    AssertionEvidenceLink,
    AssertionRevision,
    ConnectionHypothesisRecord,
    Entity,
    EvidenceSpan,
    HistoricalRelationship,
    IdentityAssertion,
    LineageEdge,
    LineageNode,
    Place,
    PlaceLocation,
    ResearchTask,
    SourceArtifact,
)


class KnowledgeGapCategory(StrEnum):
    """Canonical 5-class taxonomy of actionable archival and analytical knowledge gaps."""

    UNRESOLVED_FACTUAL_CONTRADICTION = "UNRESOLVED_FACTUAL_CONTRADICTION"
    SINGLE_SOURCE_UNCORROBORATED_CLAIM = "SINGLE_SOURCE_UNCORROBORATED_CLAIM"
    AMBIGUOUS_ENTITY_LINKAGE = "AMBIGUOUS_ENTITY_LINKAGE"
    UNLOCATED_OR_COARSE_GEOGRAPHY = "UNLOCATED_OR_COARSE_GEOGRAPHY"
    DOCUMENTED_ARCHIVAL_SILENCE_FOLLOWUP = "DOCUMENTED_ARCHIVAL_SILENCE_FOLLOWUP"


class PriorityEthicsViolationError(ValueError):
    """Raised if caller attempts to weight research priority by demographics, victim counts,
    or human-worth rankings in violation of Sonderance ethical invariants.
    """


ALLOWED_PRIORITY_FACTOR_KEYS = frozenset(
    {
        "epistemic_entropy_reduction",
        "structural_hole_bridge_score",
        "downstream_lineage_impact",
        "preservation_urgency",
    }
)

DEFAULT_PRIORITY_WEIGHTS: dict[str, float] = {
    "epistemic_entropy_reduction": 0.40,
    "structural_hole_bridge_score": 0.25,
    "downstream_lineage_impact": 0.20,
    "preservation_urgency": 0.15,
}

_PROHIBITED_ETHICAL_SUBSTRINGS = (
    "demographic",
    "race",
    "racial",
    "ethnic",
    "ethnicity",
    "religion",
    "religious",
    "gender",
    "sex",
    "nationality",
    "caste",
    "tribe",
    "tribal",
    "indigenous",
    "minority",
    "majority",
    "group_weight",
    "victim",
    "casualty",
    "casualties",
    "fatality",
    "fatalities",
    "death_toll",
    "body_count",
    "human_worth",
    "person_worth",
    "person_importance",
    "elite",
    "wealth",
    "fame",
    "celebrity",
    "popularity",
    "upvote",
    "karma",
)

_COARSE_OR_UNLOCATED_PRECISIONS = frozenset(
    {
        SpatialPrecision.UNLOCATED_ATTESTED_TOPONYM.value,
        SpatialPrecision.LOCATION_UNKNOWN.value,
        SpatialPrecision.HISTORICAL_POLITY_OR_TERRITORY.value,
        SpatialPrecision.COUNTY_OR_ADMIN_DISTRICT_POLYGON.value,
    }
)

_AMBIGUOUS_IDENTITY_STATUSES = frozenset(
    {
        "PROBABLE_MATCH",
        "PROBABLE_COREFERENCE",
        "AMBIGUOUS_CANDIDATE",
        "PENDING_REVIEW",
    }
)


@dataclass(frozen=True, slots=True)
class _DetectedGap:
    dedup_key: str
    gap_category: KnowledgeGapCategory
    title: str
    description: str
    target_entity_id: uuid.UUID | None
    target_assertion_id: uuid.UUID | None
    secondary_entity_id: uuid.UUID | None
    required_expertise_tags: list[str]
    epistemic_entropy_reduction: float
    preservation_urgency: float


def validate_priority_weights(
    scoring_weights: Mapping[str, float] | None,
) -> dict[str, float]:
    """Enforce hard ethical invariants on research prioritization factor weights."""
    if scoring_weights is None:
        return dict(DEFAULT_PRIORITY_WEIGHTS)

    resolved = dict(DEFAULT_PRIORITY_WEIGHTS)
    for raw_key, raw_val in scoring_weights.items():
        key_norm = str(raw_key).strip().lower()
        if any(tok in key_norm for tok in _PROHIBITED_ETHICAL_SUBSTRINGS):
            raise PriorityEthicsViolationError(
                f"Prohibited priority ranking key {raw_key!r}: Sonderance strictly forbids "
                "demographic group weights, victim-count thresholds, popularity metrics, or "
                "rankings of human worth."
            )
        if raw_key not in ALLOWED_PRIORITY_FACTOR_KEYS:
            raise PriorityEthicsViolationError(
                f"Unrecognized or non-epistemic priority factor key {raw_key!r}; allowed "
                f"factors are {sorted(ALLOWED_PRIORITY_FACTOR_KEYS)}."
            )
        val = float(raw_val)
        if not math.isfinite(val) or val < 0.0:
            raise ValueError(f"Priority weight for {raw_key!r} must be finite and >= 0.0.")
        resolved[raw_key] = val

    total = sum(resolved.values())
    if total <= 0.0:
        raise ValueError("At least one priority factor weight must be > 0.0.")
    return resolved


def _binary_shannon_entropy(prob: float) -> float:
    """Compute binary Shannon entropy H_2(p) in [0.0, 1.0] bits."""
    p = max(1e-6, min(1.0 - 1e-6, prob))
    return float(-(p * math.log2(p) + (1.0 - p) * math.log2(1.0 - p)))


def _build_entity_adjacency(session: Session) -> dict[uuid.UUID, dict[uuid.UUID, float]]:
    """Build symmetric undirected weighted adjacency map over non-tombstoned entities."""
    valid_ent_ids = set(
        session.scalars(select(Entity.id).where(Entity.tombstoned_at.is_(None))).all()
    )
    adj: dict[uuid.UUID, dict[uuid.UUID, float]] = {eid: {} for eid in valid_ent_ids}

    def _add_tie(u: uuid.UUID, v: uuid.UUID, weight: float = 1.0) -> None:
        if u == v or u not in adj or v not in adj:
            return
        adj[u][v] = adj[u].get(v, 0.0) + weight
        adj[v][u] = adj[v].get(u, 0.0) + weight

    for rel in session.scalars(select(HistoricalRelationship)).all():
        _add_tie(rel.from_entity_id, rel.to_entity_id, 1.0)

    pub_bin_asrts = session.scalars(
        select(Assertion).where(
            Assertion.object_entity_id.is_not(None),
            Assertion.tombstoned_at.is_(None),
            Assertion.publication_state.in_(
                [PublicationState.PUBLISHED.value, PublicationState.IN_REVIEW.value]
            ),
        )
    ).all()
    for asrt in pub_bin_asrts:
        if asrt.object_entity_id is not None:
            _add_tie(asrt.subject_entity_id, asrt.object_entity_id, 1.0)

    return adj


def _compute_burt_bridge_score(
    adj: dict[uuid.UUID, dict[uuid.UUID, float]],
    entity_id: uuid.UUID | None,
    secondary_entity_id: uuid.UUID | None = None,
) -> float:
    """Compute Ronald Burt's structural hole bridge score in [0.0, 1.0].

    - For single entity `i` with degree >= 2, Burt's network constraint is:
        C_i = sum_j (p_{ij} + sum_{q != i, j} p_{iq} p_{qj})^2
      where low constraint (high `1 - C_i`) identifies actors/events bridging otherwise
      disconnected clusters without redundant triadic closure.
    - For an ambiguous entity pair `(i, k)`, measures neighborhood non-overlap (`1 - Jaccard`)
      so resolving a cross-collection bridge link receives maximum structural hole bonus.
    """
    if entity_id is not None and secondary_entity_id is not None:
        n_left = set(adj.get(entity_id, {}).keys()) - {secondary_entity_id}
        n_right = set(adj.get(secondary_entity_id, {}).keys()) - {entity_id}
        union = n_left | n_right
        if not union:
            return 0.65  # Isolated cross-record pair awaiting first graph bridge
        jaccard = len(n_left & n_right) / len(union)
        return round(max(0.0, min(1.0, 0.35 + 0.65 * (1.0 - jaccard))), 6)

    if entity_id is None or entity_id not in adj:
        return 0.25

    neighbors = adj[entity_id]
    deg = len(neighbors)
    if deg == 0:
        # Under-documented isolated vertex (archival bottleneck)
        return 0.45
    if deg == 1:
        return 0.35

    # Normalize proportional tie strengths p_{uv} for ego and its alters
    def _prop_weights(u: uuid.UUID) -> dict[uuid.UUID, float]:
        nbrs = adj.get(u, {})
        tot = sum(nbrs.values())
        if tot <= 0.0:
            return {}
        return {v: w / tot for v, w in nbrs.items()}

    p_i = _prop_weights(entity_id)
    p_alters = {q: _prop_weights(q) for q in neighbors}

    constraint = 0.0
    for j, p_ij in p_i.items():
        indirect = 0.0
        for q, p_iq in p_i.items():
            if q == j:
                continue
            indirect += p_iq * p_alters[q].get(j, 0.0)
        constraint += (p_ij + indirect) ** 2

    # Burt's constraint can slightly exceed 1.0 in small dyads/triads; clamp 1 - C_i into [0.05, 1.0]
    bridge_score = max(0.05, min(1.0, 1.0 - constraint))
    return round(bridge_score, 6)


def _count_downstream_lineage_dependents(
    session: Session,
    *,
    assertion_id: uuid.UUID | None,
    entity_id: uuid.UUID | None,
) -> tuple[int, float]:
    """Count transitive downstream dependents (`AnalyticalRun`, `SynthesisArtifact`,
    `ForecastRegistration`, `ConnectionHypothesisRecord`) and return `(raw_count, impact_score)`.
    """
    seed_nodes: list[LineageNode] = []
    if assertion_id is not None:
        n_asrt = session.scalar(
            select(LineageNode).where(
                LineageNode.node_kind == "ASSERTION",
                LineageNode.object_id == assertion_id,
            )
        )
        if n_asrt is not None:
            seed_nodes.append(n_asrt)
    if entity_id is not None:
        n_ent = session.scalar(
            select(LineageNode).where(
                LineageNode.node_kind == "ENTITY",
                LineageNode.object_id == entity_id,
            )
        )
        if n_ent is not None:
            seed_nodes.append(n_ent)

    visited_lnodes: set[uuid.UUID] = {n.id for n in seed_nodes}
    queue: deque[uuid.UUID] = deque(visited_lnodes)
    dependent_objects: set[tuple[str, str]] = set()

    while queue:
        curr_id = queue.popleft()
        edges = session.scalars(
            select(LineageEdge).where(LineageEdge.upstream_node_id == curr_id)
        ).all()
        for edge in edges:
            if edge.downstream_node_id not in visited_lnodes:
                visited_lnodes.add(edge.downstream_node_id)
                dnode = session.get(LineageNode, edge.downstream_node_id)
                if dnode is not None:
                    dependent_objects.add((dnode.node_kind, str(dnode.object_id)))
                    queue.append(dnode.id)

    # Also check ConnectionHypothesisRecords referencing assertion_id or entity_id directly
    for hyp in session.scalars(select(ConnectionHypothesisRecord)).all():
        asrt_match = assertion_id is not None and (
            str(assertion_id) in hyp.supporting_assertion_ids_json
            or str(assertion_id) in hyp.contradicting_assertion_ids_json
        )
        ent_match = entity_id is not None and entity_id in (hyp.from_entity_id, hyp.to_entity_id)
        if asrt_match or ent_match:
            dependent_objects.add(("HYPOTHESIS", str(hyp.id)))

    dep_count = len(dependent_objects)
    # Smooth diminishing-returns score in [0.0, 1.0]: 0 -> 0.0, 1 -> 0.50, 3 -> 0.75, 7+ -> ~0.90+
    impact_score = round(1.0 - (1.0 / (1.0 + dep_count)), 6)
    return dep_count, impact_score


def _estimate_assertion_urgency(
    session: Session,
    asrt: Assertion,
    rev: AssertionRevision,
) -> tuple[float, list[str]]:
    """Estimate archival preservation urgency and required specialist skill tags (never demographics)."""
    urgency = 0.25
    tags: set[str] = {"archival_verification"}

    if asrt.risk_tier == RiskTier.R2_SENSITIVE_TRAUMA_OR_CULTURAL.value:
        urgency = max(urgency, 0.70)
        tags.add("community_stewardship_protocol")
    if rev.evidentiary_status == EvidentiaryStatus.RETROSPECTIVE_TESTIMONY_OR_MEMOIR.value:
        urgency = max(urgency, 0.85)
        tags.add("oral_history_preservation")

    links = session.scalars(
        select(AssertionEvidenceLink).where(
            AssertionEvidenceLink.assertion_revision_id == rev.id
        )
    ).all()
    for lnk in links:
        sp = session.get(EvidenceSpan, lnk.evidence_span_id)
        if sp is None:
            continue
        if sp.is_uncertain_transcription:
            urgency = max(urgency, 0.65)
            tags.add("paleography_and_ocr_audit")
        src = session.get(SourceArtifact, sp.source_id)
        if src is not None:
            if src.language_code != "en":
                tags.add(f"historical_translation_{src.language_code}")
                urgency = max(urgency, 0.60)
            if src.ocr_legibility_score is not None and src.ocr_legibility_score < 0.75:
                urgency = max(urgency, 0.70)
                tags.add("degraded_microfilm_inspection")

    return round(min(1.0, urgency), 6), sorted(tags)


def scan_knowledge_gaps_and_prioritize_tasks(
    session: Session,
    *,
    scoring_weights: Mapping[str, float] | None = None,
    persist: bool = True,
    naan: str = "99999",
    shoulder: str = "sond",
) -> list[ResearchTask]:
    """Scan the live knowledge kernel for all 5 missing-knowledge categories, score each
    via EPIG + Burt structural hole bridge centrality + downstream lineage impact +
    preservation urgency, enforce ethical anti-worth invariants, and persist `ResearchTask`
    records idempotently.
    """
    weights = validate_priority_weights(scoring_weights)
    adj = _build_entity_adjacency(session)
    detected_gaps: list[_DetectedGap] = []
    seen_dedup_keys: set[str] = set()

    def _register_gap(gap: _DetectedGap) -> None:
        if gap.dedup_key not in seen_dedup_keys:
            seen_dedup_keys.add(gap.dedup_key)
            detected_gaps.append(gap)

    active_assertions = session.scalars(
        select(Assertion).where(
            Assertion.tombstoned_at.is_(None),
            Assertion.publication_state.in_(
                [
                    PublicationState.PUBLISHED.value,
                    PublicationState.IN_REVIEW.value,
                    PublicationState.DRAFT_QUARANTINE.value,
                ]
            ),
        )
    ).all()

    rev_map: dict[uuid.UUID, AssertionRevision] = {}
    by_subj_pred: dict[tuple[uuid.UUID, str], list[tuple[Assertion, AssertionRevision]]] = {}

    for asrt in active_assertions:
        if asrt.current_revision_id is None:
            continue
        rev = session.get(AssertionRevision, asrt.current_revision_id)
        if rev is None:
            continue
        rev_map[asrt.id] = rev
        if asrt.publication_state in {
            PublicationState.PUBLISHED.value,
            PublicationState.IN_REVIEW.value,
        }:
            by_subj_pred.setdefault((asrt.subject_entity_id, asrt.predicate), []).append(
                (asrt, rev)
            )

    # -----------------------------------------------------------------------
    # Gap 1: UNRESOLVED_FACTUAL_CONTRADICTION
    # -----------------------------------------------------------------------
    contradicted_asrt_ids: set[uuid.UUID] = set()

    # 1a. Assertions carrying CONTRADICTS evidence spans or contradicting_assertion_count > 0
    for asrt in active_assertions:
        rev = rev_map.get(asrt.id)
        if rev is None:
            continue
        links = session.scalars(
            select(AssertionEvidenceLink).where(
                AssertionEvidenceLink.assertion_revision_id == rev.id
            )
        ).all()
        con_count = sum(1 for lnk in links if lnk.stance == EvidenceStance.CONTRADICTS.value)
        sup_count = sum(1 for lnk in links if lnk.stance == EvidenceStance.SUPPORTS.value)
        vec_con = int(
            rev.epistemic_vector_json.get("corroboration_profile", {}).get(
                "contradicting_assertion_count", 0
            )
        )
        if con_count > 0 or vec_con > 0:
            contradicted_asrt_ids.add(asrt.id)
            balance_p = (sup_count + 1.0) / (sup_count + con_count + vec_con + 2.0)
            epig = max(0.80, _binary_shannon_entropy(balance_p))
            urgency, tags = _estimate_assertion_urgency(session, asrt, rev)
            tags = sorted({*tags, "contradiction_adjudication", "source_genealogy"})
            _register_gap(
                _DetectedGap(
                    dedup_key=f"contradiction:asrt:{asrt.id}",
                    gap_category=KnowledgeGapCategory.UNRESOLVED_FACTUAL_CONTRADICTION,
                    title=f"Adjudicate conflicting primary evidence on {asrt.ark_id} ({asrt.predicate})",
                    description=(
                        f"Assertion '{rev.summary_statement}' ({rev.valid_edtf}) carries "
                        f"{con_count} contradicting span(s) and {vec_con} competing assertion(s). "
                        "Inspect primary-source denominators, timestamps, and provenance chains."
                    ),
                    target_entity_id=asrt.subject_entity_id,
                    target_assertion_id=asrt.id,
                    secondary_entity_id=asrt.object_entity_id,
                    required_expertise_tags=tags,
                    epistemic_entropy_reduction=round(epig, 6),
                    preservation_urgency=urgency,
                )
            )

    # 1b. HistoricalRelationship explicit GENUINE_FACTUAL_CONTRADICTION or competing_assertion_id
    contradiction_rels = session.scalars(
        select(HistoricalRelationship).where(
            (
                HistoricalRelationship.epistemic_relation_type
                == EpistemicRelationType.GENUINE_FACTUAL_CONTRADICTION.value
            )
            | HistoricalRelationship.competing_assertion_id.is_not(None)
        )
    ).all()
    for crel in contradiction_rels:
        target_asrt_id = crel.backing_assertion_id or crel.competing_assertion_id
        if target_asrt_id is not None and target_asrt_id in contradicted_asrt_ids:
            continue
        if target_asrt_id is not None:
            contradicted_asrt_ids.add(target_asrt_id)
        _register_gap(
            _DetectedGap(
                dedup_key=f"contradiction:rel:{crel.id}",
                gap_category=KnowledgeGapCategory.UNRESOLVED_FACTUAL_CONTRADICTION,
                title=f"Resolve disputed historical relationship ({crel.relation_type})",
                description=(
                    f"Explicit {crel.epistemic_relation_type or 'COMPETING_CLAIM'} recorded on "
                    f"{crel.ark_id}: {crel.rationale}"
                ),
                target_entity_id=crel.from_entity_id,
                target_assertion_id=target_asrt_id,
                secondary_entity_id=crel.to_entity_id,
                required_expertise_tags=["contradiction_adjudication", "archival_verification"],
                epistemic_entropy_reduction=0.92,
                preservation_urgency=0.45,
            )
        )

    # 1c. Opposing polarities on identical (subject_entity_id, predicate)
    for (subj_id, pred), group in by_subj_pred.items():
        if len(group) >= 2:
            pols = {r.polarity for _, r in group}
            if Polarity.AFFIRMED.value in pols and Polarity.EXPLICITLY_NEGATED.value in pols:
                lead_asrt, lead_rev = group[0]
                if lead_asrt.id not in contradicted_asrt_ids:
                    contradicted_asrt_ids.add(lead_asrt.id)
                    urgency, tags = _estimate_assertion_urgency(session, lead_asrt, lead_rev)
                    _register_gap(
                        _DetectedGap(
                            dedup_key=f"contradiction:polarity:{subj_id}:{pred}",
                            gap_category=KnowledgeGapCategory.UNRESOLVED_FACTUAL_CONTRADICTION,
                            title=f"Opposing AFFIRMED vs. EXPLICITLY_NEGATED assertions on '{pred}'",
                            description=(
                                f"Multiple active assertions on subject {subj_id} assert mutually "
                                f"exclusive polarities for predicate '{pred}'."
                            ),
                            target_entity_id=subj_id,
                            target_assertion_id=lead_asrt.id,
                            secondary_entity_id=lead_asrt.object_entity_id,
                            required_expertise_tags=sorted({*tags, "contradiction_adjudication"}),
                            epistemic_entropy_reduction=0.95,
                            preservation_urgency=urgency,
                        )
                    )

    # -----------------------------------------------------------------------
    # Gap 2 & Gap 5: SINGLE_SOURCE_UNCORROBORATED_CLAIM & DOCUMENTED_ARCHIVAL_SILENCE_FOLLOWUP
    # -----------------------------------------------------------------------
    for asrt in active_assertions:
        rev = rev_map.get(asrt.id)
        if rev is None:
            continue

        # Gap 5: DOCUMENTED_ARCHIVAL_SILENCE_FOLLOWUP
        if rev.polarity == Polarity.DOCUMENTED_ABSENCE_OF_EVIDENCE.value:
            scope = (
                rev.epistemic_vector_json.get("corroboration_profile", {}).get(
                    "absence_of_evidence_scope"
                )
                or "audited primary fonds"
            )
            urgency, tags = _estimate_assertion_urgency(session, asrt, rev)
            tags = sorted({*tags, "archival_silence_followup", "multilingual_press_search"})
            _register_gap(
                _DetectedGap(
                    dedup_key=f"silence:asrt:{asrt.id}",
                    gap_category=KnowledgeGapCategory.DOCUMENTED_ARCHIVAL_SILENCE_FOLLOWUP,
                    title=f"Follow up documented archival silence on {asrt.predicate} ({rev.valid_edtf})",
                    description=(
                        f"Documented absence of evidence recorded within scope '{scope}'. "
                        "Search adjacent repositories (vernacular/multilingual community newspapers, "
                        "fraternal/church registers, county coroner/municipal dockets, and family oral histories)."
                    ),
                    target_entity_id=asrt.subject_entity_id,
                    target_assertion_id=asrt.id,
                    secondary_entity_id=asrt.object_entity_id,
                    required_expertise_tags=tags,
                    epistemic_entropy_reduction=0.78,
                    preservation_urgency=max(urgency, 0.55),
                )
            )
            continue

        # Gap 2: SINGLE_SOURCE_UNCORROBORATED_CLAIM (independent_provenance_chain_count < 2)
        if asrt.publication_state not in {
            PublicationState.PUBLISHED.value,
            PublicationState.IN_REVIEW.value,
        }:
            continue

        sup_span_ids = list(
            session.scalars(
                select(AssertionEvidenceLink.evidence_span_id).where(
                    AssertionEvidenceLink.assertion_revision_id == rev.id,
                    AssertionEvidenceLink.stance == EvidenceStance.SUPPORTS.value,
                )
            ).all()
        )
        live_chains = count_independent_provenance_chains(session, sup_span_ids)
        vec = EpistemicStateVector.model_validate(rev.epistemic_vector_json)
        recorded_chains = vec.corroboration_profile.independent_provenance_chain_count
        effective_chains = max(live_chains, recorded_chains) if sup_span_ids else recorded_chains
        if sup_span_ids:
            # Live genealogical root check catches wire-reprint inflation!
            effective_chains = live_chains

        if (
            effective_chains < 2
            or rev.evidentiary_status == EvidentiaryStatus.SINGLE_SOURCE_UNCORROBORATED.value
        ):
            urgency, tags = _estimate_assertion_urgency(session, asrt, rev)
            tags = sorted({*tags, "independent_source_corroboration"})
            epig = 0.72 if effective_chains == 0 else 0.62
            _register_gap(
                _DetectedGap(
                    dedup_key=f"uncorroborated:asrt:{asrt.id}",
                    gap_category=KnowledgeGapCategory.SINGLE_SOURCE_UNCORROBORATED_CLAIM,
                    title=f"Seek independent archival corroboration for {asrt.ark_id} ({asrt.predicate})",
                    description=(
                        f"Assertion '{rev.summary_statement}' currently rests on "
                        f"{effective_chains} independent genealogical provenance chain(s) "
                        f"across {len(sup_span_ids)} span(s). Locate an independent witness repository."
                    ),
                    target_entity_id=asrt.subject_entity_id,
                    target_assertion_id=asrt.id,
                    secondary_entity_id=asrt.object_entity_id,
                    required_expertise_tags=tags,
                    epistemic_entropy_reduction=epig,
                    preservation_urgency=urgency,
                )
            )

    # -----------------------------------------------------------------------
    # Gap 3: AMBIGUOUS_ENTITY_LINKAGE (`PROBABLE_MATCH` IdentityAssertion awaiting review)
    # -----------------------------------------------------------------------
    ambiguous_links = session.scalars(
        select(IdentityAssertion).where(
            IdentityAssertion.link_status.in_(_AMBIGUOUS_IDENTITY_STATUSES),
            IdentityAssertion.reviewed_by.is_(None),
        )
    ).all()
    for id_link in ambiguous_links:
        left_ent = session.get(Entity, id_link.left_entity_id)
        right_ent = session.get(Entity, id_link.right_entity_id)
        if (
            left_ent is None
            or right_ent is None
            or left_ent.tombstoned_at is not None
            or right_ent.tombstoned_at is not None
        ):
            continue
        post_p = (
            id_link.posterior_probability
            if id_link.posterior_probability is not None
            else 0.65
        )
        epig = max(0.55, _binary_shannon_entropy(post_p))
        _register_gap(
            _DetectedGap(
                dedup_key=f"identity_link:{id_link.id}",
                gap_category=KnowledgeGapCategory.AMBIGUOUS_ENTITY_LINKAGE,
                title=(
                    f"Adjudicate {id_link.link_status} identity link: "
                    f"{left_ent.canonical_label} <-> {right_ent.canonical_label}"
                ),
                description=(
                    f"Probabilistic record linkage ({id_link.link_status}, posterior={post_p:.2f}) "
                    f"between {left_ent.ark_id} and {right_ent.ark_id} awaits human prosopographical "
                    "verification (vital records, city directories, WRA/INS case files, or household co-residence)."
                ),
                target_entity_id=left_ent.id,
                target_assertion_id=None,
                secondary_entity_id=right_ent.id,
                required_expertise_tags=[
                    "prosopography_record_linkage",
                    "archival_genealogy",
                ],
                epistemic_entropy_reduction=round(epig, 6),
                preservation_urgency=0.40,
            )
        )

    # -----------------------------------------------------------------------
    # Gap 4: UNLOCATED_OR_COARSE_GEOGRAPHY
    # -----------------------------------------------------------------------
    for pl in session.scalars(select(Place)).all():
        locs = session.scalars(
            select(PlaceLocation).where(PlaceLocation.place_id == pl.id)
        ).all()
        is_unlocated_or_coarse = False
        worst_precision = SpatialPrecision.LOCATION_UNKNOWN.value
        max_radius: float | None = None

        if not locs:
            is_unlocated_or_coarse = True
        else:
            for loc in locs:
                if (
                    loc.spatial_precision in _COARSE_OR_UNLOCATED_PRECISIONS
                    or loc.latitude is None
                    or loc.longitude is None
                    or (
                        loc.uncertainty_radius_meters is not None
                        and loc.uncertainty_radius_meters >= 25_000.0
                    )
                ):
                    is_unlocated_or_coarse = True
                    worst_precision = loc.spatial_precision
                    max_radius = loc.uncertainty_radius_meters
                    break

        if not is_unlocated_or_coarse:
            continue

        # Attach referencing assertion/entity if any active assertion uses this Place
        ref_asrt = session.scalar(
            select(Assertion)
            .where(
                Assertion.place_id == pl.id,
                Assertion.tombstoned_at.is_(None),
            )
            .limit(1)
        )
        epig_geo = (
            0.70
            if worst_precision
            in {
                SpatialPrecision.UNLOCATED_ATTESTED_TOPONYM.value,
                SpatialPrecision.LOCATION_UNKNOWN.value,
            }
            else 0.48
        )
        radius_note = (
            f", uncertainty_radius={max_radius:.0f}m" if max_radius is not None else ""
        )
        _register_gap(
            _DetectedGap(
                dedup_key=f"geography:place:{pl.id}",
                gap_category=KnowledgeGapCategory.UNLOCATED_OR_COARSE_GEOGRAPHY,
                title=f"Georeference historical toponym '{pl.canonical_name}' ({worst_precision})",
                description=(
                    f"Place {pl.ark_id} ('{pl.canonical_name}') has spatial precision "
                    f"{worst_precision}{radius_note}. Consult Sanborn fire insurance maps, "
                    "GLO land plats, county cadastral surveys, or historical gazetteers."
                ),
                target_entity_id=ref_asrt.subject_entity_id if ref_asrt else None,
                target_assertion_id=ref_asrt.id if ref_asrt else None,
                secondary_entity_id=None,
                required_expertise_tags=["historical_gis", "gazetteer_curation"],
                epistemic_entropy_reduction=epig_geo,
                preservation_urgency=0.35,
            )
        )

    # -----------------------------------------------------------------------
    # Compute Transparent Multi-Factor Priority & Idempotently Persist Tasks
    # -----------------------------------------------------------------------
    tasks_out: list[ResearchTask] = []

    for gap in detected_gaps:
        bridge_score = _compute_burt_bridge_score(
            adj,
            gap.target_entity_id,
            gap.secondary_entity_id,
        )
        dep_count, lineage_impact = _count_downstream_lineage_dependents(
            session,
            assertion_id=gap.target_assertion_id,
            entity_id=gap.target_entity_id,
        )

        priority_score = round(
            weights["epistemic_entropy_reduction"] * gap.epistemic_entropy_reduction
            + weights["structural_hole_bridge_score"] * bridge_score
            + weights["downstream_lineage_impact"] * lineage_impact
            + weights["preservation_urgency"] * gap.preservation_urgency,
            6,
        )

        breakdown: dict[str, float] = {
            "epistemic_entropy_reduction": round(gap.epistemic_entropy_reduction, 6),
            "structural_hole_bridge_score": round(bridge_score, 6),
            "downstream_lineage_impact": round(lineage_impact, 6),
            "downstream_dependent_count": float(dep_count),
            "preservation_urgency": round(gap.preservation_urgency, 6),
            "total_priority_score": priority_score,
        }

        slug_digest = hashlib.sha256(gap.dedup_key.encode("utf-8")).hexdigest()[:16]
        cat_slug = gap.gap_category.value.lower().replace("_", "-")[:28]
        task_ark = mint_ark(
            ArkObjectKind.TASK, f"{cat_slug}-{slug_digest}", naan=naan, shoulder=shoulder
        )

        existing = session.scalar(
            select(ResearchTask).where(ResearchTask.ark_id == task_ark)
        )
        if existing is not None:
            existing.title = gap.title
            existing.description = gap.description
            existing.target_entity_id = gap.target_entity_id
            existing.target_assertion_id = gap.target_assertion_id
            existing.required_expertise_tags_json = gap.required_expertise_tags
            existing.priority_score = priority_score
            existing.priority_breakdown_json = breakdown
            tasks_out.append(existing)
        else:
            task_row = ResearchTask(
                ark_id=task_ark,
                gap_category=gap.gap_category.value,
                title=gap.title,
                description=gap.description,
                target_entity_id=gap.target_entity_id,
                target_assertion_id=gap.target_assertion_id,
                required_expertise_tags_json=gap.required_expertise_tags,
                priority_score=priority_score,
                priority_breakdown_json=breakdown,
                status="OPEN",
            )
            if persist:
                session.add(task_row)
            tasks_out.append(task_row)

    if persist:
        session.flush()

    tasks_out.sort(key=lambda t: (-t.priority_score, t.ark_id))
    return tasks_out
