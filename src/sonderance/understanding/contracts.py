"""Public Interaction & Generative Understanding Contracts (`UnderstandingPlan` v1).

Enforces the four non-negotiable zero-hallucination architectural invariants:
1. Zero Inline Data Arrays (`DataBindingRef` references verified Kernel UUIDs + SHA-256 digests only).
2. Zero Ungrounded Factual Prose (`AnchoredTextRun` requires verified citations/metrics + server-side
   `{{metric:token_key}}` interpolation).
3. Honest Uncertainty Ontology (Manski partial-identification bounds strictly forbid central trend lines).
4. Total Aesthetic & UI Framework Agnosticism (semantic marks, channels, and progressive disclosure tiers).
"""

from __future__ import annotations

import re
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

_IDENTIFIER_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]{0,63}$")
_METRIC_PLACEHOLDER_RE = re.compile(r"\{\{metric:([a-zA-Z][a-zA-Z0-9_]{0,63})\}\}")
_ANY_MUSTACHE_RE = re.compile(r"\{\{.*?\}\}")


class StrictContractModel(BaseModel):
    """Base contract enforcing immutability and zero undeclared fields."""

    model_config = ConfigDict(frozen=True, extra="forbid")


class QueryModality(StrEnum):
    """Six canonical public understanding query modalities."""

    CHRONOLOGICAL = "chronological"
    SPATIAL = "spatial"
    RELATIONAL = "relational"
    EVIDENTIARY_DISPUTE = "evidentiary_dispute"
    STATISTICAL_CAUSAL = "statistical_causal"
    FORECAST_OR_ABSTENTION = "forecast_or_abstention"


class DisclosureDepth(StrEnum):
    """Monotonic four-tier progressive disclosure hierarchy."""

    SUMMARY = "summary"
    CONTEXTUAL = "contextual"
    SCHOLARLY = "scholarly"
    RAW_EVIDENCE = "raw_evidence"

    @property
    def rank(self) -> int:
        return _DISCLOSURE_DEPTH_RANK[self]

    def includes(self, minimum_depth: DisclosureDepth) -> bool:
        """Return True iff `self` unlocks content gated at `minimum_depth`."""
        return self.rank >= minimum_depth.rank


_DISCLOSURE_DEPTH_RANK: dict[DisclosureDepth, int] = {
    DisclosureDepth.SUMMARY: 0,
    DisclosureDepth.CONTEXTUAL: 1,
    DisclosureDepth.SCHOLARLY: 2,
    DisclosureDepth.RAW_EVIDENCE: 3,
}


class EpistemicBadge(StrEnum):
    """Top-level and segment-level epistemic status badges."""

    CORROBORATED = "corroborated"
    CONTESTED = "contested"
    SINGLE_SOURCE_PROVISIONAL = "single_source_provisional"
    PARTIALLY_IDENTIFIED_BOUNDS = "partially_identified_bounds"
    HYPOTHESIS_UNDER_TEST = "hypothesis_under_test"
    METHODOLOGICAL_ABSTENTION = "methodological_abstention"


class FreshnessStatus(StrEnum):
    """Universal Lineage DAG freshness statuses surfaced to readers."""

    FRESH = "FRESH"
    STALE_DEPENDENCY = "STALE_DEPENDENCY"
    INVALIDATED_RETRACTED = "INVALIDATED_RETRACTED"


class UncertaintySemantics(StrEnum):
    """Distinct uncertainty regimes preventing Gaussian/midpoint conflation."""

    NONE = "none"
    SAMPLING_CONFIDENCE_INTERVAL = "sampling_confidence_interval"
    BAYESIAN_CREDIBLE_DISTRIBUTION = "bayesian_credible_distribution"
    PARTIAL_IDENTIFICATION_MANSKI_BOUNDS = "partial_identification_manski_bounds"
    HISTORICAL_TEMPORAL_IMPRECISION = "historical_temporal_imprecision"


