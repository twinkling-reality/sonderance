"""Deterministic scalar metric resolution and AnchoredTextRun interpolation."""

from __future__ import annotations

import math
import re
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.epistemic import EvidenceStance
from sonderance.kernel.lineage import count_independent_provenance_chains
from sonderance.kernel.models import (
    AnalyticalRun,
    Assertion,
    AssertionEvidenceLink,
    AssertionRevision,
    EvidenceSpan,
    ForecastRegistration,
    SourceArtifact,
    StatisticalDataset,
)
from sonderance.understanding.compiler.guards import (
    _check_synthetic_guard,
    _is_assertion_usable,
    _is_source_usable,
)
from sonderance.understanding.compiler.types import (
    _METRIC_TOKEN_SUB_RE,
    PlanVerificationError,
)
from sonderance.understanding.contracts import (
    AnchoredTextRun,
    FreshnessStatus,
    MetricTokenPointer,
)


def _coerce_scalar_metric(value: Any, *, label: str) -> float | int | str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise PlanVerificationError(f"Metric {label!r} is non-finite ({value!r}).")
        return value
    if isinstance(value, str):
        return value
    raise PlanVerificationError(
        f"Metric {label!r} resolved to non-scalar type {type(value).__name__}."
    )


def _lookup_nested_key(mapping: dict[str, Any], dotted_key: str) -> tuple[bool, Any]:
    if dotted_key in mapping:
        return True, mapping[dotted_key]
    current: Any = mapping
    for part in dotted_key.split("."):
        if isinstance(current, dict) and part in current:
            current = current[part]
        else:
            return False, None
    return True, current


