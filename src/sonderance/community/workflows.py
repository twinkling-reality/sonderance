"""Risk-Tiered Collective Intelligence Workflows, Independent Review Quorums,
Versioned Assertion Lifecycle (`v1` -> `v2` + Lineage Stale Propagation),
Plural Scholarly Disagreement Preservation, and R3 Contemporary Case Firewalls.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from sonderance.community.attestation import (
    GovernanceAttestationAction,
    GovernanceAuditEventType,
    GovernanceWorkflowError,
    OrcidValidationError,
    StewardAttestationEnvelope,
    StewardAttestationError,
    StewardAttestationMode,
    append_governance_audit_event,
    normalize_and_validate_orcid,
    verify_steward_attestation,
)
from sonderance.config import Settings, get_settings
from sonderance.kernel.edtf import parse_edtf
from sonderance.kernel.epistemic import (
    CorroborationProfile,
    EpistemicRelationType,
    EpistemicStateVector,
    EvidenceStance,
    EvidentiaryStatus,
    ExtractionCalibration,
    ExtractionOriginMode,
    HumanReviewStatus,
    LegalOutcome,
    Polarity,
    PublicationState,
    RelationshipSemantics,
    RiskTier,
)
from sonderance.kernel.ids import (
    ArkObjectKind,
    canonical_sha256,
    generate_record_salt,
    mint_ark,
    new_uuid7,
    salted_envelope_commitment,
)
from sonderance.kernel.lineage import (
    count_independent_provenance_chains,
    propagate_stale_dependency,
    register_lineage_node,
)
from sonderance.kernel.models import (
    Assertion,
    AssertionEvidenceLink,
    AssertionRevision,
    CommunityNarrativeLayer,
    ContributionRecord,
    ContributionReview,
    Entity,
    EvidenceSpan,
    HistoricalRelationship,
    LineageNode,
    R3ContemporaryCaseEnvelope,
    ResearchTask,
    StewardIdentity,
)


class ContributionType(StrEnum):
    """All 19 canonical structured community and specialist contribution types."""

    EVIDENCE_SUBMISSION = "EVIDENCE_SUBMISSION"
    SOURCE_DISCOVERY = "SOURCE_DISCOVERY"
    TRANSCRIPTION = "TRANSCRIPTION"
    TRANSLATION = "TRANSLATION"
    ENTITY_CORRECTION = "ENTITY_CORRECTION"
    HISTORICAL_CONTEXTUALIZATION = "HISTORICAL_CONTEXTUALIZATION"
    RELATIONSHIP_PROPOSAL = "RELATIONSHIP_PROPOSAL"
    CONTRADICTION_REPORT = "CONTRADICTION_REPORT"
    TESTIMONY_SUBMISSION = "TESTIMONY_SUBMISSION"
    FAMILY_HISTORY_PRESERVATION = "FAMILY_HISTORY_PRESERVATION"
    RESEARCH_QUESTION_SUBMISSION = "RESEARCH_QUESTION_SUBMISSION"
    DATASET_CONTRIBUTION = "DATASET_CONTRIBUTION"
    STATISTICAL_INVESTIGATION = "STATISTICAL_INVESTIGATION"
    REPRODUCIBILITY_REVIEW = "REPRODUCIBILITY_REVIEW"
    METHODOLOGICAL_CRITICISM = "METHODOLOGICAL_CRITICISM"
    HISTORICAL_INTERPRETATION = "HISTORICAL_INTERPRETATION"
    EXPERT_VERIFICATION = "EXPERT_VERIFICATION"
    APPEAL = "APPEAL"
    CORRECTION_REQUEST = "CORRECTION_REQUEST"


class ReviewDecision(StrEnum):
    """Structured evidentiary review decisions (never unweighted crowd upvotes)."""

    APPROVE = "APPROVE"
    DISPUTE = "DISPUTE"
    REQUEST_CHANGES = "REQUEST_CHANGES"
    REJECT = "REJECT"
    REJECT_FABRICATION = "REJECT_FABRICATION"


class SelfReviewForbiddenError(GovernanceWorkflowError):
    """Raised when a contributor attempts to review or approve their own submission/assertion."""


class DuplicateReviewError(GovernanceWorkflowError):
    """Raised when the same reviewer submits more than one review on a contribution."""


class ConflictOfInterestError(GovernanceWorkflowError):
    """Raised when a reviewer has a declared or structural conflict of interest."""


class QuorumNotMetError(GovernanceWorkflowError):
    """Raised when attempting to incorporate a contribution without its RiskTier quorum."""


class FabricationBlockedError(GovernanceWorkflowError):
    """Raised when a contribution is blocked due to evidentiary rejection or proven fabrication."""


class R3FirewallViolationError(GovernanceWorkflowError):
    """Raised when an R3ContemporaryCaseEnvelope violates quadripartite legal/privacy invariants."""


_RISK_RANK: dict[str, int] = {
    RiskTier.R0_PUBLIC_ARCHIVAL.value: 0,
    RiskTier.R1_HISTORICAL_INTERPRETATION.value: 1,
    RiskTier.R2_SENSITIVE_TRAUMA_OR_CULTURAL.value: 2,
    RiskTier.R3_LIVING_PERSON_OR_ACTIVE_LEGAL.value: 3,
}

_DEFAULT_CONTRIBUTION_RISK: dict[ContributionType, RiskTier] = {
    ContributionType.EVIDENCE_SUBMISSION: RiskTier.R0_PUBLIC_ARCHIVAL,
    ContributionType.SOURCE_DISCOVERY: RiskTier.R0_PUBLIC_ARCHIVAL,
    ContributionType.TRANSCRIPTION: RiskTier.R0_PUBLIC_ARCHIVAL,
    ContributionType.TRANSLATION: RiskTier.R1_HISTORICAL_INTERPRETATION,
    ContributionType.ENTITY_CORRECTION: RiskTier.R1_HISTORICAL_INTERPRETATION,
    ContributionType.HISTORICAL_CONTEXTUALIZATION: RiskTier.R1_HISTORICAL_INTERPRETATION,
    ContributionType.RELATIONSHIP_PROPOSAL: RiskTier.R1_HISTORICAL_INTERPRETATION,
    ContributionType.CONTRADICTION_REPORT: RiskTier.R1_HISTORICAL_INTERPRETATION,
    ContributionType.TESTIMONY_SUBMISSION: RiskTier.R2_SENSITIVE_TRAUMA_OR_CULTURAL,
    ContributionType.FAMILY_HISTORY_PRESERVATION: RiskTier.R2_SENSITIVE_TRAUMA_OR_CULTURAL,
    ContributionType.RESEARCH_QUESTION_SUBMISSION: RiskTier.R0_PUBLIC_ARCHIVAL,
    ContributionType.DATASET_CONTRIBUTION: RiskTier.R1_HISTORICAL_INTERPRETATION,
    ContributionType.STATISTICAL_INVESTIGATION: RiskTier.R1_HISTORICAL_INTERPRETATION,
    ContributionType.REPRODUCIBILITY_REVIEW: RiskTier.R1_HISTORICAL_INTERPRETATION,
    ContributionType.METHODOLOGICAL_CRITICISM: RiskTier.R1_HISTORICAL_INTERPRETATION,
    ContributionType.HISTORICAL_INTERPRETATION: RiskTier.R1_HISTORICAL_INTERPRETATION,
    ContributionType.EXPERT_VERIFICATION: RiskTier.R1_HISTORICAL_INTERPRETATION,
    ContributionType.APPEAL: RiskTier.R1_HISTORICAL_INTERPRETATION,
    ContributionType.CORRECTION_REQUEST: RiskTier.R1_HISTORICAL_INTERPRETATION,
}

_DISQUALIFYING_COI_RE = re.compile(
    r"^(?:conflict\b|disqualif|undisclosed[_\s-]*conflict)|"
    r"\b(?:direct[_\s-]+financial[_\s-]+conflict|party[_\s-]+to[_\s-]+litigation|"
    r"co-?author[_\s-]+of[_\s-]+submission)\b",
    flags=re.IGNORECASE,
)

_HIDDEN_INJECTION_CHARS_RE = re.compile(r"[\u202a-\u202e\u2066-\u2069\U000e0000-\U000e007f]")

_UNQUALIFIED_FOR_HIGH_RISK_TAGS = frozenset({"R0_CROWD_ONLY", "UNQUALIFIED"})

_PLURAL_DISAGREEMENT_RELATIONS = frozenset(
    {
        EpistemicRelationType.INTERPRETIVE_FRAMING_DIVERGENCE.value,
        EpistemicRelationType.GENUINE_FACTUAL_CONTRADICTION.value,
    }
)

_POSITIVE_ADJUDICATED_OUTCOMES = frozenset(
    {
        LegalOutcome.CONVICTED.value,
        "CONVICTED_HATE_ENHANCEMENT",
        LegalOutcome.CIVIL_LIABLE.value,
        "CIVIL_LIABILITY_FOUND",
        LegalOutcome.COMMISSION_FINDING_CONFIRMED.value,
        LegalOutcome.REPARATION_OR_INDEMNITY_ENACTED.value,
    }
)


@dataclass(frozen=True, slots=True)
class AdjudicationOutcome:
    """Structured result of adjudicating and incorporating a community contribution."""

    contribution_id: uuid.UUID
    contribution_ark: str
    status: str
    effective_risk_tier: str
    required_approvals: int
    qualified_approval_count: int
    incorporated_object_ark: str | None = None
    plural_disagreement_preserved: bool = False
    dispute_relationship_ark: str | None = None
    stale_downstream_ids: list[uuid.UUID] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class AssertionRevisionOutcome:
    """Result of publishing or revising a versioned `Assertion`."""

    assertion: Assertion
    revision: AssertionRevision
    transition_path: tuple[str, ...]
    stale_downstream_object_ids: list[uuid.UUID] = field(default_factory=list)
    dispute_relationship: HistoricalRelationship | None = None


def _escalate_risk_tier(tiers: Sequence[str]) -> str:
    best = RiskTier.R0_PUBLIC_ARCHIVAL.value
    best_rank = 0
    for t in tiers:
        if t not in _RISK_RANK:
            raise GovernanceWorkflowError(f"Invalid RiskTier: {t!r}")
        r = _RISK_RANK[t]
        if r > best_rank:
            best = t
            best_rank = r
    return best


def required_quorum_for_risk_tier(risk_tier: RiskTier | str) -> int:
    """Return minimum independent qualified approvals required for `risk_tier`."""
    tier_val = risk_tier.value if isinstance(risk_tier, RiskTier) else str(risk_tier)
    if tier_val not in _RISK_RANK:
        raise GovernanceWorkflowError(f"Unsupported risk_tier: {tier_val!r}")
    if tier_val in {
        RiskTier.R0_PUBLIC_ARCHIVAL.value,
        RiskTier.R1_HISTORICAL_INTERPRETATION.value,
    }:
        return 1
    return 2


def _scan_payload_security(value: Any, *, allow_code: bool = False) -> None:
    if isinstance(value, Mapping):
        for k, v in value.items():
            k_norm = str(k).strip().lower()
            if not allow_code and k_norm in {"python_exec", "raw_exec_code", "pickle_bytes", "eval_expr"}:
                raise GovernanceWorkflowError(
                    f"Arbitrary executable code key {k!r} is strictly forbidden in contribution payloads."
                )
            _scan_payload_security(v, allow_code=allow_code)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _scan_payload_security(item, allow_code=allow_code)
    elif isinstance(value, str) and _HIDDEN_INJECTION_CHARS_RE.search(value):
        raise GovernanceWorkflowError(
            "Contribution payload contains hidden Unicode BiDi/Tag characters associated with prompt injection."
        )


def _extract_referenced_entity_risk_tiers(
    session: Session, payload: Mapping[str, Any]
) -> list[str]:
    tiers: list[str] = []
    entity_keys = (
        "subject_entity_id",
        "object_entity_id",
        "target_entity_id",
        "from_entity_id",
        "to_entity_id",
        "event_entity_id",
    )
    for key in entity_keys:
        raw_val = payload.get(key)
        if raw_val:
            try:
                eid = raw_val if isinstance(raw_val, uuid.UUID) else uuid.UUID(str(raw_val))
            except ValueError:
                continue
            ent = session.get(Entity, eid)
            if ent is not None:
                tiers.append(ent.risk_tier)
                if ent.is_living_person:
                    tiers.append(RiskTier.R3_LIVING_PERSON_OR_ACTIVE_LEGAL.value)

    asrt_keys = ("assertion_id", "target_assertion_id", "revise_assertion_id", "competing_with_assertion_id")
    for akey in asrt_keys:
        raw_aid = payload.get(akey)
        if raw_aid:
            try:
                aid = raw_aid if isinstance(raw_aid, uuid.UUID) else uuid.UUID(str(raw_aid))
            except ValueError:
                continue
            asrt = session.get(Assertion, aid)
            if asrt is not None:
                tiers.append(asrt.risk_tier)
    return tiers


def compute_contribution_payload_sha256(
    *,
    contribution_type: ContributionType | str,
    contributor_id: str,
    payload: Mapping[str, Any],
    research_task_id: uuid.UUID | None = None,
) -> str:
    """Compute deterministic canonical SHA-256 digest for `SUBMIT_CONTRIBUTION` attestations."""
    ctype_val = (
        contribution_type.value
        if isinstance(contribution_type, ContributionType)
        else str(contribution_type)
    )
    return canonical_sha256(
        {
            "contribution_type": ctype_val,
            "contributor_id": contributor_id.strip(),
            "research_task_id": str(research_task_id) if research_task_id is not None else None,
            "payload": dict(payload),
        }
    )


def compute_review_payload_sha256(
    *,
    contribution_id: uuid.UUID,
    reviewer_id: str,
    decision: ReviewDecision | str,
    evidentiary_rationale: str,
    preserve_as_plural_disagreement: bool = False,
) -> str:
    """Compute deterministic canonical SHA-256 digest for `SUBMIT_REVIEW` attestations."""
    dec_val = decision.value if isinstance(decision, ReviewDecision) else str(decision)
    return canonical_sha256(
        {
            "contribution_id": str(contribution_id),
            "reviewer_id": reviewer_id.strip(),
            "decision": dec_val,
            "evidentiary_rationale": evidentiary_rationale.strip(),
            "preserve_as_plural_disagreement": bool(preserve_as_plural_disagreement),
        }
    )


def compute_quorum_adjudication_payload_sha256(
    *,
    contribution_id: uuid.UUID,
    preserve_as_plural_disagreement: bool | None = None,
    epistemic_relation_type: EpistemicRelationType | str | None = None,
) -> str:
    """Compute deterministic canonical SHA-256 digest for `ADJUDICATE_QUORUM` attestations."""
    ep_val = (
        (
            epistemic_relation_type.value
            if isinstance(epistemic_relation_type, EpistemicRelationType)
            else str(epistemic_relation_type)
        )
        if epistemic_relation_type is not None
        else None
    )
    return canonical_sha256(
        {
            "contribution_id": str(contribution_id),
            "preserve_as_plural_disagreement": preserve_as_plural_disagreement,
            "epistemic_relation_type": ep_val,
        }
    )


def compute_assertion_revision_payload_sha256(
    *,
    assertion_id: uuid.UUID,
    updated_summary_statement: str,
    revised_by: str,
    change_rationale: str,
    updated_valid_edtf: str | None = None,
    supporting_evidence_span_ids: Sequence[uuid.UUID] | None = None,
    contradicting_evidence_span_ids: Sequence[uuid.UUID] | None = None,
    epistemic_effective_edtf: str | None = None,
) -> str:
    """Compute deterministic canonical SHA-256 digest for `REVISE_ASSERTION` attestations."""
    return canonical_sha256(
        {
            "assertion_id": str(assertion_id),
            "updated_summary_statement": updated_summary_statement.strip(),
            "revised_by": revised_by.strip(),
            "change_rationale": change_rationale.strip(),
            "updated_valid_edtf": updated_valid_edtf.strip() if updated_valid_edtf else None,
            "supporting_evidence_span_ids": (
                sorted(str(s) for s in supporting_evidence_span_ids)
                if supporting_evidence_span_ids is not None
                else None
            ),
            "contradicting_evidence_span_ids": (
                sorted(str(s) for s in contradicting_evidence_span_ids)
                if contradicting_evidence_span_ids is not None
                else None
            ),
            "epistemic_effective_edtf": epistemic_effective_edtf,
        }
    )


def _verify_or_enforce_workflow_attestation(
    session: Session,
    *,
    attestation: StewardAttestationEnvelope | None,
    expected_actor_id: str,
    expected_action: str,
    canonical_payload_sha256: str,
    alternate_payload_sha256s: Sequence[str] = (),
    accepted_target_identifiers: set[str] | None = None,
    settings: Settings | None = None,
) -> tuple[str, str | None, str | None, str]:
    """Verify an optional `StewardAttestationEnvelope` or enforce `require_steward_attestation`.

    Returns `(attestation_mode, signature_hex, signed_nonce, audited_payload_sha256)`.
    """
    if attestation is None:
        cfg = settings or get_settings()
        if cfg.require_steward_attestation:
            raise StewardAttestationError(
                f"Governance action {expected_action!r} requires a cryptographic Ed25519 "
                "StewardAttestationEnvelope when require_steward_attestation=True."
            )
        return (
            StewardAttestationMode.UNATTESTED_DEV_LOCAL.value,
            None,
            None,
            canonical_payload_sha256,
        )

    allowed_digests = {canonical_payload_sha256.lower(), *(d.lower() for d in alternate_payload_sha256s)}
    env_digest = attestation.payload_sha256.lower()
    effective_expected_digest = (
        env_digest if env_digest in allowed_digests else canonical_payload_sha256
    )

    expected_target: str | None = None
    if accepted_target_identifiers is not None:
        if attestation.target_identifier not in accepted_target_identifiers:
            raise StewardAttestationError(
                f"Attestation target_identifier {attestation.target_identifier!r} does not match "
                f"target resource {sorted(accepted_target_identifiers)!r}."
            )
        expected_target = attestation.target_identifier

    identity = verify_steward_attestation(
        session,
        attestation,
        expected_actor_id=expected_actor_id,
        expected_action=expected_action,
        expected_payload_sha256=effective_expected_digest,
        expected_target_identifier=expected_target,
    )
    return (
        identity.attestation_mode,
        attestation.signature_hex,
        attestation.nonce,
        effective_expected_digest,
    )


def _try_extract_orcid_from_actor_id(actor_id: str) -> str | None:
    candidate = actor_id.strip()
    if candidate.lower().startswith("orcid:"):
        candidate = candidate[6:].strip()
    try:
        return normalize_and_validate_orcid(candidate)
    except OrcidValidationError:
        return None


def _resolve_actor_principals(session: Session, actor_id: str) -> tuple[set[str], set[str]]:
    """Resolve `(normalized_orcid_ids, key_fingerprints_sha256)` bound to `actor_id` for Sybil defense."""
    clean = actor_id.strip()
    orcids: set[str] = set()
    fingerprints: set[str] = set()
    if not clean:
        return orcids, fingerprints

    identity = session.scalar(
        select(StewardIdentity).where(StewardIdentity.actor_id == clean)
    )
    if identity is not None:
        if identity.orcid_id:
            try:
                orcids.add(normalize_and_validate_orcid(identity.orcid_id))
            except OrcidValidationError:
                orcids.add(identity.orcid_id.strip())
        if identity.key_fingerprint_sha256:
            fingerprints.add(identity.key_fingerprint_sha256.strip().lower())

    inline_orcid = _try_extract_orcid_from_actor_id(clean)
    if inline_orcid is not None:
        orcids.add(inline_orcid)
        linked_rows = session.scalars(
            select(StewardIdentity).where(StewardIdentity.orcid_id == inline_orcid)
        ).all()
        for row in linked_rows:
            if row.key_fingerprint_sha256:
                fingerprints.add(row.key_fingerprint_sha256.strip().lower())

    return orcids, fingerprints


# ===========================================================================
# 1. Contribution Submission, Independent Review & Quorum Incorporation
# ===========================================================================


def submit_contribution(
    session: Session,
    *,
    contribution_type: ContributionType | str,
    contributor_id: str,
    payload: dict[str, Any],
    risk_tier: RiskTier | str | None = None,
    research_task_id: uuid.UUID | None = None,
    contributor_affiliation: str | None = None,
    conflict_of_interest_declaration: str = "None declared",
    attestation: StewardAttestationEnvelope | None = None,
    settings: Settings | None = None,
    naan: str = "99999",
    shoulder: str = "sond",
) -> ContributionRecord:
    """Submit a typed community or specialist contribution across all 19 canonical types."""
    try:
        ctype = (
            contribution_type
            if isinstance(contribution_type, ContributionType)
            else ContributionType(str(contribution_type))
        )
    except ValueError as exc:
        raise GovernanceWorkflowError(
            f"Unsupported contribution_type {contribution_type!r}; must be one of 19 ContributionType values."
        ) from exc

    clean_contributor = contributor_id.strip()
    if not clean_contributor:
        raise GovernanceWorkflowError("contributor_id must be non-empty.")
    if not conflict_of_interest_declaration.strip():
        raise GovernanceWorkflowError("conflict_of_interest_declaration must be non-empty.")

    _scan_payload_security(payload, allow_code=False)

    primary_payload_sha = compute_contribution_payload_sha256(
        contribution_type=ctype,
        contributor_id=clean_contributor,
        payload=payload,
        research_task_id=research_task_id,
    )
    raw_payload_sha = canonical_sha256(dict(payload))
    att_mode, sig_hex, sig_nonce, audited_sha = _verify_or_enforce_workflow_attestation(
        session,
        attestation=attestation,
        expected_actor_id=clean_contributor,
        expected_action=GovernanceAttestationAction.SUBMIT_CONTRIBUTION.value,
        canonical_payload_sha256=primary_payload_sha,
        alternate_payload_sha256s=(raw_payload_sha,),
        accepted_target_identifiers=None,
        settings=settings,
    )

    if research_task_id is not None and session.get(ResearchTask, research_task_id) is None:
        raise KeyError(f"Referenced ResearchTask {research_task_id} not found.")

    requested_tier = (
        (risk_tier.value if isinstance(risk_tier, RiskTier) else str(risk_tier))
        if risk_tier is not None
        else _DEFAULT_CONTRIBUTION_RISK[ctype].value
    )
    ref_tiers = _extract_referenced_entity_risk_tiers(session, payload)
    # Enforce R2 floor on oral testimony / family history preservation
    mandatory_floors: list[str] = [requested_tier, *ref_tiers]
    if ctype in {
        ContributionType.TESTIMONY_SUBMISSION,
        ContributionType.FAMILY_HISTORY_PRESERVATION,
    } and risk_tier is None:
        mandatory_floors.append(RiskTier.R2_SENSITIVE_TRAUMA_OR_CULTURAL.value)

    effective_tier = _escalate_risk_tier(mandatory_floors)

    contrib_id = new_uuid7()
    record = ContributionRecord(
        id=contrib_id,
        ark_id=mint_ark(ArkObjectKind.CONTRIBUTION, contrib_id, naan=naan, shoulder=shoulder),
        contribution_type=ctype.value,
        research_task_id=research_task_id,
        contributor_id=clean_contributor,
        contributor_affiliation=contributor_affiliation,
        conflict_of_interest_declaration=conflict_of_interest_declaration.strip(),
        risk_tier=effective_tier,
        payload_json=dict(payload),
        status="SUBMITTED",
    )
    session.add(record)
    session.flush()

    append_governance_audit_event(
        session,
        event_type=GovernanceAuditEventType.CONTRIBUTION_SUBMITTED.value,
        actor_id=clean_contributor,
        target_ark_id=record.ark_id,
        attestation_mode=att_mode,
        ed25519_signature_hex=sig_hex,
        signed_nonce=sig_nonce,
        payload_sha256=audited_sha,
        metadata={
            "contribution_id": str(record.id),
            "contribution_type": record.contribution_type,
            "risk_tier": record.risk_tier,
        },
    )
    return record


def submit_contribution_review(
    session: Session,
    *,
    contribution_id: uuid.UUID,
    reviewer_id: str,
    decision: ReviewDecision | str,
    evidentiary_rationale: str,
    reviewer_expertise_tags: Sequence[str] | None = None,
    conflict_of_interest_declaration: str = "None declared",
    has_coi_conflict: bool = False,
    preserve_as_plural_disagreement: bool = False,
    attestation: StewardAttestationEnvelope | None = None,
    settings: Settings | None = None,
) -> ContributionReview:
    """Record an independent evidentiary review, hard-blocking self-review, Sybil ORCID/key sockpuppets,
    duplicate review, and conflicts of interest.
    """
    contrib = session.get(ContributionRecord, contribution_id)
    if contrib is None:
        raise KeyError(f"ContributionRecord {contribution_id} not found.")

    clean_reviewer = reviewer_id.strip()
    if not clean_reviewer:
        raise GovernanceWorkflowError("reviewer_id must be non-empty.")

    try:
        dec = (
            decision
            if isinstance(decision, ReviewDecision)
            else ReviewDecision(str(decision))
        )
    except ValueError as exc:
        raise GovernanceWorkflowError(
            f"Invalid ReviewDecision {decision!r}; expected {[d.value for d in ReviewDecision]}."
        ) from exc

    if not evidentiary_rationale.strip():
        raise GovernanceWorkflowError(
            "evidentiary_rationale must be non-empty; unweighted click-approvals are forbidden."
        )

    primary_review_sha = compute_review_payload_sha256(
        contribution_id=contribution_id,
        reviewer_id=clean_reviewer,
        decision=dec,
        evidentiary_rationale=evidentiary_rationale,
        preserve_as_plural_disagreement=preserve_as_plural_disagreement,
    )
    alt_review_shas: tuple[str, ...] = (
        (
            canonical_sha256(
                {
                    "contribution_id": str(contribution_id),
                    "decision": dec.value,
                    "evidentiary_rationale": evidentiary_rationale.strip(),
                }
            ),
        )
        if not preserve_as_plural_disagreement
        else ()
    )
    att_mode, sig_hex, sig_nonce, audited_sha = _verify_or_enforce_workflow_attestation(
        session,
        attestation=attestation,
        expected_actor_id=clean_reviewer,
        expected_action=GovernanceAttestationAction.SUBMIT_REVIEW.value,
        canonical_payload_sha256=primary_review_sha,
        alternate_payload_sha256s=alt_review_shas,
        accepted_target_identifiers={str(contribution_id), contrib.ark_id},
        settings=settings,
    )

    # Hard Invariant 1: Self-review strictly forbidden (exact actor_id OR shared ORCID / Ed25519 key fingerprint)
    clean_contributor = contrib.contributor_id.strip()
    if clean_reviewer == clean_contributor:
        raise SelfReviewForbiddenError(
            f"Self-review forbidden: contributor {clean_reviewer!r} cannot review their own "
            f"contribution {contrib.ark_id}."
        )

    reviewer_orcids, reviewer_fps = _resolve_actor_principals(session, clean_reviewer)
    contributor_orcids, contributor_fps = _resolve_actor_principals(session, clean_contributor)
    if (reviewer_orcids & contributor_orcids) or (reviewer_fps & contributor_fps):
        raise SelfReviewForbiddenError(
            f"Sybil self-review forbidden: reviewer {clean_reviewer!r} shares verified ORCID iD "
            f"or Ed25519 key fingerprint with contributor {clean_contributor!r} on {contrib.ark_id}."
        )

    # Hard Invariant 2: Duplicate review by the same reviewer (or Sybil alias sharing ORCID / key) strictly forbidden
    existing = session.scalar(
        select(ContributionReview).where(
            ContributionReview.contribution_id == contribution_id,
            ContributionReview.reviewer_id == clean_reviewer,
        )
    )
    if existing is not None:
        raise DuplicateReviewError(
            f"Reviewer {clean_reviewer!r} has already submitted a review for contribution {contrib.ark_id}."
        )

    if reviewer_orcids or reviewer_fps:
        prior_reviews = session.scalars(
            select(ContributionReview).where(ContributionReview.contribution_id == contribution_id)
        ).all()
        for earlier_rev in prior_reviews:
            prior_orcids, prior_fps = _resolve_actor_principals(session, earlier_rev.reviewer_id)
            if (reviewer_orcids & prior_orcids) or (reviewer_fps & prior_fps):
                raise DuplicateReviewError(
                    f"Sybil duplicate review forbidden: reviewer {clean_reviewer!r} shares verified "
                    f"ORCID iD or Ed25519 key fingerprint with earlier reviewer "
                    f"{earlier_rev.reviewer_id!r} on contribution {contrib.ark_id}."
                )

    # Hard Invariant 3: Conflict-of-interest check (plus zero overlap with first-instance reviewers on APPEAL)
    coi_text = conflict_of_interest_declaration.strip()
    if not coi_text:
        raise ConflictOfInterestError("conflict_of_interest_declaration cannot be empty.")
    if has_coi_conflict or _DISQUALIFYING_COI_RE.search(coi_text):
        raise ConflictOfInterestError(
            f"Disqualifying conflict of interest declared for reviewer {clean_reviewer!r}: {coi_text!r}"
        )

    if contrib.contribution_type == ContributionType.APPEAL.value:
        appealed_raw = contrib.payload_json.get("appealed_contribution_id")
        if appealed_raw:
            appealed_id = (
                appealed_raw
                if isinstance(appealed_raw, uuid.UUID)
                else uuid.UUID(str(appealed_raw))
            )
            prior_rev = session.scalar(
                select(ContributionReview).where(
                    ContributionReview.contribution_id == appealed_id,
                    ContributionReview.reviewer_id == clean_reviewer,
                )
            )
            if prior_rev is not None:
                raise ConflictOfInterestError(
                    f"Reviewer {clean_reviewer!r} adjudicated first-instance contribution {appealed_id} "
                    "and must recuse from the appellate review panel."
                )

    tags = [t.strip() for t in (reviewer_expertise_tags or []) if t.strip()]
    review = ContributionReview(
        contribution_id=contribution_id,
        reviewer_id=clean_reviewer,
        reviewer_expertise_tags_json=tags,
        conflict_of_interest_declaration=coi_text,
        decision=dec.value,
        evidentiary_rationale=evidentiary_rationale.strip(),
        preserve_as_plural_disagreement=preserve_as_plural_disagreement,
    )
    session.add(review)

    if contrib.status == "SUBMITTED":
        contrib.status = "IN_REVIEW"
    session.flush()

    append_governance_audit_event(
        session,
        event_type=GovernanceAuditEventType.REVIEW_SUBMITTED.value,
        actor_id=clean_reviewer,
        target_ark_id=contrib.ark_id,
        attestation_mode=att_mode,
        ed25519_signature_hex=sig_hex,
        signed_nonce=sig_nonce,
        payload_sha256=audited_sha,
        metadata={
            "contribution_id": str(contrib.id),
            "review_id": str(review.id),
            "decision": review.decision,
            "preserve_as_plural_disagreement": review.preserve_as_plural_disagreement,
        },
    )
    return review


# ===========================================================================
# 2. Assertion Publication, Versioned Revision & Plural Disagreement
# ===========================================================================


def _compute_revision_digests(
    *,
    assertion_id: uuid.UUID,
    version_number: int,
    summary_statement: str,
    valid_edtf: str,
    epistemic_vector_dict: dict[str, Any],
    record_salt_hex: str,
) -> tuple[str, str]:
    payload = {
        "assertion_id": str(assertion_id),
        "version_number": version_number,
        "summary_statement": summary_statement,
        "valid_edtf": valid_edtf,
        "epistemic_vector": epistemic_vector_dict,
    }
    digest = canonical_sha256(payload)
    commitment = salted_envelope_commitment(record_salt_hex, payload)
    return digest, commitment


def get_assertion_revision(
    session: Session,
    *,
    assertion_id: uuid.UUID,
    version_number: int | None = None,
) -> AssertionRevision:
    """Retrieve either the current revision (`version_number=None`) or a version-pinned revision (`v1`, `v2`, ...)."""
    asrt = session.get(Assertion, assertion_id)
    if asrt is None:
        raise KeyError(f"Assertion {assertion_id} not found.")
    if version_number is None:
        if asrt.current_revision_id is None:
            raise KeyError(f"Assertion {asrt.ark_id} has no current revision.")
        rev = session.get(AssertionRevision, asrt.current_revision_id)
        if rev is None:
            raise KeyError(f"Missing current revision {asrt.current_revision_id}.")
        return rev

    pinned = session.scalar(
        select(AssertionRevision).where(
            AssertionRevision.assertion_id == assertion_id,
            AssertionRevision.version_number == version_number,
        )
    )
    if pinned is None:
        raise KeyError(
            f"Version-pinned revision v{version_number} not found for Assertion {asrt.ark_id}."
        )
    return pinned


def _ensure_contested_multi_perspective_on_published_assertion(
    session: Session,
    *,
    assertion: Assertion,
    reviewer_id: str,
    rationale: str,
    naan: str = "99999",
    shoulder: str = "sond",
) -> AssertionRevision:
    """Ensure an existing assertion is PUBLISHED with `CONTESTED_MULTI_PERSPECTIVE` without overwriting its statement."""
    if assertion.current_revision_id is None:
        raise GovernanceWorkflowError(f"Competing assertion {assertion.ark_id} has no revision.")
    cur_rev = session.get(AssertionRevision, assertion.current_revision_id)
    if cur_rev is None:
        raise GovernanceWorkflowError(f"Missing revision on {assertion.ark_id}.")

    if (
        assertion.publication_state == PublicationState.PUBLISHED.value
        and cur_rev.evidentiary_status == EvidentiaryStatus.CONTESTED_MULTI_PERSPECTIVE.value
    ):
        return cur_rev

    old_vec = EpistemicStateVector.model_validate(cur_rev.epistemic_vector_json)
    new_origin = (
        ExtractionOriginMode.HYBRID_MODEL_HUMAN_VERIFIED
        if old_vec.extraction_calibration.origin_mode
        == ExtractionOriginMode.UNVERIFIED_MACHINE_CANDIDATE
        else old_vec.extraction_calibration.origin_mode
    )
    updated_vec = EpistemicStateVector(
        comprehension_mode=old_vec.comprehension_mode,
        polarity=old_vec.polarity,
        evidentiary_status=EvidentiaryStatus.CONTESTED_MULTI_PERSPECTIVE,
        legal_determination=old_vec.legal_determination,
        corroboration_profile=CorroborationProfile(
            supporting_evidence_span_count=old_vec.corroboration_profile.supporting_evidence_span_count,
            independent_provenance_chain_count=old_vec.corroboration_profile.independent_provenance_chain_count,
            contradicting_assertion_count=max(
                1, old_vec.corroboration_profile.contradicting_assertion_count
            ),
            absence_of_evidence_scope=old_vec.corroboration_profile.absence_of_evidence_scope,
        ),
        extraction_calibration=ExtractionCalibration(
            origin_mode=new_origin,
            extractor_id=old_vec.extraction_calibration.extractor_id,
            ocr_legibility_score=old_vec.extraction_calibration.ocr_legibility_score,
            span_entailment_prob=old_vec.extraction_calibration.span_entailment_prob,
            human_review_status=HumanReviewStatus.VERIFIED_BY_REVIEWER,
            reviewer_id=reviewer_id,
        ),
    )

    if assertion.publication_state != PublicationState.PUBLISHED.value:
        # Unpublished draft -> finalize v1 in place as PUBLISHED
        if not assertion.record_salt_hex:
            assertion.record_salt_hex = generate_record_salt()
        vec_json = updated_vec.model_dump(mode="json")
        digest, commit = _compute_revision_digests(
            assertion_id=assertion.id,
            version_number=cur_rev.version_number,
            summary_statement=cur_rev.summary_statement,
            valid_edtf=cur_rev.valid_edtf,
            epistemic_vector_dict=vec_json,
            record_salt_hex=assertion.record_salt_hex,
        )
        cur_rev.evidentiary_status = EvidentiaryStatus.CONTESTED_MULTI_PERSPECTIVE.value
        cur_rev.epistemic_vector_json = vec_json
        cur_rev.reviewed_by = reviewer_id
        cur_rev.canonical_sha256 = digest
        cur_rev.salted_commitment_hex = commit
        assertion.publication_state = PublicationState.PUBLISHED.value
        session.flush()
        register_lineage_node(
            session,
            node_kind="ASSERTION",
            object_id=assertion.id,
            ark_id=assertion.ark_id,
            content_sha256=digest,
        )
        return cur_rev

    # Already PUBLISHED -> preserve vN and mint v(N+1) carrying CONTESTED_MULTI_PERSPECTIVE
    rev_outcome = _revise_assertion_version_core(
        session,
        assertion_id=assertion.id,
        updated_summary_statement=cur_rev.summary_statement,
        revised_by=reviewer_id,
        reviewed_by=reviewer_id,
        change_rationale=rationale,
        updated_epistemic_vector=updated_vec,
        naan=naan,
        shoulder=shoulder,
    )
    return rev_outcome.revision


def link_plural_disagreement_assertions(
    session: Session,
    *,
    first_assertion_id: uuid.UUID,
    second_assertion_id: uuid.UUID,
    reviewer_id: str,
    epistemic_relation_type: EpistemicRelationType | str = (
        EpistemicRelationType.INTERPRETIVE_FRAMING_DIVERGENCE
    ),
    rationale: str = "Both assertions satisfy primary evidentiary grounding and are preserved as plural scholarly perspectives.",
    naan: str = "99999",
    shoulder: str = "sond",
) -> HistoricalRelationship:
    """Publish/mark two competing assertions with `CONTESTED_MULTI_PERSPECTIVE` without overwriting
    either, and link them via a `DISPUTED_RELATIONSHIP` `HistoricalRelationship`.
    """
    if first_assertion_id == second_assertion_id:
        raise GovernanceWorkflowError("Competing assertions must have distinct IDs.")

    rel_val = (
        epistemic_relation_type.value
        if isinstance(epistemic_relation_type, EpistemicRelationType)
        else str(epistemic_relation_type)
    )
    if rel_val not in _PLURAL_DISAGREEMENT_RELATIONS:
        raise GovernanceWorkflowError(
            f"Plural disagreement epistemic_relation_type must be one of "
            f"{sorted(_PLURAL_DISAGREEMENT_RELATIONS)}, got {rel_val!r}."
        )

    asrt_a = session.get(Assertion, first_assertion_id)
    asrt_b = session.get(Assertion, second_assertion_id)
    if asrt_a is None or asrt_b is None:
        raise KeyError("Both competing assertions must exist.")
    if asrt_a.tombstoned_at is not None or asrt_b.tombstoned_at is not None:
        raise GovernanceWorkflowError("Cannot link tombstoned assertions in plural disagreement.")

    rev_a = _ensure_contested_multi_perspective_on_published_assertion(
        session,
        assertion=asrt_a,
        reviewer_id=reviewer_id,
        rationale=rationale,
        naan=naan,
        shoulder=shoulder,
    )
    _ensure_contested_multi_perspective_on_published_assertion(
        session,
        assertion=asrt_b,
        reviewer_id=reviewer_id,
        rationale=rationale,
        naan=naan,
        shoulder=shoulder,
    )

    existing_rel = session.scalar(
        select(HistoricalRelationship).where(
            HistoricalRelationship.backing_assertion_id == asrt_a.id,
            HistoricalRelationship.competing_assertion_id == asrt_b.id,
        )
    )
    if existing_rel is not None:
        existing_rel.epistemic_relation_type = rel_val
        existing_rel.rationale = rationale
        session.flush()
        return existing_rel

    rel_id = new_uuid7()
    to_ent_id = asrt_b.object_entity_id or asrt_b.subject_entity_id
    bounds_a = parse_edtf(rev_a.valid_edtf)
    rel = HistoricalRelationship(
        id=rel_id,
        ark_id=mint_ark(ArkObjectKind.RELATIONSHIP, rel_id, naan=naan, shoulder=shoulder),
        from_entity_id=asrt_a.subject_entity_id,
        to_entity_id=to_ent_id,
        relationship_semantics=RelationshipSemantics.DISPUTED_RELATIONSHIP.value,
        relation_type=asrt_a.predicate,
        backing_assertion_id=asrt_a.id,
        competing_assertion_id=asrt_b.id,
        epistemic_relation_type=rel_val,
        valid_edtf=rev_a.valid_edtf,
        valid_min_start=bounds_a.min_start,
        valid_max_end=bounds_a.max_end,
        rationale=rationale,
    )
    session.add(rel)
    session.flush()
    return rel


def publish_assertion_from_review(
    session: Session,
    *,
    assertion_id: uuid.UUID,
    reviewer_id: str,
    evidentiary_status: EvidentiaryStatus | str | None = None,
    review_rationale: str = "Verified against primary archival evidence spans.",
    preserve_as_plural_disagreement: bool = False,
    competing_with_assertion_id: uuid.UUID | None = None,
    epistemic_relation_type: EpistemicRelationType | str = (
        EpistemicRelationType.INTERPRETIVE_FRAMING_DIVERGENCE
    ),
    naan: str = "99999",
    shoulder: str = "sond",
) -> AssertionRevisionOutcome:
    """Transition an assertion through `DRAFT_QUARANTINE` -> `IN_REVIEW` -> `PUBLISHED`,
    upgrading `UNVERIFIED_MACHINE_CANDIDATE` to `HYBRID_MODEL_HUMAN_VERIFIED` with `VERIFIED_BY_REVIEWER`.
    """
    asrt = session.get(Assertion, assertion_id)
    if asrt is None:
        raise KeyError(f"Assertion {assertion_id} not found.")
    if asrt.tombstoned_at is not None or asrt.publication_state in {
        PublicationState.TOMBSTONED_REDACTED.value,
        PublicationState.RETRACTED.value,
    }:
        raise GovernanceWorkflowError(
            f"Cannot publish tombstoned or retracted Assertion {asrt.ark_id}."
        )
    if asrt.current_revision_id is None:
        raise GovernanceWorkflowError(f"Assertion {asrt.ark_id} has no AssertionRevision.")

    rev = session.get(AssertionRevision, asrt.current_revision_id)
    if rev is None:
        raise KeyError(f"Missing AssertionRevision {asrt.current_revision_id}.")

    clean_reviewer = reviewer_id.strip()
    if not clean_reviewer:
        raise GovernanceWorkflowError("reviewer_id must be non-empty.")
    if clean_reviewer == rev.created_by.strip():
        raise SelfReviewForbiddenError(
            f"Self-review forbidden: creator {clean_reviewer!r} cannot review and publish their own assertion."
        )

    initial_state = asrt.publication_state
    if initial_state == PublicationState.DRAFT_QUARANTINE.value:
        asrt.publication_state = PublicationState.IN_REVIEW.value
        session.flush()
        transition_path: tuple[str, ...] = (
            PublicationState.DRAFT_QUARANTINE.value,
            PublicationState.IN_REVIEW.value,
            PublicationState.PUBLISHED.value,
        )
    elif initial_state == PublicationState.IN_REVIEW.value:
        transition_path = (
            PublicationState.IN_REVIEW.value,
            PublicationState.PUBLISHED.value,
        )
    elif initial_state == PublicationState.PUBLISHED.value:
        transition_path = (PublicationState.PUBLISHED.value,)
    else:
        raise GovernanceWorkflowError(
            f"Cannot transition Assertion {asrt.ark_id} from {initial_state!r} to PUBLISHED."
        )

    old_vec = EpistemicStateVector.model_validate(rev.epistemic_vector_json)
    upgraded_origin = (
        ExtractionOriginMode.HYBRID_MODEL_HUMAN_VERIFIED
        if old_vec.extraction_calibration.origin_mode
        == ExtractionOriginMode.UNVERIFIED_MACHINE_CANDIDATE
        else old_vec.extraction_calibration.origin_mode
    )

    sup_span_ids = list(
        session.scalars(
            select(AssertionEvidenceLink.evidence_span_id).where(
                AssertionEvidenceLink.assertion_revision_id == rev.id,
                AssertionEvidenceLink.stance == EvidenceStance.SUPPORTS.value,
            )
        ).all()
    )
    indep_chains = (
        count_independent_provenance_chains(session, sup_span_ids)
        if sup_span_ids
        else old_vec.corroboration_profile.independent_provenance_chain_count
    )
    sup_count = max(
        len(sup_span_ids), old_vec.corroboration_profile.supporting_evidence_span_count
    )

    if preserve_as_plural_disagreement:
        target_ev_status = EvidentiaryStatus.CONTESTED_MULTI_PERSPECTIVE
    elif evidentiary_status is not None:
        target_ev_status = (
            evidentiary_status
            if isinstance(evidentiary_status, EvidentiaryStatus)
            else EvidentiaryStatus(str(evidentiary_status))
        )
    elif old_vec.evidentiary_status == EvidentiaryStatus.ALLEGED_UNVERIFIED:
        target_ev_status = (
            EvidentiaryStatus.CORROBORATED_MULTI_SOURCE
            if indep_chains >= 2
            else EvidentiaryStatus.PRIMARY_CONTEMPORANEOUS
        )
    else:
        target_ev_status = old_vec.evidentiary_status

    con_asrt_count = old_vec.corroboration_profile.contradicting_assertion_count
    if preserve_as_plural_disagreement and competing_with_assertion_id is not None:
        con_asrt_count = max(1, con_asrt_count)

    new_vec = EpistemicStateVector(
        comprehension_mode=old_vec.comprehension_mode,
        polarity=old_vec.polarity,
        evidentiary_status=target_ev_status,
        legal_determination=old_vec.legal_determination,
        corroboration_profile=CorroborationProfile(
            supporting_evidence_span_count=sup_count,
            independent_provenance_chain_count=indep_chains,
            contradicting_assertion_count=con_asrt_count,
            absence_of_evidence_scope=old_vec.corroboration_profile.absence_of_evidence_scope,
        ),
        extraction_calibration=ExtractionCalibration(
            origin_mode=upgraded_origin,
            extractor_id=old_vec.extraction_calibration.extractor_id,
            ocr_legibility_score=old_vec.extraction_calibration.ocr_legibility_score,
            span_entailment_prob=old_vec.extraction_calibration.span_entailment_prob,
            human_review_status=HumanReviewStatus.VERIFIED_BY_REVIEWER,
            reviewer_id=clean_reviewer,
        ),
    )

    if not asrt.record_salt_hex:
        asrt.record_salt_hex = generate_record_salt()

    vec_json = new_vec.model_dump(mode="json")
    digest, commit = _compute_revision_digests(
        assertion_id=asrt.id,
        version_number=rev.version_number,
        summary_statement=rev.summary_statement,
        valid_edtf=rev.valid_edtf,
        epistemic_vector_dict=vec_json,
        record_salt_hex=asrt.record_salt_hex,
    )

    rev.evidentiary_status = new_vec.evidentiary_status.value
    rev.epistemic_vector_json = vec_json
    rev.reviewed_by = clean_reviewer
    rev.change_rationale = review_rationale.strip() or rev.change_rationale
    rev.canonical_sha256 = digest
    rev.salted_commitment_hex = commit
    asrt.publication_state = PublicationState.PUBLISHED.value
    session.flush()

    register_lineage_node(
        session,
        node_kind="ASSERTION",
        object_id=asrt.id,
        ark_id=asrt.ark_id,
        content_sha256=digest,
    )

    dispute_rel: HistoricalRelationship | None = None
    if preserve_as_plural_disagreement and competing_with_assertion_id is not None:
        dispute_rel = link_plural_disagreement_assertions(
            session,
            first_assertion_id=competing_with_assertion_id,
            second_assertion_id=asrt.id,
            reviewer_id=clean_reviewer,
            epistemic_relation_type=epistemic_relation_type,
            rationale=review_rationale,
            naan=naan,
            shoulder=shoulder,
        )

    return AssertionRevisionOutcome(
        assertion=asrt,
        revision=rev,
        transition_path=transition_path,
        stale_downstream_object_ids=[],
        dispute_relationship=dispute_rel,
    )


def _revise_assertion_version_core(
    session: Session,
    *,
    assertion_id: uuid.UUID,
    updated_summary_statement: str,
    revised_by: str,
    change_rationale: str,
    reviewed_by: str | None = None,
    updated_valid_edtf: str | None = None,
    updated_epistemic_vector: EpistemicStateVector | None = None,
    supporting_evidence_span_ids: Sequence[uuid.UUID] | None = None,
    contradicting_evidence_span_ids: Sequence[uuid.UUID] | None = None,
    epistemic_effective_edtf: str | None = None,
    naan: str = "99999",
    shoulder: str = "sond",
) -> AssertionRevisionOutcome:
    asrt = session.get(Assertion, assertion_id)
    if asrt is None:
        raise KeyError(f"Assertion {assertion_id} not found.")
    if (
        asrt.tombstoned_at is not None
        or asrt.publication_state == PublicationState.TOMBSTONED_REDACTED.value
    ):
        raise GovernanceWorkflowError(f"Cannot revise tombstoned Assertion {asrt.ark_id}.")
    if asrt.current_revision_id is None:
        raise GovernanceWorkflowError(f"Assertion {asrt.ark_id} has no prior revision to revise.")

    prev_rev = session.get(AssertionRevision, asrt.current_revision_id)
    if prev_rev is None:
        raise KeyError(f"Missing previous revision {asrt.current_revision_id}.")

    if not updated_summary_statement.strip():
        raise GovernanceWorkflowError("updated_summary_statement must be non-empty.")
    if not change_rationale.strip():
        raise GovernanceWorkflowError("change_rationale must be non-empty.")
    if not revised_by.strip():
        raise GovernanceWorkflowError("revised_by must be non-empty.")

    new_version = asrt.latest_version_number + 1
    effective_edtf = updated_valid_edtf.strip() if updated_valid_edtf else prev_rev.valid_edtf
    bounds = parse_edtf(effective_edtf)

    if updated_epistemic_vector is not None:
        vec = updated_epistemic_vector
    else:
        vec = EpistemicStateVector.model_validate(prev_rev.epistemic_vector_json)
        if supporting_evidence_span_ids is not None:
            indep = count_independent_provenance_chains(
                session, list(supporting_evidence_span_ids)
            )
            vec = EpistemicStateVector(
                comprehension_mode=vec.comprehension_mode,
                polarity=vec.polarity,
                evidentiary_status=(
                    EvidentiaryStatus.CORROBORATED_MULTI_SOURCE
                    if indep >= 2
                    and vec.evidentiary_status == EvidentiaryStatus.SINGLE_SOURCE_UNCORROBORATED
                    else vec.evidentiary_status
                ),
                legal_determination=vec.legal_determination,
                corroboration_profile=CorroborationProfile(
                    supporting_evidence_span_count=len(supporting_evidence_span_ids),
                    independent_provenance_chain_count=indep,
                    contradicting_assertion_count=(
                        len(contradicting_evidence_span_ids)
                        if contradicting_evidence_span_ids is not None
                        else vec.corroboration_profile.contradicting_assertion_count
                    ),
                    absence_of_evidence_scope=vec.corroboration_profile.absence_of_evidence_scope,
                ),
                extraction_calibration=vec.extraction_calibration,
            )

    if not asrt.record_salt_hex:
        asrt.record_salt_hex = generate_record_salt()

    vec_json = vec.model_dump(mode="json")
    digest, commit = _compute_revision_digests(
        assertion_id=asrt.id,
        version_number=new_version,
        summary_statement=updated_summary_statement.strip(),
        valid_edtf=effective_edtf,
        epistemic_vector_dict=vec_json,
        record_salt_hex=asrt.record_salt_hex,
    )

    new_rev = AssertionRevision(
        id=new_uuid7(),
        ark_id=mint_ark(
            ArkObjectKind.ASSERTION, asrt.id, version=new_version, naan=naan, shoulder=shoulder
        ),
        assertion_id=asrt.id,
        version_number=new_version,
        summary_statement=updated_summary_statement.strip(),
        valid_edtf=effective_edtf,
        valid_min_start=bounds.min_start,
        valid_max_start=bounds.max_start,
        valid_min_end=bounds.min_end,
        valid_max_end=bounds.max_end,
        valid_precision=bounds.precision.value,
        valid_set_semantics=bounds.set_semantics.value,
        comprehension_mode=vec.comprehension_mode.value,
        polarity=vec.polarity.value,
        evidentiary_status=vec.evidentiary_status.value,
        epistemic_vector_json=vec_json,
        created_by=revised_by.strip(),
        reviewed_by=reviewed_by.strip() if reviewed_by else prev_rev.reviewed_by,
        change_rationale=change_rationale.strip(),
        epistemic_effective_edtf=epistemic_effective_edtf,
        canonical_sha256=digest,
        salted_commitment_hex=commit,
    )
    session.add(new_rev)
    session.flush()

    # Copy forward or update AssertionEvidenceLink rows onto the new immutable revision
    if supporting_evidence_span_ids is None and contradicting_evidence_span_ids is None:
        prev_links = session.scalars(
            select(AssertionEvidenceLink).where(
                AssertionEvidenceLink.assertion_revision_id == prev_rev.id
            )
        ).all()
        for plnk in prev_links:
            session.add(
                AssertionEvidenceLink(
                    assertion_revision_id=new_rev.id,
                    evidence_span_id=plnk.evidence_span_id,
                    stance=plnk.stance,
                    note=plnk.note,
                )
            )
    else:
        for sid in supporting_evidence_span_ids or ():
            session.add(
                AssertionEvidenceLink(
                    assertion_revision_id=new_rev.id,
                    evidence_span_id=sid,
                    stance=EvidenceStance.SUPPORTS.value,
                )
            )
        for cid in contradicting_evidence_span_ids or ():
            session.add(
                AssertionEvidenceLink(
                    assertion_revision_id=new_rev.id,
                    evidence_span_id=cid,
                    stance=EvidenceStance.CONTRADICTS.value,
                )
            )

    asrt.current_revision_id = new_rev.id
    asrt.latest_version_number = new_version
    session.flush()

    # Update Universal Lineage DAG node & propagate STALE_DEPENDENCY to all downstream dependents!
    existing_lnode = session.scalar(
        select(LineageNode).where(
            LineageNode.node_kind == "ASSERTION",
            LineageNode.object_id == asrt.id,
        )
    )
    lnode = register_lineage_node(
        session,
        node_kind="ASSERTION",
        object_id=asrt.id,
        ark_id=asrt.ark_id,
        content_sha256=digest,
    )
    stale_downstream = propagate_stale_dependency(
        session,
        trigger_node_id=(existing_lnode.id if existing_lnode is not None else lnode.id),
        reason_code="UPSTREAM_ASSERTION_REVISED",
        reason_detail=(
            f"Assertion {asrt.ark_id} revised from v{prev_rev.version_number} to v{new_version}: "
            f"{change_rationale.strip()}"
        ),
        new_status="STALE_DEPENDENCY",
    )

    return AssertionRevisionOutcome(
        assertion=asrt,
        revision=new_rev,
        transition_path=(f"v{prev_rev.version_number}", f"v{new_version}"),
        stale_downstream_object_ids=stale_downstream,
    )


def revise_assertion_version(
    session: Session,
    *,
    assertion_id: uuid.UUID,
    updated_summary_statement: str,
    revised_by: str,
    change_rationale: str,
    reviewed_by: str | None = None,
    updated_valid_edtf: str | None = None,
    updated_epistemic_vector: EpistemicStateVector | None = None,
    supporting_evidence_span_ids: Sequence[uuid.UUID] | None = None,
    contradicting_evidence_span_ids: Sequence[uuid.UUID] | None = None,
    epistemic_effective_edtf: str | None = None,
    attestation: StewardAttestationEnvelope | None = None,
    settings: Settings | None = None,
    naan: str = "99999",
    shoulder: str = "sond",
) -> AssertionRevisionOutcome:
    """Create immutable `AssertionRevision` `version_number = prev + 1` (e.g. `/v2`),
    preserve `v1..vN` in `assertion_revisions` for version-pinned retrieval, update
    `Assertion.current_revision_id`, propagate `STALE_DEPENDENCY` to all downstream
    `AnalyticalRun`s, `SynthesisArtifact`s, and `ForecastRegistration`s, and record an
    immutable `ASSERTION_REVISED` hash-chained governance audit event.
    """
    asrt = session.get(Assertion, assertion_id)
    if asrt is None:
        raise KeyError(f"Assertion {assertion_id} not found.")

    clean_reviser = revised_by.strip()
    if not clean_reviser:
        raise GovernanceWorkflowError("revised_by must be non-empty.")

    primary_rev_sha = compute_assertion_revision_payload_sha256(
        assertion_id=assertion_id,
        updated_summary_statement=updated_summary_statement,
        revised_by=clean_reviser,
        change_rationale=change_rationale,
        updated_valid_edtf=updated_valid_edtf,
        supporting_evidence_span_ids=supporting_evidence_span_ids,
        contradicting_evidence_span_ids=contradicting_evidence_span_ids,
        epistemic_effective_edtf=epistemic_effective_edtf,
    )
    has_only_core_fields = (
        updated_valid_edtf is None
        and supporting_evidence_span_ids is None
        and contradicting_evidence_span_ids is None
        and epistemic_effective_edtf is None
    )
    alt_rev_shas: tuple[str, ...] = (
        (
            canonical_sha256(
                {
                    "assertion_id": str(assertion_id),
                    "updated_summary_statement": updated_summary_statement.strip(),
                    "change_rationale": change_rationale.strip(),
                }
            ),
        )
        if has_only_core_fields
        else ()
    )
    att_mode, sig_hex, sig_nonce, audited_sha = _verify_or_enforce_workflow_attestation(
        session,
        attestation=attestation,
        expected_actor_id=clean_reviser,
        expected_action=GovernanceAttestationAction.REVISE_ASSERTION.value,
        canonical_payload_sha256=primary_rev_sha,
        alternate_payload_sha256s=alt_rev_shas,
        accepted_target_identifiers={str(assertion_id), asrt.ark_id},
        settings=settings,
    )

    outcome = _revise_assertion_version_core(
        session,
        assertion_id=assertion_id,
        updated_summary_statement=updated_summary_statement,
        revised_by=clean_reviser,
        change_rationale=change_rationale,
        reviewed_by=reviewed_by,
        updated_valid_edtf=updated_valid_edtf,
        updated_epistemic_vector=updated_epistemic_vector,
        supporting_evidence_span_ids=supporting_evidence_span_ids,
        contradicting_evidence_span_ids=contradicting_evidence_span_ids,
        epistemic_effective_edtf=epistemic_effective_edtf,
        naan=naan,
        shoulder=shoulder,
    )

    append_governance_audit_event(
        session,
        event_type=GovernanceAuditEventType.ASSERTION_REVISED.value,
        actor_id=clean_reviser,
        target_ark_id=outcome.revision.ark_id,
        attestation_mode=att_mode,
        ed25519_signature_hex=sig_hex,
        signed_nonce=sig_nonce,
        payload_sha256=audited_sha,
        metadata={
            "assertion_id": str(outcome.assertion.id),
            "assertion_ark": outcome.assertion.ark_id,
            "new_version_number": outcome.revision.version_number,
            "transition_path": list(outcome.transition_path),
            "stale_downstream_count": len(outcome.stale_downstream_object_ids),
        },
    )
    return outcome


def _create_published_assertion_from_payload(
    session: Session,
    *,
    payload: Mapping[str, Any],
    contributor_id: str,
    reviewer_id: str,
    risk_tier: str,
    force_contested_multi_perspective: bool,
    naan: str,
    shoulder: str,
) -> Assertion:
    raw_subj = payload.get("subject_entity_id")
    if not raw_subj:
        raise GovernanceWorkflowError("Assertion payload requires 'subject_entity_id'.")
    subj_id = raw_subj if isinstance(raw_subj, uuid.UUID) else uuid.UUID(str(raw_subj))
    if session.get(Entity, subj_id) is None:
        raise KeyError(f"Subject Entity {subj_id} not found.")

    raw_obj = payload.get("object_entity_id")
    obj_id = (
        (raw_obj if isinstance(raw_obj, uuid.UUID) else uuid.UUID(str(raw_obj)))
        if raw_obj
        else None
    )
    raw_place = payload.get("place_id")
    place_id = (
        (raw_place if isinstance(raw_place, uuid.UUID) else uuid.UUID(str(raw_place)))
        if raw_place
        else None
    )

    predicate = str(payload.get("predicate", "documented_claim")).strip()
    summary = str(payload.get("summary_statement", "")).strip()
    valid_edtf = str(payload.get("valid_edtf", "")).strip()
    if not summary or not valid_edtf:
        raise GovernanceWorkflowError(
            "Assertion payload requires non-empty 'summary_statement' and 'valid_edtf'."
        )
    bounds = parse_edtf(valid_edtf)

    raw_spans = payload.get("evidence_span_ids") or []
    span_ids = [
        s if isinstance(s, uuid.UUID) else uuid.UUID(str(s))
        for s in raw_spans
    ]
    for sid in span_ids:
        if session.get(EvidenceSpan, sid) is None:
            raise KeyError(f"EvidenceSpan {sid} not found.")

    indep_chains = count_independent_provenance_chains(session, span_ids)
    ev_status = (
        EvidentiaryStatus.CONTESTED_MULTI_PERSPECTIVE
        if force_contested_multi_perspective
        else (
            EvidentiaryStatus.CORROBORATED_MULTI_SOURCE
            if indep_chains >= 2
            else EvidentiaryStatus.PRIMARY_CONTEMPORANEOUS
            if indep_chains == 1
            else EvidentiaryStatus.SINGLE_SOURCE_UNCORROBORATED
        )
    )
    polarity_raw = payload.get("polarity", Polarity.AFFIRMED.value)
    pol = Polarity(str(polarity_raw))

    vec = EpistemicStateVector(
        polarity=pol,
        evidentiary_status=ev_status,
        corroboration_profile=CorroborationProfile(
            supporting_evidence_span_count=len(span_ids),
            independent_provenance_chain_count=indep_chains,
            contradicting_assertion_count=1 if force_contested_multi_perspective else 0,
            absence_of_evidence_scope=payload.get("absence_of_evidence_scope"),
        ),
        extraction_calibration=ExtractionCalibration(
            origin_mode=ExtractionOriginMode.CURATED_HUMAN,
            human_review_status=HumanReviewStatus.VERIFIED_BY_REVIEWER,
            reviewer_id=reviewer_id,
        ),
    )
    vec_json = vec.model_dump(mode="json")
    asrt_id = new_uuid7()
    salt = generate_record_salt()
    digest, commit = _compute_revision_digests(
        assertion_id=asrt_id,
        version_number=1,
        summary_statement=summary,
        valid_edtf=valid_edtf,
        epistemic_vector_dict=vec_json,
        record_salt_hex=salt,
    )

    asrt = Assertion(
        id=asrt_id,
        ark_id=mint_ark(ArkObjectKind.ASSERTION, asrt_id, naan=naan, shoulder=shoulder),
        subject_entity_id=subj_id,
        predicate=predicate,
        object_entity_id=obj_id,
        object_value_json=payload.get("object_value_json"),
        place_id=place_id,
        latest_version_number=1,
        publication_state=PublicationState.PUBLISHED.value,
        risk_tier=risk_tier,
        stewardship_communities_json=list(payload.get("stewardship_communities") or []),
        record_salt_hex=salt,
    )
    session.add(asrt)
    session.flush()

    rev = AssertionRevision(
        id=new_uuid7(),
        ark_id=mint_ark(ArkObjectKind.ASSERTION, asrt_id, version=1, naan=naan, shoulder=shoulder),
        assertion_id=asrt.id,
        version_number=1,
        summary_statement=summary,
        valid_edtf=valid_edtf,
        valid_min_start=bounds.min_start,
        valid_max_start=bounds.max_start,
        valid_min_end=bounds.min_end,
        valid_max_end=bounds.max_end,
        valid_precision=bounds.precision.value,
        valid_set_semantics=bounds.set_semantics.value,
        comprehension_mode=vec.comprehension_mode.value,
        polarity=vec.polarity.value,
        evidentiary_status=vec.evidentiary_status.value,
        epistemic_vector_json=vec_json,
        created_by=contributor_id,
        reviewed_by=reviewer_id,
        change_rationale="Published via independent contribution review quorum.",
        canonical_sha256=digest,
        salted_commitment_hex=commit,
    )
    session.add(rev)
    session.flush()

    for sid in span_ids:
        session.add(
            AssertionEvidenceLink(
                assertion_revision_id=rev.id,
                evidence_span_id=sid,
                stance=EvidenceStance.SUPPORTS.value,
            )
        )

    asrt.current_revision_id = rev.id
    session.flush()

    register_lineage_node(
        session,
        node_kind="ASSERTION",
        object_id=asrt.id,
        ark_id=asrt.ark_id,
        content_sha256=digest,
    )
    return asrt


def adjudicate_and_incorporate_contribution(
    session: Session,
    *,
    contribution_id: uuid.UUID,
    preserve_as_plural_disagreement: bool | None = None,
    epistemic_relation_type: EpistemicRelationType | str | None = None,
    adjudicator_id: str | None = None,
    attestation: StewardAttestationEnvelope | None = None,
    settings: Settings | None = None,
    naan: str = "99999",
    shoulder: str = "sond",
) -> AdjudicationOutcome:
    """Verify Risk-Tier quorum and zero fabrication blocks, then incorporate contribution
    into the Ring 0 Knowledge Kernel (supporting plural disagreement preservation, draft
    assertion publication, versioned revision, community narrative layers, and relationship links).
    """
    contrib = session.get(ContributionRecord, contribution_id)
    if contrib is None:
        raise KeyError(f"ContributionRecord {contribution_id} not found.")

    if adjudicator_id is not None and not adjudicator_id.strip():
        raise GovernanceWorkflowError("adjudicator_id must be non-empty when provided.")

    expected_adjudicator = (
        adjudicator_id.strip()
        if adjudicator_id is not None
        else (attestation.actor_id.strip() if attestation is not None else "quorum_adjudicator")
    )
    primary_quorum_sha = compute_quorum_adjudication_payload_sha256(
        contribution_id=contribution_id,
        preserve_as_plural_disagreement=preserve_as_plural_disagreement,
        epistemic_relation_type=epistemic_relation_type,
    )
    alt_quorum_shas: tuple[str, ...] = (
        (canonical_sha256({"contribution_id": str(contribution_id)}),)
        if preserve_as_plural_disagreement is None and epistemic_relation_type is None
        else ()
    )
    att_mode, sig_hex, sig_nonce, audited_sha = _verify_or_enforce_workflow_attestation(
        session,
        attestation=attestation,
        expected_actor_id=expected_adjudicator,
        expected_action=GovernanceAttestationAction.ADJUDICATE_QUORUM.value,
        canonical_payload_sha256=primary_quorum_sha,
        alternate_payload_sha256s=alt_quorum_shas,
        accepted_target_identifiers={str(contribution_id), contrib.ark_id},
        settings=settings,
    )

    reviews = list(
        session.scalars(
            select(ContributionReview)
            .where(ContributionReview.contribution_id == contribution_id)
            .order_by(ContributionReview.reviewed_at.asc())
        ).all()
    )

    # 1. Hard Block on unresolved factual fabrication or rejection reviews
    blocking_rejections = [
        r
        for r in reviews
        if r.decision in {ReviewDecision.REJECT.value, ReviewDecision.REJECT_FABRICATION.value}
    ]
    if blocking_rejections:
        contrib.status = "REJECTED"
        session.flush()
        raise FabricationBlockedError(
            f"Contribution {contrib.ark_id} rejected due to evidentiary/fabrication block "
            f"by {blocking_rejections[0].reviewer_id!r}: {blocking_rejections[0].evidentiary_rationale}"
        )

    # 2. Evaluate Risk-Tier Independent Qualified Quorum (with Sybil ORCID/key defense-in-depth)
    req_approvals = required_quorum_for_risk_tier(contrib.risk_tier)
    is_high_risk = contrib.risk_tier != RiskTier.R0_PUBLIC_ARCHIVAL.value
    contributor_orcids, contributor_fps = _resolve_actor_principals(
        session, contrib.contributor_id.strip()
    )

    qualified_approvals: list[ContributionReview] = []
    seen_approvers: set[str] = set()
    seen_approver_orcids: set[str] = set()
    seen_approver_fps: set[str] = set()
    for rev in reviews:
        if rev.decision != ReviewDecision.APPROVE.value:
            continue
        clean_rev_actor = rev.reviewer_id.strip()
        if clean_rev_actor == contrib.contributor_id.strip():
            continue
        if clean_rev_actor in seen_approvers:
            continue
        rev_orcids, rev_fps = _resolve_actor_principals(session, clean_rev_actor)
        if (rev_orcids & contributor_orcids) or (rev_fps & contributor_fps):
            continue
        if (rev_orcids & seen_approver_orcids) or (rev_fps & seen_approver_fps):
            continue
        if _DISQUALIFYING_COI_RE.search(rev.conflict_of_interest_declaration):
            continue
        if is_high_risk and any(
            tag in _UNQUALIFIED_FOR_HIGH_RISK_TAGS for tag in rev.reviewer_expertise_tags_json
        ):
            continue
        seen_approvers.add(clean_rev_actor)
        seen_approver_orcids.update(rev_orcids)
        seen_approver_fps.update(rev_fps)
        qualified_approvals.append(rev)

    if len(qualified_approvals) < req_approvals:
        raise QuorumNotMetError(
            f"Risk tier {contrib.risk_tier} requires >= {req_approvals} independent qualified "
            f"approval(s), but contribution {contrib.ark_id} has {len(qualified_approvals)}."
        )

    lead_reviewer = qualified_approvals[0].reviewer_id
    effective_audit_actor = (
        adjudicator_id.strip()
        if adjudicator_id is not None
        else (attestation.actor_id.strip() if attestation is not None else lead_reviewer)
    )
    payload = contrib.payload_json

    plural_flag = (
        preserve_as_plural_disagreement
        if preserve_as_plural_disagreement is not None
        else (
            any(r.preserve_as_plural_disagreement for r in reviews)
            or bool(payload.get("preserve_as_plural_disagreement"))
        )
    )

    default_ep_rel = (
        EpistemicRelationType.GENUINE_FACTUAL_CONTRADICTION.value
        if contrib.contribution_type == ContributionType.CONTRADICTION_REPORT.value
        else EpistemicRelationType.INTERPRETIVE_FRAMING_DIVERGENCE.value
    )
    resolved_ep_rel = (
        (
            epistemic_relation_type.value
            if isinstance(epistemic_relation_type, EpistemicRelationType)
            else str(epistemic_relation_type)
        )
        if epistemic_relation_type is not None
        else str(payload.get("epistemic_relation_type") or default_ep_rel)
    )

    incorporated_ark: str | None = None
    dispute_rel_ark: str | None = None
    stale_ids: list[uuid.UUID] = []

    raw_competing_id = payload.get("competing_with_assertion_id") or (
        payload.get("target_assertion_id") if plural_flag else None
    )

    # Branch A: Plural Scholarly Disagreement Preservation (never overwrites!)
    if plural_flag and raw_competing_id:
        comp_id = (
            raw_competing_id
            if isinstance(raw_competing_id, uuid.UUID)
            else uuid.UUID(str(raw_competing_id))
        )
        if payload.get("assertion_id"):
            draft_id = (
                payload["assertion_id"]
                if isinstance(payload["assertion_id"], uuid.UUID)
                else uuid.UUID(str(payload["assertion_id"]))
            )
            pub_out = publish_assertion_from_review(
                session,
                assertion_id=draft_id,
                reviewer_id=lead_reviewer,
                review_rationale=qualified_approvals[0].evidentiary_rationale,
                preserve_as_plural_disagreement=True,
                competing_with_assertion_id=comp_id,
                epistemic_relation_type=resolved_ep_rel,
                naan=naan,
                shoulder=shoulder,
            )
            incorporated_ark = pub_out.assertion.ark_id
            dispute_rel_ark = (
                pub_out.dispute_relationship.ark_id if pub_out.dispute_relationship else None
            )
        else:
            existing_asrt = session.get(Assertion, comp_id)
            if existing_asrt is None:
                raise KeyError(f"Competing target Assertion {comp_id} not found.")
            existing_rev = get_assertion_revision(session, assertion_id=comp_id)
            merged_payload = {
                "subject_entity_id": payload.get(
                    "subject_entity_id", existing_asrt.subject_entity_id
                ),
                "object_entity_id": payload.get(
                    "object_entity_id", existing_asrt.object_entity_id
                ),
                "place_id": payload.get("place_id", existing_asrt.place_id),
                "predicate": payload.get("predicate", existing_asrt.predicate),
                "summary_statement": payload.get("summary_statement"),
                "valid_edtf": payload.get("valid_edtf", existing_rev.valid_edtf),
                "evidence_span_ids": payload.get("evidence_span_ids", []),
                "polarity": payload.get("polarity", Polarity.AFFIRMED.value),
            }
            new_asrt = _create_published_assertion_from_payload(
                session,
                payload=merged_payload,
                contributor_id=contrib.contributor_id,
                reviewer_id=lead_reviewer,
                risk_tier=contrib.risk_tier,
                force_contested_multi_perspective=True,
                naan=naan,
                shoulder=shoulder,
            )
            drel = link_plural_disagreement_assertions(
                session,
                first_assertion_id=comp_id,
                second_assertion_id=new_asrt.id,
                reviewer_id=lead_reviewer,
                epistemic_relation_type=resolved_ep_rel,
                rationale=qualified_approvals[0].evidentiary_rationale,
                naan=naan,
                shoulder=shoulder,
            )
            incorporated_ark = new_asrt.ark_id
            dispute_rel_ark = drel.ark_id

    # Branch B: Publish existing quarantined/in-review assertion
    elif payload.get("assertion_id"):
        aid = (
            payload["assertion_id"]
            if isinstance(payload["assertion_id"], uuid.UUID)
            else uuid.UUID(str(payload["assertion_id"]))
        )
        pub_out = publish_assertion_from_review(
            session,
            assertion_id=aid,
            reviewer_id=lead_reviewer,
            review_rationale=qualified_approvals[0].evidentiary_rationale,
            naan=naan,
            shoulder=shoulder,
        )
        incorporated_ark = pub_out.assertion.ark_id

    # Branch C: Revise existing assertion (`v1` -> `v2` + lineage stale propagation)
    elif payload.get("revise_assertion_id") or (
        contrib.contribution_type
        in {
            ContributionType.CORRECTION_REQUEST.value,
            ContributionType.ENTITY_CORRECTION.value,
        }
        and payload.get("target_assertion_id")
        and payload.get("summary_statement")
    ):
        raw_rev_id = payload.get("revise_assertion_id") or payload["target_assertion_id"]
        rev_aid = raw_rev_id if isinstance(raw_rev_id, uuid.UUID) else uuid.UUID(str(raw_rev_id))
        rev_out = _revise_assertion_version_core(
            session,
            assertion_id=rev_aid,
            updated_summary_statement=str(payload["summary_statement"]),
            revised_by=contrib.contributor_id,
            reviewed_by=lead_reviewer,
            change_rationale=qualified_approvals[0].evidentiary_rationale,
            updated_valid_edtf=payload.get("valid_edtf"),
            naan=naan,
            shoulder=shoulder,
        )
        incorporated_ark = rev_out.revision.ark_id
        stale_ids = rev_out.stale_downstream_object_ids

    # Branch D: CommunityNarrativeLayer (Lattice B non-overwriting community framing)
    elif (
        payload.get("community_slug")
        and payload.get("target_entity_id")
        and payload.get("contextual_narrative")
    ):
        tent_raw = payload["target_entity_id"]
        tent_id = tent_raw if isinstance(tent_raw, uuid.UUID) else uuid.UUID(str(tent_raw))
        layer = CommunityNarrativeLayer(
            target_entity_id=tent_id,
            community_slug=str(payload["community_slug"]).strip(),
            perspective_title=str(
                payload.get("perspective_title") or "Community Historical Context"
            ).strip(),
            contextual_narrative=str(payload["contextual_narrative"]).strip(),
            citing_assertion_ids_json=[
                str(x) for x in (payload.get("citing_assertion_ids") or [])
            ],
            steward_contributor_id=contrib.contributor_id,
        )
        session.add(layer)
        session.flush()
        incorporated_ark = f"{contrib.ark_id}#narrative-layer-{layer.id}"

    # Branch E: New Assertion from contribution payload
    elif (
        payload.get("subject_entity_id")
        and payload.get("summary_statement")
        and payload.get("valid_edtf")
    ):
        created_asrt = _create_published_assertion_from_payload(
            session,
            payload=payload,
            contributor_id=contrib.contributor_id,
            reviewer_id=lead_reviewer,
            risk_tier=contrib.risk_tier,
            force_contested_multi_perspective=False,
            naan=naan,
            shoulder=shoulder,
        )
        incorporated_ark = created_asrt.ark_id

    # Branch F: Relationship Proposal
    elif payload.get("from_entity_id") and payload.get("to_entity_id") and payload.get("relation_type"):
        fe_raw, te_raw = payload["from_entity_id"], payload["to_entity_id"]
        fe_id = fe_raw if isinstance(fe_raw, uuid.UUID) else uuid.UUID(str(fe_raw))
        te_id = te_raw if isinstance(te_raw, uuid.UUID) else uuid.UUID(str(te_raw))
        rel_id = new_uuid7()
        hrel = HistoricalRelationship(
            id=rel_id,
            ark_id=mint_ark(ArkObjectKind.RELATIONSHIP, rel_id, naan=naan, shoulder=shoulder),
            from_entity_id=fe_id,
            to_entity_id=te_id,
            relationship_semantics=str(
                payload.get(
                    "relationship_semantics", RelationshipSemantics.DIRECTLY_DOCUMENTED.value
                )
            ),
            relation_type=str(payload["relation_type"]).strip(),
            rationale=str(
                payload.get("rationale") or qualified_approvals[0].evidentiary_rationale
            ),
        )
        session.add(hrel)
        session.flush()
        incorporated_ark = hrel.ark_id

    # Branch G: Research Question Submission -> Open ResearchTask
    elif (
        contrib.contribution_type == ContributionType.RESEARCH_QUESTION_SUBMISSION.value
        and payload.get("title")
        and payload.get("description")
    ):
        task_id = new_uuid7()
        rtask = ResearchTask(
            id=task_id,
            ark_id=mint_ark(ArkObjectKind.TASK, task_id, naan=naan, shoulder=shoulder),
            gap_category="COMMUNITY_RESEARCH_QUESTION",
            title=str(payload["title"]).strip(),
            description=str(payload["description"]).strip(),
            required_expertise_tags_json=list(payload.get("required_expertise_tags") or []),
            priority_score=float(payload.get("priority_score", 0.50)),
            priority_breakdown_json={"community_question_baseline": 0.50},
            status="OPEN",
        )
        session.add(rtask)
        session.flush()
        incorporated_ark = rtask.ark_id

    else:
        incorporated_ark = contrib.ark_id

    contrib.status = "INCORPORATED"
    contrib.incorporated_object_ark = incorporated_ark

    if contrib.research_task_id is not None:
        linked_task = session.get(ResearchTask, contrib.research_task_id)
        if linked_task is not None:
            linked_task.status = "RESOLVED"

    session.flush()

    plural_preserved = bool(plural_flag and dispute_rel_ark is not None)
    append_governance_audit_event(
        session,
        event_type=GovernanceAuditEventType.QUORUM_ADJUDICATED.value,
        actor_id=effective_audit_actor,
        target_ark_id=contrib.ark_id,
        attestation_mode=att_mode,
        ed25519_signature_hex=sig_hex,
        signed_nonce=sig_nonce,
        payload_sha256=audited_sha,
        metadata={
            "contribution_id": str(contrib.id),
            "status": contrib.status,
            "effective_risk_tier": contrib.risk_tier,
            "required_approvals": req_approvals,
            "qualified_approval_count": len(qualified_approvals),
            "incorporated_object_ark": incorporated_ark,
            "plural_disagreement_preserved": plural_preserved,
        },
    )

    return AdjudicationOutcome(
        contribution_id=contrib.id,
        contribution_ark=contrib.ark_id,
        status=contrib.status,
        effective_risk_tier=contrib.risk_tier,
        required_approvals=req_approvals,
        qualified_approval_count=len(qualified_approvals),
        incorporated_object_ark=incorporated_ark,
        plural_disagreement_preserved=plural_preserved,
        dispute_relationship_ark=dispute_rel_ark,
        stale_downstream_ids=stale_ids,
    )


def adjudicate_contribution_quorum(
    session: Session,
    *,
    contribution_id: uuid.UUID,
    preserve_as_plural_disagreement: bool | None = None,
    epistemic_relation_type: EpistemicRelationType | str | None = None,
    adjudicator_id: str | None = None,
    attestation: StewardAttestationEnvelope | None = None,
    settings: Settings | None = None,
    naan: str = "99999",
    shoulder: str = "sond",
) -> AdjudicationOutcome:
    """Adjudicate independent review quorum and incorporate contribution into Ring 0 (with optional Ed25519 attestation)."""
    return adjudicate_and_incorporate_contribution(
        session,
        contribution_id=contribution_id,
        preserve_as_plural_disagreement=preserve_as_plural_disagreement,
        epistemic_relation_type=epistemic_relation_type,
        adjudicator_id=adjudicator_id,
        attestation=attestation,
        settings=settings,
        naan=naan,
        shoulder=shoulder,
    )


# ===========================================================================
# 3. R3 Contemporary Case Quadripartite Firewall (`upsert_r3_contemporary_case`)
# ===========================================================================


def _finding_establishes_verified_bias_motive(finding: Mapping[str, Any]) -> bool:
    """Return True iff `finding` represents a verified conviction or formal legal determination
    that sustained a bias/hate-crime or civil-rights finding.
    """
    if finding.get("verified") is False:
        return False
    if finding.get("bias_enhancement_sustained") is False:
        return False

    outcome_raw = str(
        finding.get("outcome") or finding.get("disposition") or ""
    ).strip().upper()
    return bool(
        outcome_raw
        and outcome_raw in _POSITIVE_ADJUDICATED_OUTCOMES
        and outcome_raw != "CONVICTED_BASE_OFFENSE_ONLY"
    )


def upsert_r3_contemporary_case(
    session: Session,
    *,
    event_entity_id: uuid.UUID,
    documented_event_summary: str,
    official_charges: Sequence[Mapping[str, Any]] | None = None,
    alleged_motives: Sequence[Mapping[str, Any]] | None = None,
    adjudicated_findings: Sequence[Mapping[str, Any]] | None = None,
    bias_motive_established_in_law: bool = False,
    private_living_persons_redacted: bool = True,
) -> R3ContemporaryCaseEnvelope:
    """Register or update an `R3ContemporaryCaseEnvelope` enforcing strict quadripartite
    epistemic separation (`documented_event_summary`, `official_charges`, `alleged_motives`,
    `adjudicated_findings`), living-private-person redaction, and the legal determination firewall:
    `bias_motive_established_in_law=True` is strictly forbidden unless `adjudicated_findings`
    contains a verified conviction or formal finding!
    """
    event_ent = session.get(Entity, event_entity_id)
    if event_ent is None or event_ent.tombstoned_at is not None:
        raise R3FirewallViolationError(
            f"Event Entity {event_entity_id} is missing or tombstoned."
        )

    if not private_living_persons_redacted:
        raise R3FirewallViolationError(
            "R3ContemporaryCaseEnvelope requires private_living_persons_redacted=True to protect "
            "living private individuals from doxxing and defamation per se."
        )

    summary_clean = documented_event_summary.strip()
    if not summary_clean:
        raise R3FirewallViolationError("documented_event_summary cannot be empty.")

    charges_list: list[dict[str, Any]] = []
    for idx, ch in enumerate(official_charges or ()):
        if not isinstance(ch, Mapping) or not ch:
            raise R3FirewallViolationError(
                f"official_charges[{idx}] must be a non-empty structured dictionary."
            )
        if ch.get("bias_motive_established_in_law") is True or ch.get("adjudicated_guilt") is True:
            raise R3FirewallViolationError(
                f"official_charges[{idx}] cannot assert adjudicated guilt or established bias motive; "
                "official charges record procedural filings only (presumed innocent)."
            )
        charges_list.append(dict(ch))

    motives_list: list[dict[str, Any]] = []
    for idx, mot in enumerate(alleged_motives or ()):
        if not isinstance(mot, Mapping) or not mot:
            raise R3FirewallViolationError(
                f"alleged_motives[{idx}] must be a non-empty structured dictionary."
            )
        has_attribution = any(
            bool(str(mot.get(k, "")).strip())
            for k in (
                "source",
                "asserted_by",
                "asserting_actor",
                "asserting_actor_type",
                "attributed_to",
            )
        )
        if not has_attribution:
            raise R3FirewallViolationError(
                f"alleged_motives[{idx}] must explicitly attribute who alleged the motive "
                "('source', 'asserted_by', or 'asserting_actor')."
            )
        if mot.get("established_in_law") is True:
            raise R3FirewallViolationError(
                f"alleged_motives[{idx}] cannot mark 'established_in_law=True'; "
                "adjudicated legal outcomes belong exclusively in adjudicated_findings."
            )
        motives_list.append(dict(mot))

    findings_list: list[dict[str, Any]] = []
    for idx, fnd in enumerate(adjudicated_findings or ()):
        if not isinstance(fnd, Mapping) or not fnd:
            raise R3FirewallViolationError(
                f"adjudicated_findings[{idx}] must be a non-empty structured dictionary."
            )
        outcome_str = str(fnd.get("outcome") or fnd.get("disposition") or "").strip()
        if not outcome_str:
            raise R3FirewallViolationError(
                f"adjudicated_findings[{idx}] requires an explicit 'outcome' or 'disposition'."
            )
        findings_list.append(dict(fnd))

    if bias_motive_established_in_law:
        if not findings_list:
            raise R3FirewallViolationError(
                "bias_motive_established_in_law=True is strictly forbidden when "
                "adjudicated_findings is empty."
            )
        if not any(_finding_establishes_verified_bias_motive(f) for f in findings_list):
            raise R3FirewallViolationError(
                "bias_motive_established_in_law=True requires at least one verified conviction, "
                "civil liability judgment, or confirmed commission finding in adjudicated_findings."
            )

    # Monotonically enforce R3 risk tier on the contemporary event entity
    event_ent.risk_tier = RiskTier.R3_LIVING_PERSON_OR_ACTIVE_LEGAL.value

    existing = session.scalar(
        select(R3ContemporaryCaseEnvelope).where(
            R3ContemporaryCaseEnvelope.event_entity_id == event_entity_id
        )
    )
    now = datetime.now(UTC)
    if existing is not None:
        existing.documented_event_summary = summary_clean
        existing.official_charges_json = charges_list
        existing.alleged_motives_json = motives_list
        existing.adjudicated_findings_json = findings_list
        existing.bias_motive_established_in_law = bias_motive_established_in_law
        existing.private_living_persons_redacted = private_living_persons_redacted
        existing.disposition_last_verified_at = now
        session.flush()
        return existing

    envelope = R3ContemporaryCaseEnvelope(
        event_entity_id=event_entity_id,
        documented_event_summary=summary_clean,
        official_charges_json=charges_list,
        alleged_motives_json=motives_list,
        adjudicated_findings_json=findings_list,
        bias_motive_established_in_law=bias_motive_established_in_law,
        private_living_persons_redacted=private_living_persons_redacted,
        disposition_last_verified_at=now,
    )
    session.add(envelope)
    session.flush()
    return envelope
