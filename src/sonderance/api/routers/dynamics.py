"""FastAPI domain router: dynamics."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from sonderance.api.deps import (
    AppStateContainer,
    get_cas,
    get_container,
    get_db_session,
)
from sonderance.api.routers._shared import check_immutable_etag, make_strong_etag
from sonderance.api.schemas import (
    HarmonizeCrosswalkRequest,
    RegisterDatasetRequest,
    RegisterForecastRequest,
    RegisterSpatialCrosswalkRequest,
    ScoreForecastRequest,
)
from sonderance.dynamics import (
    AnalyticalSpec,
    execute_analytical_run,
    materialize_catalog_analytical_runs,
    register_forecast_request,
    register_statistical_dataset,
    score_realized_forecast,
)
from sonderance.ingestion import (
    harmonize_dataset_via_crosswalk,
    register_spatial_crosswalk,
    select_applicable_census_taxonomy_breaks,
)
from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.models import (
    AnalyticalRun,
    ForecastRegistration,
    SpatialCrosswalk,
    SpatialCrosswalkWeight,
    StatisticalDataset,
)

router = APIRouter()


@router.post("/api/v1/dynamics/datasets", status_code=201)
def create_dataset_endpoint(
    req: RegisterDatasetRequest,
    session: Session = Depends(get_db_session),
    cas_store: ContentAddressedStore = Depends(get_cas),
    container: AppStateContainer = Depends(get_container),
) -> dict[str, Any]:
    ds = register_statistical_dataset(
        session,
        cas_store,
        slug=req.slug,
        version=req.version,
        title=req.title,
        unit_of_analysis=req.unit_of_analysis,
        universe_definition=req.universe_definition,
        denominator_methodology=req.denominator_methodology,
        temporal_coverage_edtf=req.temporal_coverage_edtf,
        geographic_scope=req.geographic_scope,
        source_modality=req.source_modality,
        missingness_regime=req.missingness_regime,
        known_measurement_breaks=req.known_measurement_breaks,
        license_uri=req.license_uri,
        rows=req.rows,
        is_synthetic=req.is_synthetic,
        source_uri=req.source_uri,
        allow_synthetic=container.settings.allow_synthetic_records,
    )
    return {
        "id": str(ds.id),
        "ark_id": ds.ark_id,
        "slug": ds.slug,
        "version": ds.version,
        "row_count": ds.row_count,
        "parquet_sha256": ds.parquet_sha256,
        "schema": ds.schema_json,
        "missingness_regime": ds.missingness_regime,
        "is_synthetic": ds.is_synthetic,
    }


@router.get("/api/v1/dynamics/datasets")
def list_datasets(session: Session = Depends(get_db_session)) -> dict[str, Any]:
    rows = session.scalars(
        select(StatisticalDataset).order_by(StatisticalDataset.created_at.desc())
    ).all()
    return {
        "count": len(rows),
        "items": [
            {
                "id": str(d.id),
                "ark_id": d.ark_id,
                "slug": d.slug,
                "version": d.version,
                "title": d.title,
                "unit_of_analysis": d.unit_of_analysis,
                "row_count": d.row_count,
                "parquet_sha256": d.parquet_sha256,
                "is_synthetic": d.is_synthetic,
            }
            for d in rows
        ],
    }


@router.get("/api/v1/dynamics/datasets/{dataset_id}", response_model=dict[str, Any])
def get_dataset(
    dataset_id: uuid.UUID,
    request: Request,
    response: Response,
    session: Session = Depends(get_db_session),
) -> Any:
    ds = session.get(StatisticalDataset, dataset_id)
    if ds is None:
        raise HTTPException(status_code=404, detail="StatisticalDataset not found")
    etag = make_strong_etag(ds.parquet_sha256, suffix=":meta")
    not_modified = check_immutable_etag(request, response, etag=etag)
    if not_modified is not None:
        return not_modified
    return {
        "id": str(ds.id),
        "ark_id": ds.ark_id,
        "slug": ds.slug,
        "version": ds.version,
        "title": ds.title,
        "unit_of_analysis": ds.unit_of_analysis,
        "universe_definition": ds.universe_definition,
        "denominator_methodology": ds.denominator_methodology,
        "temporal_coverage_edtf": ds.temporal_coverage_edtf,
        "geographic_scope": ds.geographic_scope,
        "source_modality": ds.source_modality,
        "missingness_regime": ds.missingness_regime,
        "known_measurement_breaks": ds.known_measurement_breaks_json,
        "parquet_sha256": ds.parquet_sha256,
        "row_count": ds.row_count,
        "schema": ds.schema_json,
        "is_synthetic": ds.is_synthetic,
    }


@router.get("/api/v1/dynamics/datasets/{dataset_id}/rows", response_model=dict[str, Any])
def get_dataset_rows(
    dataset_id: uuid.UUID,
    request: Request,
    response: Response,
    limit: int = Query(default=500, ge=1, le=2000),
    session: Session = Depends(get_db_session),
    cas_store: ContentAddressedStore = Depends(get_cas),
) -> Any:
    ds = session.get(StatisticalDataset, dataset_id)
    if ds is None:
        raise HTTPException(status_code=404, detail="StatisticalDataset not found")
    etag = make_strong_etag(ds.parquet_sha256, suffix=f":rows:{limit}")
    not_modified = check_immutable_etag(request, response, etag=etag)
    if not_modified is not None:
        return not_modified
    arrow_table = cas_store.read_parquet_table(ds.parquet_sha256)
    total_rows = int(arrow_table.num_rows)
    sliced_rows = arrow_table.slice(0, limit).to_pylist()
    return {
        "dataset_id": str(ds.id),
        "ark_id": ds.ark_id,
        "slug": ds.slug,
        "version": ds.version,
        "title": ds.title,
        "parquet_sha256": ds.parquet_sha256,
        "row_count": total_rows,
        "rows": sliced_rows,
        "known_measurement_breaks": ds.known_measurement_breaks_json,
        "census_taxonomy_breaks": select_applicable_census_taxonomy_breaks(1870, 2024),
    }


@router.post("/api/v1/dynamics/runs", status_code=201)
def run_analysis_endpoint(
    spec: AnalyticalSpec,
    session: Session = Depends(get_db_session),
    cas_store: ContentAddressedStore = Depends(get_cas),
) -> dict[str, Any]:
    run = execute_analytical_run(session, cas_store, spec)
    return {
        "id": str(run.id),
        "ark_id": run.ark_id,
        "dataset_id": str(run.dataset_id),
        "method_family": run.method_family,
        "epistemic_rung": run.epistemic_rung,
        "spec_sha256": run.spec_sha256,
        "canonical_sha256": run.canonical_sha256,
        "freshness_status": run.freshness_status,
        "estimates": run.estimates_json,
        "uncertainty": run.uncertainty_json,
        "sensitivity": run.sensitivity_json,
        "diagnostics": run.diagnostics_json,
        "limitations": run.limitations_json,
    }


@router.post("/api/v1/dynamics/materialize-catalog-analyses")
def materialize_catalog_analyses_endpoint(
    session: Session = Depends(get_db_session),
    cas_store: ContentAddressedStore = Depends(get_cas),
) -> dict[str, Any]:
    report = materialize_catalog_analytical_runs(session, cas_store)
    return {
        "created_keys": list(report.created_keys),
        "reused_keys": list(report.reused_keys),
        "skipped_missing_datasets": list(report.skipped_missing_datasets),
        "count": len(report.runs_by_key),
        "runs_by_key": {
            key: {
                "id": str(run.id),
                "ark_id": run.ark_id,
                "dataset_id": str(run.dataset_id),
                "method_family": run.method_family,
                "epistemic_rung": run.epistemic_rung,
                "spec_sha256": run.spec_sha256,
                "freshness_status": run.freshness_status,
            }
            for key, run in report.runs_by_key.items()
        },
        "created_forecast_keys": list(report.created_forecast_keys),
        "reused_forecast_keys": list(report.reused_forecast_keys),
        "skipped_forecast_keys": list(report.skipped_forecast_keys),
        "forecast_count": len(report.forecasts_by_key),
        "forecasts_by_key": {
            key: {
                "id": str(fc.id),
                "ark_id": fc.ark_id,
                "dataset_id": str(fc.dataset_id),
                "eligibility_gate_passed": fc.eligibility_gate_passed,
                "failed_gate_code": fc.failed_gate_code,
                "preregistration_sha256": fc.preregistration_sha256,
                "freshness_status": fc.freshness_status,
            }
            for key, fc in report.forecasts_by_key.items()
        },
    }


@router.get("/api/v1/dynamics/runs/{run_id}")
def get_analysis_run(
    run_id: uuid.UUID,
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    run = session.get(AnalyticalRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="AnalyticalRun not found")
    return {
        "id": str(run.id),
        "ark_id": run.ark_id,
        "dataset_id": str(run.dataset_id),
        "research_question": run.research_question,
        "method_family": run.method_family,
        "epistemic_rung": run.epistemic_rung,
        "spec_sha256": run.spec_sha256,
        "canonical_sha256": run.canonical_sha256,
        "freshness_status": run.freshness_status,
        "stale_reason": run.stale_reason_json,
        "estimates": run.estimates_json,
        "uncertainty": run.uncertainty_json,
        "sensitivity": run.sensitivity_json,
        "diagnostics": run.diagnostics_json,
        "limitations": run.limitations_json,
    }


@router.get("/api/v1/dynamics/runs")
def list_analysis_runs(
    dataset_id: uuid.UUID | None = None,
    method_family: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    stmt = select(AnalyticalRun).order_by(AnalyticalRun.created_at.desc())
    if dataset_id is not None:
        stmt = stmt.where(AnalyticalRun.dataset_id == dataset_id)
    if method_family is not None:
        stmt = stmt.where(AnalyticalRun.method_family == method_family.upper())
    runs = session.scalars(stmt.limit(limit)).all()
    return {
        "count": len(runs),
        "items": [
            {
                "id": str(r.id),
                "ark_id": r.ark_id,
                "dataset_id": str(r.dataset_id),
                "research_question": r.research_question,
                "method_family": r.method_family,
                "epistemic_rung": r.epistemic_rung,
                "spec_sha256": r.spec_sha256,
                "canonical_sha256": r.canonical_sha256,
                "freshness_status": r.freshness_status,
                "stale_reason": r.stale_reason_json,
                "estimates": r.estimates_json,
                "uncertainty": r.uncertainty_json,
                "sensitivity": r.sensitivity_json,
                "diagnostics": r.diagnostics_json,
                "limitations": r.limitations_json,
                "created_at": r.created_at.isoformat(),
            }
            for r in runs
        ],
    }


@router.post("/api/v1/dynamics/forecasts", status_code=201)
def create_forecast_endpoint(
    req: RegisterForecastRequest,
    session: Session = Depends(get_db_session),
    cas_store: ContentAddressedStore = Depends(get_cas),
) -> dict[str, Any]:
    rec = register_forecast_request(
        session,
        cas_store,
        dataset_id=req.dataset_id,
        target_quantity=req.target_quantity,
        geographic_scope=req.geographic_scope,
        training_period=req.training_period,
        horizon_periods=req.horizon_periods,
        value_col=req.value_col,
        time_col=req.time_col,
        coverage_col=req.coverage_col,
        ascertainment_audited=req.ascertainment_audited,
        reporting_rate_bounds=req.reporting_rate_bounds,
        seasonal_period=req.seasonal_period,
        model_family=req.model_family,
        has_unbridged_regime_break=req.has_unbridged_regime_break,
    )
    return {
        "id": str(rec.id),
        "ark_id": rec.ark_id,
        "eligibility_gate_passed": rec.eligibility_gate_passed,
        "failed_gate_code": rec.failed_gate_code,
        "abstention_rationale": rec.abstention_rationale,
        "preregistration_sha256": rec.preregistration_sha256,
        "backtest_metrics": rec.backtest_metrics_json,
        "forecast_intervals": rec.forecast_intervals_json,
        "manski_bounds_fallback": rec.manski_bounds_fallback_json,
        "invalidation_conditions": rec.invalidation_conditions_json,
        "limitations": rec.limitations_json,
        "freshness_status": rec.freshness_status,
    }


@router.get("/api/v1/dynamics/forecasts/{forecast_id}")
def get_forecast_endpoint(
    forecast_id: uuid.UUID,
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rec = session.get(ForecastRegistration, forecast_id)
    if rec is None:
        raise HTTPException(status_code=404, detail="ForecastRegistration not found")
    return {
        "id": str(rec.id),
        "ark_id": rec.ark_id,
        "dataset_id": str(rec.dataset_id),
        "target_quantity": rec.target_quantity,
        "geographic_scope": rec.geographic_scope,
        "eligibility_gate_passed": rec.eligibility_gate_passed,
        "failed_gate_code": rec.failed_gate_code,
        "abstention_rationale": rec.abstention_rationale,
        "preregistration_sha256": rec.preregistration_sha256,
        "backtest_metrics": rec.backtest_metrics_json,
        "forecast_intervals": rec.forecast_intervals_json,
        "manski_bounds_fallback": rec.manski_bounds_fallback_json,
        "realized_evaluation": rec.realized_evaluation_json,
        "freshness_status": rec.freshness_status,
    }


@router.post("/api/v1/dynamics/forecasts/{forecast_id}/score")
def score_forecast_endpoint(
    forecast_id: uuid.UUID,
    req: ScoreForecastRequest,
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rec = score_realized_forecast(
        session,
        forecast_id=forecast_id,
        realized_values=req.realized_values,
    )
    return {
        "id": str(rec.id),
        "ark_id": rec.ark_id,
        "realized_evaluation": rec.realized_evaluation_json,
    }


@router.get("/api/v1/dynamics/forecasts")
def list_forecasts(
    dataset_id: uuid.UUID | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    stmt = select(ForecastRegistration).order_by(ForecastRegistration.preregistered_at.desc())
    if dataset_id is not None:
        stmt = stmt.where(ForecastRegistration.dataset_id == dataset_id)
    rows = session.scalars(stmt.limit(limit)).all()
    return {
        "count": len(rows),
        "items": [
            {
                "id": str(fc.id),
                "ark_id": fc.ark_id,
                "dataset_id": str(fc.dataset_id),
                "target_quantity": fc.target_quantity,
                "geographic_scope": fc.geographic_scope,
                "training_period": fc.training_period,
                "horizon_periods": fc.horizon_periods,
                "eligibility_gate_passed": fc.eligibility_gate_passed,
                "failed_gate_code": fc.failed_gate_code,
                "abstention_rationale": fc.abstention_rationale,
                "preregistration_sha256": fc.preregistration_sha256,
                "backtest_metrics": fc.backtest_metrics_json,
                "forecast_intervals": fc.forecast_intervals_json,
                "manski_bounds_fallback": fc.manski_bounds_fallback_json,
                "realized_evaluation": fc.realized_evaluation_json,
                "invalidation_conditions": fc.invalidation_conditions_json,
                "limitations": fc.limitations_json,
                "freshness_status": fc.freshness_status,
            }
            for fc in rows
        ],
    }


@router.get("/api/v1/dynamics/crosswalks")
def list_spatial_crosswalks_endpoint(
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    rows = session.scalars(
        select(SpatialCrosswalk).order_by(
            SpatialCrosswalk.slug.asc(),
            SpatialCrosswalk.version.asc(),
        )
    ).all()
    crosswalk_ids = [xw.id for xw in rows]
    weights_by_xwalk: dict[uuid.UUID, list[SpatialCrosswalkWeight]] = {}
    if crosswalk_ids:
        all_weights = session.scalars(
            select(SpatialCrosswalkWeight)
            .where(SpatialCrosswalkWeight.crosswalk_id.in_(crosswalk_ids))
            .order_by(
                SpatialCrosswalkWeight.source_unit_code.asc(),
                SpatialCrosswalkWeight.target_unit_code.asc(),
            )
        ).all()
        for w in all_weights:
            weights_by_xwalk.setdefault(w.crosswalk_id, []).append(w)

    items: list[dict[str, Any]] = []
    for xw in rows:
        weights = weights_by_xwalk.get(xw.id, [])
        items.append(
            {
                "id": str(xw.id),
                "ark_id": xw.ark_id,
                "slug": xw.slug,
                "version": xw.version,
                "title": xw.title,
                "source_geography_regime": xw.source_geography_regime,
                "target_geography_regime": xw.target_geography_regime,
                "valid_edtf": xw.valid_edtf,
                "weighting_method": xw.weighting_method,
                "methodology_note": xw.methodology_note,
                "source_uri": xw.source_uri,
                "license_uri": xw.license_uri,
                "canonical_sha256": xw.canonical_sha256,
                "is_synthetic": xw.is_synthetic,
                "weight_count": len(weights),
                "weights": [
                    {
                        "source_unit_code": w.source_unit_code,
                        "source_unit_label": w.source_unit_label,
                        "target_unit_code": w.target_unit_code,
                        "target_unit_label": w.target_unit_label,
                        "allocation_weight": w.allocation_weight,
                        "overlap_area_sq_km": w.overlap_area_sq_km,
                    }
                    for w in weights
                ],
            }
        )
    return {"count": len(items), "items": items}


@router.post("/api/v1/dynamics/crosswalks", status_code=201)
def register_spatial_crosswalk_endpoint(
    req: RegisterSpatialCrosswalkRequest,
    session: Session = Depends(get_db_session),
    container: AppStateContainer = Depends(get_container),
) -> dict[str, Any]:
    xw = register_spatial_crosswalk(
        session,
        req.crosswalk,
        allow_synthetic=container.settings.allow_synthetic_records,
    )
    return {
        "id": str(xw.id),
        "ark_id": xw.ark_id,
        "slug": xw.slug,
        "version": xw.version,
        "title": xw.title,
        "source_geography_regime": xw.source_geography_regime,
        "target_geography_regime": xw.target_geography_regime,
        "valid_edtf": xw.valid_edtf,
        "weighting_method": xw.weighting_method,
        "canonical_sha256": xw.canonical_sha256,
        "is_synthetic": xw.is_synthetic,
    }


@router.post("/api/v1/dynamics/crosswalks/{crosswalk_id}/harmonize", status_code=201)
def harmonize_spatial_crosswalk_endpoint(
    crosswalk_id: uuid.UUID,
    req: HarmonizeCrosswalkRequest,
    session: Session = Depends(get_db_session),
    cas_store: ContentAddressedStore = Depends(get_cas),
) -> dict[str, Any]:
    res = harmonize_dataset_via_crosswalk(
        session,
        cas_store,
        dataset_id=req.dataset_id,
        crosswalk_id=crosswalk_id,
        unit_col=req.unit_col,
        time_col=req.time_col,
        extensive_count_cols=req.extensive_count_cols,
        intensive_rate_cols=req.intensive_rate_cols,
        population_col=req.population_col,
        output_slug=req.output_slug,
        output_version=req.output_version,
    )
    return {
        "dataset_id": str(res.dataset.id),
        "ark_id": res.dataset.ark_id,
        "slug": res.dataset.slug,
        "version": res.dataset.version,
        "parquet_sha256": res.dataset.parquet_sha256,
        "upstream_dataset_id": str(res.upstream_dataset_id),
        "crosswalk_id": str(res.crosswalk_id),
        "crosswalk_ark_id": res.crosswalk_ark_id,
        "source_units_matched": res.source_units_matched,
        "target_row_count": res.target_row_count,
        "upstream_extensive_totals": res.upstream_extensive_totals,
        "harmonized_extensive_totals": res.harmonized_extensive_totals,
        "mass_conservation_deltas": res.mass_conservation_deltas,
    }