def compute_analytical_run_derived_metrics(run: AnalyticalRun) -> dict[str, float | int | str]:
    """Compute deterministic scalar summary metrics from an AnalyticalRun's verified JSON columns."""
    estimates = run.estimates_json or {}
    uncertainty = run.uncertainty_json or {}
    diagnostics = run.diagnostics_json or {}
    sensitivity = run.sensitivity_json or {}

    derived: dict[str, float | int | str] = {
        "random_seed": run.random_seed,
        "code_version": run.code_version,
        "epistemic_rung": run.epistemic_rung,
        "method_family": run.method_family,
    }

    # Spatial Moran's I / Anselin LISA summaries
    lisa_units = estimates.get("lisa_units")
    if isinstance(lisa_units, list):
        derived["lisa_unit_count"] = len(lisa_units)
    cluster_counts = estimates.get("cluster_counts")
    if isinstance(cluster_counts, dict):
        sig_total = 0
        hh_total = 0
        ll_total = 0
        for raw_k, raw_v in cluster_counts.items():
            if not isinstance(raw_v, (int, float)) or isinstance(raw_v, bool):
                continue
            k_norm = str(raw_k).strip().lower().replace("_", " ").replace("-", " ")
            count_val = int(raw_v)
            if "not significant" not in k_norm and k_norm != "ns":
                sig_total += count_val
            if k_norm in {"hh", "high high"}:
                hh_total += count_val
            elif k_norm in {"ll", "low low"}:
                ll_total += count_val
        derived["cluster_counts_significant"] = sig_total
        derived["cluster_counts_high_high"] = hh_total
        derived["cluster_counts_low_low"] = ll_total
    island_units = diagnostics.get("island_units")
    if isinstance(island_units, list):
        derived["island_unit_count"] = len(island_units)

    # PELT structural breaks summaries
    attr_breaks = estimates.get("attributed_breaks")
    if isinstance(attr_breaks, list):
        derived["attributed_break_count"] = len(attr_breaks)
        artifact_count = 0
        for item in attr_breaks:
            if isinstance(item, dict):
                cls_val = str(
                    item.get("attribution")
                    or item.get("classification")
                    or item.get("break_attribution")
                    or ""
                ).upper()
                if "ARTIFACT" in cls_val or "MEASUREMENT" in cls_val or "COVERAGE" in cls_val:
                    artifact_count += 1
        derived["measurement_artifact_break_count"] = artifact_count
        if attr_breaks and isinstance(attr_breaks[0], dict):
            lead = attr_breaks[0]
            period_val = lead.get("period", lead.get("break_period", lead.get("year")))
            if isinstance(period_val, (int, float, str)) and not isinstance(period_val, bool):
                derived["lead_break_period"] = period_val
            cls_lead = (
                lead.get("attribution")
                or lead.get("classification")
                or lead.get("break_attribution")
            )
            if isinstance(cls_lead, str) and cls_lead:
                derived["lead_break_classification"] = cls_lead

    # Callaway-Sant'Anna DiD + HonestDiD + Cinelli-Hazlett summaries
    event_study = estimates.get("event_study")
    if isinstance(event_study, list):
        derived["event_study_horizon_count"] = len(event_study)
    honest_did = sensitivity.get("honest_did")
    if isinstance(honest_did, dict):
        m_star = honest_did.get("breakdown_m_star")
        if (
            isinstance(m_star, (int, float))
            and not isinstance(m_star, bool)
            and math.isfinite(float(m_star))
        ):
            derived["honest_did_breakdown_m_star"] = round(float(m_star), 4)
        grid = (
            honest_did.get("grid")
            or honest_did.get("m_grid")
            or honest_did.get("sensitivity_grid")
            or honest_did.get("points")
        )
        if isinstance(grid, list) and grid:
            m_vals = [
                float(pt["m_value"])
                for pt in grid
                if isinstance(pt, dict)
                and isinstance(pt.get("m_value"), (int, float))
                and not isinstance(pt.get("m_value"), bool)
            ]
            if m_vals:
                derived["honest_did_m_grid_max"] = round(max(m_vals), 4)
    ovb = sensitivity.get("cinelli_hazlett_ovb")
    if isinstance(ovb, dict):
        rv_q = ovb.get("rv_q")
        if (
            isinstance(rv_q, (int, float))
            and not isinstance(rv_q, bool)
            and math.isfinite(float(rv_q))
        ):
            derived["cinelli_hazlett_rv_q"] = round(float(rv_q), 4)

    # HRDAG MSE capture-recapture summaries
    comp = estimates.get("completeness_estimate")
    if isinstance(comp, (int, float)) and not isinstance(comp, bool) and math.isfinite(float(comp)):
        derived["completeness_pct"] = round(
            float(comp) * 100.0 if float(comp) <= 1.0 else float(comp), 1
        )

    # Empirical Bayes shrinkage summaries
    eb_units = estimates.get("units")
    if isinstance(eb_units, list):
        derived["unit_count"] = len(eb_units)
    crude_var = diagnostics.get("crude_rate_variance")
    shrunk_var = diagnostics.get("shrunk_rate_variance")
    if (
        isinstance(crude_var, (int, float))
        and isinstance(shrunk_var, (int, float))
        and not isinstance(crude_var, bool)
        and not isinstance(shrunk_var, bool)
        and float(crude_var) > 0.0
    ):
        derived["variance_reduction_pct"] = round(
            (1.0 - float(shrunk_var) / float(crude_var)) * 100.0, 1
        )

    # Manski bounds sensitivity grid
    rep_grid = sensitivity.get("reporting_sensitivity_grid")
    if isinstance(rep_grid, list):
        derived["gamma_grid_count"] = len(rep_grid)
    p_obs_raw = estimates.get("p_observed")
    if (
        isinstance(p_obs_raw, (int, float))
        and not isinstance(p_obs_raw, bool)
        and math.isfinite(float(p_obs_raw))
    ):
        p_obs = float(p_obs_raw)
        derived["p_observed_pct"] = round(p_obs * 100.0 if p_obs <= 1.0 else p_obs, 1)
    cl_raw = uncertainty.get("confidence_level")
    if (
        isinstance(cl_raw, (int, float))
        and not isinstance(cl_raw, bool)
        and math.isfinite(float(cl_raw))
    ):
        cl = float(cl_raw)
        derived["confidence_level_pct"] = round(cl * 100.0 if cl <= 1.0 else cl, 1)

    return derived


