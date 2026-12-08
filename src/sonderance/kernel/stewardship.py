"""Polycentric Federated Community Stewardship Engine (Asymmetric Two-Lattice Policy Algebra).

Implements:
- Lattice A (Protective Meet): Most-protective community rule governs raw R2/R3 sensitive
  materials, Local Contexts TK/BC labels (`TK SS`, `TK CO`, `TK S`), and generative AI exclusions,
  bounded below by the `PUBLIC_HISTORICAL_ACCOUNTABILITY_FLOOR` so public statutes, treaties,
  and court rulings cannot be pretextually hidden.
- Lattice B (Attribution & Interpretive Join): Aggregates all overlapping community attribution
  notices and parallel `CommunityNarrativeLayer` perspectives without allowing any single
  gatekeeper to erase shared cross-community histories (e.g., Black-Chinese Mississippi Delta,
  Afro-Indigenous Freedmen, Punjabi-Mexican California, Jewish civil rights solidarity).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from sonderance.kernel.epistemic import RiskTier
from sonderance.kernel.models import CommunityNarrativeLayer, CommunityStewardshipPolicy


class AccessRestrictionRank(IntEnum):
    """Monotonic lattice ordering from least restrictive (0) to most protective (3)."""

    PUBLIC_OPEN = 0
    ATTRIBUTION_AND_WARNING_REQUIRED = 1
    COMMUNITY_STEWARD_GATED = 2
    EMBARGOED_OR_SACRED = 3


_ACCESS_STR_TO_RANK: dict[str, AccessRestrictionRank] = {
    "PUBLIC_OPEN": AccessRestrictionRank.PUBLIC_OPEN,
    "ATTRIBUTION_AND_WARNING_REQUIRED": AccessRestrictionRank.ATTRIBUTION_AND_WARNING_REQUIRED,
    "COMMUNITY_STEWARD_GATED": AccessRestrictionRank.COMMUNITY_STEWARD_GATED,
    "EMBARGOED_OR_SACRED": AccessRestrictionRank.EMBARGOED_OR_SACRED,
}

# Public accountability records (statutes, treaties, published court opinions) cannot be
# hidden above ATTRIBUTION_AND_WARNING_REQUIRED even if tagged with a restrictive community policy.
PUBLIC_ACCOUNTABILITY_SOURCE_TYPES = frozenset(
    {"STATUTE", "TREATY", "COURT_OPINION", "FEDERAL_REGISTER", "CONGRESSIONAL_RECORD"}
)

# Local Contexts Traditional Knowledge / Biocultural Labels triggering active protocol gates
RESTRICTED_TK_LABELS = frozenset({"TK_SS", "TK SS", "TK_CO", "TK CO", "TK_S", "TK S"})
SENSITIVE_TK_LABELS = frozenset({"TK_CS", "TK CS", "BC_CV", "BC CV"})


@dataclass(frozen=True, slots=True)
class StewardshipDecision:
    allowed_for_caller: bool
    effective_access_level: str
    requires_trauma_content_gate: bool
    forbid_generative_training: bool
    public_accountability_floor_applied: bool
    combined_attribution_notices: tuple[str, ...]
    active_tk_bc_labels: tuple[str, ...]
    denial_reason: str | None = None


def evaluate_two_lattice_stewardship(
    session: Session,
    *,
    stewardship_communities: list[str],
    tk_bc_labels: list[str] | None = None,
    risk_tier: str = RiskTier.R0_PUBLIC_ARCHIVAL.value,
    source_type: str | None = None,
    is_living_private_person: bool = False,
    caller_communities: set[str] | None = None,
    caller_roles: set[str] | None = None,
    caller_acknowledged_trauma_gate: bool = True,
) -> StewardshipDecision:
    """Evaluate Asymmetric Two-Lattice Stewardship Policy across overlapping communities."""
    caller_comms = caller_communities or set()
    roles = caller_roles or set()
    labels = tuple(tk_bc_labels or [])

    # 1. Living private person protection (FOUNDATION.md Principles P03, P04, P13)
    if is_living_private_person and "ETHICS_REVIEWER" not in roles:
        return StewardshipDecision(
            allowed_for_caller=False,
            effective_access_level=AccessRestrictionRank.EMBARGOED_OR_SACRED.name,
            requires_trauma_content_gate=True,
            forbid_generative_training=True,
            public_accountability_floor_applied=False,
            combined_attribution_notices=(),
            active_tk_bc_labels=labels,
            denial_reason="Living private individual PII is protected from public disclosure.",
        )

    policies: list[CommunityStewardshipPolicy] = []
    if stewardship_communities:
        policies = list(
            session.scalars(
                select(CommunityStewardshipPolicy).where(
                    CommunityStewardshipPolicy.community_slug.in_(stewardship_communities)
                )
            ).all()
        )

    # Lattice A (Protective Meet — max restriction rank across participating stewards & TK labels)
    rank = AccessRestrictionRank.PUBLIC_OPEN
    trauma_gate = risk_tier in {
        RiskTier.R2_SENSITIVE_TRAUMA_OR_CULTURAL.value,
        RiskTier.R3_LIVING_PERSON_OR_ACTIVE_LEGAL.value,
    }
    forbid_ai_train = False
    attributions: list[str] = []

    for pol in sorted(policies, key=lambda p: p.community_slug):
        pol_rank = _ACCESS_STR_TO_RANK.get(pol.access_level, AccessRestrictionRank.PUBLIC_OPEN)
        if pol_rank > rank:
            rank = pol_rank
        trauma_gate = trauma_gate or pol.require_trauma_content_gate
        forbid_ai_train = forbid_ai_train or pol.forbid_generative_training
        # Lattice B (Attribution Join — union of all participating communities' attribution notices)
        if pol.required_attribution_notice:
            attributions.append(f"[{pol.community_name}] {pol.required_attribution_notice}")

    if any(lbl in RESTRICTED_TK_LABELS for lbl in labels):
        rank = max(rank, AccessRestrictionRank.COMMUNITY_STEWARD_GATED)
        forbid_ai_train = True
    if any(lbl in SENSITIVE_TK_LABELS for lbl in labels):
        rank = max(rank, AccessRestrictionRank.ATTRIBUTION_AND_WARNING_REQUIRED)
        trauma_gate = True
        forbid_ai_train = True

    # Apply PUBLIC_HISTORICAL_ACCOUNTABILITY_FLOOR for public legal/statutory records
    floor_applied = False
    if (
        source_type in PUBLIC_ACCOUNTABILITY_SOURCE_TYPES
        and rank > AccessRestrictionRank.ATTRIBUTION_AND_WARNING_REQUIRED
    ):
        rank = AccessRestrictionRank.ATTRIBUTION_AND_WARNING_REQUIRED
        floor_applied = True

    # Evaluate caller access against resolved Lattice A rank
    allowed = True
    denial_reason: str | None = None

    if rank == AccessRestrictionRank.EMBARGOED_OR_SACRED:
        if "STEWARD_ADMIN" not in roles:
            allowed = False
            denial_reason = (
                "Material is governed by sacred/embargoed cultural protocol (TK SS / Embargo)."
            )
    elif rank == AccessRestrictionRank.COMMUNITY_STEWARD_GATED:
        has_community_match = bool(caller_comms.intersection(stewardship_communities))
        if not (has_community_match or "STEWARD_ADMIN" in roles):
            allowed = False
            denial_reason = (
                "Material requires community steward authorization under CARE / Local Contexts protocol."
            )

    if allowed and trauma_gate and not caller_acknowledged_trauma_gate:
        allowed = False
        denial_reason = (
            "Opt-in distressing/graphic historical content acknowledgment required before viewing."
        )

    return StewardshipDecision(
        allowed_for_caller=allowed,
        effective_access_level=rank.name,
        requires_trauma_content_gate=trauma_gate,
        forbid_generative_training=forbid_ai_train,
        public_accountability_floor_applied=floor_applied,
        combined_attribution_notices=tuple(attributions),
        active_tk_bc_labels=labels,
        denial_reason=denial_reason,
    )


def get_joined_community_narratives(
    session: Session, *, target_entity_id: Any
) -> list[dict[str, Any]]:
    """Lattice B Interpretive Join: return all parallel community narratives without overwriting."""
    layers = session.scalars(
        select(CommunityNarrativeLayer)
        .where(CommunityNarrativeLayer.target_entity_id == target_entity_id)
        .order_by(CommunityNarrativeLayer.community_slug, CommunityNarrativeLayer.created_at)
    ).all()
    return [
        {
            "id": str(layer.id),
            "community_slug": layer.community_slug,
            "perspective_title": layer.perspective_title,
            "contextual_narrative": layer.contextual_narrative,
            "citing_assertion_ids": layer.citing_assertion_ids_json,
            "steward_contributor_id": layer.steward_contributor_id,
            "created_at": layer.created_at.isoformat(),
        }
        for layer in layers
    ]
