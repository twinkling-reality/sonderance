"""Zero-Hallucination UnderstandingPlan Compiler, Ring 0 Verifier, and Slice Resolver.

Implements:
- `UnderstandingPlannerProtocol`: Replaceable model-independent planner interface.
- `DeterministicUnderstandingCompiler`: 100% deterministic compiler (`SONDERANCE_LLM_PROVIDER=none`)
  classifying queries across all 6 modalities, binding exclusively to verified Kernel objects, and
  persisting `SynthesisArtifact` + Universal Lineage DAG nodes/edges.
- `KernelPlanVerifier` (`verify_understanding_plan`): Zero-trust Ring 0 gate rejecting missing,
  `DRAFT_QUARANTINE`, `TOMBSTONED_REDACTED`, restricted, synthetic-leaked, SHA-256-mismatched, or
  missing-metric plans.
- `resolve_understanding_plan`: Resolves `DataBindingRef` slices via DuckDB/PyArrow & SQLAlchemy,
  interpolates `{{metric:...}}` tokens, filters monotonically by `DisclosureDepth`, and surfaces
  live `STALE_DEPENDENCY` warnings.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import deque
from datetime import UTC, datetime
from typing import Any, Literal, Protocol, runtime_checkable
from uuid import UUID

import duckdb
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from sonderance.config import Settings, get_settings
from sonderance.ingestion.security import redact_living_person_pii
from sonderance.kernel.cas import ContentAddressedStore, ContentIntegrityError
from sonderance.kernel.epistemic import (
    EvidenceStance,
    EvidentiaryStatus,
    PublicationState,
    RiskTier,
)
from sonderance.kernel.ids import (
    ArkObjectKind,
    canonical_sha256,
    is_synthetic_uri,
    is_synthetic_uuid,
    mint_ark,
    new_uuid7,
)
from sonderance.kernel.lineage import (
    add_lineage_dependency,
    count_independent_provenance_chains,
    register_lineage_node,
)
from sonderance.kernel.models import (
    AnalyticalRun,
    Assertion,
    AssertionEvidenceLink,
    AssertionRevision,
    CaseClassificationProfile,
    ConnectionHypothesisRecord,
    Entity,
    EntityAlias,
    EvidenceSpan,
    ForecastRegistration,
    HistoricalRelationship,
    LineageNode,
    Place,
    PlaceLocation,
    R3ContemporaryCaseEnvelope,
    SourceArtifact,
    SpatialCrosswalk,
    StatisticalDataset,
    SynthesisArtifact,
)
from sonderance.kernel.stewardship import evaluate_two_lattice_stewardship
from sonderance.understanding.contracts import (
    AbstentionDiagnosticBlock,
    AnchoredTextRun,
    ChannelEncoding,
    ChannelSemanticType,
    CrossViewSelection,
    DataBindingRef,
    DataBindingSourceKind,
    DisclosureDepth,
    EpistemicBadge,
    EvidentiaryDisputeBlock,
    FailedGateCode,
    FilterPredicate,
    FreshnessBanner,
    FreshnessStatus,
    GrammarVisualBlock,
    LineageFreshnessManifest,
    MetricTokenPointer,
    QueryModality,
    RawEvidenceWitness,
    RelationalSubgraphBlock,
    ResolvedDataSlice,
    ResolvedNarrativeSegment,
    ResolvedUnderstandingResponse,
    StrictContractModel,
    UncertaintySemantics,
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


def _check_synthetic_guard(
    *,
    allow_synthetic: bool,
    record_label: str,
    record_id: UUID,
    is_synthetic_flag: bool = False,
    uri: str | None = None,
) -> str | None:
    if allow_synthetic:
        return None
    if is_synthetic_flag or is_synthetic_uuid(record_id) or (uri and is_synthetic_uri(uri)):
        return f"{record_label} ({record_id}) is marked synthetic and blocked in production mode."
    return None


def _is_assertion_usable(
    session: Session,
    asrt: Assertion,
    *,
    caller_communities: set[str],
    caller_roles: set[str],
    allow_synthetic: bool,
) -> tuple[bool, str | None]:
    syn_err = _check_synthetic_guard(
        allow_synthetic=allow_synthetic,
        record_label=f"Assertion {asrt.ark_id}",
        record_id=asrt.id,
        is_synthetic_flag=asrt.is_synthetic,
    )
    if syn_err:
        return False, syn_err
    if (
        asrt.tombstoned_at is not None
        or asrt.publication_state == PublicationState.TOMBSTONED_REDACTED.value
    ):
        return (
            False,
            f"Assertion {asrt.ark_id} ({asrt.id}) is TOMBSTONED_REDACTED and cannot be cited.",
        )
    if asrt.publication_state != PublicationState.PUBLISHED.value:
        return (
            False,
            f"Assertion {asrt.ark_id} ({asrt.id}) has publication_state={asrt.publication_state!r} "
            "(must be 'PUBLISHED').",
        )
    if asrt.current_revision_id is None:
        return False, f"Assertion {asrt.ark_id} ({asrt.id}) has no current_revision_id."
    rev = session.get(AssertionRevision, asrt.current_revision_id)
    if rev is None:
        return False, f"Assertion {asrt.ark_id} ({asrt.id}) is missing current AssertionRevision."
    dec = evaluate_two_lattice_stewardship(
        session,
        stewardship_communities=list(asrt.stewardship_communities_json or []),
        risk_tier=asrt.risk_tier,
        caller_communities=caller_communities,
        caller_roles=caller_roles,
        caller_acknowledged_trauma_gate=True,
    )
    if not dec.allowed_for_caller:
        return (
            False,
            f"Assertion {asrt.ark_id} ({asrt.id}) restricted by stewardship: {dec.denial_reason}",
        )
    return True, None


def _is_entity_usable(
    session: Session,
    ent: Entity,
    *,
    caller_communities: set[str],
    caller_roles: set[str],
    allow_synthetic: bool,
) -> tuple[bool, str | None]:
    syn_err = _check_synthetic_guard(
        allow_synthetic=allow_synthetic,
        record_label=f"Entity {ent.ark_id}",
        record_id=ent.id,
        is_synthetic_flag=ent.is_synthetic,
    )
    if syn_err:
        return False, syn_err
    if ent.tombstoned_at is not None:
        return False, f"Entity {ent.ark_id} ({ent.id}) is tombstoned."
    dec = evaluate_two_lattice_stewardship(
        session,
        stewardship_communities=list(ent.stewardship_communities_json or []),
        risk_tier=ent.risk_tier,
        is_living_private_person=ent.is_living_person,
        caller_communities=caller_communities,
        caller_roles=caller_roles,
        caller_acknowledged_trauma_gate=True,
    )
    if not dec.allowed_for_caller:
        return (
            False,
            f"Entity {ent.ark_id} ({ent.id}) restricted by stewardship: {dec.denial_reason}",
        )
    return True, None


def _is_source_usable(
    session: Session,
    src: SourceArtifact,
    *,
    caller_communities: set[str],
    caller_roles: set[str],
    allow_synthetic: bool,
) -> tuple[bool, str | None]:
    syn_err = _check_synthetic_guard(
        allow_synthetic=allow_synthetic,
        record_label=f"SourceArtifact {src.ark_id}",
        record_id=src.id,
        is_synthetic_flag=src.is_synthetic,
        uri=src.uri,
    )
    if syn_err:
        return False, syn_err
    if src.tombstoned_at is not None:
        return False, f"SourceArtifact {src.ark_id} ({src.id}) is tombstoned."
    dec = evaluate_two_lattice_stewardship(
        session,
        stewardship_communities=list(src.stewardship_communities_json or []),
        tk_bc_labels=list(src.tk_bc_labels_json or []),
        risk_tier=src.risk_tier,
        source_type=src.source_type,
        caller_communities=caller_communities,
        caller_roles=caller_roles,
        caller_acknowledged_trauma_gate=True,
    )
    if not dec.allowed_for_caller:
        return (
            False,
            f"SourceArtifact {src.ark_id} ({src.id}) restricted by stewardship: {dec.denial_reason}",
        )
    return True, None


def _published_assertions_for_entity_or_corpus(
    session: Session,
    *,
    entity_id: UUID | None,
    caller_communities: set[str],
    caller_roles: set[str],
    allow_synthetic: bool,
) -> list[tuple[Assertion, AssertionRevision]]:
    all_asrts = session.scalars(
        select(Assertion)
        .where(
            Assertion.publication_state == PublicationState.PUBLISHED.value,
            Assertion.tombstoned_at.is_(None),
        )
        .order_by(Assertion.ark_id.asc())
    ).all()

    usable: list[tuple[Assertion, AssertionRevision]] = []
    entity_scoped: list[tuple[Assertion, AssertionRevision]] = []
    for asrt in all_asrts:
        ok, _ = _is_assertion_usable(
            session,
            asrt,
            caller_communities=caller_communities,
            caller_roles=caller_roles,
            allow_synthetic=allow_synthetic,
        )
        if not ok or asrt.current_revision_id is None:
            continue
        rev = session.get(AssertionRevision, asrt.current_revision_id)
        if rev is None:
            continue
        usable.append((asrt, rev))
        if entity_id is not None and (
            asrt.subject_entity_id == entity_id or asrt.object_entity_id == entity_id
        ):
            entity_scoped.append((asrt, rev))

    return entity_scoped if (entity_id is not None and entity_scoped) else usable


def _compute_binding_target_sha256(
    session: Session,
    *,
    source_kind: DataBindingSourceKind,
    target_artifact_id: UUID,
    caller_communities: set[str],
    caller_roles: set[str],
    allow_synthetic: bool,
) -> str:
    """Compute canonical SHA-256 expected for a `DataBindingRef` target."""
    if source_kind == "statistical_dataset_version":
        ds = session.get(StatisticalDataset, target_artifact_id)
        if ds is None:
            raise PlanVerificationError(
                f"StatisticalDataset {target_artifact_id} does not exist."
            )
        syn_err = _check_synthetic_guard(
            allow_synthetic=allow_synthetic,
            record_label=f"StatisticalDataset {ds.ark_id}",
            record_id=ds.id,
            is_synthetic_flag=ds.is_synthetic,
        )
        if syn_err:
            raise PlanVerificationError(syn_err)
        return ds.parquet_sha256

    if source_kind == "analytical_run_table":
        run = session.get(AnalyticalRun, target_artifact_id)
        if run is None:
            raise PlanVerificationError(f"AnalyticalRun {target_artifact_id} does not exist.")
        syn_err = _check_synthetic_guard(
            allow_synthetic=allow_synthetic,
            record_label=f"AnalyticalRun {run.ark_id}",
            record_id=run.id,
        )
        if syn_err:
            raise PlanVerificationError(syn_err)
        if run.freshness_status == FreshnessStatus.INVALIDATED_RETRACTED.value:
            raise PlanVerificationError(
                f"AnalyticalRun {run.ark_id} ({run.id}) is INVALIDATED_RETRACTED."
            )
        ds = session.get(StatisticalDataset, run.dataset_id)
        if ds is None:
            raise PlanVerificationError(
                f"AnalyticalRun {run.ark_id} references missing dataset {run.dataset_id}."
            )
        ds_syn_err = _check_synthetic_guard(
            allow_synthetic=allow_synthetic,
            record_label=f"StatisticalDataset {ds.ark_id}",
            record_id=ds.id,
            is_synthetic_flag=ds.is_synthetic,
        )
        if ds_syn_err:
            raise PlanVerificationError(ds_syn_err)
        return run.canonical_sha256

    if source_kind == "forecast_registration_bounds":
        fc = session.get(ForecastRegistration, target_artifact_id)
        if fc is None:
            raise PlanVerificationError(
                f"ForecastRegistration {target_artifact_id} does not exist."
            )
        syn_err = _check_synthetic_guard(
            allow_synthetic=allow_synthetic,
            record_label=f"ForecastRegistration {fc.ark_id}",
            record_id=fc.id,
        )
        if syn_err:
            raise PlanVerificationError(syn_err)
        if fc.freshness_status == FreshnessStatus.INVALIDATED_RETRACTED.value:
            raise PlanVerificationError(
                f"ForecastRegistration {fc.ark_id} ({fc.id}) is INVALIDATED_RETRACTED."
            )
        ds = session.get(StatisticalDataset, fc.dataset_id)
        if ds is None:
            raise PlanVerificationError(
                f"ForecastRegistration {fc.ark_id} references missing dataset {fc.dataset_id}."
            )
        ds_syn_err = _check_synthetic_guard(
            allow_synthetic=allow_synthetic,
            record_label=f"StatisticalDataset {ds.ark_id}",
            record_id=ds.id,
            is_synthetic_flag=ds.is_synthetic,
        )
        if ds_syn_err:
            raise PlanVerificationError(ds_syn_err)
        return fc.preregistration_sha256

    if source_kind in {
        "temporal_assertion_query",
        "spatial_assertion_query",
        "entity_lineage_subgraph",
    }:
        ent = session.get(Entity, target_artifact_id)
        if ent is None:
            raise PlanVerificationError(
                f"Entity {target_artifact_id} referenced by {source_kind} does not exist."
            )
        ok, err = _is_entity_usable(
            session,
            ent,
            caller_communities=caller_communities,
            caller_roles=caller_roles,
            allow_synthetic=allow_synthetic,
        )
        if not ok:
            raise PlanVerificationError(err or f"Entity {target_artifact_id} unusable.")
        pairs = _published_assertions_for_entity_or_corpus(
            session,
            entity_id=ent.id,
            caller_communities=caller_communities,
            caller_roles=caller_roles,
            allow_synthetic=allow_synthetic,
        )
        if source_kind == "entity_lineage_subgraph":
            rels = session.scalars(
                select(HistoricalRelationship).order_by(HistoricalRelationship.ark_id.asc())
            ).all()
            usable_rel_arks: list[str] = []
            for rel in rels:
                if rel.backing_assertion_id is not None:
                    b_asrt = session.get(Assertion, rel.backing_assertion_id)
                    if b_asrt is None:
                        continue
                    b_ok, _ = _is_assertion_usable(
                        session,
                        b_asrt,
                        caller_communities=caller_communities,
                        caller_roles=caller_roles,
                        allow_synthetic=allow_synthetic,
                    )
                    if not b_ok:
                        continue
                usable_rel_arks.append(rel.ark_id)
            return canonical_sha256(
                {
                    "entity_ark": ent.ark_id,
                    "source_kind": source_kind,
                    "assertion_revisions": [rev.canonical_sha256 for _, rev in pairs],
                    "relationship_arks": usable_rel_arks,
                }
            )
        return canonical_sha256(
            {
                "entity_ark": ent.ark_id,
                "source_kind": source_kind,
                "assertion_revisions": [rev.canonical_sha256 for _, rev in pairs],
            }
        )

    if source_kind == "contestation_evidence_matrix":
        asrt = session.get(Assertion, target_artifact_id)
        if asrt is not None:
            ok, err = _is_assertion_usable(
                session,
                asrt,
                caller_communities=caller_communities,
                caller_roles=caller_roles,
                allow_synthetic=allow_synthetic,
            )
            if not ok or asrt.current_revision_id is None:
                raise PlanVerificationError(err or f"Assertion {target_artifact_id} unusable.")
            rev = session.get(AssertionRevision, asrt.current_revision_id)
            if rev is None:
                raise PlanVerificationError(
                    f"Assertion {asrt.ark_id} missing current AssertionRevision."
                )
            return rev.canonical_sha256

        ent = session.get(Entity, target_artifact_id)
        if ent is not None:
            ok, err = _is_entity_usable(
                session,
                ent,
                caller_communities=caller_communities,
                caller_roles=caller_roles,
                allow_synthetic=allow_synthetic,
            )
            if not ok:
                raise PlanVerificationError(err or f"Entity {target_artifact_id} unusable.")
            pairs = _published_assertions_for_entity_or_corpus(
                session,
                entity_id=ent.id,
                caller_communities=caller_communities,
                caller_roles=caller_roles,
                allow_synthetic=allow_synthetic,
            )
            return canonical_sha256(
                {
                    "entity_ark": ent.ark_id,
                    "source_kind": source_kind,
                    "assertion_revisions": [rev.canonical_sha256 for _, rev in pairs],
                }
            )
        raise PlanVerificationError(
            f"Target {target_artifact_id} for contestation_evidence_matrix does not exist."
        )

    raise PlanVerificationError(f"Unsupported DataBindingRef.source_kind: {source_kind!r}")


def _coerce_scalar_metric(value: Any, *, label: str) -> float | int | str:
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise PlanVerificationError(f"Non-finite float metric in {label}.")
        return value
    if isinstance(value, str):
        return value
    raise PlanVerificationError(
        f"Metric {label} resolved to non-scalar value of type {type(value).__name__}."
    )


def _lookup_nested_key(mapping: dict[str, Any], dotted_key: str) -> tuple[bool, Any]:
    if dotted_key in mapping:
        return True, mapping[dotted_key]
    parts = dotted_key.split(".")
    curr: Any = mapping
    for part in parts:
        if isinstance(curr, dict) and part in curr:
            curr = curr[part]
        elif isinstance(curr, list) and part.isdigit() and int(part) < len(curr):
            curr = curr[int(part)]
        else:
            return False, None
    return True, curr


def _resolve_metric_pointer(
    session: Session,
    ptr: MetricTokenPointer,
    *,
    caller_communities: set[str],
    caller_roles: set[str],
    allow_synthetic: bool,
) -> float | int | str:
    """Verify and resolve a `MetricTokenPointer` against Ring 0 SQL records."""
    if ptr.analytical_run_id is not None:
        run = session.get(AnalyticalRun, ptr.analytical_run_id)
        if run is None:
            raise PlanVerificationError(
                f"MetricTokenPointer {ptr.token_key!r} references missing AnalyticalRun "
                f"{ptr.analytical_run_id}."
            )
        syn_err = _check_synthetic_guard(
            allow_synthetic=allow_synthetic,
            record_label=f"AnalyticalRun {run.ark_id}",
            record_id=run.id,
        )
        if syn_err:
            raise PlanVerificationError(syn_err)
        if run.freshness_status == FreshnessStatus.INVALIDATED_RETRACTED.value:
            raise PlanVerificationError(
                f"AnalyticalRun {run.ark_id} referenced by metric {ptr.token_key!r} "
                "is INVALIDATED_RETRACTED."
            )
        builtin_run: dict[str, Any] = {
            "random_seed": run.random_seed,
            "code_version": run.code_version,
            "epistemic_rung": run.epistemic_rung,
            "method_family": run.method_family,
        }
        for candidate_map in (
            run.estimates_json or {},
            run.uncertainty_json or {},
            run.diagnostics_json or {},
            run.sensitivity_json or {},
            builtin_run,
        ):
            found, val = _lookup_nested_key(candidate_map, ptr.metric_name)
            if found and val is not None:
                return _coerce_scalar_metric(
                    val, label=f"{run.ark_id}:{ptr.metric_name}"
                )
        raise PlanVerificationError(
            f"Missing metric key {ptr.metric_name!r} on AnalyticalRun {run.ark_id} "
            f"({ptr.analytical_run_id})."
        )

    if ptr.forecast_registration_id is not None:
        fc = session.get(ForecastRegistration, ptr.forecast_registration_id)
        if fc is None:
            raise PlanVerificationError(
                f"MetricTokenPointer {ptr.token_key!r} references missing ForecastRegistration "
                f"{ptr.forecast_registration_id}."
            )
        syn_err = _check_synthetic_guard(
            allow_synthetic=allow_synthetic,
            record_label=f"ForecastRegistration {fc.ark_id}",
            record_id=fc.id,
        )
        if syn_err:
            raise PlanVerificationError(syn_err)
        if fc.freshness_status == FreshnessStatus.INVALIDATED_RETRACTED.value:
            raise PlanVerificationError(
                f"ForecastRegistration {fc.ark_id} referenced by metric {ptr.token_key!r} "
                "is INVALIDATED_RETRACTED."
            )
        builtin_fc: dict[str, Any] = {
            "horizon_periods": fc.horizon_periods,
            "training_period": fc.training_period,
            "manski_bound_row_count": len(fc.manski_bounds_fallback_json or []),
            "forecast_interval_count": len(fc.forecast_intervals_json or []),
            "failed_gate_code": fc.failed_gate_code or "NONE",
        }
        for candidate_map in (
            fc.backtest_metrics_json or {},
            fc.baseline_comparison_json or {},
            fc.model_spec_json or {},
            builtin_fc,
        ):
            found, val = _lookup_nested_key(candidate_map, ptr.metric_name)
            if found and val is not None:
                return _coerce_scalar_metric(val, label=f"{fc.ark_id}:{ptr.metric_name}")
        raise PlanVerificationError(
            f"Missing metric key {ptr.metric_name!r} on ForecastRegistration {fc.ark_id} "
            f"({ptr.forecast_registration_id})."
        )

    if ptr.dataset_id is not None:
        ds = session.get(StatisticalDataset, ptr.dataset_id)
        if ds is None:
            raise PlanVerificationError(
                f"MetricTokenPointer {ptr.token_key!r} references missing StatisticalDataset "
                f"{ptr.dataset_id}."
            )
        syn_err = _check_synthetic_guard(
            allow_synthetic=allow_synthetic,
            record_label=f"StatisticalDataset {ds.ark_id}",
            record_id=ds.id,
            is_synthetic_flag=ds.is_synthetic,
        )
        if syn_err:
            raise PlanVerificationError(syn_err)
        ds_metrics: dict[str, Any] = {
            "row_count": ds.row_count,
            "column_count": len(ds.schema_json or {}),
            "missingness_regime": ds.missingness_regime,
            "version": ds.version,
            "measurement_break_count": len(ds.known_measurement_breaks_json or []),
        }
        if ptr.metric_name in ds_metrics:
            return _coerce_scalar_metric(
                ds_metrics[ptr.metric_name], label=f"{ds.ark_id}:{ptr.metric_name}"
            )
        raise PlanVerificationError(
            f"Missing metric key {ptr.metric_name!r} on StatisticalDataset {ds.ark_id} "
            f"({ptr.dataset_id})."
        )

    if ptr.assertion_id is not None:
        asrt = session.get(Assertion, ptr.assertion_id)
        if asrt is None:
            raise PlanVerificationError(
                f"MetricTokenPointer {ptr.token_key!r} references missing Assertion "
                f"{ptr.assertion_id}."
            )
        ok, err = _is_assertion_usable(
            session,
            asrt,
            caller_communities=caller_communities,
            caller_roles=caller_roles,
            allow_synthetic=allow_synthetic,
        )
        if not ok or asrt.current_revision_id is None:
            raise PlanVerificationError(err or f"Assertion {ptr.assertion_id} unusable.")
        rev = session.get(AssertionRevision, asrt.current_revision_id)
        if rev is None:
            raise PlanVerificationError(
                f"Assertion {asrt.ark_id} missing current AssertionRevision."
            )
        links = session.scalars(
            select(AssertionEvidenceLink).where(
                AssertionEvidenceLink.assertion_revision_id == rev.id
            )
        ).all()
        support_span_ids: list[UUID] = []
        contradict_count = 0
        for lnk in links:
            sp = session.get(EvidenceSpan, lnk.evidence_span_id)
            if sp is None:
                continue
            src = session.get(SourceArtifact, sp.source_id)
            if src is None:
                continue
            s_ok, _ = _is_source_usable(
                session,
                src,
                caller_communities=caller_communities,
                caller_roles=caller_roles,
                allow_synthetic=allow_synthetic,
            )
            if not s_ok:
                continue
            if lnk.stance == EvidenceStance.SUPPORTS.value:
                support_span_ids.append(sp.id)
            elif lnk.stance == EvidenceStance.CONTRADICTS.value:
                contradict_count += 1

        cp = (rev.epistemic_vector_json or {}).get("corroboration_profile", {})
        core_days = (
            max(0, rev.valid_min_end - rev.valid_max_start + 1)
            if rev.valid_max_start <= rev.valid_min_end
            else 0
        )
        asrt_metrics: dict[str, Any] = {
            "supporting_evidence_span_count": max(
                int(cp.get("supporting_evidence_span_count", 0)), len(support_span_ids)
            ),
            "independent_provenance_chain_count": max(
                int(cp.get("independent_provenance_chain_count", 0)),
                count_independent_provenance_chains(session, support_span_ids),
            ),
            "contradicting_assertion_count": int(cp.get("contradicting_assertion_count", 0)),
            "contradicting_span_count": contradict_count,
            "valid_guaranteed_core_days": core_days,
            "latest_version_number": asrt.latest_version_number,
            "valid_edtf": rev.valid_edtf,
        }
        if isinstance(asrt.object_value_json, dict):
            found, val = _lookup_nested_key(asrt.object_value_json, ptr.metric_name)
            if found and val is not None:
                return _coerce_scalar_metric(val, label=f"{asrt.ark_id}:{ptr.metric_name}")
        if ptr.metric_name in asrt_metrics:
            return _coerce_scalar_metric(
                asrt_metrics[ptr.metric_name], label=f"{asrt.ark_id}:{ptr.metric_name}"
            )
        raise PlanVerificationError(
            f"Missing metric key {ptr.metric_name!r} on Assertion {asrt.ark_id} "
            f"({ptr.assertion_id})."
        )

    raise PlanVerificationError(f"MetricTokenPointer {ptr.token_key!r} has no target ID.")


def _format_metric_value(val: float | int | str) -> str:
    if isinstance(val, float):
        if val.is_integer():
            return f"{val:.1f}"
        return f"{val:.4g}"
    return str(val)


def _interpolate_text_run(
    session: Session,
    run: AnchoredTextRun,
    *,
    caller_communities: set[str],
    caller_roles: set[str],
    allow_synthetic: bool,
) -> tuple[str, dict[str, float | int | str]]:
    resolved: dict[str, float | int | str] = {}
    for ptr in run.metric_tokens:
        resolved[ptr.token_key] = _resolve_metric_pointer(
            session,
            ptr,
            caller_communities=caller_communities,
            caller_roles=caller_roles,
            allow_synthetic=allow_synthetic,
        )

    def _repl(match: re.Match[str]) -> str:
        key = match.group(1)
        if key not in resolved:
            raise PlanVerificationError(
                f"Unresolved metric placeholder {{{{metric:{key}}}}} in segment {run.segment_id!r}."
            )
        return _format_metric_value(resolved[key])

    rendered = _METRIC_TOKEN_SUB_RE.sub(_repl, run.template_text)
    return rendered, resolved


# ---------------------------------------------------------------------------
# ZERO-TRUST RING 0 PLAN VERIFIER
# ---------------------------------------------------------------------------


class KernelPlanVerifier:
    """Zero-trust Ring 0 gate verifying every UUID, publication state, SHA-256, and metric key."""

    def __init__(self, *, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()

    def verify(
        self,
        session: Session,
        plan: UnderstandingPlan,
        *,
        cas: ContentAddressedStore | None = None,
        caller_communities: set[str] | frozenset[str] | None = None,
        caller_roles: set[str] | frozenset[str] | None = None,
        allow_synthetic: bool | None = None,
        allow_stale_persisted_synthesis: bool = False,
    ) -> UnderstandingPlan:
        comms = set(caller_communities or ())
        roles = set(caller_roles or ())
        syn_ok = (
            self._settings.allow_synthetic_records if allow_synthetic is None else allow_synthetic
        )
        violations: list[str] = []

        if not syn_ok and is_synthetic_uuid(plan.plan_id):
            violations.append(f"Plan ID {plan.plan_id} uses synthetic UUIDv8 prefix.")

        is_verified_stale_persisted = False
        if allow_stale_persisted_synthesis:
            persisted_syn = session.get(SynthesisArtifact, plan.plan_id)
            if (
                persisted_syn is not None
                and persisted_syn.freshness_status == FreshnessStatus.STALE_DEPENDENCY.value
                and persisted_syn.canonical_sha256 == canonical_sha256(plan.model_dump(mode="json"))
            ):
                is_verified_stale_persisted = True

        assertion_derived_kinds = {
            "temporal_assertion_query",
            "spatial_assertion_query",
            "entity_lineage_subgraph",
            "contestation_evidence_matrix",
        }
        bindings_by_id: dict[str, DataBindingRef] = {b.binding_id: b for b in plan.data_bindings}

        # 1. Verify every DataBindingRef against SQL + CAS SHA-256
        for binding in plan.data_bindings:
            try:
                actual_sha = _compute_binding_target_sha256(
                    session,
                    source_kind=binding.source_kind,
                    target_artifact_id=binding.target_artifact_id,
                    caller_communities=comms,
                    caller_roles=roles,
                    allow_synthetic=syn_ok,
                )
                if actual_sha != binding.expected_content_sha256 and not (
                    is_verified_stale_persisted and binding.source_kind in assertion_derived_kinds
                ):
                    violations.append(
                        f"DataBindingRef {binding.binding_id!r} SHA-256 mismatch: "
                        f"expected {binding.expected_content_sha256}, actual {actual_sha}."
                    )
                if binding.source_kind == "statistical_dataset_version":
                    ds = session.get(StatisticalDataset, binding.target_artifact_id)
                    if ds is not None:
                        if ds.schema_json:
                            unknown_cols = [
                                c for c in binding.projected_fields if c not in ds.schema_json
                            ]
                            if unknown_cols:
                                violations.append(
                                    f"DataBindingRef {binding.binding_id!r} projects unknown "
                                    f"columns {unknown_cols} not in dataset {ds.ark_id}."
                                )
                        if cas is not None:
                            try:
                                cas.parquet_path(ds.parquet_sha256)
                            except (FileNotFoundError, ContentIntegrityError) as exc:
                                violations.append(
                                    f"DataBindingRef {binding.binding_id!r} CAS Parquet check "
                                    f"failed: {exc}"
                                )
                if binding.spatial_crosswalk_id is not None:
                    xwalk = session.get(SpatialCrosswalk, binding.spatial_crosswalk_id)
                    if xwalk is None:
                        violations.append(
                            f"DataBindingRef {binding.binding_id!r} references missing "
                            f"SpatialCrosswalk {binding.spatial_crosswalk_id}."
                        )
                    else:
                        xw_syn = _check_synthetic_guard(
                            allow_synthetic=syn_ok,
                            record_label=f"SpatialCrosswalk {xwalk.ark_id}",
                            record_id=xwalk.id,
                            is_synthetic_flag=xwalk.is_synthetic,
                            uri=xwalk.source_uri,
                        )
                        if xw_syn:
                            violations.append(xw_syn)
            except PlanVerificationError as exc:
                violations.extend(exc.violations)

        # 2. Collect all AnchoredTextRuns (top-level + inside AbstentionDiagnosticBlocks)
        all_runs: list[AnchoredTextRun] = list(plan.narrative_runs)
        for blk in plan.view_blocks:
            if isinstance(blk, AbstentionDiagnosticBlock):
                all_runs.append(blk.formal_obstruction_summary)

        for text_run in all_runs:
            for asrt_id in text_run.assertion_ids:
                asrt = session.get(Assertion, asrt_id)
                if asrt is None:
                    violations.append(
                        f"AnchoredTextRun {text_run.segment_id!r} cites non-existent "
                        f"Assertion {asrt_id}."
                    )
                    continue
                ok, err = _is_assertion_usable(
                    session,
                    asrt,
                    caller_communities=comms,
                    caller_roles=roles,
                    allow_synthetic=syn_ok,
                )
                if not ok:
                    violations.append(err or f"Assertion {asrt_id} is not usable.")

            for span_id in text_run.evidence_span_ids:
                span = session.get(EvidenceSpan, span_id)
                if span is None:
                    violations.append(
                        f"AnchoredTextRun {text_run.segment_id!r} cites non-existent "
                        f"EvidenceSpan {span_id}."
                    )
                    continue
                src = session.get(SourceArtifact, span.source_id)
                if src is None:
                    violations.append(
                        f"EvidenceSpan {span.ark_id} ({span_id}) references missing SourceArtifact."
                    )
                    continue
                s_ok, s_err = _is_source_usable(
                    session,
                    src,
                    caller_communities=comms,
                    caller_roles=roles,
                    allow_synthetic=syn_ok,
                )
                if not s_ok:
                    violations.append(
                        s_err or f"SourceArtifact {src.id} for span {span_id} unusable."
                    )

            for ptr in text_run.metric_tokens:
                try:
                    _resolve_metric_pointer(
                        session,
                        ptr,
                        caller_communities=comms,
                        caller_roles=roles,
                        allow_synthetic=syn_ok,
                    )
                except PlanVerificationError as exc:
                    violations.extend(exc.violations)

        # 3. Verify ViewBlock epistemic & ForecastEligibilityGate constraints
        for blk in plan.view_blocks:
            if isinstance(blk, EvidentiaryDisputeBlock):
                for comp_id in blk.competing_assertion_ids:
                    comp_asrt = session.get(Assertion, comp_id)
                    if comp_asrt is None:
                        violations.append(
                            f"EvidentiaryDisputeBlock {blk.block_id!r} references missing "
                            f"Assertion {comp_id}."
                        )
                        continue
                    ok, err = _is_assertion_usable(
                        session,
                        comp_asrt,
                        caller_communities=comms,
                        caller_roles=roles,
                        allow_synthetic=syn_ok,
                    )
                    if not ok:
                        violations.append(err or f"Competing Assertion {comp_id} unusable.")
            elif isinstance(blk, GrammarVisualBlock):
                b_ref = bindings_by_id.get(blk.data_binding_id)
                if b_ref is not None and b_ref.source_kind == "forecast_registration_bounds":
                    fc = session.get(ForecastRegistration, b_ref.target_artifact_id)
                    if (
                        fc is not None
                        and not fc.eligibility_gate_passed
                        and (
                            blk.mark_intent != "manski_bounds_bracket"
                            or not blk.forbid_central_point_line
                        )
                    ):
                        violations.append(
                            f"GrammarVisualBlock {blk.block_id!r} attempts point/fan rendering "
                            f"({blk.mark_intent!r}) on abstained ForecastRegistration {fc.ark_id}; "
                            "only 'manski_bounds_bracket' with forbid_central_point_line=True "
                            "is permitted."
                        )

        if violations:
            joined = "; ".join(violations)
            raise PlanVerificationError(
                f"UnderstandingPlan {plan.plan_id} failed Ring 0 verification: {joined}",
                violations=violations,
            )
        return plan


def verify_understanding_plan(
    session: Session,
    plan: UnderstandingPlan,
    *,
    cas: ContentAddressedStore | None = None,
    caller_communities: set[str] | frozenset[str] | None = None,
    caller_roles: set[str] | frozenset[str] | None = None,
    allow_synthetic: bool | None = None,
    allow_stale_persisted_synthesis: bool = False,
) -> UnderstandingPlan:
    """Functional entrypoint for zero-trust Ring 0 `UnderstandingPlan` verification."""
    verifier = KernelPlanVerifier()
    return verifier.verify(
        session,
        plan,
        cas=cas,
        caller_communities=caller_communities,
        caller_roles=caller_roles,
        allow_synthetic=allow_synthetic,
        allow_stale_persisted_synthesis=allow_stale_persisted_synthesis,
    )


# ---------------------------------------------------------------------------
# DETERMINISTIC SLICE RESOLVER (DUCKDB / PYARROW + SQLALCHEMY)
# ---------------------------------------------------------------------------


def _apply_python_filters(
    rows: list[dict[str, Any]],
    filters: tuple[FilterPredicate, ...],
    parameter_bindings: dict[str, Any],
) -> list[dict[str, Any]]:
    result = rows
    for flt in filters:
        if flt.bound_param_key not in parameter_bindings:
            continue
        bound_val = parameter_bindings[flt.bound_param_key]
        if bound_val is None:
            continue
        col = flt.field_name
        if flt.op == "eq":
            result = [r for r in result if r.get(col) == bound_val]
        elif flt.op == "neq":
            result = [r for r in result if r.get(col) != bound_val]
        elif flt.op == "gte":
            result = [r for r in result if r.get(col) is not None and r[col] >= bound_val]
        elif flt.op == "lte":
            result = [r for r in result if r.get(col) is not None and r[col] <= bound_val]
        elif flt.op == "in":
            allowed_vals = set(bound_val) if isinstance(bound_val, (list, tuple, set)) else {bound_val}
            result = [r for r in result if r.get(col) in allowed_vals]
        elif (
            flt.op == "between"
            and isinstance(bound_val, (list, tuple))
            and len(bound_val) == 2
        ):
            lo, hi = bound_val[0], bound_val[1]
            result = [
                r for r in result if r.get(col) is not None and lo <= r[col] <= hi
            ]
    return result


def _project_rows(
    rows: list[dict[str, Any]], projected_fields: tuple[str, ...]
) -> list[dict[str, Any]]:
    return [{col: row.get(col) for col in projected_fields} for row in rows]


def _resolve_parquet_dataset_slice(
    session: Session,
    cas: ContentAddressedStore | None,
    binding: DataBindingRef,
    parameter_bindings: dict[str, Any],
) -> tuple[str, list[dict[str, Any]]]:
    if cas is None:
        raise PlanVerificationError(
            f"ContentAddressedStore (`cas`) is required to resolve Parquet dataset binding "
            f"{binding.binding_id!r}."
        )
    ds = session.get(StatisticalDataset, binding.target_artifact_id)
    if ds is None:
        raise PlanVerificationError(f"Missing StatisticalDataset {binding.target_artifact_id}.")

    # Verify cryptographic SHA-256 of Parquet frame via CAS before zero-copy DuckDB query
    arrow_table = cas.read_parquet_table(ds.parquet_sha256)
    quoted_cols = ", ".join(f'"{col}"' for col in binding.projected_fields)
    where_clauses: list[str] = []
    sql_params: list[Any] = []

    for flt in binding.filters:
        if flt.bound_param_key not in parameter_bindings:
            continue
        val = parameter_bindings[flt.bound_param_key]
        if val is None:
            continue
        qcol = f'"{flt.field_name}"'
        if flt.op == "eq":
            where_clauses.append(f"{qcol} = ?")
            sql_params.append(val)
        elif flt.op == "neq":
            where_clauses.append(f"{qcol} != ?")
            sql_params.append(val)
        elif flt.op == "gte":
            where_clauses.append(f"{qcol} >= ?")
            sql_params.append(val)
        elif flt.op == "lte":
            where_clauses.append(f"{qcol} <= ?")
            sql_params.append(val)
        elif flt.op == "in":
            seq = list(val) if isinstance(val, (list, tuple, set)) else [val]
            if not seq:
                return ds.parquet_sha256, []
            placeholders = ", ".join("?" for _ in seq)
            where_clauses.append(f"{qcol} IN ({placeholders})")
            sql_params.extend(seq)
        elif flt.op == "between" and isinstance(val, (list, tuple)) and len(val) == 2:
            where_clauses.append(f"{qcol} BETWEEN ? AND ?")
            sql_params.extend([val[0], val[1]])

    order_col = f'"{binding.projected_fields[0]}"'
    sql = f"SELECT {quoted_cols} FROM cas_frame"
    if where_clauses:
        sql += " WHERE " + " AND ".join(where_clauses)
    sql += f" ORDER BY {order_col} ASC"

    conn = duckdb.connect(":memory:")
    try:
        conn.register("cas_frame", arrow_table)
        out_arrow = conn.sql(sql, params=sql_params if sql_params else None).to_arrow_table()
        rows: list[dict[str, Any]] = out_arrow.to_pylist() if out_arrow is not None else []
    finally:
        conn.close()

    return ds.parquet_sha256, rows


def _extract_analytical_run_rows(run: AnalyticalRun) -> list[dict[str, Any]]:
    for container in (run.estimates_json, run.sensitivity_json, run.uncertainty_json):
        if isinstance(container, dict):
            for list_key in ("rows", "series", "table", "bounds_grid", "event_study", "bounds"):
                candidate = container.get(list_key)
                if (
                    isinstance(candidate, list)
                    and candidate
                    and all(isinstance(item, dict) for item in candidate)
                    and candidate[0]
                    and all(
                        isinstance(k, str) and _SAFE_COL_IDENT_RE.match(k) is not None
                        for k in candidate[0]
                    )
                ):
                    return [dict(item) for item in candidate]

    rows: list[dict[str, Any]] = []
    unc = run.uncertainty_json or {}
    for metric_key, est_val in sorted((run.estimates_json or {}).items()):
        if isinstance(est_val, (int, float, str)):
            lower_val: float | None = None
            upper_val: float | None = None
            bounds_candidate = unc.get(metric_key) or unc.get("ci_95") or unc.get("bounds")
            if isinstance(bounds_candidate, list) and len(bounds_candidate) == 2:
                if isinstance(bounds_candidate[0], (int, float)):
                    lower_val = float(bounds_candidate[0])
                if isinstance(bounds_candidate[1], (int, float)):
                    upper_val = float(bounds_candidate[1])
            elif isinstance(bounds_candidate, dict):
                lo = bounds_candidate.get("lower")
                hi = bounds_candidate.get("upper")
                if isinstance(lo, (int, float)):
                    lower_val = float(lo)
                if isinstance(hi, (int, float)):
                    upper_val = float(hi)
            rows.append(
                {
                    "metric": metric_key,
                    "estimate": est_val,
                    "lower_bound": lower_val,
                    "upper_bound": upper_val,
                    "method_family": run.method_family,
                    "epistemic_rung": run.epistemic_rung,
                }
            )
    if not rows and isinstance(unc, dict):
        bounds_pair = unc.get("manski_bounds") or unc.get("bounds") or unc.get("ci_95")
        if isinstance(bounds_pair, list) and len(bounds_pair) == 2:
            rows.append(
                {
                    "metric": "primary_interval",
                    "estimate": None,
                    "lower_bound": bounds_pair[0],
                    "upper_bound": bounds_pair[1],
                    "method_family": run.method_family,
                    "epistemic_rung": run.epistemic_rung,
                }
            )
    return rows


def _resolve_single_binding(
    session: Session,
    *,
    binding: DataBindingRef,
    plan: UnderstandingPlan,
    cas: ContentAddressedStore | None,
    parameter_bindings: dict[str, Any],
    caller_communities: set[str],
    caller_roles: set[str],
    allow_synthetic: bool,
) -> ResolvedDataSlice:
    if binding.source_kind == "statistical_dataset_version":
        src_sha, rows = _resolve_parquet_dataset_slice(
            session, cas, binding, parameter_bindings
        )
    elif binding.source_kind == "analytical_run_table":
        run = session.get(AnalyticalRun, binding.target_artifact_id)
        if run is None:
            raise PlanVerificationError(f"Missing AnalyticalRun {binding.target_artifact_id}.")
        src_sha = run.canonical_sha256
        raw_rows = _extract_analytical_run_rows(run)
        filtered = _apply_python_filters(raw_rows, binding.filters, parameter_bindings)
        rows = _project_rows(filtered, binding.projected_fields)
    elif binding.source_kind == "forecast_registration_bounds":
        fc = session.get(ForecastRegistration, binding.target_artifact_id)
        if fc is None:
            raise PlanVerificationError(
                f"Missing ForecastRegistration {binding.target_artifact_id}."
            )
        src_sha = fc.preregistration_sha256
        base_rows = (
            list(fc.forecast_intervals_json or [])
            if fc.eligibility_gate_passed and fc.forecast_intervals_json
            else list(fc.manski_bounds_fallback_json or [])
        )
        filtered = _apply_python_filters(base_rows, binding.filters, parameter_bindings)
        rows = _project_rows(filtered, binding.projected_fields)
    elif binding.source_kind == "temporal_assertion_query":
        src_sha = _compute_binding_target_sha256(
            session,
            source_kind=binding.source_kind,
            target_artifact_id=binding.target_artifact_id,
            caller_communities=caller_communities,
            caller_roles=caller_roles,
            allow_synthetic=allow_synthetic,
        )
        pairs = _published_assertions_for_entity_or_corpus(
            session,
            entity_id=binding.target_artifact_id,
            caller_communities=caller_communities,
            caller_roles=caller_roles,
            allow_synthetic=allow_synthetic,
        )
        pairs_sorted = sorted(
            pairs, key=lambda item: (item[1].valid_min_start, item[1].valid_max_end, item[0].ark_id)
        )
        raw_rows = []
        for asrt, rev in pairs_sorted:
            subj = session.get(Entity, asrt.subject_entity_id)
            raw_rows.append(
                {
                    "assertion_ark": asrt.ark_id,
                    "subject_label": subj.canonical_label if subj else str(asrt.subject_entity_id),
                    "predicate": asrt.predicate,
                    "summary_statement": rev.summary_statement,
                    "valid_edtf": rev.valid_edtf,
                    "valid_min_start": rev.valid_min_start,
                    "valid_max_start": rev.valid_max_start,
                    "valid_min_end": rev.valid_min_end,
                    "valid_max_end": rev.valid_max_end,
                    "evidentiary_status": rev.evidentiary_status,
                    "polarity": rev.polarity,
                }
            )
        filtered = _apply_python_filters(raw_rows, binding.filters, parameter_bindings)
        rows = _project_rows(filtered, binding.projected_fields)
    elif binding.source_kind == "spatial_assertion_query":
        src_sha = _compute_binding_target_sha256(
            session,
            source_kind=binding.source_kind,
            target_artifact_id=binding.target_artifact_id,
            caller_communities=caller_communities,
            caller_roles=caller_roles,
            allow_synthetic=allow_synthetic,
        )
        pairs = _published_assertions_for_entity_or_corpus(
            session,
            entity_id=binding.target_artifact_id,
            caller_communities=caller_communities,
            caller_roles=caller_roles,
            allow_synthetic=allow_synthetic,
        )
        raw_rows = []
        for asrt, rev in pairs:
            place = session.get(Place, asrt.place_id) if asrt.place_id else None
            loc = (
                session.scalars(
                    select(PlaceLocation)
                    .where(PlaceLocation.place_id == place.id)
                    .order_by(PlaceLocation.id.asc())
                ).first()
                if place is not None
                else None
            )
            raw_rows.append(
                {
                    "assertion_ark": asrt.ark_id,
                    "place_ark": place.ark_id if place else "unlinked",
                    "place_name": place.canonical_name if place else "Unlocated",
                    "spatial_precision": (
                        loc.spatial_precision if loc else "LOCATION_UNKNOWN"
                    ),
                    "uncertainty_radius_meters": (
                        loc.uncertainty_radius_meters if loc else None
                    ),
                    "latitude": loc.latitude if loc else None,
                    "longitude": loc.longitude if loc else None,
                    "valid_edtf": rev.valid_edtf,
                    "evidentiary_status": rev.evidentiary_status,
                }
            )
        filtered = _apply_python_filters(raw_rows, binding.filters, parameter_bindings)
        rows = _project_rows(filtered, binding.projected_fields)
    elif binding.source_kind == "entity_lineage_subgraph":
        src_sha = _compute_binding_target_sha256(
            session,
            source_kind=binding.source_kind,
            target_artifact_id=binding.target_artifact_id,
            caller_communities=caller_communities,
            caller_roles=caller_roles,
            allow_synthetic=allow_synthetic,
        )
        max_hops = 3
        require_contrast = True
        for blk in plan.view_blocks:
            if (
                isinstance(blk, RelationalSubgraphBlock)
                and blk.data_binding_id == binding.binding_id
            ):
                max_hops = blk.max_verified_hops
                require_contrast = blk.require_contrast_and_negative_controls
                break

        visited_entities: dict[UUID, int] = {binding.target_artifact_id: 0}
        frontier: deque[tuple[UUID, int]] = deque([(binding.target_artifact_id, 0)])
        seen_rel_ids: set[UUID] = set()
        raw_rows = []

        while frontier:
            curr_ent_id, depth = frontier.popleft()
            if depth >= max_hops:
                continue
            incident_rels = session.scalars(
                select(HistoricalRelationship)
                .where(
                    (HistoricalRelationship.from_entity_id == curr_ent_id)
                    | (HistoricalRelationship.to_entity_id == curr_ent_id)
                )
                .order_by(HistoricalRelationship.ark_id.asc())
            ).all()
            for rel in incident_rels:
                if rel.id in seen_rel_ids:
                    continue
                support_count = 0
                chain_count = 0
                if rel.backing_assertion_id is not None:
                    b_asrt = session.get(Assertion, rel.backing_assertion_id)
                    if b_asrt is None:
                        continue
                    b_ok, _ = _is_assertion_usable(
                        session,
                        b_asrt,
                        caller_communities=caller_communities,
                        caller_roles=caller_roles,
                        allow_synthetic=allow_synthetic,
                    )
                    if not b_ok or b_asrt.current_revision_id is None:
                        continue
                    b_rev = session.get(AssertionRevision, b_asrt.current_revision_id)
                    if b_rev is not None:
                        lnks = session.scalars(
                            select(AssertionEvidenceLink).where(
                                AssertionEvidenceLink.assertion_revision_id == b_rev.id,
                                AssertionEvidenceLink.stance == EvidenceStance.SUPPORTS.value,
                            )
                        ).all()
                        span_ids = [lnk.evidence_span_id for lnk in lnks]
                        cp = (b_rev.epistemic_vector_json or {}).get("corroboration_profile", {})
                        support_count = max(
                            int(cp.get("supporting_evidence_span_count", 0)), len(span_ids)
                        )
                        chain_count = max(
                            int(cp.get("independent_provenance_chain_count", 0)),
                            count_independent_provenance_chains(session, span_ids),
                        )

                from_ent = session.get(Entity, rel.from_entity_id)
                to_ent = session.get(Entity, rel.to_entity_id)
                if from_ent is None or to_ent is None:
                    continue
                f_ok, _ = _is_entity_usable(
                    session,
                    from_ent,
                    caller_communities=caller_communities,
                    caller_roles=caller_roles,
                    allow_synthetic=allow_synthetic,
                )
                t_ok, _ = _is_entity_usable(
                    session,
                    to_ent,
                    caller_communities=caller_communities,
                    caller_roles=caller_roles,
                    allow_synthetic=allow_synthetic,
                )
                if not (f_ok and t_ok):
                    continue

                seen_rel_ids.add(rel.id)
                nxt_id = (
                    rel.to_entity_id if rel.from_entity_id == curr_ent_id else rel.from_entity_id
                )
                if nxt_id not in visited_entities:
                    visited_entities[nxt_id] = depth + 1
                    frontier.append((nxt_id, depth + 1))

                hyp = session.scalars(
                    select(ConnectionHypothesisRecord).where(
                        ConnectionHypothesisRecord.from_entity_id == rel.from_entity_id,
                        ConnectionHypothesisRecord.to_entity_id == rel.to_entity_id,
                    )
                ).first()
                raw_rows.append(
                    {
                        "edge_ark": rel.ark_id,
                        "from_entity_label": from_ent.canonical_label,
                        "to_entity_label": to_ent.canonical_label,
                        "relation_type": rel.relation_type,
                        "relationship_semantics": rel.relationship_semantics,
                        "hop_depth": depth + 1,
                        "supporting_span_count": support_count,
                        "independent_chain_count": chain_count,
                        "valid_edtf": rel.valid_edtf,
                        "structural_divergences": (
                            hyp.structural_divergences_json if (hyp and require_contrast) else []
                        ),
                        "negative_control_summary": (
                            hyp.negative_control_summary_json if (hyp and require_contrast) else {}
                        ),
                    }
                )

        if not raw_rows:
            # Synthesize verified 1-hop entity-assertion edges if no explicit HistoricalRelationship rows exist
            pairs = _published_assertions_for_entity_or_corpus(
                session,
                entity_id=binding.target_artifact_id,
                caller_communities=caller_communities,
                caller_roles=caller_roles,
                allow_synthetic=allow_synthetic,
            )
            for asrt, rev in pairs:
                subj = session.get(Entity, asrt.subject_entity_id)
                obj = session.get(Entity, asrt.object_entity_id) if asrt.object_entity_id else None
                cp = (rev.epistemic_vector_json or {}).get("corroboration_profile", {})
                raw_rows.append(
                    {
                        "edge_ark": asrt.ark_id,
                        "from_entity_label": subj.canonical_label if subj else str(asrt.subject_entity_id),
                        "to_entity_label": obj.canonical_label if obj else asrt.predicate,
                        "relation_type": asrt.predicate,
                        "relationship_semantics": "DIRECTLY_DOCUMENTED",
                        "hop_depth": 1,
                        "supporting_span_count": int(cp.get("supporting_evidence_span_count", 0)),
                        "independent_chain_count": int(
                            cp.get("independent_provenance_chain_count", 0)
                        ),
                        "valid_edtf": rev.valid_edtf,
                        "structural_divergences": [],
                        "negative_control_summary": {},
                    }
                )

        filtered = _apply_python_filters(raw_rows, binding.filters, parameter_bindings)
        rows = _project_rows(filtered, binding.projected_fields)
    elif binding.source_kind == "contestation_evidence_matrix":
        src_sha = _compute_binding_target_sha256(
            session,
            source_kind=binding.source_kind,
            target_artifact_id=binding.target_artifact_id,
            caller_communities=caller_communities,
            caller_roles=caller_roles,
            allow_synthetic=allow_synthetic,
        )
        competing_ids: list[UUID] = []
        for blk in plan.view_blocks:
            if (
                isinstance(blk, EvidentiaryDisputeBlock)
                and blk.data_binding_id == binding.binding_id
            ):
                competing_ids.extend(blk.competing_assertion_ids)
        if not competing_ids:
            pairs = _published_assertions_for_entity_or_corpus(
                session,
                entity_id=binding.target_artifact_id,
                caller_communities=caller_communities,
                caller_roles=caller_roles,
                allow_synthetic=allow_synthetic,
            )
            competing_ids = [a.id for a, _ in pairs]

        raw_rows = []
        seen_ids: set[UUID] = set()
        for c_id in competing_ids:
            if c_id in seen_ids:
                continue
            seen_ids.add(c_id)
            c_asrt = session.get(Assertion, c_id)
            if c_asrt is None or c_asrt.current_revision_id is None:
                continue
            c_rev = session.get(AssertionRevision, c_asrt.current_revision_id)
            if c_rev is None:
                continue
            lnks = session.scalars(
                select(AssertionEvidenceLink).where(
                    AssertionEvidenceLink.assertion_revision_id == c_rev.id
                )
            ).all()
            sup_spans: list[UUID] = []
            contra_count = 0
            min_lag_days: int | None = None
            custody_institutions: list[str] = []
            for lnk in lnks:
                sp = session.get(EvidenceSpan, lnk.evidence_span_id)
                if sp is None:
                    continue
                src = session.get(SourceArtifact, sp.source_id)
                if src is None:
                    continue
                s_ok, _ = _is_source_usable(
                    session,
                    src,
                    caller_communities=caller_communities,
                    caller_roles=caller_roles,
                    allow_synthetic=allow_synthetic,
                )
                if not s_ok:
                    continue
                if src.holding_institution:
                    custody_institutions.append(src.holding_institution)
                if src.reported_min_ord is not None:
                    lag = max(0, src.reported_min_ord - c_rev.valid_min_start)
                    min_lag_days = lag if min_lag_days is None else min(min_lag_days, lag)
                if lnk.stance == EvidenceStance.SUPPORTS.value:
                    sup_spans.append(sp.id)
                elif lnk.stance == EvidenceStance.CONTRADICTS.value:
                    contra_count += 1

            cp = (c_rev.epistemic_vector_json or {}).get("corroboration_profile", {})
            raw_rows.append(
                {
                    "assertion_ark": c_asrt.ark_id,
                    "comprehension_mode": c_rev.comprehension_mode,
                    "polarity": c_rev.polarity,
                    "evidentiary_status": c_rev.evidentiary_status,
                    "summary_statement": c_rev.summary_statement,
                    "corroborating_span_count": max(
                        int(cp.get("supporting_evidence_span_count", 0)), len(sup_spans)
                    ),
                    "independent_chain_count": max(
                        int(cp.get("independent_provenance_chain_count", 0)),
                        count_independent_provenance_chains(session, sup_spans),
                    ),
                    "contradicting_span_count": max(
                        int(cp.get("contradicting_assertion_count", 0)), contra_count
                    ),
                    "temporal_recording_lag_days": min_lag_days,
                    "institutional_custody_bias": (
                        ", ".join(sorted(set(custody_institutions)))
                        if custody_institutions
                        else "Unrecorded"
                    ),
                    "primary_witness_proximity": c_rev.evidentiary_status,
                }
            )
        filtered = _apply_python_filters(raw_rows, binding.filters, parameter_bindings)
        rows = _project_rows(filtered, binding.projected_fields)
    else:
        raise PlanVerificationError(f"Unsupported source_kind: {binding.source_kind!r}")

    out_cols: tuple[str, ...] = binding.projected_fields
    if binding.spatial_crosswalk_id is not None and rows:
        from sonderance.ingestion.spatial_crosswalks import apply_crosswalk_to_rows

        candidate_unit_cols = ("unit_id", "source_unit_code", "county_fips", "fips", "place_code")
        chosen_unit_col = next(
            (c for c in candidate_unit_cols if c in rows[0]),
            binding.projected_fields[0],
        )
        rows = apply_crosswalk_to_rows(
            session,
            crosswalk_id=binding.spatial_crosswalk_id,
            rows=rows,
            unit_col=chosen_unit_col,
        )
        if rows:
            extra_cols = tuple(
                k for k in rows[0] if k not in set(binding.projected_fields)
            )
            out_cols = binding.projected_fields + extra_cols

    return ResolvedDataSlice(
        binding_id=binding.binding_id,
        source_kind=binding.source_kind,
        target_artifact_id=binding.target_artifact_id,
        source_content_sha256=src_sha,
        slice_sha256=canonical_sha256(rows),
        columns=out_cols,
        row_count=len(rows),
        rows=tuple(rows),
    )


def _evaluate_live_plan_freshness(
    session: Session, plan: UnderstandingPlan
) -> tuple[LineageFreshnessManifest, FreshnessBanner]:
    """Inspect live SQL `LineageNode`, `AnalyticalRun`, `ForecastRegistration`, and `SynthesisArtifact` status."""
    stale_triggers: list[str] = list(plan.lineage_manifest.stale_upstream_triggers)
    status_rank = {
        FreshnessStatus.FRESH: 0,
        FreshnessStatus.STALE_DEPENDENCY: 1,
        FreshnessStatus.INVALIDATED_RETRACTED: 2,
    }
    overall = plan.lineage_manifest.overall_freshness
    detail_notes: list[str] = []

    def _observe(raw_status: str | None, reason_json: dict[str, Any] | None, fallback_ark: str) -> None:
        nonlocal overall
        if not raw_status:
            return
        try:
            st = FreshnessStatus(raw_status)
        except ValueError:
            return
        if status_rank[st] > status_rank[overall]:
            overall = st
        if st != FreshnessStatus.FRESH:
            trig_ark = (reason_json or {}).get("trigger_ark") or fallback_ark
            if trig_ark and trig_ark not in stale_triggers:
                stale_triggers.append(str(trig_ark))
            detail = (reason_json or {}).get("detail")
            if detail and detail not in detail_notes:
                detail_notes.append(str(detail))

    # 1. Check persisted SynthesisArtifact & its LineageNode
    syn = session.get(SynthesisArtifact, plan.plan_id)
    if syn is not None:
        _observe(syn.freshness_status, syn.stale_reason_json, syn.ark_id)
    syn_node = session.scalar(
        select(LineageNode).where(
            LineageNode.node_kind == "SYNTHESIS",
            LineageNode.object_id == plan.plan_id,
        )
    )
    if syn_node is not None:
        _observe(syn_node.freshness_status, syn_node.stale_reason_json, syn_node.ark_id)

    # 2. Check all upstream artifacts referenced across bindings, narrative runs, and blocks
    referenced_objects: list[tuple[str, UUID]] = []
    for b in plan.data_bindings:
        if b.source_kind == "statistical_dataset_version":
            referenced_objects.append(("DATASET", b.target_artifact_id))
        elif b.source_kind == "analytical_run_table":
            referenced_objects.append(("ANALYTICAL_RUN", b.target_artifact_id))
            run = session.get(AnalyticalRun, b.target_artifact_id)
            if run is not None:
                _observe(run.freshness_status, run.stale_reason_json, run.ark_id)
                referenced_objects.append(("DATASET", run.dataset_id))
        elif b.source_kind == "forecast_registration_bounds":
            referenced_objects.append(("FORECAST", b.target_artifact_id))
            fc = session.get(ForecastRegistration, b.target_artifact_id)
            if fc is not None:
                _observe(fc.freshness_status, None, fc.ark_id)
                referenced_objects.append(("DATASET", fc.dataset_id))
        elif b.source_kind == "contestation_evidence_matrix":
            referenced_objects.append(("ASSERTION", b.target_artifact_id))
            referenced_objects.append(("ENTITY", b.target_artifact_id))
        else:
            referenced_objects.append(("ENTITY", b.target_artifact_id))

    all_runs = list(plan.narrative_runs) + [
        blk.formal_obstruction_summary
        for blk in plan.view_blocks
        if isinstance(blk, AbstentionDiagnosticBlock)
    ]
    for tr in all_runs:
        for aid in tr.assertion_ids:
            referenced_objects.append(("ASSERTION", aid))
        for ptr in tr.metric_tokens:
            if ptr.analytical_run_id is not None:
                referenced_objects.append(("ANALYTICAL_RUN", ptr.analytical_run_id))
                run = session.get(AnalyticalRun, ptr.analytical_run_id)
                if run is not None:
                    _observe(run.freshness_status, run.stale_reason_json, run.ark_id)
            elif ptr.forecast_registration_id is not None:
                referenced_objects.append(("FORECAST", ptr.forecast_registration_id))
                fc = session.get(ForecastRegistration, ptr.forecast_registration_id)
                if fc is not None:
                    _observe(fc.freshness_status, None, fc.ark_id)
            elif ptr.dataset_id is not None:
                referenced_objects.append(("DATASET", ptr.dataset_id))
            elif ptr.assertion_id is not None:
                referenced_objects.append(("ASSERTION", ptr.assertion_id))

    for blk in plan.view_blocks:
        if isinstance(blk, EvidentiaryDisputeBlock):
            for cid in blk.competing_assertion_ids:
                referenced_objects.append(("ASSERTION", cid))

    seen_pairs: set[tuple[str, UUID]] = set()
    upstream_hashes: list[dict[str, str]] = []
    for kind, obj_id in referenced_objects:
        if (kind, obj_id) in seen_pairs:
            continue
        seen_pairs.add((kind, obj_id))
        lnode = session.scalar(
            select(LineageNode).where(
                LineageNode.node_kind == kind,
                LineageNode.object_id == obj_id,
            )
        )
        if lnode is not None:
            _observe(lnode.freshness_status, lnode.stale_reason_json, lnode.ark_id)
            upstream_hashes.append(
                {
                    "ark_id": lnode.ark_id,
                    "content_sha256": lnode.content_sha256,
                    "freshness_status": lnode.freshness_status,
                }
            )

    if overall == FreshnessStatus.INVALIDATED_RETRACTED:
        raise PlanVerificationError(
            f"UnderstandingPlan {plan.plan_id} is INVALIDATED_RETRACTED due to upstream "
            f"tombstone/retraction ({stale_triggers})."
        )

    merkle_sha = (
        canonical_sha256(sorted(upstream_hashes, key=lambda d: d["ark_id"]))
        if upstream_hashes
        else plan.lineage_manifest.merkle_lineage_sha256
    )
    live_manifest = LineageFreshnessManifest(
        merkle_lineage_sha256=merkle_sha,
        overall_freshness=overall,
        stale_upstream_triggers=tuple(stale_triggers),
        revalidation_job_id=plan.lineage_manifest.revalidation_job_id,
    )

    if overall == FreshnessStatus.STALE_DEPENDENCY:
        reason_suffix = f" ({'; '.join(detail_notes)})" if detail_notes else ""
        banner = FreshnessBanner(
            status=FreshnessStatus.STALE_DEPENDENCY,
            warning_active=True,
            banner_message=(
                "Upstream evidence, dataset denominator, or analytical run has been updated "
                f"since this view was compiled; revalidation recommended{reason_suffix}."
            ),
            stale_upstream_arks=tuple(stale_triggers),
        )
    else:
        banner = FreshnessBanner(
            status=FreshnessStatus.FRESH,
            warning_active=False,
            banner_message=None,
            stale_upstream_arks=(),
        )
    return live_manifest, banner


def resolve_understanding_plan(
    session: Session,
    plan: UnderstandingPlan,
    *,
    cas: ContentAddressedStore | None = None,
    requested_depth: DisclosureDepth | None = None,
    parameter_bindings: dict[str, Any] | None = None,
    caller_communities: set[str] | frozenset[str] | None = None,
    caller_roles: set[str] | frozenset[str] | None = None,
    allow_synthetic: bool | None = None,
) -> ResolvedUnderstandingResponse:
    """Verify an `UnderstandingPlan`, resolve slices, interpolate metrics, and filter by `DisclosureDepth`."""
    settings = get_settings()
    comms = set(caller_communities or ())
    roles = set(caller_roles or ())
    syn_ok = settings.allow_synthetic_records if allow_synthetic is None else allow_synthetic
    params = dict(parameter_bindings or {})
    effective_depth = requested_depth or plan.active_disclosure_depth

    # 1. Zero-trust Ring 0 verification first
    verify_understanding_plan(
        session,
        plan,
        cas=cas,
        caller_communities=comms,
        caller_roles=roles,
        allow_synthetic=syn_ok,
        allow_stale_persisted_synthesis=True,
    )

    # 2. Live Lineage DAG freshness inspection
    live_manifest, freshness_banner = _evaluate_live_plan_freshness(session, plan)
    updated_plan = plan.model_copy(
        update={
            "active_disclosure_depth": effective_depth,
            "lineage_manifest": live_manifest,
        }
    )

    # 3. Filter and interpolate AnchoredTextRuns monotonically by DisclosureDepth
    visible_segments: list[ResolvedNarrativeSegment] = []
    for run in updated_plan.narrative_runs:
        if not effective_depth.includes(run.min_disclosure_depth):
            continue
        rendered_text, resolved_metrics = _interpolate_text_run(
            session,
            run,
            caller_communities=comms,
            caller_roles=roles,
            allow_synthetic=syn_ok,
        )
        asrt_arks = tuple(
            asrt.ark_id
            for aid in run.assertion_ids
            if (asrt := session.get(Assertion, aid)) is not None
        )
        span_arks = tuple(
            sp.ark_id
            for sid in run.evidence_span_ids
            if (sp := session.get(EvidenceSpan, sid)) is not None
        )
        visible_segments.append(
            ResolvedNarrativeSegment(
                segment_id=run.segment_id,
                min_disclosure_depth=run.min_disclosure_depth,
                rendered_text=rendered_text,
                resolved_metrics=resolved_metrics,
                assertion_arks=asrt_arks,
                evidence_span_arks=span_arks,
                epistemic_status=run.epistemic_status,
            )
        )

    # 4. Filter ViewBlocks monotonically by DisclosureDepth (interpolating abstention summaries)
    visible_blocks: list[ViewBlock] = []
    required_binding_ids: set[str] = set()
    for blk in updated_plan.view_blocks:
        if not effective_depth.includes(blk.min_disclosure_depth):
            continue
        if isinstance(blk, AbstentionDiagnosticBlock):
            obs_rendered, _ = _interpolate_text_run(
                session,
                blk.formal_obstruction_summary,
                caller_communities=comms,
                caller_roles=roles,
                allow_synthetic=syn_ok,
            )
            obs_copy = blk.formal_obstruction_summary.model_copy(
                update={"template_text": obs_rendered}
            )
            visible_blocks.append(blk.model_copy(update={"formal_obstruction_summary": obs_copy}))
        else:
            required_binding_ids.add(blk.data_binding_id)
            visible_blocks.append(blk)

    visible_block_ids = {blk.block_id for blk in visible_blocks}

    # 5. Filter CrossViewSelections to currently visible blocks
    visible_interactions: list[CrossViewSelection] = []
    for sel in updated_plan.interactions:
        if sel.source_block_id not in visible_block_ids:
            continue
        active_targets = tuple(t for t in sel.target_block_ids if t in visible_block_ids)
        if active_targets:
            visible_interactions.append(
                sel.model_copy(update={"target_block_ids": active_targets})
            )

    # 6. Deterministically resolve DataBindingRef slices for visible ViewBlocks
    resolved_slices: dict[str, ResolvedDataSlice] = {}
    for binding in updated_plan.data_bindings:
        if binding.binding_id not in required_binding_ids:
            continue
        resolved_slices[binding.binding_id] = _resolve_single_binding(
            session,
            binding=binding,
            plan=updated_plan,
            cas=cas,
            parameter_bindings=params,
            caller_communities=comms,
            caller_roles=roles,
            allow_synthetic=syn_ok,
        )

    # 7. Attach RawEvidenceWitnesses strictly at DisclosureDepth.RAW_EVIDENCE
    raw_witnesses: list[RawEvidenceWitness] = []
    if effective_depth == DisclosureDepth.RAW_EVIDENCE:
        candidate_span_ids: set[UUID] = set()
        candidate_assertion_ids: set[UUID] = set()
        for run in updated_plan.narrative_runs:
            candidate_span_ids.update(run.evidence_span_ids)
            candidate_assertion_ids.update(run.assertion_ids)
            for ptr in run.metric_tokens:
                if ptr.assertion_id is not None:
                    candidate_assertion_ids.add(ptr.assertion_id)
        for blk in updated_plan.view_blocks:
            if isinstance(blk, EvidentiaryDisputeBlock):
                candidate_assertion_ids.update(blk.competing_assertion_ids)
            elif isinstance(blk, AbstentionDiagnosticBlock):
                candidate_assertion_ids.update(blk.formal_obstruction_summary.assertion_ids)
                candidate_span_ids.update(blk.formal_obstruction_summary.evidence_span_ids)
        for b in updated_plan.data_bindings:
            if b.source_kind in {"temporal_assertion_query", "spatial_assertion_query"}:
                pairs = _published_assertions_for_entity_or_corpus(
                    session,
                    entity_id=b.target_artifact_id,
                    caller_communities=comms,
                    caller_roles=roles,
                    allow_synthetic=syn_ok,
                )
                candidate_assertion_ids.update(a.id for a, _ in pairs)

        for aid in candidate_assertion_ids:
            asrt = session.get(Assertion, aid)
            if asrt is not None and asrt.current_revision_id is not None:
                lnks = session.scalars(
                    select(AssertionEvidenceLink).where(
                        AssertionEvidenceLink.assertion_revision_id == asrt.current_revision_id
                    )
                ).all()
                candidate_span_ids.update(lnk.evidence_span_id for lnk in lnks)

        for sid in sorted(candidate_span_ids, key=str):
            sp = session.get(EvidenceSpan, sid)
            if sp is None:
                continue
            src = session.get(SourceArtifact, sp.source_id)
            if src is None:
                continue
            s_ok, _ = _is_source_usable(
                session,
                src,
                caller_communities=comms,
                caller_roles=roles,
                allow_synthetic=syn_ok,
            )
            if not s_ok:
                continue
            raw_witnesses.append(
                RawEvidenceWitness(
                    evidence_span_id=sp.id,
                    span_ark_id=sp.ark_id,
                    source_ark_id=src.ark_id,
                    source_title=src.title,
                    source_uri=src.uri,
                    copyright_status_uri=src.copyright_status_uri,
                    exact_quote=sp.exact_quote,
                    char_start=sp.char_start,
                    char_end=sp.char_end,
                    iiif_canvas_uri=sp.iiif_canvas_uri,
                    iiif_xywh=sp.iiif_xywh,
                    span_sha256=sp.span_sha256,
                    source_content_sha256=src.content_sha256,
                )
            )

    digest_payload = {
        "requested_depth": effective_depth.value,
        "plan_id": str(updated_plan.plan_id),
        "freshness": freshness_banner.status.value,
        "segments": [s.model_dump(mode="json") for s in visible_segments],
        "slices": {k: v.slice_sha256 for k, v in sorted(resolved_slices.items())},
        "witness_arks": [w.span_ark_id for w in raw_witnesses],
    }

    return ResolvedUnderstandingResponse(
        requested_depth=effective_depth,
        plan=updated_plan,
        freshness_banner=freshness_banner,
        visible_narrative_segments=tuple(visible_segments),
        visible_view_blocks=tuple(visible_blocks),
        visible_interactions=tuple(visible_interactions),
        resolved_data_slices=resolved_slices,
        raw_evidence_witnesses=tuple(raw_witnesses),
        response_sha256=canonical_sha256(digest_payload),
    )


# ---------------------------------------------------------------------------
# DETERMINISTIC UNDERSTANDING COMPILER (`SONDERANCE_LLM_PROVIDER=none`)
# ---------------------------------------------------------------------------


_FORECAST_KEYWORDS = (
    "forecast",
    "predict",
    "projection",
    "project ",
    "2027",
    "2028",
    "2029",
    "2030",
    "2031",
    "2032",
    "future",
    "horizon",
    "abstain",
    "abstention",
)

_STATISTICAL_KEYWORDS = (
    "causal",
    "regression",
    "difference-in-differences",
    "diff-in-diff",
    "staggered did",
    "did estimator",
    "did regression",
    "did model",
    "did panel",
    "did analysis",
    "econometric",
    "treatment",
    " att ",
    "att(",
    "elasticity",
    "rate per",
    "panel",
    "estimator",
    "shrinkage",
    "empirical bayes",
    "clayton-kaldor",
    "clayton kaldor",
    "discontinuity",
    "manski",
    "partial identification",
    "partial-identification",
    "partial_id",
    "callaway",
    "sant'anna",
    "santanna",
    "staggered",
    "pelt",
    "structural break",
    "measurement break",
    "changepoint",
    "change point",
    "capture-recapture",
    "capture recapture",
    "dark figure",
    "hrdag",
    " mse ",
)

_STATISTICAL_POLICY_ENTITY_MARKERS = (
    "statistical policy",
    "statistical directive",
    "statistical category",
    "statistical standard",
    "directive 15",
    "directive no. 15",
    "spd 15",
    "2024-06469",
    "89 fr 22182",
    "62 fr 58782",
)

_DID_UPPER_RE = re.compile(r"\b(?:DiD|DID)\b")

_DISPUTE_KEYWORDS = (
    "dispute",
    "contested",
    "contradict",
    "conflicting",
    "disagree",
    "competing",
    "versus",
    " vs ",
    "vs.",
    "debate",
)

_RELATIONAL_KEYWORDS = (
    "relationship",
    "network",
    "subgraph",
    "lineage",
    "connected",
    "connection",
    "continuity",
    "hops",
    "pathway",
)

_SPATIAL_KEYWORDS = (
    "map",
    "spatial",
    "geography",
    "geographic",
    "boundary",
    "polygon",
    "choropleth",
    "territory",
    "county",
    "where",
    "location",
    "redlining",
    "holc",
    "tract",
    "moran",
    "lisa",
    "autocorrelation",
    "spatial clustering",
)

_WORD_TOKEN_RE = re.compile(r"[^\W_]+", re.UNICODE)

_ENTITY_QUERY_STOPWORDS: frozenset[str] = frozenset(
    {
        "the",
        "of",
        "in",
        "on",
        "and",
        "or",
        "for",
        "to",
        "a",
        "an",
        "what",
        "is",
        "are",
        "was",
        "were",
        "about",
        "show",
        "tell",
        "me",
        "case",
        "status",
        "history",
        "timeline",
        "how",
        "why",
        "legal",
        "current",
        "with",
        "from",
        "by",
        "at",
        "as",
        "be",
        "this",
        "that",
        "who",
        "when",
        "where",
        "which",
    }
)

_ANALYTICAL_ESTIMATOR_FAMILIES: tuple[tuple[tuple[str, ...], tuple[str, ...]], ...] = (
    (
        ("empirical bayes", "clayton", "kaldor", "shrinkage", " eb "),
        ("eb shrinkage", "empirical bayes", "clayton", "kaldor", "shrinkage"),
    ),
    (
        ("moran", "lisa", "autocorrelation", "spatial clustering", "hotspot"),
        ("moran", "lisa", "spatial autocorrelation", "spatial clustering", "autocorrelation"),
    ),
    (
        ("pelt", "structural break", "measurement break", "changepoint", "change point", "break"),
        ("pelt", "break", "changepoint"),
    ),
    (
        ("manski", "partial identification", "partial id", "bounds", "underreporting"),
        ("manski", "partial id", "partial identification", "partial bounds", "bounds"),
    ),
    (
        (
            "callaway",
            "sant anna",
            "santanna",
            "staggered",
            "difference in differences",
            "diff in diff",
            "doubly robust",
            "dr did",
        ),
        ("callaway", "sant anna", "santanna", " did ", "staggered", "doubly robust"),
    ),
    (
        (
            " mse ",
            "multiple systems",
            "capture recapture",
            "capture",
            "dark figure",
            "hrdag",
            "chapman",
            "fienberg",
        ),
        (" mse ", "capture", "dark figure", "hrdag", "chapman", "fienberg", "completeness"),
    ),
)

_ANALYTICAL_DOMAIN_MARKERS: tuple[tuple[str, ...], ...] = (
    ("new york", " ny ", "62 county", "62 counties", "dcjs"),
    ("nyc", "nypd", "borough", "brooklyn", "manhattan", "queens", "bronx"),
    ("national", "fbi", "ncvs", "bjs", "nibrs"),
    ("state", "audit", "mandate", "statute"),
    ("catalog", "multi scale", "multiscale", "completeness"),
)

_FORECAST_NYC_QUERY_MARKERS: tuple[str, ...] = (
    " nyc ",
    " nypd ",
    " new york city ",
    " brooklyn ",
    " kings county ",
    " manhattan ",
    " queens ",
    " bronx ",
    " staten island ",
    " borough ",
    " boroughs ",
    " five borough ",
    " jacky liang ",
    " jie cai ",
    " michelle go ",
    " michelle alyssa go ",
    " yao pan ma ",
    " christina yuna lee ",
    " guiying ma ",
)

_FORECAST_NYC_RECORD_MARKERS: tuple[str, ...] = (
    " nyc ",
    " nypd ",
    " new york city ",
    " five borough ",
    " 5 borough ",
    " borough ",
    " brooklyn ",
)

_FORECAST_NY_STATE_QUERY_MARKERS: tuple[str, ...] = (
    " new york state ",
    " ny state ",
    " ny dcjs ",
    " dcjs ",
    " 62 county ",
    " 62 counties ",
    " sixty two county ",
    " sixty two counties ",
    " new york county ",
    " new york counties ",
    " buffalo ",
    " erie county ",
)

_FORECAST_NY_DCJS_RECORD_MARKERS: tuple[str, ...] = (
    " dcjs ",
    " ny state ",
    " new york state ",
    " 62 county ",
    " 62 counties ",
)

_FORECAST_SURVEY_QUERY_MARKERS: tuple[str, ...] = (
    " bjs ",
    " ncvs ",
    " victimization survey ",
    " household survey ",
    " household probability ",
    " audited survey ",
    " probability sample ",
    " calibrated quantile ",
    " quantile ",
    " calibrated forecast ",
    " survey ",
    " household ",
)

_FORECAST_EXPLICIT_SURVEY_TOKENS: tuple[str, ...] = (
    " ncvs ",
    " bjs ",
    " survey ",
    " household ",
)

_FORECAST_POLICE_ADMIN_QUERY_MARKERS: tuple[str, ...] = (
    " fbi ",
    " ucr ",
    " nibrs ",
    " cde ",
    " police ",
    " law enforcement ",
    " administrative ",
    " hate crime ",
    " hate crimes ",
    " bias incident ",
    " bias incidents ",
    " crime count ",
    " crime counts ",
    " incident count ",
    " incident counts ",
    " nypd ",
    " dcjs ",
)

_FORECAST_NATIONAL_FBI_MARKERS: tuple[str, ...] = (
    " fbi ",
    " ucr ",
    " nibrs ",
    " cde ",
    " national ",
    " united states ",
)

_EXPLICIT_ENTITY_GENERIC_TOKENS: frozenset[str] = frozenset(
    {
        "100k",
        "abstain",
        "abstention",
        "across",
        "act",
        "administrative",
        "after",
        "against",
        "american",
        "americans",
        "analysis",
        "analyze",
        "anchored",
        "annual",
        "anti",
        "arab",
        "archival",
        "archive",
        "asian",
        "assault",
        "atlanta",
        "attack",
        "attribution",
        "audit",
        "audited",
        "autocorrelation",
        "bayes",
        "bayesian",
        "before",
        "between",
        "bias",
        "bill",
        "binomial",
        "bjs",
        "black",
        "borough",
        "boroughs",
        "bounds",
        "break",
        "breaks",
        "bronx",
        "brooklyn",
        "buffalo",
        "calibrated",
        "california",
        "callaway",
        "capita",
        "capture",
        "case",
        "cases",
        "causal",
        "census",
        "changepoint",
        "changepoints",
        "check",
        "chinatown",
        "chinese",
        "city",
        "civil",
        "classification",
        "clustering",
        "compare",
        "comparison",
        "completeness",
        "confidence",
        "connect",
        "connected",
        "connection",
        "connections",
        "connects",
        "contemporary",
        "contested",
        "corona",
        "count",
        "counties",
        "counts",
        "county",
        "court",
        "coverage",
        "credible",
        "crime",
        "crimes",
        "daily",
        "dark",
        "data",
        "dataset",
        "dcjs",
        "decennial",
        "denominator",
        "denominators",
        "detroit",
        "did",
        "directive",
        "disposition",
        "dispute",
        "disputed",
        "doj",
        "draft",
        "during",
        "east",
        "econometric",
        "effect",
        "effects",
        "elder",
        "empirical",
        "enforcement",
        "enhancement",
        "estimate",
        "estimates",
        "estimation",
        "estimator",
        "estimators",
        "examine",
        "explain",
        "fatal",
        "fbi",
        "federal",
        "figure",
        "filipino",
        "forecast",
        "francisco",
        "future",
        "gamma",
        "georgia",
        "grounded",
        "harlem",
        "hate",
        "hispanic",
        "historical",
        "homicide",
        "horizon",
        "household",
        "hrdag",
        "identification",
        "immigrant",
        "immigrants",
        "impact",
        "incident",
        "incidents",
        "inspect",
        "interval",
        "intervals",
        "island",
        "japanese",
        "jewish",
        "killing",
        "kings",
        "korean",
        "latino",
        "law",
        "linear",
        "lisa",
        "lookup",
        "manhattan",
        "manski",
        "mar",
        "massacre",
        "mcar",
        "measurement",
        "michigan",
        "missingness",
        "mnar",
        "model",
        "modeling",
        "models",
        "modern",
        "monthly",
        "moran",
        "motive",
        "mse",
        "murder",
        "national",
        "ncvs",
        "negative",
        "new",
        "nibrs",
        "non",
        "nonlinear",
        "north",
        "nyc",
        "nypd",
        "observed",
        "official",
        "omb",
        "order",
        "oregon",
        "over",
        "overview",
        "panel",
        "partial",
        "pelt",
        "per",
        "period",
        "periods",
        "pittsburgh",
        "poisson",
        "police",
        "policy",
        "population",
        "predict",
        "probabilistic",
        "probability",
        "proceedings",
        "profile",
        "profiles",
        "projection",
        "provisional",
        "public",
        "published",
        "quantile",
        "quarterly",
        "queens",
        "query",
        "question",
        "rate",
        "rates",
        "recapture",
        "recent",
        "record",
        "recorded",
        "records",
        "reform",
        "regime",
        "regimes",
        "regression",
        "related",
        "report",
        "reported",
        "reporting",
        "reports",
        "rights",
        "riot",
        "san",
        "santanna",
        "search",
        "series",
        "shooting",
        "shrinkage",
        "sikh",
        "small",
        "south",
        "spatial",
        "square",
        "staggered",
        "state",
        "staten",
        "states",
        "statistical",
        "statistics",
        "statute",
        "statutory",
        "street",
        "structural",
        "subway",
        "summary",
        "survey",
        "taxonomy",
        "texas",
        "thai",
        "times",
        "total",
        "totals",
        "transit",
        "trend",
        "trends",
        "trial",
        "ucr",
        "unanchored",
        "under",
        "underreporting",
        "united",
        "unobserved",
        "unreported",
        "unverified",
        "verified",
        "versus",
        "victimization",
        "violence",
        "weekly",
        "west",
        "within",
        "wyoming",
        "york",
    }
)

_CASE_NYC_UNAMBIGUOUS_MARKERS: tuple[str, ...] = (
    " brooklyn ",
    " kings county ",
    " manhattan ",
    " queens ",
    " bronx ",
    " staten island ",
    " new york city ",
    " nyc ",
    " times square ",
    " east harlem ",
    " borough park ",
    " d train ",
    " lower manhattan ",
    " new york county ",
)

_CASE_NYC_CONTEXTUAL_MARKERS: tuple[str, ...] = (
    " chinatown ",
    " corona ",
    " subway ",
)

_CASE_NY_STATE_MARKERS: tuple[str, ...] = (
    " new york ",
    " new york state ",
    " buffalo ",
    " erie county ",
)

_NYC_REGIONAL_ANALYSIS_KEYS: tuple[str, ...] = (
    "nyc_nypd_vs_ny_dcjs_manski_partial_id_2019_2024",
    "nyc_nypd_borough_pelt_breaks_2019_2025",
)

_NY_STATE_REGIONAL_ANALYSIS_KEYS: tuple[str, ...] = (
    "ny_62_county_clayton_kaldor_eb_shrinkage_2024",
)


def _has_non_latin(text: str) -> bool:
    """Return True if `text` contains characters outside Basic Latin and Latin Extended blocks."""
    return any(ord(ch) > 0x024F for ch in text)


def _fold_token(token: str) -> str:
    """Normalize token deterministically; strip Latin combining marks while preserving non-Latin scripts."""
    nfc = unicodedata.normalize("NFC", token).lower()
    if _has_non_latin(nfc):
        return nfc
    decomposed = unicodedata.normalize("NFKD", nfc)
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")


def _tokenize_query_text(text: str, *, filter_stopwords: bool = True) -> list[str]:
    """Deterministically tokenize Unicode text into lowercased, folded discriminative word tokens."""
    tokens: list[str] = []
    for raw in _WORD_TOKEN_RE.findall(text):
        tok = _fold_token(raw)
        if len(tok) < 2:
            continue
        if filter_stopwords and tok in _ENTITY_QUERY_STOPWORDS:
            continue
        tokens.append(tok)
    return tokens


def _phrase_in_text(phrase: str, haystack: str) -> bool:
    """Check whether `phrase` matches inside `haystack` with word boundaries for Latin scripts."""
    if not phrase:
        return False
    if _has_non_latin(phrase):
        return phrase in haystack
    left = r"(?<!\w)" if phrase[0].isalnum() else ""
    right = r"(?!\w)" if phrase[-1].isalnum() else ""
    return re.search(f"{left}{re.escape(phrase)}{right}", haystack) is not None


def _normalize_analytical_haystack(text: str) -> str:
    """Normalize punctuation, underscores, hyphens, and apostrophes for analytical run matching."""
    folded = _fold_token(text) if not _has_non_latin(text) else unicodedata.normalize("NFC", text).lower()
    cleaned = re.sub(r"[_'\u2019\-/.,;:()]+", " ", folded)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return f" {cleaned} "


def _sanitize_template_prose(text: str, *, redact_r3_pii: bool = False) -> str:
    """Escape mustache delimiters and optionally enforce R3 PII redaction on grounded prose."""
    cleaned = text.strip()
    if redact_r3_pii:
        cleaned = redact_living_person_pii(
            cleaned, risk_tier=RiskTier.R3_LIVING_PERSON_OR_ACTIVE_LEGAL
        )
    return cleaned.replace("{{", "{ {").replace("}}", "} }")


def _normalize_failed_gate(code: str | None) -> FailedGateCode:
    if code in {
        "GATE_1_UNIDENTIFIED_REPORTING_DYNAMICS",
        "GATE_2_ETHICAL_PERFORMATIVITY_AND_STIGMA_RISK",
        "GATE_3_STRUCTURAL_REGIME_OR_TAXONOMY_BREAK",
        "GATE_4_FAILED_OUT_OF_SAMPLE_CALIBRATION",
        "GATE_5_PARTIAL_IDENTIFICATION_ONLY",
    }:
        return code  # type: ignore[return-value]
    upper = (code or "").upper()
    if "PERFORMATIV" in upper or "GATE_2" in upper or "HARM" in upper:
        return "GATE_2_ETHICAL_PERFORMATIVITY_AND_STIGMA_RISK"
    if "REGIME" in upper or "TAXONOMY" in upper or "GATE_3" in upper:
        return "GATE_3_STRUCTURAL_REGIME_OR_TAXONOMY_BREAK"
    if "CALIBRAT" in upper or "BACKTEST" in upper or "GATE_4" in upper:
        return "GATE_4_FAILED_OUT_OF_SAMPLE_CALIBRATION"
    if "PARTIAL" in upper or "MANSKI" in upper or "GATE_5" in upper:
        return "GATE_5_PARTIAL_IDENTIFICATION_ONLY"
    return "GATE_1_UNIDENTIFIED_REPORTING_DYNAMICS"


def _badge_for_evidentiary_status(status: str) -> EpistemicBadge:
    if status in {
        EvidentiaryStatus.CORROBORATED_MULTI_SOURCE.value,
        EvidentiaryStatus.HISTORICAL_CONSENSUS.value,
        EvidentiaryStatus.PRIMARY_CONTEMPORANEOUS.value,
    }:
        return EpistemicBadge.CORROBORATED
    if status == EvidentiaryStatus.CONTESTED_MULTI_PERSPECTIVE.value:
        return EpistemicBadge.CONTESTED
    return EpistemicBadge.SINGLE_SOURCE_PROVISIONAL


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
        q = _ensure_query(query)
        if q.modality_hint is not None:
            return q.modality_hint
        if q.focal_forecast_id is not None:
            return QueryModality.FORECAST_OR_ABSTENTION
        if q.focal_analytical_run_id is not None:
            return QueryModality.STATISTICAL_CAUSAL
        if len(q.competing_assertion_ids) >= 2:
            return QueryModality.EVIDENTIARY_DISPUTE

        text_lower = f" {q.query_text.lower()} "
        if any(kw in text_lower for kw in _FORECAST_KEYWORDS):
            return QueryModality.FORECAST_OR_ABSTENTION
        is_policy_statistical_ref = any(
            marker in text_lower for marker in _STATISTICAL_POLICY_ENTITY_MARKERS
        )
        if (
            any(kw in text_lower for kw in _STATISTICAL_KEYWORDS)
            or _DID_UPPER_RE.search(q.query_text) is not None
            or ("statistical" in text_lower and not is_policy_statistical_ref)
        ):
            return QueryModality.STATISTICAL_CAUSAL
        if any(kw in text_lower for kw in _DISPUTE_KEYWORDS):
            return QueryModality.EVIDENTIARY_DISPUTE
        if any(kw in text_lower for kw in _RELATIONAL_KEYWORDS):
            return QueryModality.RELATIONAL
        if any(kw in text_lower for kw in _SPATIAL_KEYWORDS):
            return QueryModality.SPATIAL
        return QueryModality.CHRONOLOGICAL

    def _load_usable_entities_and_aliases(
        self,
        session: Session,
        *,
        comms: set[str],
        roles: set[str],
        syn_ok: bool,
    ) -> tuple[set[UUID], list[Entity], list[Entity], dict[UUID, list[str]]]:
        pairs = _published_assertions_for_entity_or_corpus(
            session,
            entity_id=None,
            caller_communities=comms,
            caller_roles=roles,
            allow_synthetic=syn_ok,
        )
        published_entity_ids: set[UUID] = set()
        fallback_published_subjects: list[Entity] = []
        seen_fallback_ids: set[UUID] = set()
        for asrt, _ in pairs:
            published_entity_ids.add(asrt.subject_entity_id)
            if asrt.object_entity_id is not None:
                published_entity_ids.add(asrt.object_entity_id)
            if asrt.subject_entity_id not in seen_fallback_ids:
                subj = session.get(Entity, asrt.subject_entity_id)
                if subj is not None:
                    ok, _ = _is_entity_usable(
                        session,
                        subj,
                        caller_communities=comms,
                        caller_roles=roles,
                        allow_synthetic=syn_ok,
                    )
                    if ok:
                        seen_fallback_ids.add(subj.id)
                        fallback_published_subjects.append(subj)

        all_entities = session.scalars(select(Entity).order_by(Entity.ark_id.asc())).all()
        usable_entities: list[Entity] = []
        for ent in all_entities:
            ok, _ = _is_entity_usable(
                session, ent, caller_communities=comms, caller_roles=roles, allow_synthetic=syn_ok
            )
            if ok:
                usable_entities.append(ent)

        aliases_by_entity: dict[UUID, list[str]] = {}
        for alias_row in session.scalars(
            select(EntityAlias).order_by(EntityAlias.entity_id.asc(), EntityAlias.name_variant.asc())
        ).all():
            aliases_by_entity.setdefault(alias_row.entity_id, []).append(alias_row.name_variant)

        return published_entity_ids, fallback_published_subjects, usable_entities, aliases_by_entity

    def _match_entity_tiers_1_2(
        self,
        *,
        query_text: str,
        usable_entities: list[Entity],
        published_entity_ids: set[UUID],
        aliases_by_entity: dict[UUID, list[str]],
    ) -> Entity | None:
        q_lower = unicodedata.normalize("NFC", query_text).lower().strip()
        q_folded_lower = _fold_token(q_lower) if not _has_non_latin(q_lower) else q_lower
        q_tokens_list = _tokenize_query_text(query_text, filter_stopwords=True)
        q_non_latin_tokens: list[str] = [
            tok for tok in q_tokens_list if _has_non_latin(tok) and len(tok) >= 2
        ]
        if _has_non_latin(q_lower) and len(q_lower) >= 2 and q_lower not in q_non_latin_tokens:
            q_non_latin_tokens.append(q_lower)

        # Tier 1: Exact full substring match of Entity.canonical_label.lower() in q_lower
        tier1_matches: list[tuple[int, int, str, Entity]] = []
        for ent in usable_entities:
            label_lower = unicodedata.normalize("NFC", ent.canonical_label).lower().strip()
            min_len = 2 if _has_non_latin(label_lower) else 3
            if len(label_lower) >= min_len and (
                _phrase_in_text(label_lower, q_lower)
                or (
                    not _has_non_latin(label_lower)
                    and _phrase_in_text(_fold_token(label_lower), q_folded_lower)
                )
            ):
                pub_rank = 0 if ent.id in published_entity_ids else 1
                tier1_matches.append((-len(label_lower), pub_rank, ent.ark_id, ent))
        if tier1_matches:
            tier1_matches.sort(key=lambda item: (item[0], item[1], item[2]))
            return tier1_matches[0][3]

        # Tier 2: Exact full substring match of any EntityAlias.name_variant.lower() in q_lower
        # (plus non-Latin query token match inside multilingual EntityAlias strings, e.g. "高慧民")
        tier2_matches: list[tuple[int, int, int, str, Entity]] = []
        for ent in usable_entities:
            best_subtier = 0
            best_len = 0
            for alias_raw in aliases_by_entity.get(ent.id, ()):
                alias_lower = unicodedata.normalize("NFC", alias_raw).lower().strip()
                if not alias_lower:
                    continue
                is_nl = _has_non_latin(alias_lower)
                min_len = 2 if is_nl else 3
                if len(alias_lower) >= min_len and (
                    _phrase_in_text(alias_lower, q_lower)
                    or (not is_nl and _phrase_in_text(_fold_token(alias_lower), q_folded_lower))
                ):
                    if (2, len(alias_lower)) > (best_subtier, best_len):
                        best_subtier = 2
                        best_len = len(alias_lower)
                elif is_nl and q_non_latin_tokens:
                    matched_nl_len = sum(len(tok) for tok in q_non_latin_tokens if tok in alias_lower)
                    if matched_nl_len > 0 and (1, matched_nl_len) > (best_subtier, best_len):
                        best_subtier = 1
                        best_len = matched_nl_len
            if best_subtier > 0:
                pub_rank = 0 if ent.id in published_entity_ids else 1
                tier2_matches.append((-best_subtier, -best_len, pub_rank, ent.ark_id, ent))
        if tier2_matches:
            tier2_matches.sort(key=lambda item: (item[0], item[1], item[2], item[3]))
            return tier2_matches[0][4]

        return None

    def _select_anchor_entity(
        self,
        session: Session,
        q: UnderstandingQuery,
        *,
        comms: set[str],
        roles: set[str],
        syn_ok: bool,
    ) -> Entity:
        if q.focal_entity_id is not None:
            ent = session.get(Entity, q.focal_entity_id)
            if ent is None:
                raise PlanVerificationError(f"Focal Entity {q.focal_entity_id} not found.")
            ok, err = _is_entity_usable(
                session, ent, caller_communities=comms, caller_roles=roles, allow_synthetic=syn_ok
            )
            if not ok:
                raise PlanVerificationError(err or f"Entity {ent.id} unusable.")
            return ent

        (
            published_entity_ids,
            fallback_published_subjects,
            usable_entities,
            aliases_by_entity,
        ) = self._load_usable_entities_and_aliases(
            session, comms=comms, roles=roles, syn_ok=syn_ok
        )

        if not usable_entities:
            raise PlanVerificationError("No published, accessible Entity available to compile plan.")

        matched_12 = self._match_entity_tiers_1_2(
            query_text=q.query_text,
            usable_entities=usable_entities,
            published_entity_ids=published_entity_ids,
            aliases_by_entity=aliases_by_entity,
        )
        if matched_12 is not None:
            return matched_12

        q_tokens = set(_tokenize_query_text(q.query_text, filter_stopwords=True))

        # Tier 3: Discriminative token-overlap scoring across canonical_label (3.0),
        # aliases (2.5), and description (0.5)
        if q_tokens:
            tier3_matches: list[tuple[float, int, str, Entity]] = []
            for ent in usable_entities:
                label_lower = unicodedata.normalize("NFC", ent.canonical_label).lower()
                label_tokens = set(_tokenize_query_text(ent.canonical_label, filter_stopwords=True))

                ent_aliases = aliases_by_entity.get(ent.id, ())
                alias_lowers = [unicodedata.normalize("NFC", a).lower() for a in ent_aliases]
                alias_tokens: set[str] = set()
                for alias_raw in ent_aliases:
                    alias_tokens.update(_tokenize_query_text(alias_raw, filter_stopwords=True))

                desc_text = ent.description or ""
                desc_lower = unicodedata.normalize("NFC", desc_text).lower()
                desc_tokens = set(_tokenize_query_text(desc_text, filter_stopwords=True))

                label_hits = sum(
                    1
                    for tok in q_tokens
                    if tok in label_tokens
                    or (_has_non_latin(tok) and len(tok) >= 2 and tok in label_lower)
                )
                alias_hits = sum(
                    1
                    for tok in q_tokens
                    if tok in alias_tokens
                    or (
                        _has_non_latin(tok)
                        and len(tok) >= 2
                        and any(tok in al for al in alias_lowers)
                    )
                )
                desc_hits = sum(
                    1
                    for tok in q_tokens
                    if tok in desc_tokens
                    or (_has_non_latin(tok) and len(tok) >= 2 and tok in desc_lower)
                )
                if (label_hits + alias_hits >= 1) or (desc_hits >= 2):
                    score = 3.0 * label_hits + 2.5 * alias_hits + 0.5 * desc_hits
                    pub_rank = 0 if ent.id in published_entity_ids else 1
                    tier3_matches.append((-score, pub_rank, ent.ark_id, ent))
            if tier3_matches:
                tier3_matches.sort(key=lambda item: (item[0], item[1], item[2]))
                return tier3_matches[0][3]

        # Tier 4: Fallback to first usable published entity (exact existing fallback order)
        if fallback_published_subjects:
            return fallback_published_subjects[0]
        return usable_entities[0]

    def _select_explicit_named_entity(
        self,
        session: Session,
        q: UnderstandingQuery,
        *,
        comms: set[str],
        roles: set[str],
        syn_ok: bool,
    ) -> Entity | None:
        """Return an `Entity` only when explicitly referenced via focal ID or Tiers 1-3 matching.

        Unlike `_select_anchor_entity`, this helper NEVER falls back to an arbitrary Tier 4
        corpus entity and filters generic statistical/geographic vocabulary in Tier 3 so
        purely aggregate statistical or forecast queries do not attach unrelated case envelopes.
        """
        if q.focal_entity_id is not None:
            ent = session.get(Entity, q.focal_entity_id)
            if ent is None:
                return None
            ok, _ = _is_entity_usable(
                session, ent, caller_communities=comms, caller_roles=roles, allow_synthetic=syn_ok
            )
            return ent if ok else None

        (
            published_entity_ids,
            _,
            usable_entities,
            aliases_by_entity,
        ) = self._load_usable_entities_and_aliases(
            session, comms=comms, roles=roles, syn_ok=syn_ok
        )
        if not usable_entities:
            return None

        matched_12 = self._match_entity_tiers_1_2(
            query_text=q.query_text,
            usable_entities=usable_entities,
            published_entity_ids=published_entity_ids,
            aliases_by_entity=aliases_by_entity,
        )
        if matched_12 is not None:
            return matched_12

        q_tokens = set(_tokenize_query_text(q.query_text, filter_stopwords=True))
        disc_q_tokens = {
            tok
            for tok in q_tokens
            if tok not in _EXPLICIT_ENTITY_GENERIC_TOKENS and not tok.isdigit()
        }
        if not disc_q_tokens:
            return None

        # Precompute label/alias token sets and corpus frequency to guard single-token matches
        ent_token_sets: list[tuple[Entity, str, set[str], list[str], set[str], str, set[str]]] = []
        token_entity_freq: dict[str, int] = {}
        for ent in usable_entities:
            label_lower = unicodedata.normalize("NFC", ent.canonical_label).lower()
            label_tokens = set(_tokenize_query_text(ent.canonical_label, filter_stopwords=True))

            ent_aliases = aliases_by_entity.get(ent.id, ())
            alias_lowers = [unicodedata.normalize("NFC", a).lower() for a in ent_aliases]
            alias_tokens: set[str] = set()
            for alias_raw in ent_aliases:
                alias_tokens.update(_tokenize_query_text(alias_raw, filter_stopwords=True))

            desc_text = ent.description or ""
            desc_lower = unicodedata.normalize("NFC", desc_text).lower()
            desc_tokens = set(_tokenize_query_text(desc_text, filter_stopwords=True))

            ent_token_sets.append(
                (ent, label_lower, label_tokens, alias_lowers, alias_tokens, desc_lower, desc_tokens)
            )
            for tok in label_tokens | alias_tokens:
                token_entity_freq[tok] = token_entity_freq.get(tok, 0) + 1

        tier3_matches: list[tuple[float, int, str, Entity]] = []
        for (
            ent,
            label_lower,
            label_tokens,
            alias_lowers,
            alias_tokens,
            desc_lower,
            desc_tokens,
        ) in ent_token_sets:
            matched_label_tokens = {
                tok
                for tok in disc_q_tokens
                if tok in label_tokens
                or (_has_non_latin(tok) and len(tok) >= 2 and tok in label_lower)
            }
            matched_alias_tokens = {
                tok
                for tok in disc_q_tokens
                if tok in alias_tokens
                or (
                    _has_non_latin(tok)
                    and len(tok) >= 2
                    and any(tok in al for al in alias_lowers)
                )
            }
            matched_name_tokens = matched_label_tokens | matched_alias_tokens
            if not matched_name_tokens:
                continue

            distinct_name_hits = len(matched_name_tokens)
            has_non_latin_hit = any(
                _has_non_latin(tok) and len(tok) >= 2 for tok in matched_name_tokens
            )
            has_unique_proper_label_hit = any(
                len(tok) >= 6 and token_entity_freq.get(tok, 0) == 1
                for tok in matched_label_tokens
            )
            if not (distinct_name_hits >= 2 or has_non_latin_hit or has_unique_proper_label_hit):
                continue

            desc_hits = sum(
                1
                for tok in disc_q_tokens
                if tok in desc_tokens
                or (_has_non_latin(tok) and len(tok) >= 2 and tok in desc_lower)
            )
            score = (
                3.0 * len(matched_label_tokens)
                + 2.5 * len(matched_alias_tokens)
                + 0.5 * desc_hits
            )
            pub_rank = 0 if ent.id in published_entity_ids else 1
            tier3_matches.append((-score, pub_rank, ent.ark_id, ent))

        if tier3_matches:
            tier3_matches.sort(key=lambda item: (item[0], item[1], item[2]))
            return tier3_matches[0][3]
        return None

    def _select_analytical_run(
        self,
        session: Session,
        q: UnderstandingQuery,
        *,
        syn_ok: bool,
        require_positive_match: bool = False,
        min_score: float = 0.0,
    ) -> AnalyticalRun | None:
        """Deterministically select the best matching usable `AnalyticalRun` for `q`."""
        if q.focal_analytical_run_id is not None:
            explicit = session.get(AnalyticalRun, q.focal_analytical_run_id)
            if explicit is None:
                return None
            if explicit.freshness_status == FreshnessStatus.INVALIDATED_RETRACTED.value:
                return None
            if (
                _check_synthetic_guard(
                    allow_synthetic=syn_ok,
                    record_label=f"AnalyticalRun {explicit.ark_id}",
                    record_id=explicit.id,
                )
                is not None
            ):
                return None
            return explicit

        stmt = select(AnalyticalRun).where(
            AnalyticalRun.freshness_status != FreshnessStatus.INVALIDATED_RETRACTED.value
        )
        if q.focal_dataset_id is not None:
            stmt = stmt.where(AnalyticalRun.dataset_id == q.focal_dataset_id)
        stmt = stmt.order_by(AnalyticalRun.created_at.desc(), AnalyticalRun.ark_id.asc())

        usable_candidates: list[tuple[AnalyticalRun, StatisticalDataset]] = []
        for candidate in session.scalars(stmt).all():
            if (
                _check_synthetic_guard(
                    allow_synthetic=syn_ok,
                    record_label=f"AnalyticalRun {candidate.ark_id}",
                    record_id=candidate.id,
                )
                is not None
            ):
                continue
            ds = session.get(StatisticalDataset, candidate.dataset_id)
            if ds is None:
                continue
            if (
                _check_synthetic_guard(
                    allow_synthetic=syn_ok,
                    record_label=f"StatisticalDataset {ds.ark_id}",
                    record_id=ds.id,
                    is_synthetic_flag=ds.is_synthetic,
                )
                is not None
            ):
                continue
            usable_candidates.append((candidate, ds))

        if not usable_candidates:
            return None

        q_lower = q.query_text.lower()
        q_norm = _normalize_analytical_haystack(q.query_text)
        q_has_upper_did = _DID_UPPER_RE.search(q.query_text) is not None
        q_tokens = set(_tokenize_query_text(q.query_text, filter_stopwords=True))

        scored: list[tuple[float, float, str, AnalyticalRun]] = []
        for run, ds in usable_candidates:
            spec_ast = run.spec_ast_json if isinstance(run.spec_ast_json, dict) else {}
            raw_method_cfg = spec_ast.get("method_config")
            method_cfg: dict[str, Any] = (
                raw_method_cfg if isinstance(raw_method_cfg, dict) else {}
            )
            estimates_map = run.estimates_json if isinstance(run.estimates_json, dict) else {}
            extra_spec = getattr(run, "spec_json", None)
            extra_spec_map = extra_spec if isinstance(extra_spec, dict) else {}

            analysis_key = str(
                spec_ast.get("analysis_key")
                or extra_spec_map.get("analysis_key")
                or estimates_map.get("analysis_key")
                or ""
            )
            estimator_parts = [
                run.method_family or "",
                str(getattr(run, "estimator_name", "") or ""),
                analysis_key,
                str(spec_ast.get("estimand_label") or ""),
                str(spec_ast.get("estimator") or ""),
                str(spec_ast.get("estimator_name") or ""),
                str(method_cfg.get("method") or ""),
                str(estimates_map.get("estimator_name") or ""),
            ]
            dataset_parts = [
                ds.slug or "",
                ds.title or "",
                ds.geographic_scope or "",
                ds.unit_of_analysis or "",
                str(spec_ast.get("unit_of_analysis") or ""),
            ]
            question_text = run.research_question or ""

            est_tokens = set(_tokenize_query_text(" ".join(estimator_parts), filter_stopwords=True))
            ds_tokens = set(_tokenize_query_text(" ".join(dataset_parts), filter_stopwords=True))
            rq_tokens = set(_tokenize_query_text(question_text, filter_stopwords=True))

            score = (
                4.0 * len(q_tokens & est_tokens)
                + 2.5 * len(q_tokens & ds_tokens)
                + 1.0 * len(q_tokens & rq_tokens)
            )

            run_norm = _normalize_analytical_haystack(
                " ".join([*estimator_parts, *dataset_parts, question_text])
            )
            for idx, (q_markers, run_markers) in enumerate(_ANALYTICAL_ESTIMATOR_FAMILIES):
                q_hit = any(m in q_norm for m in q_markers) or (idx == 4 and q_has_upper_did)
                r_hit = any(m in run_norm for m in run_markers)
                if q_hit and r_hit:
                    score += 8.0

            for domain_markers in _ANALYTICAL_DOMAIN_MARKERS:
                if any(m in q_norm for m in domain_markers) and any(
                    m in run_norm for m in domain_markers
                ):
                    score += 4.0

            if analysis_key and analysis_key.lower() in q_lower:
                score += 10.0
            if ds.slug and ds.slug.lower() in q_lower:
                score += 10.0

            created_ts = run.created_at.timestamp() if run.created_at is not None else 0.0
            scored.append((-score, -created_ts, run.ark_id, run))

        scored.sort(key=lambda item: (item[0], item[1], item[2]))
        best_neg_score, _, _, best_run = scored[0]
        best_score = -best_neg_score
        if best_score > 0.0 and best_score >= min_score:
            return best_run
        if require_positive_match:
            return None
        return usable_candidates[0][0]

    def _select_forecast_registration(
        self,
        session: Session,
        q: UnderstandingQuery,
        *,
        syn_ok: bool,
    ) -> ForecastRegistration | None:
        """Deterministically select the best matching usable `ForecastRegistration` for `q`."""
        if q.focal_forecast_id is not None:
            explicit = session.get(ForecastRegistration, q.focal_forecast_id)
            if explicit is None:
                return None
            if explicit.freshness_status == FreshnessStatus.INVALIDATED_RETRACTED.value:
                return None
            if (
                _check_synthetic_guard(
                    allow_synthetic=syn_ok,
                    record_label=f"ForecastRegistration {explicit.ark_id}",
                    record_id=explicit.id,
                )
                is not None
            ):
                return None
            explicit_ds = session.get(StatisticalDataset, explicit.dataset_id)
            if explicit_ds is None:
                return None
            if (
                _check_synthetic_guard(
                    allow_synthetic=syn_ok,
                    record_label=f"StatisticalDataset {explicit_ds.ark_id}",
                    record_id=explicit_ds.id,
                    is_synthetic_flag=explicit_ds.is_synthetic,
                )
                is not None
            ):
                return None
            return explicit

        stmt = select(ForecastRegistration).where(
            ForecastRegistration.freshness_status != FreshnessStatus.INVALIDATED_RETRACTED.value
        )
        if q.focal_dataset_id is not None:
            stmt = stmt.where(ForecastRegistration.dataset_id == q.focal_dataset_id)
        stmt = stmt.order_by(
            ForecastRegistration.preregistered_at.desc(),
            ForecastRegistration.ark_id.asc(),
        )

        usable_candidates: list[tuple[ForecastRegistration, StatisticalDataset]] = []
        for candidate in session.scalars(stmt).all():
            if (
                _check_synthetic_guard(
                    allow_synthetic=syn_ok,
                    record_label=f"ForecastRegistration {candidate.ark_id}",
                    record_id=candidate.id,
                )
                is not None
            ):
                continue
            ds = session.get(StatisticalDataset, candidate.dataset_id)
            if ds is None:
                continue
            if (
                _check_synthetic_guard(
                    allow_synthetic=syn_ok,
                    record_label=f"StatisticalDataset {ds.ark_id}",
                    record_id=ds.id,
                    is_synthetic_flag=ds.is_synthetic,
                )
                is not None
            ):
                continue
            usable_candidates.append((candidate, ds))

        if not usable_candidates:
            return None

        q_lower = q.query_text.lower()
        q_norm = _normalize_analytical_haystack(q.query_text)
        q_tokens = set(_tokenize_query_text(q.query_text, filter_stopwords=True))

        q_has_nyc = any(m in q_norm for m in _FORECAST_NYC_QUERY_MARKERS)
        q_has_ny_state = any(m in q_norm for m in _FORECAST_NY_STATE_QUERY_MARKERS) or (
            " new york " in q_norm and not q_has_nyc
        )
        q_has_survey = any(m in q_norm for m in _FORECAST_SURVEY_QUERY_MARKERS)
        q_has_explicit_survey = any(m in q_norm for m in _FORECAST_EXPLICIT_SURVEY_TOKENS)
        q_has_police_admin = any(m in q_norm for m in _FORECAST_POLICE_ADMIN_QUERY_MARKERS)
        q_has_national_fbi = (
            (not q_has_nyc)
            and (not q_has_ny_state)
            and any(m in q_norm for m in _FORECAST_NATIONAL_FBI_MARKERS)
        )

        scored: list[tuple[float, float, str, ForecastRegistration]] = []
        for fc, ds in usable_candidates:
            model_spec = fc.model_spec_json if isinstance(fc.model_spec_json, dict) else {}
            forecast_key = str(model_spec.get("forecast_key") or "")

            fc_scope_norm = _normalize_analytical_haystack(
                " ".join(
                    [
                        ds.slug or "",
                        fc.target_quantity or "",
                        fc.geographic_scope or "",
                        forecast_key,
                    ]
                )
            )
            fc_target_geo_key_norm = _normalize_analytical_haystack(
                " ".join(
                    [
                        fc.target_quantity or "",
                        fc.geographic_scope or "",
                        forecast_key,
                    ]
                )
            )
            fc_full_norm = _normalize_analytical_haystack(
                " ".join(
                    [
                        ds.slug or "",
                        ds.title or "",
                        fc.target_quantity or "",
                        fc.geographic_scope or "",
                        forecast_key,
                    ]
                )
            )

            fc_is_nyc = any(m in fc_scope_norm for m in _FORECAST_NYC_RECORD_MARKERS)
            fc_is_ny_dcjs = (not fc_is_nyc) and any(
                m in fc_scope_norm for m in _FORECAST_NY_DCJS_RECORD_MARKERS
            )
            fc_is_audited_survey = bool(
                fc.eligibility_gate_passed
                and any(
                    m in fc_full_norm
                    for m in (" ncvs ", " bjs ", " survey ", " household ", " victimization ")
                )
            )
            fc_is_national_fbi = (
                (not fc.eligibility_gate_passed)
                and (not fc_is_nyc)
                and (not fc_is_ny_dcjs)
                and any(m in fc_target_geo_key_norm for m in _FORECAST_NATIONAL_FBI_MARKERS)
            )

            target_tokens = set(_tokenize_query_text(fc.target_quantity or "", filter_stopwords=True))
            geo_tokens = set(_tokenize_query_text(fc.geographic_scope or "", filter_stopwords=True))
            ds_tokens = set(
                _tokenize_query_text(
                    f"{ds.title or ''} {ds.slug or ''} {forecast_key}",
                    filter_stopwords=True,
                )
            )

            score = (
                3.0 * len(q_tokens & target_tokens)
                + 2.5 * len(q_tokens & geo_tokens)
                + 1.5 * len(q_tokens & ds_tokens)
            )

            if q_has_nyc and fc_is_nyc:
                score += 18.0
            if q_has_ny_state and fc_is_ny_dcjs:
                score += 14.0 if not q_has_nyc else 8.0
            elif q_has_nyc and fc_is_ny_dcjs:
                score += 6.0
            if q_has_survey and fc_is_audited_survey:
                score += 16.0
            if (
                q_has_police_admin
                and not q_has_explicit_survey
                and not fc.eligibility_gate_passed
            ):
                score += 12.0
            if q_has_national_fbi and not q_has_explicit_survey and fc_is_national_fbi:
                score += 6.0

            if forecast_key and forecast_key.lower() in q_lower:
                score += 10.0
            if ds.slug and ds.slug.lower() in q_lower:
                score += 10.0

            prereg_ts = fc.preregistered_at.timestamp() if fc.preregistered_at is not None else 0.0
            scored.append((-score, -prereg_ts, fc.ark_id, fc))

        scored.sort(key=lambda item: (item[0], item[1], item[2]))
        return scored[0][3]

    def _first_usable_span_ids(
        self,
        session: Session,
        rev_id: UUID,
        *,
        comms: set[str],
        roles: set[str],
        syn_ok: bool,
    ) -> tuple[UUID, ...]:
        lnks = session.scalars(
            select(AssertionEvidenceLink).where(
                AssertionEvidenceLink.assertion_revision_id == rev_id
            )
        ).all()
        out: list[UUID] = []
        for lnk in lnks:
            sp = session.get(EvidenceSpan, lnk.evidence_span_id)
            if sp is None:
                continue
            src = session.get(SourceArtifact, sp.source_id)
            if src is None:
                continue
            ok, _ = _is_source_usable(
                session, src, caller_communities=comms, caller_roles=roles, allow_synthetic=syn_ok
            )
            if ok:
                out.append(sp.id)
        return tuple(out)

    def _append_entity_classification_and_r3_runs(
        self,
        session: Session,
        *,
        ent: Entity,
        pairs: list[tuple[Assertion, AssertionRevision]],
        lead_asrt: Assertion,
        span_ids: tuple[UUID, ...],
        badge: EpistemicBadge,
        comms: set[str],
        roles: set[str],
        syn_ok: bool,
        narrative_runs: list[AnchoredTextRun],
    ) -> None:
        """Ground `CaseClassificationProfile` & `R3ContemporaryCaseEnvelope` onto verified spans."""
        entity_pairs = [
            (a, rev)
            for a, rev in pairs
            if a.subject_entity_id == ent.id or a.object_entity_id == ent.id
        ]
        if not entity_pairs:
            return

        supporting_assertion_ids = tuple(a.id for a, _ in entity_pairs)
        ordered_spans: list[UUID] = list(span_ids)
        seen_spans: set[UUID] = set(ordered_spans)
        for _, rev in entity_pairs:
            for sp_id in self._first_usable_span_ids(
                session, rev.id, comms=comms, roles=roles, syn_ok=syn_ok
            ):
                if sp_id not in seen_spans:
                    seen_spans.add(sp_id)
                    ordered_spans.append(sp_id)

        if not ordered_spans:
            return
        supporting_span_ids = tuple(ordered_spans)
        existing_segment_ids = {run.segment_id for run in narrative_runs}

        # 1. R3 Contemporary Case Legal-Scope Firewall Disclosure
        r3 = session.scalar(
            select(R3ContemporaryCaseEnvelope).where(
                R3ContemporaryCaseEnvelope.event_entity_id == ent.id
            )
        )
        if (
            r3 is not None
            and (syn_ok or not is_synthetic_uuid(r3.id))
            and "seg_r3_legal_scope" not in existing_segment_ids
        ):
            charges_count = len(r3.official_charges_json or [])
            motives_count = len(r3.alleged_motives_json or [])
            findings_count = len(r3.adjudicated_findings_json or [])
            bias_status_label = (
                "Statutory bias motive established by verified adjudication"
                if r3.bias_motive_established_in_law
                else "Statutory bias motive NOT established in law"
            )
            if r3.private_living_persons_redacted:
                safe_summary = _sanitize_template_prose(
                    r3.documented_event_summary, redact_r3_pii=True
                )
            else:
                safe_summary = (
                    "Documented event summary withheld pending living-person PII redaction check."
                )

            narrative_runs.append(
                AnchoredTextRun(
                    segment_id="seg_r3_legal_scope",
                    min_disclosure_depth=DisclosureDepth.SUMMARY,
                    template_text=(
                        f"R3 Contemporary Legal-Scope Firewall ({ent.canonical_label}): "
                        f"Documented event summary: {safe_summary} "
                        f"Quadripartite legal scope: {charges_count} official charge track(s) "
                        "(under presumption of innocence pending final adjudication), "
                        f"{motives_count} attributed alleged motive statement(s), and "
                        f"{findings_count} adjudicated finding(s). "
                        f"Bias determination: {bias_status_label} "
                        f"(bias_motive_established_in_law={r3.bias_motive_established_in_law}). "
                        "Privacy firewall: private_living_persons_redacted=True "
                        "(minor and private living-person PII strictly redacted). "
                        "Grounded at EDTF {{metric:r3_valid_edtf}} across "
                        "{{metric:r3_supporting_spans}} verified witness span(s)."
                    ),
                    assertion_ids=supporting_assertion_ids,
                    evidence_span_ids=supporting_span_ids,
                    metric_tokens=(
                        MetricTokenPointer(
                            token_key="r3_valid_edtf",
                            assertion_id=lead_asrt.id,
                            metric_name="valid_edtf",
                        ),
                        MetricTokenPointer(
                            token_key="r3_supporting_spans",
                            assertion_id=lead_asrt.id,
                            metric_name="supporting_evidence_span_count",
                        ),
                    ),
                    epistemic_status=badge,
                )
            )
            existing_segment_ids.add("seg_r3_legal_scope")

        # 2. Multi-Factor CaseClassificationProfile & Heterogeneous Completeness Disclosure
        profile = session.scalar(
            select(CaseClassificationProfile).where(
                CaseClassificationProfile.event_entity_id == ent.id
            )
        )
        if (
            profile is not None
            and _check_synthetic_guard(
                allow_synthetic=syn_ok,
                record_label=f"CaseClassificationProfile {profile.ark_id}",
                record_id=profile.id,
                is_synthetic_flag=profile.is_synthetic,
            )
            is None
            and "seg_case_classification_profile" not in existing_segment_ids
        ):
            needs_r3_redaction = (
                ent.risk_tier == RiskTier.R3_LIVING_PERSON_OR_ACTIVE_LEGAL.value
                or profile.redacted_dimension_count > 0
                or r3 is not None
            )
            safe_note = _sanitize_template_prose(
                profile.scope_and_completeness_note, redact_r3_pii=needs_r3_redaction
            )
            narrative_runs.append(
                AnchoredTextRun(
                    segment_id="seg_case_classification_profile",
                    min_disclosure_depth=DisclosureDepth.CONTEXTUAL,
                    template_text=(
                        f"Case Classification & Completeness Profile ({profile.ark_id}): "
                        f"scale_stratum={profile.scale_stratum}; "
                        f"media_salience_tier={profile.media_salience_tier}; "
                        f"legal_track_posture={profile.legal_track_posture}; "
                        f"observed_dimension_ratio={profile.observed_dimension_ratio:.3f}; "
                        f"unobserved_dimension_count={profile.unobserved_dimension_count}; "
                        f"redacted_dimension_count={profile.redacted_dimension_count}. "
                        f"Scope & completeness note: {safe_note} "
                        "Anchored across {{metric:profile_supporting_spans}} verified witness span(s)."
                    ),
                    assertion_ids=supporting_assertion_ids,
                    evidence_span_ids=supporting_span_ids,
                    metric_tokens=(
                        MetricTokenPointer(
                            token_key="profile_supporting_spans",
                            assertion_id=lead_asrt.id,
                            metric_name="supporting_evidence_span_count",
                        ),
                    ),
                    epistemic_status=badge,
                )
            )

    def _append_named_entity_r3_context_if_matched(
        self,
        session: Session,
        q: UnderstandingQuery,
        *,
        comms: set[str],
        roles: set[str],
        syn_ok: bool,
        narrative_runs: list[AnchoredTextRun],
        upstream_specs: list[tuple[str, UUID, str, str, str]],
    ) -> None:
        """Attach R3 firewall & CaseClassificationProfile when a statistical/forecast query names an entity."""
        named_ent = self._select_explicit_named_entity(
            session, q, comms=comms, roles=roles, syn_ok=syn_ok
        )
        if named_ent is None:
            return
        named_pairs = _published_assertions_for_entity_or_corpus(
            session,
            entity_id=named_ent.id,
            caller_communities=comms,
            caller_roles=roles,
            allow_synthetic=syn_ok,
        )
        entity_scoped_pairs = [
            (a, rev)
            for a, rev in named_pairs
            if a.subject_entity_id == named_ent.id or a.object_entity_id == named_ent.id
        ]
        if not entity_scoped_pairs:
            return
        named_lead_asrt, named_lead_rev = entity_scoped_pairs[0]
        named_spans = self._first_usable_span_ids(
            session, named_lead_rev.id, comms=comms, roles=roles, syn_ok=syn_ok
        )
        named_badge = _badge_for_evidentiary_status(named_lead_rev.evidentiary_status)
        before_count = len(narrative_runs)
        self._append_entity_classification_and_r3_runs(
            session,
            ent=named_ent,
            pairs=entity_scoped_pairs,
            lead_asrt=named_lead_asrt,
            span_ids=named_spans,
            badge=named_badge,
            comms=comms,
            roles=roles,
            syn_ok=syn_ok,
            narrative_runs=narrative_runs,
        )
        if len(narrative_runs) > before_count:
            for a, rev in entity_scoped_pairs:
                upstream_specs.append(
                    ("ASSERTION", a.id, a.ark_id, rev.canonical_sha256, "CITED_ASSERTION")
                )

    def _detect_entity_region(
        self,
        session: Session,
        ent: Entity,
        entity_pairs: list[tuple[Assertion, AssertionRevision]],
    ) -> Literal["NYC", "NY_STATE"] | None:
        """Detect whether `ent` has a verified NYC or New York State geographic match."""
        text_parts: list[str] = [ent.canonical_label or "", ent.description or ""]
        seen_place_ids: set[UUID] = set()
        for asrt, _ in entity_pairs:
            if asrt.place_id is not None and asrt.place_id not in seen_place_ids:
                seen_place_ids.add(asrt.place_id)
                place = session.get(Place, asrt.place_id)
                if place is not None and place.canonical_name:
                    text_parts.append(place.canonical_name)

        region_norm = _normalize_analytical_haystack(" ".join(text_parts))
        region_norm = region_norm.replace(" new york times ", " ")

        if any(m in region_norm for m in _CASE_NYC_UNAMBIGUOUS_MARKERS):
            return "NYC"
        if (" new york " in region_norm or " ny " in region_norm) and any(
            m in region_norm for m in _CASE_NYC_CONTEXTUAL_MARKERS
        ):
            return "NYC"
        if any(m in region_norm for m in _CASE_NY_STATE_MARKERS):
            return "NY_STATE"
        return None

    def _find_regional_analytical_run(
        self,
        session: Session,
        *,
        region_code: Literal["NYC", "NY_STATE"],
        syn_ok: bool,
    ) -> tuple[AnalyticalRun, StatisticalDataset] | None:
        """Find the highest-priority non-retracted regional `AnalyticalRun` for `region_code`."""
        target_keys = (
            _NYC_REGIONAL_ANALYSIS_KEYS
            if region_code == "NYC"
            else _NY_STATE_REGIONAL_ANALYSIS_KEYS
        )
        candidates = session.scalars(
            select(AnalyticalRun)
            .where(AnalyticalRun.freshness_status != FreshnessStatus.INVALIDATED_RETRACTED.value)
            .order_by(AnalyticalRun.created_at.desc(), AnalyticalRun.ark_id.asc())
        ).all()

        usable_by_key: dict[str, tuple[AnalyticalRun, StatisticalDataset]] = {}
        for run in candidates:
            if (
                _check_synthetic_guard(
                    allow_synthetic=syn_ok,
                    record_label=f"AnalyticalRun {run.ark_id}",
                    record_id=run.id,
                )
                is not None
            ):
                continue
            ds = session.get(StatisticalDataset, run.dataset_id)
            if ds is None:
                continue
            if (
                _check_synthetic_guard(
                    allow_synthetic=syn_ok,
                    record_label=f"StatisticalDataset {ds.ark_id}",
                    record_id=ds.id,
                    is_synthetic_flag=ds.is_synthetic,
                )
                is not None
            ):
                continue
            spec_ast = run.spec_ast_json if isinstance(run.spec_ast_json, dict) else {}
            estimates_map = run.estimates_json if isinstance(run.estimates_json, dict) else {}
            run_key = str(spec_ast.get("analysis_key") or estimates_map.get("analysis_key") or "")
            if run_key in target_keys and run_key not in usable_by_key:
                usable_by_key[run_key] = (run, ds)

        for key in target_keys:
            if key in usable_by_key:
                return usable_by_key[key]
        return None

    def _find_regional_abstained_forecast(
        self,
        session: Session,
        *,
        region_code: Literal["NYC", "NY_STATE"],
        syn_ok: bool,
    ) -> tuple[ForecastRegistration, StatisticalDataset] | None:
        """Find a matching non-retracted abstained regional `ForecastRegistration`."""
        candidates = session.scalars(
            select(ForecastRegistration)
            .where(
                ForecastRegistration.eligibility_gate_passed.is_(False),
                ForecastRegistration.freshness_status != FreshnessStatus.INVALIDATED_RETRACTED.value,
            )
            .order_by(
                ForecastRegistration.preregistered_at.desc(),
                ForecastRegistration.ark_id.asc(),
            )
        ).all()

        nyc_match: tuple[ForecastRegistration, StatisticalDataset] | None = None
        ny_dcjs_match: tuple[ForecastRegistration, StatisticalDataset] | None = None
        for fc in candidates:
            if (
                _check_synthetic_guard(
                    allow_synthetic=syn_ok,
                    record_label=f"ForecastRegistration {fc.ark_id}",
                    record_id=fc.id,
                )
                is not None
            ):
                continue
            ds = session.get(StatisticalDataset, fc.dataset_id)
            if ds is None:
                continue
            if (
                _check_synthetic_guard(
                    allow_synthetic=syn_ok,
                    record_label=f"StatisticalDataset {ds.ark_id}",
                    record_id=ds.id,
                    is_synthetic_flag=ds.is_synthetic,
                )
                is not None
            ):
                continue
            model_spec = fc.model_spec_json if isinstance(fc.model_spec_json, dict) else {}
            forecast_key = str(model_spec.get("forecast_key") or "")
            fc_scope_norm = _normalize_analytical_haystack(
                " ".join(
                    [
                        ds.slug or "",
                        fc.target_quantity or "",
                        fc.geographic_scope or "",
                        forecast_key,
                    ]
                )
            )
            fc_is_nyc = any(m in fc_scope_norm for m in _FORECAST_NYC_RECORD_MARKERS)
            fc_is_ny_dcjs = (not fc_is_nyc) and any(
                m in fc_scope_norm for m in _FORECAST_NY_DCJS_RECORD_MARKERS
            )
            if fc_is_nyc and nyc_match is None:
                nyc_match = (fc, ds)
            elif fc_is_ny_dcjs and ny_dcjs_match is None:
                ny_dcjs_match = (fc, ds)

        if region_code == "NYC":
            return nyc_match or ny_dcjs_match
        return ny_dcjs_match

    def _append_cross_modal_case_context(
        self,
        session: Session,
        *,
        modality: QueryModality,
        ent: Entity,
        pairs: list[tuple[Assertion, AssertionRevision]],
        lead_asrt: Assertion,
        span_ids: tuple[UUID, ...],
        badge: EpistemicBadge,
        comms: set[str],
        roles: set[str],
        syn_ok: bool,
        bindings: list[DataBindingRef],
        narrative_runs: list[AnchoredTextRun],
        view_blocks: list[ViewBlock],
        upstream_specs: list[tuple[str, UUID, str, str, str]],
    ) -> None:
        """Enrich entity case briefings with relational constellation, regional econometrics, and forecast abstention."""
        entity_pairs = [
            (a, rev)
            for a, rev in pairs
            if a.subject_entity_id == ent.id or a.object_entity_id == ent.id
        ]
        if not entity_pairs:
            return

        supporting_assertion_ids = tuple(a.id for a, _ in entity_pairs)
        ordered_spans: list[UUID] = list(span_ids)
        seen_spans: set[UUID] = set(ordered_spans)
        for _, rev in entity_pairs:
            for sp_id in self._first_usable_span_ids(
                session, rev.id, comms=comms, roles=roles, syn_ok=syn_ok
            ):
                if sp_id not in seen_spans:
                    seen_spans.add(sp_id)
                    ordered_spans.append(sp_id)
        if not ordered_spans:
            return

        supporting_span_ids = tuple(ordered_spans)
        case_lead_asrt = (
            lead_asrt
            if (lead_asrt.subject_entity_id == ent.id or lead_asrt.object_entity_id == ent.id)
            else entity_pairs[0][0]
        )
        needs_r3_redaction = ent.risk_tier == RiskTier.R3_LIVING_PERSON_OR_ACTIVE_LEGAL.value or any(
            a.risk_tier == RiskTier.R3_LIVING_PERSON_OR_ACTIVE_LEGAL.value for a, _ in entity_pairs
        )
        safe_ent_label = _sanitize_template_prose(
            ent.canonical_label, redact_r3_pii=needs_r3_redaction
        )

        existing_segment_ids = {run.segment_id for run in narrative_runs}
        existing_binding_ids = {b.binding_id for b in bindings}
        existing_block_ids = {blk.block_id for blk in view_blocks}

        # ------------------------------------------------------------------
        # A. Verified Relational Constellation & Linked Falsifiable Hypotheses
        # ------------------------------------------------------------------
        incident_rels = session.scalars(
            select(HistoricalRelationship)
            .where(
                (HistoricalRelationship.from_entity_id == ent.id)
                | (HistoricalRelationship.to_entity_id == ent.id)
            )
            .order_by(HistoricalRelationship.ark_id.asc())
        ).all()

        usable_rels: list[HistoricalRelationship] = []
        neighbor_labels: list[str] = []
        seen_neighbor_ids: set[UUID] = set()
        for rel in incident_rels:
            if not syn_ok and is_synthetic_uuid(rel.id):
                continue
            if rel.backing_assertion_id is not None:
                b_asrt = session.get(Assertion, rel.backing_assertion_id)
                if b_asrt is None:
                    continue
                b_ok, _ = _is_assertion_usable(
                    session,
                    b_asrt,
                    caller_communities=comms,
                    caller_roles=roles,
                    allow_synthetic=syn_ok,
                )
                if not b_ok:
                    continue
            from_ent = session.get(Entity, rel.from_entity_id)
            to_ent = session.get(Entity, rel.to_entity_id)
            if from_ent is None or to_ent is None:
                continue
            f_ok, _ = _is_entity_usable(
                session, from_ent, caller_communities=comms, caller_roles=roles, allow_synthetic=syn_ok
            )
            t_ok, _ = _is_entity_usable(
                session, to_ent, caller_communities=comms, caller_roles=roles, allow_synthetic=syn_ok
            )
            if not (f_ok and t_ok):
                continue
            usable_rels.append(rel)
            neighbor = to_ent if rel.from_entity_id == ent.id else from_ent
            if neighbor.id != ent.id and neighbor.id not in seen_neighbor_ids:
                seen_neighbor_ids.add(neighbor.id)
                n_redact = (
                    neighbor.risk_tier == RiskTier.R3_LIVING_PERSON_OR_ACTIVE_LEGAL.value
                    or neighbor.is_living_person
                )
                neighbor_labels.append(
                    _sanitize_template_prose(neighbor.canonical_label, redact_r3_pii=n_redact)
                )

        entity_assertion_id_strs = {str(a.id) for a, _ in entity_pairs}
        linked_hyps: list[ConnectionHypothesisRecord] = []
        hyp_titles: list[str] = []
        seen_hyp_titles: set[str] = set()
        for hyp in session.scalars(
            select(ConnectionHypothesisRecord).order_by(ConnectionHypothesisRecord.ark_id.asc())
        ).all():
            if not syn_ok and is_synthetic_uuid(hyp.id):
                continue
            if (hyp.status or "").upper() in {"RETRACTED", "TOMBSTONED", "INVALIDATED"}:
                continue
            supp_strs = {str(x) for x in (hyp.supporting_assertion_ids_json or [])}
            matches_ent = (
                hyp.from_entity_id == ent.id
                or hyp.to_entity_id == ent.id
                or bool(supp_strs & entity_assertion_id_strs)
            )
            if not matches_ent:
                continue
            h_from = session.get(Entity, hyp.from_entity_id)
            h_to = session.get(Entity, hyp.to_entity_id)
            if h_from is None or h_to is None:
                continue
            hf_ok, _ = _is_entity_usable(
                session, h_from, caller_communities=comms, caller_roles=roles, allow_synthetic=syn_ok
            )
            ht_ok, _ = _is_entity_usable(
                session, h_to, caller_communities=comms, caller_roles=roles, allow_synthetic=syn_ok
            )
            if not (hf_ok and ht_ok):
                continue
            linked_hyps.append(hyp)
            safe_title = _sanitize_template_prose(hyp.title, redact_r3_pii=needs_r3_redaction)
            if safe_title and safe_title not in seen_hyp_titles:
                seen_hyp_titles.add(safe_title)
                hyp_titles.append(safe_title)
            for peer in (h_from, h_to):
                if peer.id != ent.id and peer.id not in seen_neighbor_ids:
                    seen_neighbor_ids.add(peer.id)
                    p_redact = (
                        peer.risk_tier == RiskTier.R3_LIVING_PERSON_OR_ACTIVE_LEGAL.value
                        or peer.is_living_person
                    )
                    neighbor_labels.append(
                        _sanitize_template_prose(peer.canonical_label, redact_r3_pii=p_redact)
                    )

        if usable_rels or linked_hyps:
            if (
                modality != QueryModality.RELATIONAL
                and "case_relational_subgraph" not in existing_binding_ids
                and "blk_case_relational_constellation" not in existing_block_ids
            ):
                rel_sha = _compute_binding_target_sha256(
                    session,
                    source_kind="entity_lineage_subgraph",
                    target_artifact_id=ent.id,
                    caller_communities=comms,
                    caller_roles=roles,
                    allow_synthetic=syn_ok,
                )
                bindings.append(
                    DataBindingRef(
                        binding_id="case_relational_subgraph",
                        source_kind="entity_lineage_subgraph",
                        target_artifact_id=ent.id,
                        expected_content_sha256=rel_sha,
                        projected_fields=(
                            "edge_ark",
                            "from_entity_label",
                            "to_entity_label",
                            "relation_type",
                            "relationship_semantics",
                            "hop_depth",
                            "supporting_span_count",
                            "independent_chain_count",
                            "valid_edtf",
                        ),
                    )
                )
                existing_binding_ids.add("case_relational_subgraph")
                view_blocks.append(
                    RelationalSubgraphBlock(
                        block_id="blk_case_relational_constellation",
                        min_disclosure_depth=DisclosureDepth.CONTEXTUAL,
                        title_semantic=f"Verified Relational Constellation: {ent.canonical_label}",
                        data_binding_id="case_relational_subgraph",
                        max_verified_hops=2,
                        allowed_connection_classes=(
                            "INSTITUTIONAL_OR_LEGAL_LINEAGE",
                            "ACTOR_OR_CAPITAL_CONTINUITY",
                            "SPATIAL_BOUNDARY_PERSISTENCE",
                            "SHARED_CAUSAL_MECHANISM_HYPOTHESIS",
                        ),
                        require_edge_evidence_counts=True,
                        require_contrast_and_negative_controls=True,
                    )
                )
                existing_block_ids.add("blk_case_relational_constellation")

            if "seg_case_connections" not in existing_segment_ids:
                neighbor_clause = (
                    f" Connected entities: {'; '.join(neighbor_labels[:5])}."
                    if neighbor_labels
                    else ""
                )
                hyp_clause = (
                    f" Linked falsifiable connection hypotheses ({len(linked_hyps)}): "
                    f"{'; '.join(hyp_titles[:3])}."
                    if hyp_titles
                    else ""
                )
                narrative_runs.append(
                    AnchoredTextRun(
                        segment_id="seg_case_connections",
                        min_disclosure_depth=DisclosureDepth.CONTEXTUAL,
                        template_text=(
                            f"Verified Relational Constellation ({safe_ent_label}): "
                            f"{len(usable_rels)} verified historical relationship edge(s)."
                            f"{neighbor_clause}{hyp_clause} "
                            "Corroborated across {{metric:case_conn_independent_chains}} "
                            "independent provenance chain(s)."
                        ),
                        assertion_ids=supporting_assertion_ids,
                        evidence_span_ids=supporting_span_ids,
                        metric_tokens=(
                            MetricTokenPointer(
                                token_key="case_conn_independent_chains",
                                assertion_id=case_lead_asrt.id,
                                metric_name="independent_provenance_chain_count",
                            ),
                        ),
                        epistemic_status=badge,
                    )
                )
                existing_segment_ids.add("seg_case_connections")

        # ------------------------------------------------------------------
        # B. Regional Econometric Context (CONTEXTUAL)
        # ------------------------------------------------------------------
        region_code = self._detect_entity_region(session, ent, entity_pairs)
        if region_code is None:
            return
        region_label = "New York City (5 Boroughs)" if region_code == "NYC" else "New York State (62 Counties)"

        emitted_stat_block = False
        reg_is_manski = False
        reg_match = self._find_regional_analytical_run(
            session, region_code=region_code, syn_ok=syn_ok
        )
        if (
            reg_match is not None
            and "case_regional_analytical_run" not in existing_binding_ids
            and "seg_case_statistical_context" not in existing_segment_ids
            and "blk_case_statistical_context" not in existing_block_ids
        ):
            reg_run, reg_ds = reg_match
            reg_is_manski = (
                "MANSKI" in reg_run.method_family.upper()
                or "PARTIAL" in reg_run.method_family.upper()
                or "manski_bounds" in (reg_run.uncertainty_json or {})
                or str((reg_run.uncertainty_json or {}).get("uncertainty_semantics", "")).upper()
                == "PARTIAL_IDENTIFICATION_MANSKI_BOUNDS"
            )
            reg_badge = (
                EpistemicBadge.PARTIALLY_IDENTIFIED_BOUNDS
                if reg_is_manski
                else EpistemicBadge.CORROBORATED
            )
            reg_rows_preview = _extract_analytical_run_rows(reg_run)
            reg_cols = (
                tuple(reg_rows_preview[0].keys())
                if reg_rows_preview
                else ("metric", "estimate", "lower_bound", "upper_bound")
            )
            reg_first_est_key = next(
                (
                    k
                    for k, v in sorted((reg_run.estimates_json or {}).items())
                    if isinstance(v, (int, float))
                    and not isinstance(v, bool)
                    and (not isinstance(v, float) or math.isfinite(v))
                ),
                next(
                    (
                        k
                        for k, v in sorted((reg_run.estimates_json or {}).items())
                        if isinstance(v, str)
                    ),
                    "method_family",
                ),
            )

            bindings.append(
                DataBindingRef(
                    binding_id="case_regional_analytical_run",
                    source_kind="analytical_run_table",
                    target_artifact_id=reg_run.id,
                    expected_content_sha256=reg_run.canonical_sha256,
                    projected_fields=reg_cols,
                )
            )
            existing_binding_ids.add("case_regional_analytical_run")

            safe_ds_title = _sanitize_template_prose(reg_ds.title)
            backdrop_note = (
                "Partial-identification Manski bounds enforce forbid_central_point_line=True "
                "under MNAR police non-reporting regimes and provide ecological context only "
                "(never inferring individual motive from aggregate rates)."
                if reg_is_manski
                else "Aggregate county/borough econometric context provides ecological background "
                "only and never infers individual motive from regional rates."
            )
            narrative_runs.append(
                AnchoredTextRun(
                    segment_id="seg_case_statistical_context",
                    min_disclosure_depth=DisclosureDepth.CONTEXTUAL,
                    template_text=(
                        f"Regional Econometric Context ({region_label}) for {safe_ent_label}: "
                        f"Verified run ({reg_run.method_family}) on {safe_ds_title} reports "
                        f"{reg_first_est_key} = {{{{metric:case_stat_est}}}} across "
                        "{{metric:case_stat_rows}} observation row(s). "
                        f"{backdrop_note}"
                    ),
                    assertion_ids=supporting_assertion_ids,
                    evidence_span_ids=supporting_span_ids,
                    metric_tokens=(
                        MetricTokenPointer(
                            token_key="case_stat_est",
                            analytical_run_id=reg_run.id,
                            metric_name=reg_first_est_key,
                        ),
                        MetricTokenPointer(
                            token_key="case_stat_rows",
                            dataset_id=reg_ds.id,
                            metric_name="row_count",
                        ),
                    ),
                    epistemic_status=reg_badge,
                )
            )
            existing_segment_ids.add("seg_case_statistical_context")

            reg_x_field = "year" if "year" in reg_cols else reg_cols[0]
            reg_x_sem: ChannelSemanticType = (
                "temporal_instant" if reg_x_field == "year" else "nominal_category"
            )
            if reg_is_manski:
                reg_lo = (
                    "lower_bound"
                    if "lower_bound" in reg_cols
                    else reg_cols[min(1, len(reg_cols) - 1)]
                )
                reg_hi = (
                    "upper_bound" if "upper_bound" in reg_cols else reg_cols[-1]
                )
                view_blocks.append(
                    GrammarVisualBlock(
                        block_id="blk_case_statistical_context",
                        min_disclosure_depth=DisclosureDepth.CONTEXTUAL,
                        modality=QueryModality.STATISTICAL_CAUSAL,
                        title_semantic=(
                            f"Regional Partial-Identification Bounds ({region_label}): "
                            f"{reg_run.research_question}"
                        ),
                        data_binding_id="case_regional_analytical_run",
                        mark_intent="manski_bounds_bracket",
                        encodings={
                            "x": ChannelEncoding(
                                field=reg_x_field,
                                semantic_type=reg_x_sem,
                            ),
                            "y_lower": ChannelEncoding(
                                field=reg_lo,
                                semantic_type="quantitative_measure",
                                denominator_note=reg_ds.denominator_methodology,
                            ),
                            "y_upper": ChannelEncoding(
                                field=reg_hi,
                                semantic_type="quantitative_measure",
                                denominator_note=reg_ds.denominator_methodology,
                            ),
                        },
                        uncertainty_semantics=UncertaintySemantics.PARTIAL_IDENTIFICATION_MANSKI_BOUNDS,
                        forbid_central_point_line=True,
                    )
                )
            else:
                reg_y_field = (
                    "estimate"
                    if "estimate" in reg_cols
                    else reg_cols[min(1, len(reg_cols) - 1)]
                )
                view_blocks.append(
                    GrammarVisualBlock(
                        block_id="blk_case_statistical_context",
                        min_disclosure_depth=DisclosureDepth.CONTEXTUAL,
                        modality=QueryModality.STATISTICAL_CAUSAL,
                        title_semantic=(
                            f"Regional Econometric Backdrop ({region_label}): "
                            f"{reg_run.research_question}"
                        ),
                        data_binding_id="case_regional_analytical_run",
                        mark_intent="distribution_interval_strip",
                        encodings={
                            "x": ChannelEncoding(
                                field=reg_x_field,
                                semantic_type=reg_x_sem,
                            ),
                            "y": ChannelEncoding(
                                field=reg_y_field,
                                semantic_type="quantitative_measure",
                                denominator_note=reg_ds.denominator_methodology,
                            ),
                        },
                        uncertainty_semantics=UncertaintySemantics.SAMPLING_CONFIDENCE_INTERVAL,
                    )
                )
            existing_block_ids.add("blk_case_statistical_context")
            emitted_stat_block = True

            upstream_specs.append(
                (
                    "DATASET",
                    reg_ds.id,
                    reg_ds.ark_id,
                    reg_ds.parquet_sha256,
                    "REGIONAL_CONTEXT_DATASET",
                )
            )
            upstream_specs.append(
                (
                    "ANALYTICAL_RUN",
                    reg_run.id,
                    reg_run.ark_id,
                    reg_run.canonical_sha256,
                    "REGIONAL_CONTEXT_RUN",
                )
            )

        # ------------------------------------------------------------------
        # C. Regional Forecast Abstention Companion (SCHOLARLY)
        # ------------------------------------------------------------------
        fc_match = self._find_regional_abstained_forecast(
            session, region_code=region_code, syn_ok=syn_ok
        )
        if (
            fc_match is not None
            and "blk_case_forecast_abstention" not in existing_block_ids
            and "seg_case_forecast_abstention" not in existing_segment_ids
        ):
            reg_fc, reg_fc_ds = fc_match
            gate_code = _normalize_failed_gate(reg_fc.failed_gate_code)
            raw_rationale = (reg_fc.abstention_rationale or "").strip()
            if raw_rationale:
                safe_rationale = _sanitize_template_prose(raw_rationale)
                obs_template = (
                    f"{safe_rationale} "
                    "(Evaluated across {{metric:case_fc_obs_horizon}} horizon period(s); "
                    "gate: {{metric:case_fc_obs_gate}}.)"
                )
            else:
                obs_template = (
                    "Observed regional administrative counts confound latent incidence with "
                    "unidentified institutional reporting probability across "
                    "{{metric:case_fc_obs_horizon}} horizon period(s) "
                    "({{metric:case_fc_obs_gate}})."
                )
            obs_run = AnchoredTextRun(
                segment_id="seg_case_forecast_obstruction",
                min_disclosure_depth=DisclosureDepth.SCHOLARLY,
                template_text=obs_template,
                metric_tokens=(
                    MetricTokenPointer(
                        token_key="case_fc_obs_horizon",
                        forecast_registration_id=reg_fc.id,
                        metric_name="horizon_periods",
                    ),
                    MetricTokenPointer(
                        token_key="case_fc_obs_gate",
                        forecast_registration_id=reg_fc.id,
                        metric_name="failed_gate_code",
                    ),
                ),
                epistemic_status=EpistemicBadge.METHODOLOGICAL_ABSTENTION,
            )
            unlock_reqs = tuple(
                str(item)
                for item in (reg_fc.invalidation_conditions_json or [])
                if str(item).strip()
            ) or (
                "Independent capture-recapture (MSE) or representative victimization survey audit",
                "Consistent reporting regime without unmodeled statutory reclassification",
            )
            view_blocks.append(
                AbstentionDiagnosticBlock(
                    block_id="blk_case_forecast_abstention",
                    min_disclosure_depth=DisclosureDepth.SCHOLARLY,
                    failed_gate=gate_code,
                    requested_target_description=(
                        f"{reg_fc.target_quantity} ({reg_fc.geographic_scope})"
                    ),
                    formal_obstruction_summary=obs_run,
                    fallback_bounds_block_id=(
                        "blk_case_statistical_context"
                        if (emitted_stat_block and reg_is_manski)
                        else None
                    ),
                    unlock_requirements=unlock_reqs,
                )
            )
            existing_block_ids.add("blk_case_forecast_abstention")

            safe_fc_target = _sanitize_template_prose(reg_fc.target_quantity)
            safe_fc_scope = _sanitize_template_prose(reg_fc.geographic_scope)
            narrative_runs.append(
                AnchoredTextRun(
                    segment_id="seg_case_forecast_abstention",
                    min_disclosure_depth=DisclosureDepth.SCHOLARLY,
                    template_text=(
                        f"Regional Forecast Abstention Companion ({region_label}): "
                        f"Sonderance abstains from point/fan forecasting of {safe_fc_target} "
                        f"({safe_fc_scope}) over {{{{metric:case_fc_horizon}}}} horizon period(s) "
                        "due to {{metric:case_fc_gate}}, directing readers to partial-identification "
                        "bounds rather than unidentifiable police-count extrapolations."
                    ),
                    assertion_ids=supporting_assertion_ids,
                    evidence_span_ids=supporting_span_ids,
                    metric_tokens=(
                        MetricTokenPointer(
                            token_key="case_fc_gate",
                            forecast_registration_id=reg_fc.id,
                            metric_name="failed_gate_code",
                        ),
                        MetricTokenPointer(
                            token_key="case_fc_horizon",
                            forecast_registration_id=reg_fc.id,
                            metric_name="horizon_periods",
                        ),
                    ),
                    epistemic_status=EpistemicBadge.METHODOLOGICAL_ABSTENTION,
                )
            )
            existing_segment_ids.add("seg_case_forecast_abstention")

            upstream_specs.append(
                (
                    "DATASET",
                    reg_fc_ds.id,
                    reg_fc_ds.ark_id,
                    reg_fc_ds.parquet_sha256,
                    "REGIONAL_FORECAST_DATASET",
                )
            )
            upstream_specs.append(
                (
                    "FORECAST",
                    reg_fc.id,
                    reg_fc.ark_id,
                    reg_fc.preregistration_sha256,
                    "REGIONAL_FORECAST_ABSTENTION",
                )
            )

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

        upstream_specs: list[tuple[str, UUID, str, str, str]] = []
        bindings: list[DataBindingRef] = []
        narrative_runs: list[AnchoredTextRun] = []
        view_blocks: list[ViewBlock] = []
        interactions: list[CrossViewSelection] = []

        if modality == QueryModality.CHRONOLOGICAL:
            ent = self._select_anchor_entity(
                session, q, comms=comms, roles=roles, syn_ok=syn_ok
            )
            pairs = _published_assertions_for_entity_or_corpus(
                session,
                entity_id=ent.id,
                caller_communities=comms,
                caller_roles=roles,
                allow_synthetic=syn_ok,
            )
            if not pairs:
                raise PlanVerificationError(
                    "Cannot compile chronological plan: zero PUBLISHED assertions available."
                )
            lead_asrt, lead_rev = pairs[0]
            span_ids = self._first_usable_span_ids(
                session, lead_rev.id, comms=comms, roles=roles, syn_ok=syn_ok
            )
            target_sha = _compute_binding_target_sha256(
                session,
                source_kind="temporal_assertion_query",
                target_artifact_id=ent.id,
                caller_communities=comms,
                caller_roles=roles,
                allow_synthetic=syn_ok,
            )
            badge = _badge_for_evidentiary_status(lead_rev.evidentiary_status)
            layout_intent: Any = "single_focus_with_caveats"

            bindings.append(
                DataBindingRef(
                    binding_id="chronological_assertions",
                    source_kind="temporal_assertion_query",
                    target_artifact_id=ent.id,
                    expected_content_sha256=target_sha,
                    projected_fields=(
                        "assertion_ark",
                        "subject_label",
                        "predicate",
                        "summary_statement",
                        "valid_edtf",
                        "valid_min_start",
                        "valid_max_end",
                        "evidentiary_status",
                    ),
                )
            )
            narrative_runs.extend(
                [
                    AnchoredTextRun(
                        segment_id="seg_chrono_summary",
                        min_disclosure_depth=DisclosureDepth.SUMMARY,
                        template_text=(
                            f"Chronological synthesis for {ent.canonical_label}: primary proposition "
                            "anchored at EDTF {{metric:lead_edtf}} with "
                            "{{metric:supporting_spans}} supporting witness span(s)."
                        ),
                        assertion_ids=(lead_asrt.id,),
                        evidence_span_ids=span_ids,
                        metric_tokens=(
                            MetricTokenPointer(
                                token_key="lead_edtf",
                                assertion_id=lead_asrt.id,
                                metric_name="valid_edtf",
                            ),
                            MetricTokenPointer(
                                token_key="supporting_spans",
                                assertion_id=lead_asrt.id,
                                metric_name="supporting_evidence_span_count",
                            ),
                        ),
                        epistemic_status=badge,
                    ),
                    AnchoredTextRun(
                        segment_id="seg_chrono_context",
                        min_disclosure_depth=DisclosureDepth.CONTEXTUAL,
                        template_text=(
                            "Genealogical source deduplication confirms "
                            "{{metric:independent_chains}} independent provenance chain(s) "
                            "across the recorded timeline."
                        ),
                        assertion_ids=tuple(a.id for a, _ in pairs),
                        metric_tokens=(
                            MetricTokenPointer(
                                token_key="independent_chains",
                                assertion_id=lead_asrt.id,
                                metric_name="independent_provenance_chain_count",
                            ),
                        ),
                        epistemic_status=badge,
                    ),
                    AnchoredTextRun(
                        segment_id="seg_chrono_scholarly",
                        min_disclosure_depth=DisclosureDepth.SCHOLARLY,
                        template_text=(
                            "Compiled 4-bound EDTF interval guarantees "
                            "{{metric:core_days}} continuous core day(s) at revision "
                            "v{{metric:rev_num}}."
                        ),
                        assertion_ids=(lead_asrt.id,),
                        evidence_span_ids=span_ids,
                        metric_tokens=(
                            MetricTokenPointer(
                                token_key="core_days",
                                assertion_id=lead_asrt.id,
                                metric_name="valid_guaranteed_core_days",
                            ),
                            MetricTokenPointer(
                                token_key="rev_num",
                                assertion_id=lead_asrt.id,
                                metric_name="latest_version_number",
                            ),
                        ),
                        epistemic_status=badge,
                    ),
                ]
            )
            self._append_entity_classification_and_r3_runs(
                session,
                ent=ent,
                pairs=pairs,
                lead_asrt=lead_asrt,
                span_ids=span_ids,
                badge=badge,
                comms=comms,
                roles=roles,
                syn_ok=syn_ok,
                narrative_runs=narrative_runs,
            )
            view_blocks.extend(
                [
                    GrammarVisualBlock(
                        block_id="blk_chrono_spans",
                        min_disclosure_depth=DisclosureDepth.SUMMARY,
                        modality=QueryModality.CHRONOLOGICAL,
                        title_semantic=f"Fuzzy 4-Bound Historical Timeline: {ent.canonical_label}",
                        data_binding_id="chronological_assertions",
                        mark_intent="temporal_event_spans",
                        encodings={
                            "x": ChannelEncoding(
                                field="valid_min_start",
                                semantic_type="temporal_fuzzy_bound",
                                unit_label="Earliest Proleptic Ordinal",
                            ),
                            "x_end": ChannelEncoding(
                                field="valid_max_end",
                                semantic_type="temporal_fuzzy_bound",
                                unit_label="Latest Proleptic Ordinal",
                            ),
                            "y": ChannelEncoding(
                                field="subject_label",
                                semantic_type="nominal_category",
                            ),
                            "stance": ChannelEncoding(
                                field="evidentiary_status",
                                semantic_type="epistemic_stance",
                            ),
                        },
                        uncertainty_semantics=UncertaintySemantics.HISTORICAL_TEMPORAL_IMPRECISION,
                        emits_selection_ids=("sel_time_brush",),
                    ),
                    GrammarVisualBlock(
                        block_id="blk_chrono_regime_detail",
                        min_disclosure_depth=DisclosureDepth.SCHOLARLY,
                        modality=QueryModality.CHRONOLOGICAL,
                        title_semantic="Evidentiary Status Stratification Across Valid Time",
                        data_binding_id="chronological_assertions",
                        mark_intent="regime_annotated_series",
                        encodings={
                            "x": ChannelEncoding(
                                field="valid_min_start",
                                semantic_type="temporal_instant",
                            ),
                            "facet": ChannelEncoding(
                                field="evidentiary_status",
                                semantic_type="epistemic_stance",
                            ),
                        },
                        uncertainty_semantics=UncertaintySemantics.HISTORICAL_TEMPORAL_IMPRECISION,
                    ),
                ]
            )
            interactions.append(
                CrossViewSelection(
                    selection_id="sel_time_brush",
                    trigger_kind="temporal_brush",
                    source_block_id="blk_chrono_spans",
                    target_block_ids=("blk_chrono_regime_detail",),
                    bound_field="valid_min_start",
                )
            )
            upstream_specs.append(("ENTITY", ent.id, ent.ark_id, target_sha, "FOCAL_ENTITY"))
            for asrt, rev in pairs:
                upstream_specs.append(
                    ("ASSERTION", asrt.id, asrt.ark_id, rev.canonical_sha256, "CITED_ASSERTION")
                )
            self._append_cross_modal_case_context(
                session,
                modality=QueryModality.CHRONOLOGICAL,
                ent=ent,
                pairs=pairs,
                lead_asrt=lead_asrt,
                span_ids=span_ids,
                badge=badge,
                comms=comms,
                roles=roles,
                syn_ok=syn_ok,
                bindings=bindings,
                narrative_runs=narrative_runs,
                view_blocks=view_blocks,
                upstream_specs=upstream_specs,
            )

        elif modality == QueryModality.SPATIAL:
            ent = self._select_anchor_entity(
                session, q, comms=comms, roles=roles, syn_ok=syn_ok
            )
            pairs = _published_assertions_for_entity_or_corpus(
                session,
                entity_id=ent.id,
                caller_communities=comms,
                caller_roles=roles,
                allow_synthetic=syn_ok,
            )
            if not pairs:
                raise PlanVerificationError(
                    "Cannot compile spatial plan: zero PUBLISHED assertions available."
                )
            lead_asrt, lead_rev = pairs[0]
            span_ids = self._first_usable_span_ids(
                session, lead_rev.id, comms=comms, roles=roles, syn_ok=syn_ok
            )
            spatial_sha = _compute_binding_target_sha256(
                session,
                source_kind="spatial_assertion_query",
                target_artifact_id=ent.id,
                caller_communities=comms,
                caller_roles=roles,
                allow_synthetic=syn_ok,
            )
            chrono_sha = _compute_binding_target_sha256(
                session,
                source_kind="temporal_assertion_query",
                target_artifact_id=ent.id,
                caller_communities=comms,
                caller_roles=roles,
                allow_synthetic=syn_ok,
            )
            badge = _badge_for_evidentiary_status(lead_rev.evidentiary_status)
            layout_intent = "coordinated_spatial_chronicle"

            bindings.extend(
                [
                    DataBindingRef(
                        binding_id="spatial_historical_places",
                        source_kind="spatial_assertion_query",
                        target_artifact_id=ent.id,
                        expected_content_sha256=spatial_sha,
                        projected_fields=(
                            "assertion_ark",
                            "place_ark",
                            "place_name",
                            "spatial_precision",
                            "uncertainty_radius_meters",
                            "latitude",
                            "longitude",
                            "valid_edtf",
                            "evidentiary_status",
                        ),
                    ),
                    DataBindingRef(
                        binding_id="spatial_companion_timeline",
                        source_kind="temporal_assertion_query",
                        target_artifact_id=ent.id,
                        expected_content_sha256=chrono_sha,
                        projected_fields=(
                            "assertion_ark",
                            "subject_label",
                            "valid_edtf",
                            "valid_min_start",
                            "valid_max_end",
                            "evidentiary_status",
                        ),
                    ),
                ]
            )
            narrative_runs.extend(
                [
                    AnchoredTextRun(
                        segment_id="seg_spatial_summary",
                        min_disclosure_depth=DisclosureDepth.SUMMARY,
                        template_text=(
                            f"Historical geography for {ent.canonical_label} preserves explicit "
                            "spatial precision tiers across {{metric:supporting_spans}} witness span(s)."
                        ),
                        assertion_ids=(lead_asrt.id,),
                        evidence_span_ids=span_ids,
                        metric_tokens=(
                            MetricTokenPointer(
                                token_key="supporting_spans",
                                assertion_id=lead_asrt.id,
                                metric_name="supporting_evidence_span_count",
                            ),
                        ),
                        epistemic_status=badge,
                    ),
                    AnchoredTextRun(
                        segment_id="seg_spatial_context",
                        min_disclosure_depth=DisclosureDepth.CONTEXTUAL,
                        template_text=(
                            "Diachronic boundary jurisdictions are anchored at EDTF "
                            "{{metric:lead_edtf}} with {{metric:independent_chains}} independent "
                            "provenance chain(s), preventing false coordinate precision."
                        ),
                        assertion_ids=tuple(a.id for a, _ in pairs),
                        metric_tokens=(
                            MetricTokenPointer(
                                token_key="lead_edtf",
                                assertion_id=lead_asrt.id,
                                metric_name="valid_edtf",
                            ),
                            MetricTokenPointer(
                                token_key="independent_chains",
                                assertion_id=lead_asrt.id,
                                metric_name="independent_provenance_chain_count",
                            ),
                        ),
                        epistemic_status=badge,
                    ),
                ]
            )
            view_blocks.extend(
                [
                    GrammarVisualBlock(
                        block_id="blk_spatial_map",
                        min_disclosure_depth=DisclosureDepth.SUMMARY,
                        modality=QueryModality.SPATIAL,
                        title_semantic=f"Precision-Graded Historical Geography: {ent.canonical_label}",
                        data_binding_id="spatial_historical_places",
                        mark_intent="choropleth_boundary_layer",
                        encodings={
                            "geometry": ChannelEncoding(
                                field="place_ark",
                                semantic_type="spatial_geometry_id",
                            ),
                            "stance": ChannelEncoding(
                                field="evidentiary_status",
                                semantic_type="epistemic_stance",
                            ),
                        },
                        uncertainty_semantics=UncertaintySemantics.HISTORICAL_TEMPORAL_IMPRECISION,
                        emits_selection_ids=("sel_spatial_region",),
                    ),
                    GrammarVisualBlock(
                        block_id="blk_spatial_timeline",
                        min_disclosure_depth=DisclosureDepth.CONTEXTUAL,
                        modality=QueryModality.CHRONOLOGICAL,
                        title_semantic="Coordinated Temporal Sequence",
                        data_binding_id="spatial_companion_timeline",
                        mark_intent="temporal_event_spans",
                        encodings={
                            "x": ChannelEncoding(
                                field="valid_min_start",
                                semantic_type="temporal_fuzzy_bound",
                            ),
                            "x_end": ChannelEncoding(
                                field="valid_max_end",
                                semantic_type="temporal_fuzzy_bound",
                            ),
                            "y": ChannelEncoding(
                                field="subject_label",
                                semantic_type="nominal_category",
                            ),
                        },
                        uncertainty_semantics=UncertaintySemantics.HISTORICAL_TEMPORAL_IMPRECISION,
                    ),
                ]
            )
            interactions.append(
                CrossViewSelection(
                    selection_id="sel_spatial_region",
                    trigger_kind="spatial_region_select",
                    source_block_id="blk_spatial_map",
                    target_block_ids=("blk_spatial_timeline",),
                    bound_field="assertion_ark",
                )
            )
            self._append_entity_classification_and_r3_runs(
                session,
                ent=ent,
                pairs=pairs,
                lead_asrt=lead_asrt,
                span_ids=span_ids,
                badge=badge,
                comms=comms,
                roles=roles,
                syn_ok=syn_ok,
                narrative_runs=narrative_runs,
            )
            upstream_specs.append(("ENTITY", ent.id, ent.ark_id, spatial_sha, "FOCAL_ENTITY"))
            for asrt, rev in pairs:
                upstream_specs.append(
                    ("ASSERTION", asrt.id, asrt.ark_id, rev.canonical_sha256, "CITED_ASSERTION")
                )

            # Bind a matched spatial AnalyticalRun (e.g. Moran's I / LISA / NY 62-county spatial
            # clustering or EB shrinkage) when explicitly requested or strongly matched by query.
            explicit_spatial_run = (
                q.focal_analytical_run_id is not None or q.focal_dataset_id is not None
            )
            spatial_run = (
                self._select_analytical_run(
                    session,
                    q,
                    syn_ok=syn_ok,
                    require_positive_match=not explicit_spatial_run,
                    min_score=0.0 if explicit_spatial_run else 8.0,
                )
                if (explicit_spatial_run or q.focal_entity_id is None)
                else None
            )
            if spatial_run is not None:
                spatial_ds = session.get(StatisticalDataset, spatial_run.dataset_id)
                if spatial_ds is not None:
                    sp_is_manski = (
                        "MANSKI" in spatial_run.method_family.upper()
                        or "PARTIAL" in spatial_run.method_family.upper()
                        or "manski_bounds" in (spatial_run.uncertainty_json or {})
                    )
                    sp_run_badge = (
                        EpistemicBadge.PARTIALLY_IDENTIFIED_BOUNDS
                        if sp_is_manski
                        else EpistemicBadge.CORROBORATED
                    )
                    sp_rows_preview = _extract_analytical_run_rows(spatial_run)
                    sp_run_cols = (
                        tuple(sp_rows_preview[0].keys())
                        if sp_rows_preview
                        else ("metric", "estimate", "lower_bound", "upper_bound")
                    )
                    sp_first_est_key = next(
                        (
                            k
                            for k, v in sorted((spatial_run.estimates_json or {}).items())
                            if isinstance(v, (int, float, str)) and not isinstance(v, bool)
                        ),
                        "method_family",
                    )
                    bindings.append(
                        DataBindingRef(
                            binding_id="spatial_analytical_run",
                            source_kind="analytical_run_table",
                            target_artifact_id=spatial_run.id,
                            expected_content_sha256=spatial_run.canonical_sha256,
                            projected_fields=sp_run_cols,
                        )
                    )
                    narrative_runs.append(
                        AnchoredTextRun(
                            segment_id="seg_spatial_analytical_run",
                            min_disclosure_depth=DisclosureDepth.CONTEXTUAL,
                            template_text=(
                                f"Spatial analytical run ({spatial_run.method_family}) on "
                                f"{spatial_ds.title} reports {sp_first_est_key} = "
                                "{{metric:spatial_primary_est}} across "
                                "{{metric:spatial_panel_rows}} observation row(s)."
                            ),
                            metric_tokens=(
                                MetricTokenPointer(
                                    token_key="spatial_primary_est",
                                    analytical_run_id=spatial_run.id,
                                    metric_name=sp_first_est_key,
                                ),
                                MetricTokenPointer(
                                    token_key="spatial_panel_rows",
                                    dataset_id=spatial_ds.id,
                                    metric_name="row_count",
                                ),
                            ),
                            epistemic_status=sp_run_badge,
                        )
                    )
                    sp_x_field = sp_run_cols[0]
                    if sp_is_manski:
                        sp_lo = (
                            "lower_bound"
                            if "lower_bound" in sp_run_cols
                            else sp_run_cols[min(1, len(sp_run_cols) - 1)]
                        )
                        sp_hi = (
                            "upper_bound"
                            if "upper_bound" in sp_run_cols
                            else sp_run_cols[-1]
                        )
                        view_blocks.append(
                            GrammarVisualBlock(
                                block_id="blk_spatial_analytical_run",
                                min_disclosure_depth=DisclosureDepth.CONTEXTUAL,
                                modality=QueryModality.SPATIAL,
                                title_semantic=(
                                    f"Spatial Partial-Identification Bounds: "
                                    f"{spatial_run.research_question}"
                                ),
                                data_binding_id="spatial_analytical_run",
                                mark_intent="manski_bounds_bracket",
                                encodings={
                                    "x": ChannelEncoding(
                                        field=sp_x_field,
                                        semantic_type="nominal_category",
                                    ),
                                    "y_lower": ChannelEncoding(
                                        field=sp_lo,
                                        semantic_type="quantitative_measure",
                                        denominator_note=spatial_ds.denominator_methodology,
                                    ),
                                    "y_upper": ChannelEncoding(
                                        field=sp_hi,
                                        semantic_type="quantitative_measure",
                                        denominator_note=spatial_ds.denominator_methodology,
                                    ),
                                },
                                uncertainty_semantics=UncertaintySemantics.PARTIAL_IDENTIFICATION_MANSKI_BOUNDS,
                                forbid_central_point_line=True,
                            )
                        )
                    else:
                        sp_y_field = (
                            "estimate"
                            if "estimate" in sp_run_cols
                            else sp_run_cols[min(1, len(sp_run_cols) - 1)]
                        )
                        view_blocks.append(
                            GrammarVisualBlock(
                                block_id="blk_spatial_analytical_run",
                                min_disclosure_depth=DisclosureDepth.CONTEXTUAL,
                                modality=QueryModality.SPATIAL,
                                title_semantic=(
                                    f"Spatial Analytical Estimates: "
                                    f"{spatial_run.research_question}"
                                ),
                                data_binding_id="spatial_analytical_run",
                                mark_intent="distribution_interval_strip",
                                encodings={
                                    "x": ChannelEncoding(
                                        field=sp_x_field,
                                        semantic_type="nominal_category",
                                    ),
                                    "y": ChannelEncoding(
                                        field=sp_y_field,
                                        semantic_type="quantitative_measure",
                                        denominator_note=spatial_ds.denominator_methodology,
                                    ),
                                },
                                uncertainty_semantics=UncertaintySemantics.SAMPLING_CONFIDENCE_INTERVAL,
                            )
                        )
                    upstream_specs.append(
                        (
                            "DATASET",
                            spatial_ds.id,
                            spatial_ds.ark_id,
                            spatial_ds.parquet_sha256,
                            "INPUT_DATASET",
                        )
                    )
                    upstream_specs.append(
                        (
                            "ANALYTICAL_RUN",
                            spatial_run.id,
                            spatial_run.ark_id,
                            spatial_run.canonical_sha256,
                            "ESTIMATION_RUN",
                        )
                    )

        elif modality == QueryModality.RELATIONAL:
            ent = self._select_anchor_entity(
                session, q, comms=comms, roles=roles, syn_ok=syn_ok
            )
            pairs = _published_assertions_for_entity_or_corpus(
                session,
                entity_id=ent.id,
                caller_communities=comms,
                caller_roles=roles,
                allow_synthetic=syn_ok,
            )
            if not pairs:
                raise PlanVerificationError(
                    "Cannot compile relational plan: zero PUBLISHED assertions available."
                )
            lead_asrt, lead_rev = pairs[0]
            span_ids = self._first_usable_span_ids(
                session, lead_rev.id, comms=comms, roles=roles, syn_ok=syn_ok
            )
            rel_sha = _compute_binding_target_sha256(
                session,
                source_kind="entity_lineage_subgraph",
                target_artifact_id=ent.id,
                caller_communities=comms,
                caller_roles=roles,
                allow_synthetic=syn_ok,
            )
            badge = _badge_for_evidentiary_status(lead_rev.evidentiary_status)
            layout_intent = "relational_constellation_dossier"

            bindings.append(
                DataBindingRef(
                    binding_id="verified_entity_subgraph",
                    source_kind="entity_lineage_subgraph",
                    target_artifact_id=ent.id,
                    expected_content_sha256=rel_sha,
                    projected_fields=(
                        "edge_ark",
                        "from_entity_label",
                        "to_entity_label",
                        "relation_type",
                        "relationship_semantics",
                        "hop_depth",
                        "supporting_span_count",
                        "independent_chain_count",
                        "valid_edtf",
                    ),
                )
            )
            narrative_runs.extend(
                [
                    AnchoredTextRun(
                        segment_id="seg_rel_summary",
                        min_disclosure_depth=DisclosureDepth.SUMMARY,
                        template_text=(
                            "Verified institutional and actor subgraph centered on "
                            f"{ent.canonical_label}, "
                            "grounded in {{metric:supporting_spans}} "
                            "witness span(s) and zero embedding-similarity edges."
                        ),
                        assertion_ids=(lead_asrt.id,),
                        evidence_span_ids=span_ids,
                        metric_tokens=(
                            MetricTokenPointer(
                                token_key="supporting_spans",
                                assertion_id=lead_asrt.id,
                                metric_name="supporting_evidence_span_count",
                            ),
                        ),
                        epistemic_status=badge,
                    ),
                    AnchoredTextRun(
                        segment_id="seg_rel_scholarly",
                        min_disclosure_depth=DisclosureDepth.SCHOLARLY,
                        template_text=(
                            "Multi-hop traversal enforces structural contrast tables and "
                            "{{metric:independent_chains}} independent provenance chain(s) on "
                            "focal assertions."
                        ),
                        assertion_ids=tuple(a.id for a, _ in pairs),
                        metric_tokens=(
                            MetricTokenPointer(
                                token_key="independent_chains",
                                assertion_id=lead_asrt.id,
                                metric_name="independent_provenance_chain_count",
                            ),
                        ),
                        epistemic_status=badge,
                    ),
                ]
            )
            self._append_entity_classification_and_r3_runs(
                session,
                ent=ent,
                pairs=pairs,
                lead_asrt=lead_asrt,
                span_ids=span_ids,
                badge=badge,
                comms=comms,
                roles=roles,
                syn_ok=syn_ok,
                narrative_runs=narrative_runs,
            )
            view_blocks.append(
                RelationalSubgraphBlock(
                    block_id="blk_relational_subgraph",
                    min_disclosure_depth=DisclosureDepth.SUMMARY,
                    title_semantic=f"Evidence-Chained Relational Subgraph: {ent.canonical_label}",
                    data_binding_id="verified_entity_subgraph",
                    max_verified_hops=3,
                    allowed_connection_classes=(
                        "INSTITUTIONAL_OR_LEGAL_LINEAGE",
                        "ACTOR_OR_CAPITAL_CONTINUITY",
                        "SPATIAL_BOUNDARY_PERSISTENCE",
                    ),
                    require_edge_evidence_counts=True,
                    require_contrast_and_negative_controls=True,
                )
            )
            upstream_specs.append(("ENTITY", ent.id, ent.ark_id, rel_sha, "FOCAL_ENTITY"))
            for asrt, rev in pairs:
                upstream_specs.append(
                    ("ASSERTION", asrt.id, asrt.ark_id, rev.canonical_sha256, "CITED_ASSERTION")
                )
            self._append_cross_modal_case_context(
                session,
                modality=QueryModality.RELATIONAL,
                ent=ent,
                pairs=pairs,
                lead_asrt=lead_asrt,
                span_ids=span_ids,
                badge=badge,
                comms=comms,
                roles=roles,
                syn_ok=syn_ok,
                bindings=bindings,
                narrative_runs=narrative_runs,
                view_blocks=view_blocks,
                upstream_specs=upstream_specs,
            )

        elif modality == QueryModality.EVIDENTIARY_DISPUTE:
            competing_pairs: list[tuple[Assertion, AssertionRevision]] = []
            if len(q.competing_assertion_ids) >= 2:
                for cid in q.competing_assertion_ids:
                    ca = session.get(Assertion, cid)
                    if ca is None:
                        raise PlanVerificationError(f"Competing Assertion {cid} not found.")
                    ok, err = _is_assertion_usable(
                        session, ca, caller_communities=comms, caller_roles=roles, allow_synthetic=syn_ok
                    )
                    if not ok or ca.current_revision_id is None:
                        raise PlanVerificationError(err or f"Assertion {cid} unusable.")
                    crev = session.get(AssertionRevision, ca.current_revision_id)
                    if crev is None:
                        raise PlanVerificationError(f"Assertion {cid} missing revision.")
                    competing_pairs.append((ca, crev))
            else:
                pairs = _published_assertions_for_entity_or_corpus(
                    session,
                    entity_id=q.focal_entity_id,
                    caller_communities=comms,
                    caller_roles=roles,
                    allow_synthetic=syn_ok,
                )
                competing_pairs = pairs[: max(2, min(len(pairs), 4))]

            if len(competing_pairs) < 2:
                raise PlanVerificationError(
                    "Evidentiary dispute modality requires at least 2 distinct PUBLISHED assertions."
                )

            asrt_a, rev_a = competing_pairs[0]
            asrt_b, rev_b = competing_pairs[1]
            spans_a = self._first_usable_span_ids(
                session, rev_a.id, comms=comms, roles=roles, syn_ok=syn_ok
            )
            spans_b = self._first_usable_span_ids(
                session, rev_b.id, comms=comms, roles=roles, syn_ok=syn_ok
            )
            matrix_sha = _compute_binding_target_sha256(
                session,
                source_kind="contestation_evidence_matrix",
                target_artifact_id=asrt_a.id,
                caller_communities=comms,
                caller_roles=roles,
                allow_synthetic=syn_ok,
            )
            badge = EpistemicBadge.CONTESTED
            layout_intent = "evidentiary_dispute_triptych"

            bindings.append(
                DataBindingRef(
                    binding_id="contestation_matrix",
                    source_kind="contestation_evidence_matrix",
                    target_artifact_id=asrt_a.id,
                    expected_content_sha256=matrix_sha,
                    projected_fields=(
                        "assertion_ark",
                        "comprehension_mode",
                        "polarity",
                        "evidentiary_status",
                        "summary_statement",
                        "corroborating_span_count",
                        "independent_chain_count",
                        "contradicting_span_count",
                        "temporal_recording_lag_days",
                        "institutional_custody_bias",
                    ),
                )
            )
            narrative_runs.extend(
                [
                    AnchoredTextRun(
                        segment_id="seg_dispute_summary",
                        min_disclosure_depth=DisclosureDepth.SUMMARY,
                        template_text=(
                            "Contested archival synthesis comparing competing accounts: Claim A "
                            "draws on {{metric:claim_a_chains}} independent provenance chain(s) "
                            "versus {{metric:claim_b_chains}} independent chain(s) for Claim B."
                        ),
                        assertion_ids=tuple(a.id for a, _ in competing_pairs),
                        evidence_span_ids=spans_a + spans_b,
                        metric_tokens=(
                            MetricTokenPointer(
                                token_key="claim_a_chains",
                                assertion_id=asrt_a.id,
                                metric_name="independent_provenance_chain_count",
                            ),
                            MetricTokenPointer(
                                token_key="claim_b_chains",
                                assertion_id=asrt_b.id,
                                metric_name="independent_provenance_chain_count",
                            ),
                        ),
                        epistemic_status=badge,
                    ),
                    AnchoredTextRun(
                        segment_id="seg_dispute_scholarly",
                        min_disclosure_depth=DisclosureDepth.SCHOLARLY,
                        template_text=(
                            "Source comprehension audit separates I13 primary-source intended "
                            "meaning from I2 evaluated synthesis across {{metric:claim_a_spans}} "
                            "and {{metric:claim_b_spans}} supporting witness spans."
                        ),
                        assertion_ids=(asrt_a.id, asrt_b.id),
                        metric_tokens=(
                            MetricTokenPointer(
                                token_key="claim_a_spans",
                                assertion_id=asrt_a.id,
                                metric_name="supporting_evidence_span_count",
                            ),
                            MetricTokenPointer(
                                token_key="claim_b_spans",
                                assertion_id=asrt_b.id,
                                metric_name="supporting_evidence_span_count",
                            ),
                        ),
                        epistemic_status=badge,
                    ),
                ]
            )
            view_blocks.append(
                EvidentiaryDisputeBlock(
                    block_id="blk_evidentiary_dispute",
                    min_disclosure_depth=DisclosureDepth.SUMMARY,
                    focal_question=q.query_text,
                    data_binding_id="contestation_matrix",
                    competing_assertion_ids=tuple(a.id for a, _ in competing_pairs),
                    comparison_axes=(
                        "primary_witness_proximity",
                        "institutional_custody_bias",
                        "corroborating_span_count",
                        "contradicting_span_count",
                        "temporal_recording_lag",
                    ),
                )
            )
            for ca, crev in competing_pairs:
                upstream_specs.append(
                    ("ASSERTION", ca.id, ca.ark_id, crev.canonical_sha256, "COMPETING_ASSERTION")
                )

        elif modality == QueryModality.STATISTICAL_CAUSAL:
            run = self._select_analytical_run(session, q, syn_ok=syn_ok)

            if run is None:
                raise PlanVerificationError(
                    "Cannot compile statistical_causal plan: no valid AnalyticalRun found."
                )
            ds = session.get(StatisticalDataset, run.dataset_id)
            if ds is None:
                raise PlanVerificationError(
                    f"AnalyticalRun {run.ark_id} references missing StatisticalDataset {run.dataset_id}."
                )

            is_manski_run = (
                "MANSKI" in run.method_family.upper()
                or "PARTIAL" in run.method_family.upper()
                or "manski_bounds" in (run.uncertainty_json or {})
                or str((run.uncertainty_json or {}).get("uncertainty_semantics", "")).upper()
                == "PARTIAL_IDENTIFICATION_MANSKI_BOUNDS"
            )
            badge = (
                EpistemicBadge.PARTIALLY_IDENTIFIED_BOUNDS
                if is_manski_run
                else EpistemicBadge.CORROBORATED
            )
            layout_intent = "econometric_identification_workbench"

            run_rows_preview = _extract_analytical_run_rows(run)
            run_cols = (
                tuple(run_rows_preview[0].keys())
                if run_rows_preview
                else ("metric", "estimate", "lower_bound", "upper_bound")
            )
            first_est_key = next(
                (
                    k
                    for k, v in sorted((run.estimates_json or {}).items())
                    if isinstance(v, (int, float, str))
                    and not isinstance(v, bool)
                    and (not isinstance(v, float) or math.isfinite(v))
                ),
                "method_family",
            )

            bindings.append(
                DataBindingRef(
                    binding_id="analytical_run_estimates",
                    source_kind="analytical_run_table",
                    target_artifact_id=run.id,
                    expected_content_sha256=run.canonical_sha256,
                    projected_fields=run_cols,
                )
            )

            ds_cols = tuple(list((ds.schema_json or {}).keys())[:6])
            if ds_cols and cas is not None:
                bindings.append(
                    DataBindingRef(
                        binding_id="underlying_dataset_panel",
                        source_kind="statistical_dataset_version",
                        target_artifact_id=ds.id,
                        expected_content_sha256=ds.parquet_sha256,
                        projected_fields=ds_cols,
                    )
                )

            narrative_runs.extend(
                [
                    AnchoredTextRun(
                        segment_id="seg_stat_summary",
                        min_disclosure_depth=DisclosureDepth.SUMMARY,
                        template_text=(
                            f"Analytical run ({run.method_family}) on {ds.title} reports "
                            f"{first_est_key} = {{{{metric:primary_est}}}} across "
                            "{{metric:panel_rows}} observation row(s)."
                        ),
                        metric_tokens=(
                            MetricTokenPointer(
                                token_key="primary_est",
                                analytical_run_id=run.id,
                                metric_name=first_est_key,
                            ),
                            MetricTokenPointer(
                                token_key="panel_rows",
                                dataset_id=ds.id,
                                metric_name="row_count",
                            ),
                        ),
                        epistemic_status=badge,
                    ),
                    AnchoredTextRun(
                        segment_id="seg_stat_scholarly",
                        min_disclosure_depth=DisclosureDepth.SCHOLARLY,
                        template_text=(
                            "Identification scoped to epistemic rung {{metric:rung_label}} "
                            "under missingness regime {{metric:missingness_regime}} "
                            f"(denominator: {ds.denominator_methodology})."
                        ),
                        metric_tokens=(
                            MetricTokenPointer(
                                token_key="rung_label",
                                analytical_run_id=run.id,
                                metric_name="epistemic_rung",
                            ),
                            MetricTokenPointer(
                                token_key="missingness_regime",
                                dataset_id=ds.id,
                                metric_name="missingness_regime",
                            ),
                        ),
                        epistemic_status=badge,
                    ),
                ]
            )

            x_field = run_cols[0]
            if is_manski_run:
                lo_f = "lower_bound" if "lower_bound" in run_cols else run_cols[min(1, len(run_cols) - 1)]
                hi_f = "upper_bound" if "upper_bound" in run_cols else run_cols[-1]
                view_blocks.append(
                    GrammarVisualBlock(
                        block_id="blk_stat_primary",
                        min_disclosure_depth=DisclosureDepth.SUMMARY,
                        modality=QueryModality.STATISTICAL_CAUSAL,
                        title_semantic=f"Partial-Identification Bounds: {run.research_question}",
                        data_binding_id="analytical_run_estimates",
                        mark_intent="manski_bounds_bracket",
                        encodings={
                            "x": ChannelEncoding(
                                field=x_field,
                                semantic_type="nominal_category",
                            ),
                            "y_lower": ChannelEncoding(
                                field=lo_f,
                                semantic_type="quantitative_measure",
                                denominator_note=ds.denominator_methodology,
                            ),
                            "y_upper": ChannelEncoding(
                                field=hi_f,
                                semantic_type="quantitative_measure",
                                denominator_note=ds.denominator_methodology,
                            ),
                        },
                        uncertainty_semantics=UncertaintySemantics.PARTIAL_IDENTIFICATION_MANSKI_BOUNDS,
                        forbid_central_point_line=True,
                    )
                )
            else:
                y_field = "estimate" if "estimate" in run_cols else run_cols[min(1, len(run_cols) - 1)]
                view_blocks.append(
                    GrammarVisualBlock(
                        block_id="blk_stat_primary",
                        min_disclosure_depth=DisclosureDepth.SUMMARY,
                        modality=QueryModality.STATISTICAL_CAUSAL,
                        title_semantic=f"Specification-Conditional Estimates: {run.research_question}",
                        data_binding_id="analytical_run_estimates",
                        mark_intent="did_event_study_coefficients",
                        encodings={
                            "x": ChannelEncoding(
                                field=x_field,
                                semantic_type="nominal_category",
                            ),
                            "y": ChannelEncoding(
                                field=y_field,
                                semantic_type="quantitative_measure",
                                denominator_note=ds.denominator_methodology,
                            ),
                        },
                        uncertainty_semantics=UncertaintySemantics.SAMPLING_CONFIDENCE_INTERVAL,
                    )
                )

            if any(b.binding_id == "underlying_dataset_panel" for b in bindings):
                view_blocks.append(
                    GrammarVisualBlock(
                        block_id="blk_dataset_series",
                        min_disclosure_depth=DisclosureDepth.SCHOLARLY,
                        modality=QueryModality.STATISTICAL_CAUSAL,
                        title_semantic=f"Underlying Dataset Panel: {ds.title} (v{ds.version})",
                        data_binding_id="underlying_dataset_panel",
                        mark_intent="regime_annotated_series",
                        encodings={
                            "x": ChannelEncoding(
                                field=ds_cols[0],
                                semantic_type="temporal_instant",
                            ),
                            "y": ChannelEncoding(
                                field=ds_cols[min(1, len(ds_cols) - 1)],
                                semantic_type="quantitative_measure",
                                denominator_note=ds.denominator_methodology,
                            ),
                        },
                        uncertainty_semantics=UncertaintySemantics.NONE,
                    )
                )

            upstream_specs.append(
                ("DATASET", ds.id, ds.ark_id, ds.parquet_sha256, "INPUT_DATASET")
            )
            upstream_specs.append(
                ("ANALYTICAL_RUN", run.id, run.ark_id, run.canonical_sha256, "ESTIMATION_RUN")
            )
            self._append_named_entity_r3_context_if_matched(
                session,
                q,
                comms=comms,
                roles=roles,
                syn_ok=syn_ok,
                narrative_runs=narrative_runs,
                upstream_specs=upstream_specs,
            )

        elif modality == QueryModality.FORECAST_OR_ABSTENTION:
            fc = self._select_forecast_registration(session, q, syn_ok=syn_ok)

            if fc is None:
                raise PlanVerificationError(
                    "Cannot compile forecast_or_abstention plan: no ForecastRegistration found."
                )
            ds = session.get(StatisticalDataset, fc.dataset_id)
            if ds is None:
                raise PlanVerificationError(
                    f"ForecastRegistration {fc.ark_id} references missing dataset {fc.dataset_id}."
                )

            if not fc.eligibility_gate_passed:
                badge = EpistemicBadge.METHODOLOGICAL_ABSTENTION
                layout_intent = "abstention_and_partial_bounds_brief"
                gate_code = _normalize_failed_gate(fc.failed_gate_code)
                manski_rows = list(fc.manski_bounds_fallback_json or [])
                fallback_block_id: str | None = None

                if manski_rows and isinstance(manski_rows[0], dict):
                    fallback_block_id = "blk_manski_historical_bounds"
                    m_cols = tuple(manski_rows[0].keys())
                    x_col = m_cols[0]
                    lo_col = next(
                        (c for c in m_cols if "lower" in c.lower()),
                        m_cols[min(1, len(m_cols) - 1)],
                    )
                    hi_col = next(
                        (c for c in m_cols if "upper" in c.lower()),
                        m_cols[-1],
                    )
                    gamma_col = next(
                        (c for c in m_cols if "gamma" in c.lower()), None
                    )
                    flt_tuple = (
                        (
                            FilterPredicate(
                                field_name=gamma_col,
                                op="eq",
                                bound_param_key="sel_gamma",
                            ),
                        )
                        if gamma_col
                        else ()
                    )
                    bindings.append(
                        DataBindingRef(
                            binding_id="manski_bounds_fallback",
                            source_kind="forecast_registration_bounds",
                            target_artifact_id=fc.id,
                            expected_content_sha256=fc.preregistration_sha256,
                            projected_fields=m_cols,
                            filters=flt_tuple,
                        )
                    )

                narrative_runs.extend(
                    [
                        AnchoredTextRun(
                            segment_id="seg_abstention_lead",
                            min_disclosure_depth=DisclosureDepth.SUMMARY,
                            template_text=(
                                "Sonderance abstains from point/fan forecasting of "
                                f"{fc.target_quantity} ({fc.geographic_scope}) across "
                                "{{metric:horizon_periods}} horizon period(s) due to "
                                "{{metric:failed_gate}}."
                            ),
                            metric_tokens=(
                                MetricTokenPointer(
                                    token_key="horizon_periods",
                                    forecast_registration_id=fc.id,
                                    metric_name="horizon_periods",
                                ),
                                MetricTokenPointer(
                                    token_key="failed_gate",
                                    forecast_registration_id=fc.id,
                                    metric_name="failed_gate_code",
                                ),
                            ),
                            epistemic_status=EpistemicBadge.METHODOLOGICAL_ABSTENTION,
                        ),
                        AnchoredTextRun(
                            segment_id="seg_abstention_scholarly",
                            min_disclosure_depth=DisclosureDepth.SCHOLARLY,
                            template_text=(
                                "Fallback nonparametric Manski identification grid provides "
                                "{{metric:manski_rows}} structural bound interval(s) over "
                                "training window {{metric:training_window}}."
                            ),
                            metric_tokens=(
                                MetricTokenPointer(
                                    token_key="manski_rows",
                                    forecast_registration_id=fc.id,
                                    metric_name="manski_bound_row_count",
                                ),
                                MetricTokenPointer(
                                    token_key="training_window",
                                    forecast_registration_id=fc.id,
                                    metric_name="training_period",
                                ),
                            ),
                            epistemic_status=EpistemicBadge.PARTIALLY_IDENTIFIED_BOUNDS,
                        ),
                    ]
                )

                obstruction_run = AnchoredTextRun(
                    segment_id="seg_gate_obstruction",
                    min_disclosure_depth=DisclosureDepth.CONTEXTUAL,
                    template_text=(
                        fc.abstention_rationale
                        or "Observed administrative counts confound latent incidence with "
                        "unidentified institutional reporting probability across {{metric:horizon_periods}} periods."
                    ),
                    metric_tokens=(
                        MetricTokenPointer(
                            token_key="horizon_periods",
                            forecast_registration_id=fc.id,
                            metric_name="horizon_periods",
                        ),
                    ),
                    epistemic_status=EpistemicBadge.METHODOLOGICAL_ABSTENTION,
                )

                unlock_reqs = tuple(
                    fc.invalidation_conditions_json
                    or [
                        "Independent capture-recapture (MSE) or representative victimization survey audit",
                        "Consistent reporting regime without unmodeled statutory reclassification",
                    ]
                )
                view_blocks.append(
                    AbstentionDiagnosticBlock(
                        block_id="blk_abstention_diagnostic",
                        min_disclosure_depth=DisclosureDepth.SUMMARY,
                        failed_gate=gate_code,
                        requested_target_description=f"{fc.target_quantity} ({fc.geographic_scope})",
                        formal_obstruction_summary=obstruction_run,
                        fallback_bounds_block_id=fallback_block_id,
                        unlock_requirements=unlock_reqs,
                    )
                )

                if fallback_block_id is not None and manski_rows:
                    m_cols = tuple(manski_rows[0].keys())
                    x_col = m_cols[0]
                    lo_col = next(
                        (c for c in m_cols if "lower" in c.lower()),
                        m_cols[min(1, len(m_cols) - 1)],
                    )
                    hi_col = next(
                        (c for c in m_cols if "upper" in c.lower()),
                        m_cols[-1],
                    )
                    gamma_col = next(
                        (c for c in m_cols if "gamma" in c.lower()), None
                    )
                    view_blocks.append(
                        GrammarVisualBlock(
                            block_id=fallback_block_id,
                            min_disclosure_depth=DisclosureDepth.CONTEXTUAL,
                            modality=QueryModality.FORECAST_OR_ABSTENTION,
                            title_semantic=(
                                "Manski Nonparametric Partial-Identification Bounds: "
                                f"{fc.target_quantity}"
                            ),
                            data_binding_id="manski_bounds_fallback",
                            mark_intent="manski_bounds_bracket",
                            encodings={
                                "x": ChannelEncoding(
                                    field=x_col,
                                    semantic_type="temporal_instant",
                                ),
                                "y_lower": ChannelEncoding(
                                    field=lo_col,
                                    semantic_type="quantitative_rate_per_capita",
                                    denominator_note=ds.denominator_methodology,
                                ),
                                "y_upper": ChannelEncoding(
                                    field=hi_col,
                                    semantic_type="quantitative_rate_per_capita",
                                    denominator_note=ds.denominator_methodology,
                                ),
                            },
                            uncertainty_semantics=UncertaintySemantics.PARTIAL_IDENTIFICATION_MANSKI_BOUNDS,
                            forbid_central_point_line=True,
                            sensitivity_parameter_field=gamma_col,
                            emits_selection_ids=("sel_gamma",) if gamma_col else (),
                        )
                    )
                    if gamma_col:
                        interactions.append(
                            CrossViewSelection(
                                selection_id="sel_gamma",
                                trigger_kind="sensitivity_slider",
                                source_block_id=fallback_block_id,
                                target_block_ids=(fallback_block_id,),
                                bound_field=gamma_col,
                            )
                        )
            else:
                badge = EpistemicBadge.CORROBORATED
                layout_intent = "single_focus_with_caveats"
                iv_rows = list(fc.forecast_intervals_json or [])
                if not iv_rows or not isinstance(iv_rows[0], dict):
                    raise PlanVerificationError(
                        f"Eligible ForecastRegistration {fc.ark_id} has empty forecast_intervals_json."
                    )
                iv_cols = tuple(iv_rows[0].keys())
                bindings.append(
                    DataBindingRef(
                        binding_id="calibrated_forecast_intervals",
                        source_kind="forecast_registration_bounds",
                        target_artifact_id=fc.id,
                        expected_content_sha256=fc.preregistration_sha256,
                        projected_fields=iv_cols,
                    )
                )
                narrative_runs.append(
                    AnchoredTextRun(
                        segment_id="seg_forecast_summary",
                        min_disclosure_depth=DisclosureDepth.SUMMARY,
                        template_text=(
                            f"Pre-registered calibrated forecast for {fc.target_quantity} "
                            f"({fc.geographic_scope}) "
                            "over {{metric:horizon_periods}} period(s) "
                            "trained on {{metric:training_window}}."
                        ),
                        metric_tokens=(
                            MetricTokenPointer(
                                token_key="horizon_periods",
                                forecast_registration_id=fc.id,
                                metric_name="horizon_periods",
                            ),
                            MetricTokenPointer(
                                token_key="training_window",
                                forecast_registration_id=fc.id,
                                metric_name="training_period",
                            ),
                        ),
                        epistemic_status=badge,
                    )
                )
                view_blocks.append(
                    GrammarVisualBlock(
                        block_id="blk_calibrated_forecast",
                        min_disclosure_depth=DisclosureDepth.SUMMARY,
                        modality=QueryModality.FORECAST_OR_ABSTENTION,
                        title_semantic=f"Calibrated Predictive Distribution: {fc.target_quantity}",
                        data_binding_id="calibrated_forecast_intervals",
                        mark_intent="quantile_dotplot",
                        encodings={
                            "x": ChannelEncoding(
                                field=iv_cols[0],
                                semantic_type="temporal_instant",
                            ),
                            "y": ChannelEncoding(
                                field=iv_cols[min(1, len(iv_cols) - 1)],
                                semantic_type="quantitative_measure",
                                denominator_note=ds.denominator_methodology,
                            ),
                        },
                        uncertainty_semantics=UncertaintySemantics.BAYESIAN_CREDIBLE_DISTRIBUTION,
                    )
                )

            upstream_specs.append(
                ("DATASET", ds.id, ds.ark_id, ds.parquet_sha256, "INPUT_DATASET")
            )
            upstream_specs.append(
                ("FORECAST", fc.id, fc.ark_id, fc.preregistration_sha256, "FORECAST_LEDGER")
            )
            self._append_named_entity_r3_context_if_matched(
                session,
                q,
                comms=comms,
                roles=roles,
                syn_ok=syn_ok,
                narrative_runs=narrative_runs,
                upstream_specs=upstream_specs,
            )

        # Ensure upstream lineage nodes exist without clobbering STALE_DEPENDENCY
        upstream_nodes: list[tuple[LineageNode, str]] = []
        seen_up: set[tuple[str, UUID]] = set()
        for kind, obj_id, ark_id, sha, role in upstream_specs:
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
            edition_tag=self._settings.edition_tag,
            generated_at=now,
            planner_mode=self.planner_mode,
            primary_modality=modality,
            active_disclosure_depth=q.disclosure_depth,
            epistemic_headline_badge=badge,
            layout_intent=layout_intent,
            lineage_manifest=LineageFreshnessManifest(
                merkle_lineage_sha256=merkle_lineage_sha,
                overall_freshness=initial_freshness,
                stale_upstream_triggers=stale_arks,
            ),
            data_bindings=tuple(bindings),
            narrative_runs=tuple(narrative_runs),
            view_blocks=tuple(view_blocks),
            interactions=tuple(interactions),
            query_text=q.query_text,
            synthesis_ark_id=plan_ark,
        )

        # Zero-trust verification before persisting SynthesisArtifact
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

