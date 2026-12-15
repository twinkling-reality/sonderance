"""Contract-Gated Ring 2 LLM Understanding Planners (`UnderstandingPlannerProtocol`).

Enforces Constitutional Zero-Trust Ring 0 Isolation (`FOUNDATION.md` Principles P02, P06, P08, P16):
1. Default Zero-LLM Operation: `SONDERANCE_LLM_PROVIDER=none` returns
   `DeterministicUnderstandingCompiler` with zero network calls and zero API credentials.
2. CaMeL Query Inspection: User `query_text` is scanned via `inspect_and_sanitize_archival_text`
   before any outbound HTTP request is constructed; prompt-injected queries are quarantined.
3. Zero-PII, Zero-Raw-Series Catalog Grounding: `build_grounded_catalog_context` exposes only
   stewardship-permitted (`evaluate_two_lattice_stewardship`), non-tombstoned, synthetic-filtered
   Ring 0 identifiers, ARK URIs, supported metric keys, and precomputed `DataBindingRef` SHA-256
   commitments—never raw numeric series or private living-person PII.
4. Double Verification Gate: Every LLM candidate output must pass both Pydantic v2
   `UnderstandingPlan.model_validate` (`extra="forbid"`, Manski `forbid_central_point_line=True`)
   AND `verify_understanding_plan` (`KernelPlanVerifier`) BEFORE any `SynthesisArtifact`,
   `LineageNode`, or `LineageEdge` is persisted or returned.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal
from uuid import UUID

import httpx
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from sonderance.config import Settings, get_settings
from sonderance.ingestion.security import (
    inspect_and_sanitize_archival_text,
    redact_living_person_pii,
)
from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.epistemic import EvidenceStance, PublicationState, RiskTier
from sonderance.kernel.ids import ArkObjectKind, canonical_sha256, mint_ark, new_uuid7
from sonderance.kernel.lineage import add_lineage_dependency, register_lineage_node
from sonderance.kernel.models import (
    AnalyticalRun,
    Assertion,
    AssertionEvidenceLink,
    AssertionRevision,
    Entity,
    EvidenceSpan,
    ForecastRegistration,
    LineageNode,
    SourceArtifact,
    StatisticalDataset,
    SynthesisArtifact,
)
from sonderance.kernel.stewardship import evaluate_two_lattice_stewardship
from sonderance.understanding.compiler import (
    DeterministicUnderstandingCompiler,
    PlanVerificationError,
    UnderstandingPlannerProtocol,
    UnderstandingQuery,
    _check_synthetic_guard,
    _compute_binding_target_sha256,
    _ensure_existing_or_new_lineage_node,
    _ensure_query,
    _extract_analytical_run_rows,
    _is_assertion_usable,
    _is_entity_usable,
    _is_source_usable,
    verify_understanding_plan,
)
from sonderance.understanding.contracts import (
    AbstentionDiagnosticBlock,
    DataBindingSourceKind,
    EvidentiaryDisputeBlock,
    FreshnessStatus,
    LineageFreshnessManifest,
    QueryModality,
    UnderstandingPlan,
)

if TYPE_CHECKING:
    from sonderance.api.observability import MetricsRegistry

PlannerFailureStage = Literal[
    "camel_query_quarantine",
    "prohibited_estimand",
    "missing_credentials",
    "http_transport",
    "schema_validation",
    "kernel_plan_verifier",
]

SupportedHttpPlannerProvider = Literal["openai_compatible", "anthropic"]

_PROHIBITED_ESTIMAND_PLAN_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "PATROL_OR_ENFORCEMENT_ALLOCATION",
        re.compile(
            r"\b(predictive\s+polic(?:ing|e)|patrol\s+allocation|enforcement\s+allocation|deploy\s+police\s+patrols?)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "INDIVIDUAL_RISK_SCORING",
        re.compile(
            r"\b(individual\s+risk\s+scor(?:e|ing)|person[- ]level\s+threat\s+score|suspect\s+risk\s+ranking|recidivism\s+score)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "DEMOGRAPHIC_CAUSAL_ESSENTIALISM",
        re.compile(
            r"\b(inherent\s+racial\s+propensity|innate\s+group\s+criminality|genetic\s+violence\s+effect)\b",
            re.IGNORECASE,
        ),
    ),
)


def _detect_prohibited_estimand_in_plan(plan: UnderstandingPlan) -> str | None:
    """Reject LLM-proposed plans smuggling prohibited estimands into prose, titles, or layout."""
    haystack_parts = [
        *(run.template_text for run in plan.narrative_runs),
        *(
            blk.title_semantic
            for blk in plan.view_blocks
            if hasattr(blk, "title_semantic") and isinstance(blk.title_semantic, str)
        ),
    ]
    combined = "\n".join(haystack_parts)
    for code, pattern in _PROHIBITED_ESTIMAND_PLAN_PATTERNS:
        if pattern.search(combined):
            return code
    return None


def _classify_planner_rejection_reason(
    stage: PlannerFailureStage,
    detail: str,
    violations: list[str] | None = None,
) -> str:
    """Map planner failure details to bounded Prometheus metric reason labels."""
    if stage in {
        "camel_query_quarantine",
        "prohibited_estimand",
        "missing_credentials",
        "http_transport",
    }:
        return stage
    blob = " ".join([detail, *(violations or ())]).lower()
    if any(
        tok in blob
        for tok in (
            "jsondecodeerror",
            "expecting value",
            "expecting property name",
            "unterminated string",
            "invalid json",
            "not a json object",
            "line 1 column",
        )
    ):
        return "malformed_json"
    if (
        "undeclared metric token" in blob
        or "malformed template syntax" in blob
        or "placeholder" in blob
    ):
        return "placeholder_parity"
    if "missing metric key" in blob:
        return "invented_metric_key"
    if "abstained" in blob or "eligibility" in blob or ("forecast" in blob and "manski" in blob):
        return "forecast_gate_bypass"
    if "forbid_central_point_line" in blob or "central point line" in blob:
        return "manski_central_line"
    if "sha-256" in blob or "sha256" in blob or "mismatch" in blob:
        return "forged_digest"
    if (
        "missing" in blob
        or "does not exist" in blob
        or "unusable" in blob
        or "quarantine" in blob
    ):
        return "ungrounded_artifact_id"
    if "extra_forbidden" in blob or "extra inputs" in blob:
        return "extra_field_forbidden"
    return stage

_ASSERTION_SUPPORTED_METRIC_KEYS: tuple[str, ...] = (
    "supporting_evidence_span_count",
    "independent_provenance_chain_count",
    "contradicting_assertion_count",
    "contradicting_span_count",
    "valid_guaranteed_core_days",
    "latest_version_number",
    "valid_edtf",
)

_DATASET_SUPPORTED_METRIC_KEYS: tuple[str, ...] = (
    "row_count",
    "column_count",
    "missingness_regime",
    "version",
    "measurement_break_count",
)

_FORECAST_BUILTIN_METRIC_KEYS: tuple[str, ...] = (
    "horizon_periods",
    "training_period",
    "manski_bound_row_count",
    "forecast_interval_count",
    "failed_gate_code",
)

_ENTITY_BINDING_PROJECTED_FIELDS: dict[DataBindingSourceKind, tuple[str, ...]] = {
    "temporal_assertion_query": (
        "assertion_ark",
        "subject_label",
        "predicate",
        "summary_statement",
        "valid_edtf",
        "valid_min_start",
        "valid_max_end",
        "evidentiary_status",
    ),
    "spatial_assertion_query": (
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
    "entity_lineage_subgraph": (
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
    "contestation_evidence_matrix": (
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
}

_PLANNER_SYSTEM_INSTRUCTIONS = (
    "You are a contract-constrained Ring 2 view compiler for Sonderance. "
    "Emit ONLY a single JSON object conforming strictly to UnderstandingPlan v1 "
    "(contract_version='sonderance.understanding_plan.v1', planner_mode='llm_verified_compiler'). "
    "HARD RULES:\n"
    "1. ZERO inline numeric series or undeclared fields (extra='forbid'). Bind charts and tables "
    "exclusively via DataBindingRef pointing to verified target_artifact_id UUIDs and exact "
    "expected_content_sha256 digests from the provided Ring 0 catalog.\n"
    "2. ZERO ungrounded factual prose: every AnchoredTextRun must cite verified PUBLISHED "
    "assertion_ids, evidence_span_ids, or metric_tokens ({{metric:<token_key>}}).\n"
    "3. HONEST UNCERTAINTY: any Manski partial-identification block "
    "(mark_intent='manski_bounds_bracket' or "
    "uncertainty_semantics='partial_identification_manski_bounds') MUST set "
    "forbid_central_point_line=true and encode y_lower/y_upper rather than central y."
)


@dataclass(frozen=True, slots=True)
class PlannerFallbackReceipt:
    """Audit receipt emitted when an LLM planner request is quarantined, rejected, or degraded."""

    provider: str
    model_name: str
    failure_stage: PlannerFailureStage
    detail: str
    fell_back_to_deterministic: bool


def evaluate_read_access(
    session: Session,
    *,
    stewardship_communities: list[str] | None = None,
    tk_bc_labels: list[str] | None = None,
    risk_tier: str = RiskTier.R0_PUBLIC_ARCHIVAL.value,
    source_type: str | None = None,
    is_living_private_person: bool = False,
    caller_communities: set[str] | None = None,
    caller_roles: set[str] | None = None,
) -> bool:
    """Evaluate Two-Lattice stewardship & generative-AI export eligibility for catalog building."""
    if is_living_private_person:
        return False
    decision = evaluate_two_lattice_stewardship(
        session,
        stewardship_communities=list(stewardship_communities or []),
        tk_bc_labels=list(tk_bc_labels or []),
        risk_tier=risk_tier,
        source_type=source_type,
        is_living_private_person=is_living_private_person,
        caller_communities=caller_communities,
        caller_roles=caller_roles,
        caller_acknowledged_trauma_gate=True,
    )
    return bool(decision.allowed_for_caller and not decision.forbid_generative_training)


def build_grounded_catalog_context(
    session: Session,
    query: UnderstandingQuery,
    *,
    allow_synthetic: bool,
) -> dict[str, Any]:
    """Build a compact, zero-PII JSON catalog of stewardship-permitted Ring 0 artifacts.

    Includes only non-tombstoned, synthetic-filtered, `PUBLISHED` assertions, entities,
    schema-level metadata for datasets/runs/forecasts (zero raw numeric series!), and
    precomputed `DataBindingRef` SHA-256 commitments so a compliant model can construct
    bit-exact bindings without ever receiving private PII or raw numerical arrays.
    """
    comms = set(query.caller_communities)
    roles = set(query.caller_roles)

    # 1. Collect stewardship-permitted, non-tombstoned, synthetic-filtered Entities
    all_entities = session.scalars(select(Entity).order_by(Entity.ark_id.asc())).all()
    usable_entities: list[Entity] = []
    usable_entity_ids: set[UUID] = set()
    for ent in all_entities:
        ok, _ = _is_entity_usable(
            session,
            ent,
            caller_communities=comms,
            caller_roles=roles,
            allow_synthetic=allow_synthetic,
        )
        if not ok:
            continue
        if not evaluate_read_access(
            session,
            stewardship_communities=list(ent.stewardship_communities_json or []),
            risk_tier=ent.risk_tier,
            is_living_private_person=ent.is_living_person,
            caller_communities=comms,
            caller_roles=roles,
        ):
            continue
        usable_entities.append(ent)
        usable_entity_ids.add(ent.id)

    if query.focal_entity_id is not None and query.focal_entity_id in usable_entity_ids:
        usable_entities.sort(key=lambda item: (item.id != query.focal_entity_id, item.ark_id))

    capped_entities = usable_entities[:48]
    entities_catalog: list[dict[str, Any]] = [
        {
            "id": str(ent.id),
            "ark_id": ent.ark_id,
            "canonical_label": redact_living_person_pii(
                ent.canonical_label,
                risk_tier=RiskTier.R3_LIVING_PERSON_OR_ACTIVE_LEGAL,
            ),
            "entity_type": ent.entity_type,
        }
        for ent in capped_entities
    ]

    # 2. Collect PUBLISHED, non-tombstoned, stewardship-permitted Assertions
    published_rows = session.scalars(
        select(Assertion)
        .where(
            Assertion.publication_state == PublicationState.PUBLISHED.value,
            Assertion.tombstoned_at.is_(None),
        )
        .order_by(Assertion.ark_id.asc())
    ).all()

    usable_assertions: list[tuple[Assertion, AssertionRevision, list[UUID]]] = []
    for asrt in published_rows:
        ok, _ = _is_assertion_usable(
            session,
            asrt,
            caller_communities=comms,
            caller_roles=roles,
            allow_synthetic=allow_synthetic,
        )
        if not ok or asrt.current_revision_id is None:
            continue
        if not evaluate_read_access(
            session,
            stewardship_communities=list(asrt.stewardship_communities_json or []),
            risk_tier=asrt.risk_tier,
            caller_communities=comms,
            caller_roles=roles,
        ):
            continue
        if asrt.subject_entity_id not in usable_entity_ids:
            continue
        rev = session.get(AssertionRevision, asrt.current_revision_id)
        if rev is None:
            continue

        links = session.scalars(
            select(AssertionEvidenceLink).where(
                AssertionEvidenceLink.assertion_revision_id == rev.id,
                AssertionEvidenceLink.stance == EvidenceStance.SUPPORTS.value,
            )
        ).all()
        span_ids: list[UUID] = []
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
                caller_communities=comms,
                caller_roles=roles,
                allow_synthetic=allow_synthetic,
            )
            if not s_ok:
                continue
            if not evaluate_read_access(
                session,
                stewardship_communities=list(src.stewardship_communities_json or []),
                tk_bc_labels=list(src.tk_bc_labels_json or []),
                risk_tier=src.risk_tier,
                source_type=src.source_type,
                caller_communities=comms,
                caller_roles=roles,
            ):
                continue
            span_ids.append(sp.id)
        usable_assertions.append((asrt, rev, span_ids))

    competing_set = set(query.competing_assertion_ids)
    usable_assertions.sort(
        key=lambda item: (
            item[0].id not in competing_set,
            query.focal_entity_id is not None
            and item[0].subject_entity_id != query.focal_entity_id,
            item[0].ark_id,
        )
    )
    capped_assertions = usable_assertions[:64]

    assertions_catalog: list[dict[str, Any]] = []
    for asrt, rev, span_ids in capped_assertions:
        scalar_obj_keys = (
            sorted(
                k
                for k, v in asrt.object_value_json.items()
                if isinstance(v, (bool, int, float, str))
            )
            if isinstance(asrt.object_value_json, dict)
            else []
        )
        assertions_catalog.append(
            {
                "id": str(asrt.id),
                "ark_id": asrt.ark_id,
                "subject_entity_id": str(asrt.subject_entity_id),
                "predicate": asrt.predicate,
                "valid_edtf": rev.valid_edtf,
                "evidentiary_status": rev.evidentiary_status,
                "canonical_sha256": rev.canonical_sha256,
                "evidence_span_ids": [str(sid) for sid in span_ids[:8]],
                "supported_metric_keys": list(_ASSERTION_SUPPORTED_METRIC_KEYS) + scalar_obj_keys,
            }
        )

    # 3. Collect metadata-only summaries (ZERO raw numeric series) for Datasets, Runs & Forecasts
    datasets_catalog: list[dict[str, Any]] = []
    usable_datasets: list[StatisticalDataset] = []
    for ds in session.scalars(
        select(StatisticalDataset).order_by(StatisticalDataset.ark_id.asc())
    ).all():
        if (
            _check_synthetic_guard(
                allow_synthetic=allow_synthetic,
                record_label=f"StatisticalDataset {ds.ark_id}",
                record_id=ds.id,
                is_synthetic_flag=ds.is_synthetic,
            )
            is not None
        ):
            continue
        usable_datasets.append(ds)
        datasets_catalog.append(
            {
                "id": str(ds.id),
                "ark_id": ds.ark_id,
                "slug": ds.slug,
                "version": ds.version,
                "title": ds.title,
                "denominator_methodology": ds.denominator_methodology,
                "parquet_sha256": ds.parquet_sha256,
                "schema_columns": list((ds.schema_json or {}).keys()),
                "supported_metric_keys": list(_DATASET_SUPPORTED_METRIC_KEYS),
            }
        )
    usable_dataset_ids = {ds.id for ds in usable_datasets}

    analytical_runs_catalog: list[dict[str, Any]] = []
    usable_runs: list[AnalyticalRun] = []
    for run in session.scalars(
        select(AnalyticalRun).order_by(AnalyticalRun.ark_id.asc())
    ).all():
        if run.freshness_status == FreshnessStatus.INVALIDATED_RETRACTED.value:
            continue
        if run.dataset_id not in usable_dataset_ids:
            continue
        if (
            _check_synthetic_guard(
                allow_synthetic=allow_synthetic,
                record_label=f"AnalyticalRun {run.ark_id}",
                record_id=run.id,
            )
            is not None
        ):
            continue
        usable_runs.append(run)
        preview_rows = _extract_analytical_run_rows(run)
        run_columns = (
            list(preview_rows[0].keys())
            if preview_rows
            else ["metric", "estimate", "lower_bound", "upper_bound"]
        )
        estimate_metric_keys = sorted(
            k
            for k, v in (run.estimates_json or {}).items()
            if isinstance(v, (bool, int, float, str))
        )
        analytical_runs_catalog.append(
            {
                "id": str(run.id),
                "ark_id": run.ark_id,
                "dataset_id": str(run.dataset_id),
                "method_family": run.method_family,
                "epistemic_rung": run.epistemic_rung,
                "canonical_sha256": run.canonical_sha256,
                "projected_columns": run_columns,
                "supported_metric_keys": sorted(
                    {
                        *estimate_metric_keys,
                        "random_seed",
                        "code_version",
                        "epistemic_rung",
                        "method_family",
                    }
                ),
            }
        )

    forecasts_catalog: list[dict[str, Any]] = []
    usable_forecasts: list[ForecastRegistration] = []
    for fc in session.scalars(
        select(ForecastRegistration).order_by(ForecastRegistration.ark_id.asc())
    ).all():
        if fc.freshness_status == FreshnessStatus.INVALIDATED_RETRACTED.value:
            continue
        if fc.dataset_id not in usable_dataset_ids:
            continue
        if (
            _check_synthetic_guard(
                allow_synthetic=allow_synthetic,
                record_label=f"ForecastRegistration {fc.ark_id}",
                record_id=fc.id,
            )
            is not None
        ):
            continue
        usable_forecasts.append(fc)
        sample_rows = (
            list(fc.forecast_intervals_json or [])
            if fc.eligibility_gate_passed and fc.forecast_intervals_json
            else list(fc.manski_bounds_fallback_json or [])
        )
        fc_columns = (
            list(sample_rows[0].keys())
            if sample_rows and isinstance(sample_rows[0], dict)
            else []
        )
        backtest_keys = sorted(
            k
            for k, v in (fc.backtest_metrics_json or {}).items()
            if isinstance(v, (bool, int, float, str))
        )
        forecasts_catalog.append(
            {
                "id": str(fc.id),
                "ark_id": fc.ark_id,
                "dataset_id": str(fc.dataset_id),
                "target_quantity": fc.target_quantity,
                "geographic_scope": fc.geographic_scope,
                "eligibility_gate_passed": fc.eligibility_gate_passed,
                "failed_gate_code": fc.failed_gate_code,
                "preregistration_sha256": fc.preregistration_sha256,
                "projected_columns": fc_columns,
                "supported_metric_keys": sorted({*backtest_keys, *_FORECAST_BUILTIN_METRIC_KEYS}),
            }
        )

    # 4. Precompute valid DataBindingRef SHA-256 commitments via _compute_binding_target_sha256
    binding_digests: list[dict[str, Any]] = []
    binding_sha256_map: dict[str, str] = {}

    def _record_binding_digest(
        source_kind: DataBindingSourceKind,
        target_id: UUID,
        allowed_fields: tuple[str, ...] | list[str],
    ) -> None:
        map_key = f"{source_kind}:{target_id}"
        if map_key in binding_sha256_map:
            return
        try:
            digest = _compute_binding_target_sha256(
                session,
                source_kind=source_kind,
                target_artifact_id=target_id,
                caller_communities=comms,
                caller_roles=roles,
                allow_synthetic=allow_synthetic,
            )
        except PlanVerificationError:
            return
        binding_sha256_map[map_key] = digest
        binding_digests.append(
            {
                "source_kind": source_kind,
                "target_artifact_id": str(target_id),
                "expected_content_sha256": digest,
                "allowed_projected_fields": list(allowed_fields),
            }
        )

    candidate_entity_targets: list[UUID] = []
    if query.focal_entity_id is not None and query.focal_entity_id in usable_entity_ids:
        candidate_entity_targets.append(query.focal_entity_id)
    for asrt, _, _ in capped_assertions[:12]:
        if asrt.subject_entity_id not in candidate_entity_targets:
            candidate_entity_targets.append(asrt.subject_entity_id)
    for ent in capped_entities[:8]:
        if ent.id not in candidate_entity_targets:
            candidate_entity_targets.append(ent.id)

    for ent_id in candidate_entity_targets:
        for ent_kind, proj_cols in _ENTITY_BINDING_PROJECTED_FIELDS.items():
            _record_binding_digest(ent_kind, ent_id, proj_cols)

    assertion_targets: list[UUID] = list(query.competing_assertion_ids)
    for asrt, _, _ in capped_assertions[:12]:
        if asrt.id not in assertion_targets:
            assertion_targets.append(asrt.id)
    for asrt_id in assertion_targets:
        _record_binding_digest(
            "contestation_evidence_matrix",
            asrt_id,
            _ENTITY_BINDING_PROJECTED_FIELDS["contestation_evidence_matrix"],
        )

    for ds in usable_datasets[:16]:
        ds_cols = list((ds.schema_json or {}).keys())
        if ds_cols:
            _record_binding_digest("statistical_dataset_version", ds.id, ds_cols)

    for run_entry, run_obj in zip(analytical_runs_catalog[:16], usable_runs[:16], strict=False):
        _record_binding_digest(
            "analytical_run_table",
            run_obj.id,
            run_entry["projected_columns"],
        )

    for fc_entry, fc_obj in zip(forecasts_catalog[:16], usable_forecasts[:16], strict=False):
        if fc_entry["projected_columns"]:
            _record_binding_digest(
                "forecast_registration_bounds",
                fc_obj.id,
                fc_entry["projected_columns"],
            )

    return {
        "entities": entities_catalog,
        "assertions": assertions_catalog,
        "datasets": datasets_catalog,
        "analytical_runs": analytical_runs_catalog,
        "forecast_registrations": forecasts_catalog,
        "binding_digests": binding_digests,
        "binding_sha256_by_kind_and_target": binding_sha256_map,
    }


def _strip_optional_markdown_fence(raw_text: str) -> str:
    stripped = raw_text.strip()
    if stripped.startswith("```"):
        lines = stripped.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        return "\n".join(lines).strip()
    return stripped


def _extract_openai_plan_object(envelope: Any) -> dict[str, Any]:
    if not isinstance(envelope, dict):
        raise ValueError("OpenAI-compatible response body must be a JSON object.")
    choices = envelope.get("choices")
    if not isinstance(choices, list) or not choices:
        raise ValueError("OpenAI-compatible response is missing non-empty 'choices' list.")
    first = choices[0]
    if not isinstance(first, dict):
        raise ValueError("OpenAI-compatible choice entry must be an object.")
    message = first.get("message")
    if not isinstance(message, dict):
        raise ValueError("OpenAI-compatible choice is missing 'message' object.")
    if message.get("refusal"):
        raise ValueError(f"Model returned refusal instead of UnderstandingPlan: {message['refusal']}")

    content = message.get("content")
    if isinstance(content, dict):
        return content
    if isinstance(content, str):
        parsed = json.loads(_strip_optional_markdown_fence(content))
        if not isinstance(parsed, dict):
            raise ValueError("Parsed assistant JSON content must be an object.")
        return parsed
    if isinstance(content, list):
        text_chunks = [
            part.get("text", "")
            for part in content
            if isinstance(part, dict) and isinstance(part.get("text"), str)
        ]
        joined = "".join(text_chunks).strip()
        if joined:
            parsed = json.loads(_strip_optional_markdown_fence(joined))
            if isinstance(parsed, dict):
                return parsed
    raise ValueError("OpenAI-compatible response message contained no parseable JSON content.")


def _extract_anthropic_plan_object(envelope: Any) -> dict[str, Any]:
    if not isinstance(envelope, dict):
        raise ValueError("Anthropic response body must be a JSON object.")
    content_blocks = envelope.get("content")
    if not isinstance(content_blocks, list) or not content_blocks:
        raise ValueError("Anthropic response is missing non-empty 'content' blocks list.")

    for block in content_blocks:
        if (
            isinstance(block, dict)
            and block.get("type") == "tool_use"
            and block.get("name") == "emit_understanding_plan"
        ):
            tool_input = block.get("input")
            if isinstance(tool_input, dict):
                return tool_input
            if isinstance(tool_input, str):
                parsed = json.loads(_strip_optional_markdown_fence(tool_input))
                if isinstance(parsed, dict):
                    return parsed
            raise ValueError("Anthropic 'emit_understanding_plan' tool_use input must be an object.")

    for block in content_blocks:
        if isinstance(block, dict) and block.get("type") == "text" and isinstance(block.get("text"), str):
            parsed = json.loads(_strip_optional_markdown_fence(block["text"]))
            if isinstance(parsed, dict):
                return parsed

    raise ValueError("Anthropic response contained no 'emit_understanding_plan' tool_use block.")


def _collect_upstream_specs_for_verified_plan(
    session: Session,
    plan: UnderstandingPlan,
) -> list[tuple[str, UUID, str, str, str]]:
    """Collect `(node_kind, object_id, ark_id, content_sha256, derivation_role)` for a verified plan."""
    upstream_specs: list[tuple[str, UUID, str, str, str]] = []

    def _add_assertion_spec(assertion_id: UUID, role: str) -> None:
        asrt = session.get(Assertion, assertion_id)
        if asrt is None or asrt.current_revision_id is None:
            return
        rev = session.get(AssertionRevision, asrt.current_revision_id)
        if rev is None:
            return
        upstream_specs.append((
            "ASSERTION",
            asrt.id,
            asrt.ark_id,
            rev.canonical_sha256,
            role,
        ))

    for binding in plan.data_bindings:
        if binding.source_kind == "statistical_dataset_version":
            ds = session.get(StatisticalDataset, binding.target_artifact_id)
            if ds is not None:
                upstream_specs.append(
                    ("DATASET", ds.id, ds.ark_id, ds.parquet_sha256, "INPUT_DATASET")
                )
        elif binding.source_kind == "analytical_run_table":
            run = session.get(AnalyticalRun, binding.target_artifact_id)
            if run is not None:
                ds = session.get(StatisticalDataset, run.dataset_id)
                if ds is not None:
                    upstream_specs.append(
                        ("DATASET", ds.id, ds.ark_id, ds.parquet_sha256, "INPUT_DATASET")
                    )
                upstream_specs.append(
                    ("ANALYTICAL_RUN", run.id, run.ark_id, run.canonical_sha256, "ESTIMATION_RUN")
                )
        elif binding.source_kind == "forecast_registration_bounds":
            fc = session.get(ForecastRegistration, binding.target_artifact_id)
            if fc is not None:
                ds = session.get(StatisticalDataset, fc.dataset_id)
                if ds is not None:
                    upstream_specs.append(
                        ("DATASET", ds.id, ds.ark_id, ds.parquet_sha256, "INPUT_DATASET")
                    )
                upstream_specs.append(
                    ("FORECAST", fc.id, fc.ark_id, fc.preregistration_sha256, "FORECAST_LEDGER")
                )
        elif binding.source_kind == "contestation_evidence_matrix":
            asrt = session.get(Assertion, binding.target_artifact_id)
            if asrt is not None:
                _add_assertion_spec(asrt.id, "COMPETING_ASSERTION")
            else:
                ent = session.get(Entity, binding.target_artifact_id)
                if ent is not None:
                    upstream_specs.append(
                        (
                            "ENTITY",
                            ent.id,
                            ent.ark_id,
                            binding.expected_content_sha256,
                            "FOCAL_ENTITY",
                        )
                    )
        else:
            ent = session.get(Entity, binding.target_artifact_id)
            if ent is not None:
                upstream_specs.append(
                    ("ENTITY", ent.id, ent.ark_id, binding.expected_content_sha256, "FOCAL_ENTITY")
                )

    all_text_runs = list(plan.narrative_runs) + [
        blk.formal_obstruction_summary
        for blk in plan.view_blocks
        if isinstance(blk, AbstentionDiagnosticBlock)
    ]
    for text_run in all_text_runs:
        for aid in text_run.assertion_ids:
            _add_assertion_spec(aid, "CITED_ASSERTION")
        for ptr in text_run.metric_tokens:
            if ptr.assertion_id is not None:
                _add_assertion_spec(ptr.assertion_id, "CITED_ASSERTION")
            elif ptr.dataset_id is not None:
                ds = session.get(StatisticalDataset, ptr.dataset_id)
                if ds is not None:
                    upstream_specs.append(
                        ("DATASET", ds.id, ds.ark_id, ds.parquet_sha256, "INPUT_DATASET")
                    )
            elif ptr.analytical_run_id is not None:
                run = session.get(AnalyticalRun, ptr.analytical_run_id)
                if run is not None:
                    upstream_specs.append(
                        (
                            "ANALYTICAL_RUN",
                            run.id,
                            run.ark_id,
                            run.canonical_sha256,
                            "ESTIMATION_RUN",
                        )
                    )
            elif ptr.forecast_registration_id is not None:
                fc = session.get(ForecastRegistration, ptr.forecast_registration_id)
                if fc is not None:
                    upstream_specs.append(
                        (
                            "FORECAST",
                            fc.id,
                            fc.ark_id,
                            fc.preregistration_sha256,
                            "FORECAST_LEDGER",
                        )
                    )

    for blk in plan.view_blocks:
        if isinstance(blk, EvidentiaryDisputeBlock):
            for cid in blk.competing_assertion_ids:
                _add_assertion_spec(cid, "COMPETING_ASSERTION")

    return upstream_specs


class VerifiedHttpUnderstandingPlanner:
    """Contract-gated HTTP LLM planner verified strictly by Pydantic v2 and Ring 0 `KernelPlanVerifier`."""

    def __init__(
        self,
        *,
        provider: SupportedHttpPlannerProvider = "openai_compatible",
        settings: Settings | None = None,
        http_client: httpx.Client | None = None,
        fallback_to_deterministic: bool | None = None,
        metrics: MetricsRegistry | None = None,
        max_validation_retries: int = 0,
    ) -> None:
        if provider not in {"openai_compatible", "anthropic"}:
            raise ValueError(f"Unsupported HTTP planner provider: {provider!r}")
        if max_validation_retries < 0 or max_validation_retries > 3:
            raise ValueError("max_validation_retries must be between 0 and 3.")
        self._provider: SupportedHttpPlannerProvider = provider
        self._settings = settings or get_settings()
        self._http_client = http_client
        self._fallback_to_deterministic = (
            self._settings.llm_fallback_to_deterministic
            if fallback_to_deterministic is None
            else fallback_to_deterministic
        )
        self._metrics = metrics
        self._max_validation_retries = max_validation_retries
        self._deterministic = DeterministicUnderstandingCompiler(settings=self._settings)
        self._last_fallback_receipt: PlannerFallbackReceipt | None = None

    @property
    def planner_mode(
        self,
    ) -> Literal["llm_verified_compiler", "deterministic_template_compiler"]:
        return "llm_verified_compiler"

    @property
    def provider(self) -> SupportedHttpPlannerProvider:
        return self._provider

    @property
    def model_name(self) -> str:
        if self._provider == "anthropic":
            return self._settings.anthropic_model_name
        return self._settings.llm_model_name

    @property
    def last_fallback_receipt(self) -> PlannerFallbackReceipt | None:
        return self._last_fallback_receipt

    def classify_modality(self, query: UnderstandingQuery | str) -> QueryModality:
        return self._deterministic.classify_modality(query)

    def _record_rejection(
        self,
        *,
        failure_stage: PlannerFailureStage,
        detail: str,
        violations: list[str] | None = None,
    ) -> None:
        if self._metrics is not None:
            reason = _classify_planner_rejection_reason(failure_stage, detail, violations)
            self._metrics.record_llm_planner_rejection(
                provider=self._provider,
                stage=failure_stage,
                reason=reason,
            )

    def _fail_or_fallback(
        self,
        session: Session,
        query: UnderstandingQuery,
        *,
        failure_stage: PlannerFailureStage,
        detail: str,
        cas: ContentAddressedStore | None,
        persist_synthesis: bool,
        started_monotonic: float,
        violations: list[str] | None = None,
        already_recorded_rejection: bool = False,
    ) -> UnderstandingPlan:
        if not already_recorded_rejection:
            self._record_rejection(
                failure_stage=failure_stage,
                detail=detail,
                violations=violations,
            )
        self._last_fallback_receipt = PlannerFallbackReceipt(
            provider=self._provider,
            model_name=self.model_name,
            failure_stage=failure_stage,
            detail=detail,
            fell_back_to_deterministic=self._fallback_to_deterministic,
        )
        elapsed = time.monotonic() - started_monotonic
        if not self._fallback_to_deterministic:
            if self._metrics is not None:
                self._metrics.record_llm_planner_call(
                    provider=self._provider,
                    model=self.model_name,
                    outcome="failed",
                    duration_seconds=elapsed,
                )
            raise PlanVerificationError(detail, violations=violations or [detail])
        if self._metrics is not None:
            self._metrics.record_llm_planner_call(
                provider=self._provider,
                model=self.model_name,
                outcome="fallback",
                duration_seconds=elapsed,
            )
        return self._deterministic.compile_plan(
            session,
            query,
            cas=cas,
            persist_synthesis=persist_synthesis,
        )

    def _build_user_prompt(
        self,
        *,
        query: UnderstandingQuery,
        inferred_modality: QueryModality,
        catalog: dict[str, Any],
    ) -> str:
        suggested_id = new_uuid7()
        suggested_ark = mint_ark(
            ArkObjectKind.PLAN,
            suggested_id,
            naan=self._settings.ark_naan,
            shoulder=self._settings.ark_shoulder,
        )
        request_envelope = {
            "edition_tag": self._settings.edition_tag,
            "suggested_plan_id": str(suggested_id),
            "suggested_synthesis_ark_id": suggested_ark,
            "inferred_modality": inferred_modality.value,
            "requested_disclosure_depth": query.disclosure_depth.value,
            "query_text": redact_living_person_pii(
                query.query_text,
                risk_tier=RiskTier.R3_LIVING_PERSON_OR_ACTIVE_LEGAL,
            ),
            "focal_entity_id": str(query.focal_entity_id) if query.focal_entity_id else None,
            "focal_dataset_id": str(query.focal_dataset_id) if query.focal_dataset_id else None,
            "focal_analytical_run_id": (
                str(query.focal_analytical_run_id) if query.focal_analytical_run_id else None
            ),
            "focal_forecast_id": str(query.focal_forecast_id) if query.focal_forecast_id else None,
            "competing_assertion_ids": [str(cid) for cid in query.competing_assertion_ids],
            "ring0_catalog": catalog,
        }
        return json.dumps(request_envelope, ensure_ascii=False, sort_keys=True)

    def _post_json(
        self,
        endpoint: str,
        *,
        headers: dict[str, str],
        payload: dict[str, Any],
    ) -> httpx.Response:
        if self._http_client is not None:
            return self._http_client.post(
                endpoint,
                headers=headers,
                json=payload,
                timeout=self._settings.llm_timeout_seconds,
            )
        with httpx.Client(timeout=self._settings.llm_timeout_seconds) as client:
            return client.post(endpoint, headers=headers, json=payload)

    def _build_provider_payload(
        self,
        *,
        user_prompt: str,
        plan_json_schema: dict[str, Any],
        repair_feedback: str | None = None,
    ) -> dict[str, Any]:
        effective_prompt = (
            user_prompt
            if repair_feedback is None
            else (
                f"{user_prompt}\n\n"
                f"PRIOR_CANDIDATE_REJECTED_BY_RING0: {repair_feedback[:600]}\n"
                "Regenerate a strictly valid UnderstandingPlan JSON matching the schema and Ring-0 catalog."
            )
        )
        if self._provider == "openai_compatible":
            return {
                "model": self.model_name,
                "temperature": 0.0,
                "messages": [
                    {"role": "system", "content": _PLANNER_SYSTEM_INSTRUCTIONS},
                    {"role": "user", "content": effective_prompt},
                ],
                "response_format": {
                    "type": "json_schema",
                    "json_schema": {
                        "name": "UnderstandingPlanV1",
                        "strict": True,
                        "schema": plan_json_schema,
                    },
                },
            }
        return {
            "model": self.model_name,
            "max_tokens": 4096,
            "temperature": 0.0,
            "system": _PLANNER_SYSTEM_INSTRUCTIONS,
            "messages": [
                {"role": "user", "content": effective_prompt},
            ],
            "tools": [
                {
                    "name": "emit_understanding_plan",
                    "description": (
                        "Emit a zero-hallucination Sonderance UnderstandingPlan v1 contract "
                        "grounded strictly in Ring 0 catalog UUIDs and SHA-256 digests."
                    ),
                    "input_schema": plan_json_schema,
                }
            ],
            "tool_choice": {
                "type": "tool",
                "name": "emit_understanding_plan",
            },
        }

    def compile_plan(
        self,
        session: Session,
        query: UnderstandingQuery | str,
        *,
        cas: ContentAddressedStore | None = None,
        persist_synthesis: bool = True,
    ) -> UnderstandingPlan:
        started = time.monotonic()
        q = _ensure_query(query)
        self._last_fallback_receipt = None
        comms = set(q.caller_communities)
        roles = set(q.caller_roles)
        syn_ok = self._settings.allow_synthetic_records

        # 1. CaMeL Query Gate: block prompt-injected query_text before touching outbound HTTP
        query_scan = inspect_and_sanitize_archival_text(q.query_text)
        if query_scan.injection_detected:
            detail = (
                "CaMeL query gate blocked prompt-injection directives in query_text: "
                f"{', '.join(query_scan.matched_patterns)}"
            )
            fallback_query = q.model_copy(
                update={"query_text": query_scan.sanitized_text.strip() or "historical inquiry"}
            )
            return self._fail_or_fallback(
                session,
                fallback_query,
                failure_stage="camel_query_quarantine",
                detail=detail,
                cas=cas,
                persist_synthesis=persist_synthesis,
                started_monotonic=started,
            )

        # 2. Credential Verification & Provider HTTP Transport Request
        _, resolved_key = self._settings.resolve_llm_provider_and_key()
        if self._provider == "openai_compatible":
            api_key = (self._settings.llm_api_key or resolved_key or "").strip()
            if not api_key:
                return self._fail_or_fallback(
                    session,
                    q,
                    failure_stage="missing_credentials",
                    detail=(
                        "Missing SONDERANCE_LLM_API_KEY / OPENAI_API_KEY for "
                        "openai_compatible planner."
                    ),
                    cas=cas,
                    persist_synthesis=persist_synthesis,
                    started_monotonic=started,
                )
            endpoint = f"{self._settings.llm_api_base_url.rstrip('/')}/chat/completions"
            headers = {
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "User-Agent": self._settings.user_agent,
            }
        else:
            api_key = (self._settings.anthropic_api_key or resolved_key or "").strip()
            if not api_key:
                return self._fail_or_fallback(
                    session,
                    q,
                    failure_stage="missing_credentials",
                    detail=(
                        "Missing SONDERANCE_ANTHROPIC_API_KEY / ANTHROPIC_API_KEY for "
                        "anthropic planner."
                    ),
                    cas=cas,
                    persist_synthesis=persist_synthesis,
                    started_monotonic=started,
                )
            endpoint = f"{self._settings.anthropic_api_base_url.rstrip('/')}/messages"
            headers = {
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
                "Content-Type": "application/json",
                "User-Agent": self._settings.user_agent,
            }

        modality = self.classify_modality(q)
        catalog = build_grounded_catalog_context(session, q, allow_synthetic=syn_ok)
        user_prompt = self._build_user_prompt(
            query=q,
            inferred_modality=modality,
            catalog=catalog,
        )
        plan_json_schema = UnderstandingPlan.model_json_schema()

        verified: UnderstandingPlan | None = None
        repair_feedback: str | None = None
        total_attempts = 1 + self._max_validation_retries

        for attempt in range(total_attempts):
            request_payload = self._build_provider_payload(
                user_prompt=user_prompt,
                plan_json_schema=plan_json_schema,
                repair_feedback=repair_feedback,
            )
            try:
                response = self._post_json(endpoint, headers=headers, payload=request_payload)
            except httpx.HTTPError as exc:
                return self._fail_or_fallback(
                    session,
                    q,
                    failure_stage="http_transport",
                    detail=f"HTTP transport failure calling {self._provider} planner: {exc}",
                    cas=cas,
                    persist_synthesis=persist_synthesis,
                    started_monotonic=started,
                )

            if response.status_code < 200 or response.status_code >= 300:
                return self._fail_or_fallback(
                    session,
                    q,
                    failure_stage="http_transport",
                    detail=(
                        f"{self._provider} planner returned HTTP {response.status_code}: "
                        f"{response.text[:240]}"
                    ),
                    cas=cas,
                    persist_synthesis=persist_synthesis,
                    started_monotonic=started,
                )

            # 3a. Strict JSON Parsing & Pydantic v2 Contract Validation (`extra="forbid"`, Manski rule)
            try:
                raw_envelope = response.json()
                if self._provider == "openai_compatible":
                    raw_plan_obj = _extract_openai_plan_object(raw_envelope)
                else:
                    raw_plan_obj = _extract_anthropic_plan_object(raw_envelope)
                candidate_plan = UnderstandingPlan.model_validate(raw_plan_obj)
            except (json.JSONDecodeError, ValidationError, ValueError, TypeError, KeyError) as exc:
                detail = f"LLM candidate failed UnderstandingPlan schema validation: {exc}"
                self._record_rejection(failure_stage="schema_validation", detail=detail)
                if attempt + 1 < total_attempts:
                    repair_feedback = detail
                    continue
                return self._fail_or_fallback(
                    session,
                    q,
                    failure_stage="schema_validation",
                    detail=detail,
                    cas=cas,
                    persist_synthesis=persist_synthesis,
                    started_monotonic=started,
                    already_recorded_rejection=True,
                )

            # 3b. Ring-0 Prohibited Estimand Firewall on LLM-proposed prose & block titles
            prohibited_code = _detect_prohibited_estimand_in_plan(candidate_plan)
            if prohibited_code is not None:
                detail = (
                    f"LLM candidate proposed prohibited estimand {prohibited_code!r}, "
                    "blocked by Ring-0 ethical firewall."
                )
                self._record_rejection(failure_stage="prohibited_estimand", detail=detail)
                if attempt + 1 < total_attempts:
                    repair_feedback = detail
                    continue
                return self._fail_or_fallback(
                    session,
                    q,
                    failure_stage="prohibited_estimand",
                    detail=detail,
                    cas=cas,
                    persist_synthesis=persist_synthesis,
                    started_monotonic=started,
                    already_recorded_rejection=True,
                )

            # 3c. Zero-Trust Ring 0 KernelPlanVerifier Gate
            try:
                verified = verify_understanding_plan(
                    session,
                    candidate_plan,
                    cas=cas,
                    caller_communities=comms,
                    caller_roles=roles,
                    allow_synthetic=syn_ok,
                )
                break
            except PlanVerificationError as exc:
                detail = str(exc)
                violations = list(exc.violations)
                self._record_rejection(
                    failure_stage="kernel_plan_verifier",
                    detail=detail,
                    violations=violations,
                )
                if attempt + 1 < total_attempts:
                    repair_feedback = detail
                    continue
                return self._fail_or_fallback(
                    session,
                    q,
                    failure_stage="kernel_plan_verifier",
                    detail=detail,
                    cas=cas,
                    persist_synthesis=persist_synthesis,
                    started_monotonic=started,
                    violations=violations,
                    already_recorded_rejection=True,
                )

        assert verified is not None

        # 4. Upstream Lineage DAG Resolution & SynthesisArtifact Persistence
        upstream_specs = _collect_upstream_specs_for_verified_plan(session, verified)
        upstream_nodes: list[tuple[LineageNode, str]] = []
        seen_upstream: set[tuple[str, UUID]] = set()
        for kind, obj_id, ark_id, sha, role in upstream_specs:
            if (kind, obj_id) in seen_upstream:
                continue
            seen_upstream.add((kind, obj_id))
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
        merkle_lineage_sha = (
            canonical_sha256(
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
            if upstream_nodes
            else verified.lineage_manifest.merkle_lineage_sha256
        )

        final_plan_id = verified.plan_id
        if persist_synthesis and session.get(SynthesisArtifact, final_plan_id) is not None:
            final_plan_id = new_uuid7()

        candidate_ark = verified.synthesis_ark_id
        existing_ark_collision = (
            session.scalar(
                select(SynthesisArtifact).where(SynthesisArtifact.ark_id == candidate_ark)
            )
            is not None
            if (persist_synthesis and candidate_ark)
            else False
        )
        if not candidate_ark or existing_ark_collision or final_plan_id != verified.plan_id:
            plan_ark = mint_ark(
                ArkObjectKind.PLAN,
                final_plan_id,
                naan=self._settings.ark_naan,
                shoulder=self._settings.ark_shoulder,
            )
        else:
            plan_ark = candidate_ark

        final_plan = verified.model_copy(
            update={
                "plan_id": final_plan_id,
                "planner_mode": "llm_verified_compiler",
                "synthesis_ark_id": plan_ark,
                "lineage_manifest": LineageFreshnessManifest(
                    merkle_lineage_sha256=merkle_lineage_sha,
                    overall_freshness=initial_freshness,
                    stale_upstream_triggers=stale_arks,
                    revalidation_job_id=verified.lineage_manifest.revalidation_job_id,
                ),
            }
        )

        if persist_synthesis:
            payload_json = final_plan.model_dump(mode="json")
            plan_sha = canonical_sha256(payload_json)
            syn = SynthesisArtifact(
                id=final_plan.plan_id,
                ark_id=plan_ark,
                title=f"UnderstandingPlan ({final_plan.primary_modality.value}): {q.query_text[:120]}",
                modality=final_plan.primary_modality.value,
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

        if self._metrics is not None:
            self._metrics.record_llm_planner_call(
                provider=self._provider,
                model=self.model_name,
                outcome="verified",
                duration_seconds=time.monotonic() - started,
            )
        return final_plan


def build_understanding_planner(
    settings: Settings | None = None,
    *,
    http_client: httpx.Client | None = None,
    metrics: MetricsRegistry | None = None,
    max_validation_retries: int = 0,
) -> UnderstandingPlannerProtocol:
    """Construct the configured Ring 0 deterministic or Ring 2 contract-verified planner."""
    s = settings or get_settings()
    provider_key, _ = s.resolve_llm_provider_and_key()
    if provider_key == "none":
        return DeterministicUnderstandingCompiler(settings=s)
    if provider_key in {"openai_compatible", "openai"}:
        return VerifiedHttpUnderstandingPlanner(
            provider="openai_compatible",
            settings=s,
            http_client=http_client,
            metrics=metrics,
            max_validation_retries=max_validation_retries,
        )
    if provider_key == "anthropic":
        return VerifiedHttpUnderstandingPlanner(
            provider="anthropic",
            settings=s,
            http_client=http_client,
            metrics=metrics,
            max_validation_retries=max_validation_retries,
        )
    raise ValueError(f"Unsupported SONDERANCE_LLM_PROVIDER: {s.llm_provider!r}")


# Static structural check ensuring VerifiedHttpUnderstandingPlanner satisfies UnderstandingPlannerProtocol
_PLANNER_PROTO_CHECK: type[UnderstandingPlannerProtocol] = VerifiedHttpUnderstandingPlanner