DataBindingSourceKind = Literal[
    "statistical_dataset_version",
    "analytical_run_table",
    "forecast_registration_bounds",
    "temporal_assertion_query",
    "spatial_assertion_query",
    "entity_lineage_subgraph",
    "contestation_evidence_matrix",
]

MarkIntent = Literal[
    "temporal_event_spans",
    "regime_annotated_series",
    "choropleth_boundary_layer",
    "did_event_study_coefficients",
    "manski_bounds_bracket",
    "quantile_dotplot",
    "distribution_interval_strip",
]

ChannelName = Literal[
    "x",
    "x_end",
    "y",
    "y_lower",
    "y_upper",
    "geometry",
    "group",
    "facet",
    "stance",
]

ChannelSemanticType = Literal[
    "quantitative_measure",
    "quantitative_rate_per_capita",
    "temporal_instant",
    "temporal_fuzzy_bound",
    "nominal_category",
    "ordinal_era",
    "spatial_geometry_id",
    "epistemic_stance",
]

ConnectionClassLiteral = Literal[
    "INSTITUTIONAL_OR_LEGAL_LINEAGE",
    "ACTOR_OR_CAPITAL_CONTINUITY",
    "SPATIAL_BOUNDARY_PERSISTENCE",
    "SHARED_CAUSAL_MECHANISM_HYPOTHESIS",
    "COMPARATIVE_HISTORICAL_ANALOGY",
]

DisputeComparisonAxis = Literal[
    "primary_witness_proximity",
    "institutional_custody_bias",
    "corroborating_span_count",
    "contradicting_span_count",
    "temporal_recording_lag",
]

FailedGateCode = Literal[
    "GATE_1_UNIDENTIFIED_REPORTING_DYNAMICS",
    "GATE_2_ETHICAL_PERFORMATIVITY_AND_STIGMA_RISK",
    "GATE_3_STRUCTURAL_REGIME_OR_TAXONOMY_BREAK",
    "GATE_4_FAILED_OUT_OF_SAMPLE_CALIBRATION",
    "GATE_5_PARTIAL_IDENTIFICATION_ONLY",
]

LayoutIntent = Literal[
    "single_focus_with_caveats",
    "coordinated_spatial_chronicle",
    "relational_constellation_dossier",
    "evidentiary_dispute_triptych",
    "econometric_identification_workbench",
    "abstention_and_partial_bounds_brief",
]


# ---------------------------------------------------------------------------
# 1. ZERO-HALLUCINATION DATA & CITATION BINDINGS (NO INLINE NUMERIC ARRAYS!)
# ---------------------------------------------------------------------------


class FilterPredicate(StrictContractModel):
    """Declarative filter bound to a server-validated parameter or interactive selection."""

    field_name: str = Field(min_length=1, max_length=64)
    op: Literal["eq", "neq", "in", "gte", "lte", "between"]
    bound_param_key: str = Field(min_length=1, max_length=64)

    @field_validator("field_name")
    @classmethod
    def validate_safe_column_identifier(cls, value: str) -> str:
        if not _IDENTIFIER_RE.match(value):
            raise ValueError(f"Invalid column identifier in FilterPredicate: {value!r}")
        return value


class DataBindingRef(StrictContractModel):
    """Declarative pointer to an immutable Kernel dataset, analytical run, or verified query.

    Strictly forbids raw inline numeric arrays (`extra="forbid"`) so an LLM planner can never
    fabricate chart series, regression coefficients, or confidence bands.
    """

    binding_id: str = Field(pattern=r"^[a-z][a-z0-9_]{1,63}$")
    source_kind: DataBindingSourceKind
    target_artifact_id: UUID
    expected_content_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    projected_fields: tuple[str, ...] = Field(min_length=1)
    filters: tuple[FilterPredicate, ...] = ()
    spatial_crosswalk_id: UUID | None = None

    @field_validator("projected_fields")
    @classmethod
    def validate_projected_identifiers(cls, fields: tuple[str, ...]) -> tuple[str, ...]:
        if len(set(fields)) != len(fields):
            raise ValueError("Duplicate column names in DataBindingRef.projected_fields.")
        for col in fields:
            if not _IDENTIFIER_RE.match(col):
                raise ValueError(f"Invalid projected column identifier: {col!r}")
        return fields


