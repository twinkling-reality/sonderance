"""Core types, query model, errors, and planner protocol for the Understanding compiler."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol, runtime_checkable
from uuid import UUID

from pydantic import Field
from sqlalchemy.orm import Session

from sonderance.kernel.cas import ContentAddressedStore
from sonderance.understanding.contracts import (
    AnchoredTextRun,
    CrossViewSelection,
    DataBindingRef,
    DisclosureDepth,
    EpistemicBadge,
    QueryModality,
    StrictContractModel,
    UnderstandingPlan,
    ViewBlock,
)

_METRIC_TOKEN_SUB_RE = re.compile(r"\{\{metric:([a-zA-Z][a-zA-Z0-9_]{0,63})\}\}")
_SAFE_COL_IDENT_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]{0,63}$")


class PlanVerificationError(ValueError):
    """Raised by Ring 0 `KernelPlanVerifier` when an `UnderstandingPlan` fails zero-trust checks."""

    def __init__(self, message: str, *, violations: list[str] | None = None) -> None:
        super().__init__(message)
        self.violations: tuple[str, ...] = tuple(violations or [message])


class UnderstandingQuery(StrictContractModel):
    """Structured or natural-language public understanding request."""

    query_text: str = Field(min_length=1)
    modality_hint: QueryModality | None = None
    disclosure_depth: DisclosureDepth = DisclosureDepth.CONTEXTUAL
    focal_entity_id: UUID | None = None
    focal_dataset_id: UUID | None = None
    focal_analytical_run_id: UUID | None = None
    focal_forecast_id: UUID | None = None
    competing_assertion_ids: tuple[UUID, ...] = ()
    parameter_bindings: dict[str, Any] = Field(default_factory=dict)
    caller_communities: frozenset[str] = frozenset()
    caller_roles: frozenset[str] = frozenset()


@runtime_checkable
class UnderstandingPlannerProtocol(Protocol):
    """Replaceable model-independent interface for view planners (deterministic or verified LLM)."""

    @property
    def planner_mode(
        self,
    ) -> Literal["llm_verified_compiler", "deterministic_template_compiler"]: ...

    def classify_modality(self, query: UnderstandingQuery | str) -> QueryModality: ...

    def compile_plan(
        self,
        session: Session,
        query: UnderstandingQuery | str,
        *,
        cas: ContentAddressedStore | None = None,
        persist_synthesis: bool = True,
    ) -> UnderstandingPlan: ...


# ---------------------------------------------------------------------------
# SHARED STEWARDSHIP, SYNTHETIC ISOLATION, HASHING & METRIC HELPERS
# ---------------------------------------------------------------------------


def _ensure_query(query: UnderstandingQuery | str) -> UnderstandingQuery:
    if isinstance(query, UnderstandingQuery):
        return query
    return UnderstandingQuery(query_text=query)



LayoutIntent = Literal[
    "single_focus_with_caveats",
    "coordinated_spatial_chronicle",
    "relational_constellation_dossier",
    "evidentiary_dispute_triptych",
    "econometric_identification_workbench",
    "abstention_and_partial_bounds_brief",
]


@dataclass(slots=True)
class ModalityBuildContext:
    """Mutable accumulator populated by a modality builder before Ring-0 verification."""

    badge: EpistemicBadge = EpistemicBadge.SINGLE_SOURCE_PROVISIONAL
    layout_intent: LayoutIntent = "single_focus_with_caveats"
    upstream_specs: list[tuple[str, UUID, str, str, str]] = field(default_factory=list)
    bindings: list[DataBindingRef] = field(default_factory=list)
    narrative_runs: list[AnchoredTextRun] = field(default_factory=list)
    view_blocks: list[ViewBlock] = field(default_factory=list)
    interactions: list[CrossViewSelection] = field(default_factory=list)
