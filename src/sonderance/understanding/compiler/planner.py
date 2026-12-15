"""Deterministic UnderstandingPlan v1 compiler orchestrator."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from sqlalchemy.orm import Session

from sonderance.config import Settings, get_settings
from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.ids import ArkObjectKind, mint_ark, new_uuid7
from sonderance.understanding.compiler.lineage import finalize_and_persist_plan
from sonderance.understanding.compiler.modalities import (
    build_chronological_plan,
    build_evidentiary_dispute_plan,
    build_forecast_or_abstention_plan,
    build_relational_plan,
    build_spatial_plan,
    build_statistical_causal_plan,
)
from sonderance.understanding.compiler.retrieval import classify_modality as _classify_modality
from sonderance.understanding.compiler.types import (
    UnderstandingQuery,
    _ensure_query,
)
from sonderance.understanding.contracts import QueryModality, UnderstandingPlan


class DeterministicUnderstandingCompiler:
    """Zero-LLM deterministic compiler producing verified `UnderstandingPlan`s across all 6 modalities."""

    def __init__(self, *, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()

    @property
    def planner_mode(
        self,
    ) -> Literal["llm_verified_compiler", "deterministic_template_compiler"]:
        return "deterministic_template_compiler"

    def classify_modality(self, query: UnderstandingQuery | str) -> QueryModality:
        return _classify_modality(query)

    def compile_plan(
        self,
        session: Session,
        query: UnderstandingQuery | str,
        *,
        cas: ContentAddressedStore | None = None,
        persist_synthesis: bool = True,
    ) -> UnderstandingPlan:
        q = _ensure_query(query)
        modality = self.classify_modality(q)
        comms = set(q.caller_communities)
        roles = set(q.caller_roles)
        syn_ok = self._settings.allow_synthetic_records
        plan_id = new_uuid7()
        plan_ark = mint_ark(
            ArkObjectKind.PLAN,
            plan_id,
            naan=self._settings.ark_naan,
            shoulder=self._settings.ark_shoulder,
        )
        now = datetime.now(UTC)

        builders = {
            QueryModality.CHRONOLOGICAL: build_chronological_plan,
            QueryModality.SPATIAL: build_spatial_plan,
            QueryModality.RELATIONAL: build_relational_plan,
            QueryModality.EVIDENTIARY_DISPUTE: build_evidentiary_dispute_plan,
            QueryModality.STATISTICAL_CAUSAL: build_statistical_causal_plan,
            QueryModality.FORECAST_OR_ABSTENTION: build_forecast_or_abstention_plan,
        }
        ctx = builders[modality](
            session,
            q,
            comms=comms,
            roles=roles,
            syn_ok=syn_ok,
            cas=cas,
        )
        return finalize_and_persist_plan(
            session,
            q=q,
            modality=modality,
            ctx=ctx,
            plan_id=plan_id,
            plan_ark=plan_ark,
            now=now,
            planner_mode=self.planner_mode,
            settings=self._settings,
            comms=comms,
            roles=roles,
            syn_ok=syn_ok,
            cas=cas,
            persist_synthesis=persist_synthesis,
        )


def compile_understanding_plan(
    session: Session,
    query: UnderstandingQuery | str,
    *,
    cas: ContentAddressedStore | None = None,
    persist_synthesis: bool = True,
    settings: Settings | None = None,
) -> UnderstandingPlan:
    """Functional entrypoint for deterministic Ring 1 `UnderstandingPlan` v1 compilation."""
    compiler = DeterministicUnderstandingCompiler(settings=settings)
    return compiler.compile_plan(
        session,
        query,
        cas=cas,
        persist_synthesis=persist_synthesis,
    )