class MetricTokenPointer(StrictContractModel):
    """Server-interpolated scalar metric resolved deterministically from a verified Kernel object."""

    token_key: str = Field(pattern=r"^[a-zA-Z][a-zA-Z0-9_]{0,63}$")
    metric_name: str = Field(min_length=1, max_length=128)
    analytical_run_id: UUID | None = None
    forecast_registration_id: UUID | None = None
    dataset_id: UUID | None = None
    assertion_id: UUID | None = None

    @model_validator(mode="after")
    def enforce_exactly_one_target(self) -> MetricTokenPointer:
        provided = [
            target
            for target in (
                self.analytical_run_id,
                self.forecast_registration_id,
                self.dataset_id,
                self.assertion_id,
            )
            if target is not None
        ]
        if len(provided) != 1:
            raise ValueError(
                "MetricTokenPointer must specify exactly one target UUID among "
                "analytical_run_id, forecast_registration_id, dataset_id, or assertion_id."
            )
        return self


class AnchoredTextRun(StrictContractModel):
    """Factual prose segment strictly anchored to verified assertions, spans, or run metrics."""

    segment_id: str = Field(min_length=1, max_length=128)
    min_disclosure_depth: DisclosureDepth = DisclosureDepth.SUMMARY
    template_text: str = Field(min_length=1)
    assertion_ids: tuple[UUID, ...] = ()
    evidence_span_ids: tuple[UUID, ...] = ()
    metric_tokens: tuple[MetricTokenPointer, ...] = ()
    epistemic_status: EpistemicBadge

    @model_validator(mode="after")
    def enforce_grounding_and_placeholder_parity(self) -> AnchoredTextRun:
        if not (self.assertion_ids or self.evidence_span_ids or self.metric_tokens):
            raise ValueError(
                f"AnchoredTextRun {self.segment_id!r} must cite at least one verified "
                "assertion_id, evidence_span_id, or metric_token."
            )

        token_keys = [m.token_key for m in self.metric_tokens]
        if len(set(token_keys)) != len(token_keys):
            raise ValueError(
                f"AnchoredTextRun {self.segment_id!r} contains duplicate metric token_key entries."
            )

        all_mustaches = _ANY_MUSTACHE_RE.findall(self.template_text)
        valid_placeholders = _METRIC_PLACEHOLDER_RE.findall(self.template_text)
        if len(all_mustaches) != len(valid_placeholders):
            raise ValueError(
                f"AnchoredTextRun {self.segment_id!r} contains malformed template syntax; "
                "only {{metric:<token_key>}} placeholders are permitted."
            )

        declared_set = set(token_keys)
        referenced_set = set(valid_placeholders)
        missing_declarations = referenced_set - declared_set
        if missing_declarations:
            raise ValueError(
                f"AnchoredTextRun {self.segment_id!r} references undeclared metric token(s): "
                f"{sorted(missing_declarations)}"
            )
        return self


# ---------------------------------------------------------------------------
# 2. SEMANTIC GRAMMAR-OF-GRAPHICS & EPISTEMIC VIEW BLOCKS (AESTHETIC-FREE)
# ---------------------------------------------------------------------------


class ChannelEncoding(StrictContractModel):
    """Aesthetic-free semantic encoding of a verified column onto a visual channel."""

    field: str = Field(min_length=1, max_length=64)
    semantic_type: ChannelSemanticType
    unit_label: str | None = None
    denominator_note: str | None = None

    @field_validator("field")
    @classmethod
    def validate_field_identifier(cls, value: str) -> str:
        if not _IDENTIFIER_RE.match(value):
            raise ValueError(f"Invalid ChannelEncoding field identifier: {value!r}")
        return value