def compute_dataset_parquet_metrics(
    ds: StatisticalDataset,
    cas: ContentAddressedStore | None,
) -> dict[str, float | int | str]:
    """Compute deterministic scalar summary metrics from a verified CAS Parquet dataset."""
    if cas is None or not ds.parquet_sha256:
        return {}
    try:
        table = cas.read_parquet_table(ds.parquet_sha256)
    except Exception:
        return {}
    rows = table.to_pylist()
    if not rows:
        return {}

    derived: dict[str, float | int | str] = {}
    cols = set(rows[0].keys())

    # 1. Dual-modality FBI UCR/NIBRS vs BJS NCVS national panel metrics
    if "fbi_initial_coverage_share" in cols and "year" in cols:
        cov_2021_vals = [
            float(r["fbi_initial_coverage_share"])
            for r in rows
            if r.get("year") == 2021 and r.get("fbi_initial_coverage_share") is not None
        ]
        if cov_2021_vals:
            derived["nibrs_2021_coverage_pct"] = round(cov_2021_vals[0] * 100.0, 1)
    if "ncvs_estimated_hate_victimizations" in cols and "fbi_initial_release_incidents" in cols:
        ratios = [
            float(r["ncvs_estimated_hate_victimizations"])
            / float(r["fbi_initial_release_incidents"])
            for r in rows
            if r.get("ncvs_estimated_hate_victimizations") is not None
            and r.get("fbi_initial_release_incidents") is not None
            and float(r["fbi_initial_release_incidents"]) > 0.0
        ]
        if ratios:
            derived["mean_ncvs_fbi_ratio"] = round(sum(ratios) / len(ratios), 1)
    if "ncvs_police_nonreporting_share" in cols:
        nonrep = [
            float(r["ncvs_police_nonreporting_share"])
            for r in rows
            if r.get("ncvs_police_nonreporting_share") is not None
        ]
        if nonrep:
            derived["mean_ncvs_nonreporting_pct"] = round((sum(nonrep) / len(nonrep)) * 100.0, 1)

    # 2. 50-state + D.C. spatial NIBRS coverage panel metrics
    if "nibrs_2021_coverage_share" in cols:
        s21 = [
            float(r["nibrs_2021_coverage_share"])
            for r in rows
            if r.get("nibrs_2021_coverage_share") is not None
        ]
        if s21:
            derived["min_state_nibrs_2021_pct"] = round(min(s21) * 100.0, 1)
            derived["mean_state_nibrs_2021_pct"] = round((sum(s21) / len(s21)) * 100.0, 1)
            derived.setdefault("nibrs_2021_coverage_pct", derived["mean_state_nibrs_2021_pct"])
    if "nibrs_2024_coverage_share" in cols:
        s24 = [
            float(r["nibrs_2024_coverage_share"])
            for r in rows
            if r.get("nibrs_2024_coverage_share") is not None
        ]
        if s24:
            derived["mean_state_nibrs_2024_pct"] = round((sum(s24) / len(s24)) * 100.0, 1)
    if "state_abbr" in cols:
        derived["jurisdiction_count"] = len(
            {str(r["state_abbr"]) for r in rows if r.get("state_abbr")}
        )
    elif "unit_id" in cols:
        derived["jurisdiction_count"] = len(
            {str(r["unit_id"]) for r in rows if r.get("unit_id")}
        )
    if "episode_slug" in cols:
        derived["episode_count"] = len(
            {str(r["episode_slug"]) for r in rows if r.get("episode_slug")}
        )

    return derived


def _resolve_metric_pointer(
    session: Session,
    ptr: MetricTokenPointer,
    *,
    caller_communities: set[str],
    caller_roles: set[str],
    allow_synthetic: bool,
    cas: ContentAddressedStore | None = None,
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
        builtin_run = compute_analytical_run_derived_metrics(run)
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
            "temporal_coverage_edtf": ds.temporal_coverage_edtf or "unspecified",
            "unit_of_analysis": ds.unit_of_analysis,
            "source_modality": ds.source_modality,
        }
        if ptr.metric_name in ds_metrics:
            return _coerce_scalar_metric(
                ds_metrics[ptr.metric_name], label=f"{ds.ark_id}:{ptr.metric_name}"
            )
        parquet_metrics = compute_dataset_parquet_metrics(ds, cas)
        if ptr.metric_name in parquet_metrics:
            return _coerce_scalar_metric(
                parquet_metrics[ptr.metric_name], label=f"{ds.ark_id}:{ptr.metric_name}"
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
    cas: ContentAddressedStore | None = None,
) -> tuple[str, dict[str, float | int | str]]:
    resolved: dict[str, float | int | str] = {}
    for ptr in run.metric_tokens:
        resolved[ptr.token_key] = _resolve_metric_pointer(
            session,
            ptr,
            caller_communities=caller_communities,
            caller_roles=caller_roles,
            allow_synthetic=allow_synthetic,
            cas=cas,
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
