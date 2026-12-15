"""Deterministic slice resolver, live freshness evaluation, and L0-L3 progressive disclosure."""

from __future__ import annotations

from collections import deque
from typing import Any
from uuid import UUID

import duckdb
from sqlalchemy import select
from sqlalchemy.orm import Session

from sonderance.config import get_settings
from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.epistemic import EvidenceStance
from sonderance.kernel.ids import canonical_sha256
from sonderance.kernel.lineage import count_independent_provenance_chains
from sonderance.kernel.models import (
    AnalyticalRun,
    Assertion,
    AssertionEvidenceLink,
    AssertionRevision,
    ConnectionHypothesisRecord,
    Entity,
    EvidenceSpan,
    ForecastRegistration,
    HistoricalRelationship,
    LineageEdge,
    LineageNode,
    Place,
    PlaceLocation,
    SourceArtifact,
    StatisticalDataset,
    SynthesisArtifact,
)
from sonderance.understanding.compiler.guards import (
    _is_assertion_usable,
    _is_entity_usable,
    _is_source_usable,
    _published_assertions_for_entity_or_corpus,
)
from sonderance.understanding.compiler.hashing import _compute_binding_target_sha256
from sonderance.understanding.compiler.metrics import _interpolate_text_run
from sonderance.understanding.compiler.types import (
    _SAFE_COL_IDENT_RE,
    PlanVerificationError,
)
from sonderance.understanding.compiler.verifier import verify_understanding_plan
from sonderance.understanding.contracts import (
    AbstentionDiagnosticBlock,
    CrossViewSelection,
    DataBindingRef,
    DisclosureDepth,
    EvidentiaryDisputeBlock,
    FilterPredicate,
    FreshnessBanner,
    FreshnessStatus,
    LineageFreshnessManifest,
    RawEvidenceWitness,
    RelationalSubgraphBlock,
    ResolvedDataSlice,
    ResolvedNarrativeSegment,
    ResolvedUnderstandingResponse,
    UnderstandingPlan,
    ViewBlock,
)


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
            cas=cas,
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
        artifact_ark_list: list[str] = []
        seen_artifact_arks: set[str] = set()
        candidate_arks: list[str] = []
        linked_ds_ids: list[UUID] = []
        for ptr in run.metric_tokens:
            if ptr.analytical_run_id is not None:
                ar = session.get(AnalyticalRun, ptr.analytical_run_id)
                if ar is not None:
                    candidate_arks.append(ar.ark_id)
                    ds_obj = session.get(StatisticalDataset, ar.dataset_id)
                    if ds_obj is not None:
                        candidate_arks.append(ds_obj.ark_id)
                        linked_ds_ids.append(ds_obj.id)
            elif ptr.dataset_id is not None:
                ds_obj = session.get(StatisticalDataset, ptr.dataset_id)
                if ds_obj is not None:
                    candidate_arks.append(ds_obj.ark_id)
                    linked_ds_ids.append(ds_obj.id)
            elif ptr.forecast_registration_id is not None:
                fc_obj = session.get(ForecastRegistration, ptr.forecast_registration_id)
                if fc_obj is not None:
                    candidate_arks.append(fc_obj.ark_id)
                    ds_obj = session.get(StatisticalDataset, fc_obj.dataset_id)
                    if ds_obj is not None:
                        candidate_arks.append(ds_obj.ark_id)
                        linked_ds_ids.append(ds_obj.id)
        if linked_ds_ids:
            ds_nodes = session.scalars(
                select(LineageNode).where(
                    LineageNode.node_kind == "DATASET",
                    LineageNode.object_id.in_(linked_ds_ids),
                )
            ).all()
            if ds_nodes:
                ds_node_ids = [n.id for n in ds_nodes]
                up_edges = session.scalars(
                    select(LineageEdge).where(LineageEdge.downstream_node_id.in_(ds_node_ids))
                ).all()
                up_node_ids = [e.upstream_node_id for e in up_edges]
                if up_node_ids:
                    for up_node in session.scalars(
                        select(LineageNode).where(
                            LineageNode.id.in_(up_node_ids),
                            LineageNode.node_kind == "SOURCE",
                        )
                    ).all():
                        src_obj = session.get(SourceArtifact, up_node.object_id)
                        if src_obj is not None:
                            s_ok, _ = _is_source_usable(
                                session,
                                src_obj,
                                caller_communities=comms,
                                caller_roles=roles,
                                allow_synthetic=syn_ok,
                            )
                            if s_ok:
                                candidate_arks.append(src_obj.ark_id)
        for cand_ark in candidate_arks:
            if cand_ark and cand_ark not in seen_artifact_arks:
                seen_artifact_arks.add(cand_ark)
                artifact_ark_list.append(cand_ark)

        visible_segments.append(
            ResolvedNarrativeSegment(
                segment_id=run.segment_id,
                min_disclosure_depth=run.min_disclosure_depth,
                rendered_text=rendered_text,
                resolved_metrics=resolved_metrics,
                assertion_arks=asrt_arks,
                evidence_span_arks=span_arks,
                artifact_arks=tuple(artifact_ark_list),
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
                cas=cas,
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