class GrammarVisualBlock(StrictContractModel):
    """Covers Chronological, Spatial, Statistical/Causal, and Forecast/Bounds visual views."""

    block_type: Literal["grammar_visual"] = "grammar_visual"
    block_id: str = Field(min_length=1, max_length=128)
    min_disclosure_depth: DisclosureDepth = DisclosureDepth.SUMMARY
    modality: Literal[
        QueryModality.CHRONOLOGICAL,
        QueryModality.SPATIAL,
        QueryModality.STATISTICAL_CAUSAL,
        QueryModality.FORECAST_OR_ABSTENTION,
    ]
    title_semantic: str = Field(min_length=1)
    data_binding_id: str = Field(min_length=1)
    mark_intent: MarkIntent
    encodings: dict[ChannelName, ChannelEncoding] = Field(min_length=1)
    uncertainty_semantics: UncertaintySemantics
    forbid_central_point_line: bool = False
    sensitivity_parameter_field: str | None = None
    emits_selection_ids: tuple[str, ...] = ()

    @model_validator(mode="after")
    def enforce_manski_no_central_line_invariant(self) -> GrammarVisualBlock:
        is_manski = (
            self.uncertainty_semantics
            == UncertaintySemantics.PARTIAL_IDENTIFICATION_MANSKI_BOUNDS
            or self.mark_intent == "manski_bounds_bracket"
        )
        if is_manski and not self.forbid_central_point_line:
            raise ValueError(
                f"GrammarVisualBlock {self.block_id!r} uses Manski partial-identification bounds "
                "and MUST set forbid_central_point_line=True to prevent midpoint/Gaussian illusion."
            )
        if self.mark_intent == "manski_bounds_bracket" and "y" in self.encodings:
            raise ValueError(
                f"GrammarVisualBlock {self.block_id!r} with mark_intent='manski_bounds_bracket' "
                "must encode 'y_lower' and 'y_upper' rather than a central 'y' point series."
            )
        return self


class RelationalSubgraphBlock(StrictContractModel):
    """Covers typed institutional/legal/actor lineage and falsifiable connection subgraphs."""

    block_type: Literal["relational_subgraph"] = "relational_subgraph"
    block_id: str = Field(min_length=1, max_length=128)
    min_disclosure_depth: DisclosureDepth = DisclosureDepth.SUMMARY
    title_semantic: str = Field(min_length=1)
    data_binding_id: str = Field(min_length=1)
    max_verified_hops: int = Field(ge=1, le=4)
    allowed_connection_classes: tuple[ConnectionClassLiteral, ...] = Field(min_length=1)
    require_edge_evidence_counts: bool = True
    require_contrast_and_negative_controls: bool = True


