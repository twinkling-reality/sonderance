"""Per-modality UnderstandingPlan v1 builders (chronological, spatial, relational, dispute, causal, forecast)."""

from __future__ import annotations

from sqlalchemy.orm import Session

from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.models import (
    Assertion,
    AssertionRevision,
    StatisticalDataset,
)
from sonderance.understanding.compiler.enrichment import (
    _append_cross_modal_case_context,
    _append_entity_classification_and_r3_runs,
    _append_named_entity_r3_context_if_matched,
    _first_usable_span_ids,
)
from sonderance.understanding.compiler.guards import (
    _check_synthetic_guard,
    _is_assertion_usable,
    _published_assertions_for_entity_or_corpus,
)
from sonderance.understanding.compiler.hashing import _compute_binding_target_sha256
from sonderance.understanding.compiler.lexicons import (
    _badge_for_evidentiary_status,
    _normalize_failed_gate,
)
from sonderance.understanding.compiler.quantitative_narrative import (
    build_quantitative_narrative_runs,
    populate_run_and_dataset_context,
)
from sonderance.understanding.compiler.resolver import _extract_analytical_run_rows
from sonderance.understanding.compiler.retrieval import (
    _select_analytical_run,
    _select_anchor_entity,
    _select_explicit_named_entity,
    _select_forecast_registration,
)
from sonderance.understanding.compiler.types import (
    ModalityBuildContext,
    PlanVerificationError,
    UnderstandingQuery,
)
from sonderance.understanding.contracts import (
    AbstentionDiagnosticBlock,
    AnchoredTextRun,
    ChannelEncoding,
    CrossViewSelection,
    DataBindingRef,
    DisclosureDepth,
    EpistemicBadge,
    EvidentiaryDisputeBlock,
    FilterPredicate,
    GrammarVisualBlock,
    MetricTokenPointer,
    QueryModality,
    RelationalSubgraphBlock,
    UncertaintySemantics,
)


def _load_usable_focal_dataset(
    session: Session,
    q: UnderstandingQuery,
    *,
    syn_ok: bool,
) -> StatisticalDataset | None:
    if q.focal_dataset_id is None:
        return None
    ds = session.get(StatisticalDataset, q.focal_dataset_id)
    if ds is None:
        raise PlanVerificationError(
            f"Focal StatisticalDataset {q.focal_dataset_id} does not exist."
        )
    syn_err = _check_synthetic_guard(
        allow_synthetic=syn_ok,
        record_label=f"StatisticalDataset {ds.ark_id}",
        record_id=ds.id,
        is_synthetic_flag=ds.is_synthetic,
    )
    if syn_err:
        raise PlanVerificationError(syn_err)
    return ds


