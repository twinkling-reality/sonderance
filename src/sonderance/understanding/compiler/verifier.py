"""Zero-trust Ring-0 verifier for UnderstandingPlan v1 artifacts."""

from __future__ import annotations

from sqlalchemy.orm import Session

from sonderance.config import Settings, get_settings
from sonderance.kernel.cas import ContentAddressedStore, ContentIntegrityError
from sonderance.kernel.ids import canonical_sha256, is_synthetic_uuid
from sonderance.kernel.models import (
    Assertion,
    EvidenceSpan,
    ForecastRegistration,
    SourceArtifact,
    SpatialCrosswalk,
    StatisticalDataset,
    SynthesisArtifact,
)
from sonderance.understanding.compiler.guards import (
    _check_synthetic_guard,
    _is_assertion_usable,
    _is_source_usable,
)
from sonderance.understanding.compiler.hashing import _compute_binding_target_sha256
from sonderance.understanding.compiler.metrics import _resolve_metric_pointer
from sonderance.understanding.compiler.types import PlanVerificationError
from sonderance.understanding.contracts import (
    AbstentionDiagnosticBlock,
    AnchoredTextRun,
    DataBindingRef,
    EvidentiaryDisputeBlock,
    FreshnessStatus,
    GrammarVisualBlock,
    UnderstandingPlan,
)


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
                        cas=cas,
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