class EvidentiaryDisputeBlock(StrictContractModel):
    """First-class representation of contested claims and conflicting primary witnesses."""

    block_type: Literal["evidentiary_dispute"] = "evidentiary_dispute"
    block_id: str = Field(min_length=1, max_length=128)
    min_disclosure_depth: DisclosureDepth = DisclosureDepth.SUMMARY
    focal_question: str = Field(min_length=1)
    data_binding_id: str = Field(min_length=1)
    competing_assertion_ids: tuple[UUID, ...] = Field(min_length=2)
    comparison_axes: tuple[DisputeComparisonAxis, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def enforce_distinct_competing_assertions(self) -> EvidentiaryDisputeBlock:
        if len(set(self.competing_assertion_ids)) < 2:
            raise ValueError(
                "EvidentiaryDisputeBlock requires at least 2 distinct competing_assertion_ids."
            )
        return self


class AbstentionDiagnosticBlock(StrictContractModel):
    """Methodological abstention diagnostic returned when ForecastEligibilityGate blocks projection."""

    block_type: Literal["abstention_diagnostic"] = "abstention_diagnostic"
    block_id: str = Field(min_length=1, max_length=128)
    min_disclosure_depth: DisclosureDepth = DisclosureDepth.SUMMARY
    failed_gate: FailedGateCode
    requested_target_description: str = Field(min_length=1)
    formal_obstruction_summary: AnchoredTextRun
    fallback_bounds_block_id: str | None = None
    unlock_requirements: tuple[str, ...] = Field(min_length=1)


ViewBlock = Annotated[
    GrammarVisualBlock
    | RelationalSubgraphBlock
    | EvidentiaryDisputeBlock
    | AbstentionDiagnosticBlock,
    Field(discriminator="block_type"),
]


class CrossViewSelection(StrictContractModel):
    """Declarative Mosaic/Vega-Lite-style interaction coupling across views."""

    selection_id: str = Field(min_length=1, max_length=128)
    trigger_kind: Literal[
        "temporal_brush",
        "entity_focus",
        "spatial_region_select",
        "sensitivity_slider",
    ]
    source_block_id: str = Field(min_length=1)
    target_block_ids: tuple[str, ...] = Field(min_length=1)
    bound_field: str = Field(min_length=1)

    @field_validator("bound_field")
    @classmethod
    def validate_bound_field_identifier(cls, value: str) -> str:
        if not _IDENTIFIER_RE.match(value):
            raise ValueError(f"Invalid CrossViewSelection bound_field identifier: {value!r}")
        return value


class LineageFreshnessManifest(StrictContractModel):
    """Exposes Universal Lineage DAG freshness and invalidation triggers transparently."""

    merkle_lineage_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    overall_freshness: FreshnessStatus
    stale_upstream_triggers: tuple[str, ...] = ()
    revalidation_job_id: UUID | None = None


class UnderstandingPlan(StrictContractModel):
    """Top-level Public Interaction & Generative Understanding Contract (`v1`)."""

    contract_version: Literal["sonderance.understanding_plan.v1"] = (
        "sonderance.understanding_plan.v1"
    )
    plan_id: UUID
    edition_tag: str = Field(min_length=1, max_length=64)
    generated_at: datetime
    planner_mode: Literal["llm_verified_compiler", "deterministic_template_compiler"]
    primary_modality: QueryModality
    active_disclosure_depth: DisclosureDepth
    epistemic_headline_badge: EpistemicBadge
    layout_intent: LayoutIntent
    lineage_manifest: LineageFreshnessManifest
    data_bindings: tuple[DataBindingRef, ...] = ()
    narrative_runs: tuple[AnchoredTextRun, ...] = Field(min_length=1)
    view_blocks: tuple[ViewBlock, ...] = Field(min_length=1)
    interactions: tuple[CrossViewSelection, ...] = ()
    query_text: str | None = None
    synthesis_ark_id: str | None = None

    @model_validator(mode="after")
    def enforce_internal_plan_topology(self) -> UnderstandingPlan:
        binding_ids = [b.binding_id for b in self.data_bindings]
        if len(set(binding_ids)) != len(binding_ids):
            raise ValueError("Duplicate binding_id detected in UnderstandingPlan.data_bindings.")
        binding_set = set(binding_ids)

        segment_ids = [s.segment_id for s in self.narrative_runs]
        if len(set(segment_ids)) != len(segment_ids):
            raise ValueError("Duplicate segment_id detected in UnderstandingPlan.narrative_runs.")

        block_ids = [blk.block_id for blk in self.view_blocks]
        if len(set(block_ids)) != len(block_ids):
            raise ValueError("Duplicate block_id detected in UnderstandingPlan.view_blocks.")
        block_set = set(block_ids)

        for blk in self.view_blocks:
            if isinstance(
                blk, (GrammarVisualBlock, RelationalSubgraphBlock, EvidentiaryDisputeBlock)
            ):
                if blk.data_binding_id not in binding_set:
                    raise ValueError(
                        f"ViewBlock {blk.block_id!r} references unknown data_binding_id "
                        f"{blk.data_binding_id!r}."
                    )
            elif (
                isinstance(blk, AbstentionDiagnosticBlock)
                and blk.fallback_bounds_block_id is not None
                and blk.fallback_bounds_block_id not in block_set
            ):
                raise ValueError(
                    f"AbstentionDiagnosticBlock {blk.block_id!r} references unknown "
                    f"fallback_bounds_block_id {blk.fallback_bounds_block_id!r}."
                )

        selection_ids = [sel.selection_id for sel in self.interactions]
        if len(set(selection_ids)) != len(selection_ids):
            raise ValueError("Duplicate selection_id detected in UnderstandingPlan.interactions.")

        for sel in self.interactions:
            if sel.source_block_id not in block_set:
                raise ValueError(
                    f"CrossViewSelection {sel.selection_id!r} references unknown "
                    f"source_block_id {sel.source_block_id!r}."
                )
            missing_targets = [t for t in sel.target_block_ids if t not in block_set]
            if missing_targets:
                raise ValueError(
                    f"CrossViewSelection {sel.selection_id!r} references unknown "
                    f"target_block_ids: {missing_targets}"
                )

        return self


# ---------------------------------------------------------------------------
# 3. DETERMINISTICALLY RESOLVED RESPONSE ENVELOPE
# ---------------------------------------------------------------------------


class ResolvedNarrativeSegment(StrictContractModel):
    """Interpolated factual narrative segment filtered to the active DisclosureDepth."""

    segment_id: str
    min_disclosure_depth: DisclosureDepth
    rendered_text: str
    resolved_metrics: dict[str, float | int | str] = Field(default_factory=dict)
    assertion_arks: tuple[str, ...] = ()
    evidence_span_arks: tuple[str, ...] = ()
    artifact_arks: tuple[str, ...] = ()
    epistemic_status: EpistemicBadge


class ResolvedDataSlice(StrictContractModel):
    """Deterministically materialized, checksummed tabular or graph slice for a DataBindingRef."""

    binding_id: str
    source_kind: DataBindingSourceKind
    target_artifact_id: UUID
    source_content_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    slice_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    columns: tuple[str, ...]
    row_count: int = Field(ge=0)
    rows: tuple[dict[str, Any], ...]


class RawEvidenceWitness(StrictContractModel):
    """Primary-source witness selector envelope unlocked strictly at `DisclosureDepth.RAW_EVIDENCE`."""

    evidence_span_id: UUID
    span_ark_id: str
    source_ark_id: str
    source_title: str
    source_uri: str
    copyright_status_uri: str
    exact_quote: str
    char_start: int | None = None
    char_end: int | None = None
    iiif_canvas_uri: str | None = None
    iiif_xywh: str | None = None
    span_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_content_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class FreshnessBanner(StrictContractModel):
    """Live dependency freshness banner warning readers when upstream evidence/runs changed."""

    status: FreshnessStatus
    warning_active: bool = False
    banner_message: str | None = None
    stale_upstream_arks: tuple[str, ...] = ()


class ResolvedUnderstandingResponse(StrictContractModel):
    """Complete verified UnderstandingPlan + interpolated text + checksummed data slices."""

    requested_depth: DisclosureDepth
    plan: UnderstandingPlan
    freshness_banner: FreshnessBanner
    visible_narrative_segments: tuple[ResolvedNarrativeSegment, ...]
    visible_view_blocks: tuple[ViewBlock, ...]
    visible_interactions: tuple[CrossViewSelection, ...]
    resolved_data_slices: dict[str, ResolvedDataSlice]
    raw_evidence_witnesses: tuple[RawEvidenceWitness, ...] = ()
    response_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