def build_chronological_plan(
    session: Session,
    q: UnderstandingQuery,
    *,
    comms: set[str],
    roles: set[str],
    syn_ok: bool,
    cas: ContentAddressedStore | None,
) -> ModalityBuildContext:
    """Compile a CHRONOLOGICAL UnderstandingPlan context."""
    ctx = ModalityBuildContext()
    if q.focal_entity_id is None and (
        q.focal_analytical_run_id is not None or q.focal_dataset_id is not None
    ):
        run = _select_analytical_run(session, q, syn_ok=syn_ok)
        ds = (
            session.get(StatisticalDataset, run.dataset_id)
            if run is not None
            else _load_usable_focal_dataset(session, q, syn_ok=syn_ok)
        )
        if ds is None:
            raise PlanVerificationError(
                "Cannot compile dataset/run-first chronological plan: StatisticalDataset missing."
            )
        populate_run_and_dataset_context(
            session,
            ctx=ctx,
            ds=ds,
            run=run,
            modality=QueryModality.CHRONOLOGICAL,
            comms=comms,
            roles=roles,
            syn_ok=syn_ok,
            cas=cas,
            run_binding_id="analytical_run_estimates",
            primary_block_id="blk_stat_primary",
            segment_prefix="seg_stat",
        )
        _append_named_entity_r3_context_if_matched(
            session,
            q,
            comms=comms,
            roles=roles,
            syn_ok=syn_ok,
            narrative_runs=ctx.narrative_runs,
            upstream_specs=ctx.upstream_specs,
        )
        return ctx

    upstream_specs = ctx.upstream_specs
    bindings = ctx.bindings
    narrative_runs = ctx.narrative_runs
    view_blocks = ctx.view_blocks
    interactions = ctx.interactions
    ent = _select_anchor_entity(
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
    span_ids = _first_usable_span_ids(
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
    ctx.layout_intent = "single_focus_with_caveats"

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
    _append_entity_classification_and_r3_runs(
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
    _append_cross_modal_case_context(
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

    if q.focal_analytical_run_id is not None:
        linked_run = _select_analytical_run(session, q, syn_ok=syn_ok)
        if linked_run is not None:
            linked_ds = session.get(StatisticalDataset, linked_run.dataset_id)
            if linked_ds is not None:
                linked_segs, _ = build_quantitative_narrative_runs(
                    linked_run,
                    linked_ds,
                    cas=cas,
                    segment_prefix="seg_linked_run",
                )
                narrative_runs.extend(linked_segs)
                upstream_specs.append(
                    (
                        "DATASET",
                        linked_ds.id,
                        linked_ds.ark_id,
                        linked_ds.parquet_sha256,
                        "LINKED_QUANTITATIVE_DATASET",
                    )
                )
                upstream_specs.append(
                    (
                        "ANALYTICAL_RUN",
                        linked_run.id,
                        linked_run.ark_id,
                        linked_run.canonical_sha256,
                        "LINKED_QUANTITATIVE_RUN",
                    )
                )

    ctx.badge = badge
    return ctx


def build_spatial_plan(
    session: Session,
    q: UnderstandingQuery,
    *,
    comms: set[str],
    roles: set[str],
    syn_ok: bool,
    cas: ContentAddressedStore | None,
) -> ModalityBuildContext:
    """Compile a SPATIAL UnderstandingPlan context."""
    ctx = ModalityBuildContext()

    # Dataset-first / run-first spatial synthesis (zero Rock Springs entity fallback)
    if q.focal_entity_id is None:
        explicit_spatial_quant = (
            q.focal_analytical_run_id is not None or q.focal_dataset_id is not None
        )
        matched_named_entity = (
            None
            if explicit_spatial_quant
            else _select_explicit_named_entity(
                session, q, comms=comms, roles=roles, syn_ok=syn_ok
            )
        )
        if explicit_spatial_quant or matched_named_entity is None:
            sp_run = _select_analytical_run(
                session,
                q,
                syn_ok=syn_ok,
                require_positive_match=not explicit_spatial_quant,
                min_score=0.0 if explicit_spatial_quant else 8.0,
            )
            sp_ds = (
                session.get(StatisticalDataset, sp_run.dataset_id)
                if sp_run is not None
                else _load_usable_focal_dataset(session, q, syn_ok=syn_ok)
            )
            if sp_ds is not None:
                populate_run_and_dataset_context(
                    session,
                    ctx=ctx,
                    ds=sp_ds,
                    run=sp_run,
                    modality=QueryModality.SPATIAL,
                    comms=comms,
                    roles=roles,
                    syn_ok=syn_ok,
                    cas=cas,
                    run_binding_id="spatial_analytical_run",
                    primary_block_id="blk_spatial_analytical_run",
                    segment_prefix="seg_spatial",
                )
                _append_named_entity_r3_context_if_matched(
                    session,
                    q,
                    comms=comms,
                    roles=roles,
                    syn_ok=syn_ok,
                    narrative_runs=ctx.narrative_runs,
                    upstream_specs=ctx.upstream_specs,
                )
                return ctx

    upstream_specs = ctx.upstream_specs
    bindings = ctx.bindings
    narrative_runs = ctx.narrative_runs
    view_blocks = ctx.view_blocks
    interactions = ctx.interactions
    ent = _select_anchor_entity(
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
    span_ids = _first_usable_span_ids(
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
    ctx.layout_intent = "coordinated_spatial_chronicle"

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
    _append_entity_classification_and_r3_runs(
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
        _select_analytical_run(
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

    ctx.badge = badge
    return ctx


def build_relational_plan(
    session: Session,
    q: UnderstandingQuery,
    *,
    comms: set[str],
    roles: set[str],
    syn_ok: bool,
    cas: ContentAddressedStore | None,
) -> ModalityBuildContext:
    """Compile a RELATIONAL UnderstandingPlan context."""
    ctx = ModalityBuildContext()
    upstream_specs = ctx.upstream_specs
    bindings = ctx.bindings
    narrative_runs = ctx.narrative_runs
    view_blocks = ctx.view_blocks
    ent = _select_anchor_entity(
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
    span_ids = _first_usable_span_ids(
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
    ctx.layout_intent = "relational_constellation_dossier"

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
    _append_entity_classification_and_r3_runs(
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
    _append_cross_modal_case_context(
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

    ctx.badge = badge
    return ctx


def build_evidentiary_dispute_plan(
    session: Session,
    q: UnderstandingQuery,
    *,
    comms: set[str],
    roles: set[str],
    syn_ok: bool,
    cas: ContentAddressedStore | None,
) -> ModalityBuildContext:
    """Compile an EVIDENTIARY_DISPUTE UnderstandingPlan context."""
    ctx = ModalityBuildContext()
    upstream_specs = ctx.upstream_specs
    bindings = ctx.bindings
    narrative_runs = ctx.narrative_runs
    view_blocks = ctx.view_blocks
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
    spans_a = _first_usable_span_ids(
        session, rev_a.id, comms=comms, roles=roles, syn_ok=syn_ok
    )
    spans_b = _first_usable_span_ids(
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
    ctx.layout_intent = "evidentiary_dispute_triptych"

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

    ctx.badge = badge
    return ctx


def build_statistical_causal_plan(
    session: Session,
    q: UnderstandingQuery,
    *,
    comms: set[str],
    roles: set[str],
    syn_ok: bool,
    cas: ContentAddressedStore | None,
) -> ModalityBuildContext:
    """Compile a STATISTICAL_CAUSAL UnderstandingPlan context."""
    ctx = ModalityBuildContext()
    run = _select_analytical_run(session, q, syn_ok=syn_ok)

    if run is not None:
        ds = session.get(StatisticalDataset, run.dataset_id)
        if ds is None:
            raise PlanVerificationError(
                f"AnalyticalRun {run.ark_id} references missing StatisticalDataset {run.dataset_id}."
            )
    else:
        ds = _load_usable_focal_dataset(session, q, syn_ok=syn_ok)
        if ds is None:
            raise PlanVerificationError(
                "Cannot compile statistical_causal plan: no valid AnalyticalRun or StatisticalDataset found."
            )

    populate_run_and_dataset_context(
        session,
        ctx=ctx,
        ds=ds,
        run=run,
        modality=QueryModality.STATISTICAL_CAUSAL,
        comms=comms,
        roles=roles,
        syn_ok=syn_ok,
        cas=cas,
        run_binding_id="analytical_run_estimates",
        primary_block_id="blk_stat_primary",
        segment_prefix="seg_stat",
    )
    _append_named_entity_r3_context_if_matched(
        session,
        q,
        comms=comms,
        roles=roles,
        syn_ok=syn_ok,
        narrative_runs=ctx.narrative_runs,
        upstream_specs=ctx.upstream_specs,
    )
    return ctx


def build_forecast_or_abstention_plan(
    session: Session,
    q: UnderstandingQuery,
    *,
    comms: set[str],
    roles: set[str],
    syn_ok: bool,
    cas: ContentAddressedStore | None,
) -> ModalityBuildContext:
    """Compile a FORECAST_OR_ABSTENTION UnderstandingPlan context."""
    ctx = ModalityBuildContext()
    upstream_specs = ctx.upstream_specs
    bindings = ctx.bindings
    narrative_runs = ctx.narrative_runs
    view_blocks = ctx.view_blocks
    interactions = ctx.interactions
    fc = _select_forecast_registration(session, q, syn_ok=syn_ok)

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
        ctx.layout_intent = "abstention_and_partial_bounds_brief"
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
        ctx.layout_intent = "single_focus_with_caveats"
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
    _append_named_entity_r3_context_if_matched(
        session,
        q,
        comms=comms,
        roles=roles,
        syn_ok=syn_ok,
        narrative_runs=narrative_runs,
        upstream_specs=upstream_specs,
    )

    ctx.badge = badge
    return ctx
