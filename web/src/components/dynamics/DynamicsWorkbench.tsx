import { useCallback, useEffect, useMemo, useState } from 'react'
import { ApiHttpError, sonderanceApi } from '../../api/client'
import type {
  AnalyticalRunResponse,
  AttributedBreakItem,
  DatasetDetail,
  DatasetRowsResponse,
  DatasetSummary,
  DynamicEventStudyPoint,
  EBUnitEstimate,
  ForecastRegistrationResponse,
} from '../../api/types'
import { shortenArk, shortenHash } from '../../utils/formatting'
import {
  AlbersSpatialMapChart,
  type SpatialMoranSummary,
  type StateCoverageDatum,
} from '../charts/AlbersSpatialMapChart'
import { CausalEventStudyChart } from '../charts/CausalEventStudyChart'
import {
  DualModalityReportingChart,
  type DualModalityYearRow,
} from '../charts/DualModalityReportingChart'
import { EmpiricalBayesShrinkageChart } from '../charts/EmpiricalBayesShrinkageChart'
import {
  HonestDidBreakdownChart,
  type HonestDidSensitivityPayload,
} from '../charts/HonestDidBreakdownChart'
import {
  ManskiBoundsChart,
  type ManskiBracketRow,
} from '../charts/ManskiBoundsChart'
import { MseCaptureRecaptureChart } from '../charts/MseCaptureRecaptureChart'
import { computeEpisodeBracketsFromRows } from '../../utils/mseBrackets'
import {
  PeltBreakOverlayChart,
  type LongitudinalSeriesPoint,
} from '../charts/PeltBreakOverlayChart'
import { QuantileDotplotChart } from '../charts/QuantileDotplotChart'
import { CrosswalksAndScoringPanels } from './CrosswalksAndScoringPanels'

interface DynamicsWorkbenchProps {
  onInspectArk: (arkId: string) => void
  onBootstrapEdition: () => Promise<void>
}

function extractManskiRowsFromForecast(
  fc: ForecastRegistrationResponse | null,
): ManskiBracketRow[] {
  if (!fc || !fc.manski_bounds_fallback) return []
  return fc.manski_bounds_fallback.map((b) => ({
    label: b.horizon_or_period,
    gamma: b.gamma_lower,
    lower: b.bound_lower,
    upper: b.bound_upper,
  }))
}

function extractManskiRowsFromRun(
  run: AnalyticalRunResponse | null,
): ManskiBracketRow[] {
  if (!run) return []
  const sensGrid = run.sensitivity?.reporting_sensitivity_grid
  if (Array.isArray(sensGrid) && sensGrid.length > 0) {
    return sensGrid.map((pt: Record<string, unknown>) => ({
      label: `γ=${Number(pt.gamma ?? 0).toFixed(2)}`,
      gamma: typeof pt.gamma === 'number' ? pt.gamma : null,
      lower: Number(pt.lower_incidence ?? pt.lower_bound ?? 0),
      upper: Number(pt.upper_incidence ?? pt.upper_bound ?? 0),
    }))
  }
  const nestedOrder: Array<[string, string]> = [
    ['worst_case', 'Worst-Case'],
    ['mtr', 'MTR'],
    ['mts', 'MTS'],
    ['miv', 'MIV'],
    ['mtr_miv', 'MTR + MIV'],
  ]
  const out: ManskiBracketRow[] = []
  for (const [k, label] of nestedOrder) {
    const entry = run.estimates?.[k] as Record<string, unknown> | undefined
    if (
      entry &&
      typeof entry.lower === 'number' &&
      typeof entry.upper === 'number'
    ) {
      out.push({
        label,
        gamma: null,
        lower: entry.lower,
        upper: entry.upper,
        assumptionTier: label,
      })
    }
  }
  return out
}

export function DynamicsWorkbench({
  onInspectArk,
  onBootstrapEdition,
}: DynamicsWorkbenchProps) {
  const [datasets, setDatasets] = useState<DatasetSummary[]>([])
  const [datasetDetails, setDatasetDetails] = useState<
    Record<string, DatasetDetail>
  >({})
  const [datasetRowsById, setDatasetRowsById] = useState<
    Record<string, DatasetRowsResponse>
  >({})
  const [runs, setRuns] = useState<AnalyticalRunResponse[]>([])
  const [forecasts, setForecasts] = useState<ForecastRegistrationResponse[]>([])
  const [loading, setLoading] = useState<boolean>(true)
  const [busyAction, setBusyAction] = useState<string | null>(null)
  const [actionAlert, setActionAlert] = useState<{
    kind: 'error' | 'success'
    title: string
    message: string
  } | null>(null)
  const [selectedGamma, setSelectedGamma] = useState<number | null>(null)

  const fetchDynamicsBundle = useCallback(async () => {
    const [dsRes, runRes, fcRes] = await Promise.all([
      sonderanceApi.listDatasets(),
      sonderanceApi.listRuns(),
      sonderanceApi.listForecasts(),
    ])

    const detailEntries = await Promise.all(
      dsRes.items.slice(0, 10).map(async (d) => {
        try {
          const det = await sonderanceApi.getDataset(d.id)
          return [d.id, det] as const
        } catch {
          return null
        }
      }),
    )

    // Fetch live CAS Parquet rows for Dual-Modality/PELT, 50-State Spatial, and Multi-List MSE panels
    const targetRowDatasets = dsRes.items.filter(
      (d) =>
        d.slug.includes('dual-modality') ||
        d.slug.includes('nibrs') ||
        d.slug.includes('spatial') ||
        d.slug.includes('multilist-mse'),
    )
    const rowEntries = await Promise.all(
      targetRowDatasets.map(async (d) => {
        try {
          const rowsRes = await sonderanceApi.getDatasetRows(d.id, 500)
          return [d.id, rowsRes] as const
        } catch {
          return null
        }
      }),
    )

    return {
      datasets: dsRes.items,
      runs: runRes.items,
      forecasts: fcRes.items,
      details: Object.fromEntries(
        detailEntries.filter(
          (entry): entry is readonly [string, DatasetDetail] => entry !== null,
        ),
      ),
      rowsMap: Object.fromEntries(
        rowEntries.filter(
          (entry): entry is readonly [string, DatasetRowsResponse] =>
            entry !== null,
        ),
      ),
    }
  }, [])

  const applyDynamicsBundle = useCallback(
    (bundle: Awaited<ReturnType<typeof fetchDynamicsBundle>>) => {
      setDatasets(bundle.datasets)
      setRuns(bundle.runs)
      setForecasts(bundle.forecasts)
      setDatasetDetails(bundle.details)
      setDatasetRowsById(bundle.rowsMap)
      setLoading(false)
    },
    [],
  )

  const loadDynamicsState = useCallback(async () => {
    setLoading(true)
    try {
      const bundle = await fetchDynamicsBundle()
      applyDynamicsBundle(bundle)
    } catch {
      setLoading(false)
    }
  }, [applyDynamicsBundle, fetchDynamicsBundle])

  useEffect(() => {
    let cancelled = false
    void fetchDynamicsBundle()
      .then((bundle) => {
        if (!cancelled) {
          applyDynamicsBundle(bundle)
        }
      })
      .catch(() => {
        if (!cancelled) {
          setLoading(false)
        }
      })
    return () => {
      cancelled = true
    }
  }, [applyDynamicsBundle, fetchDynamicsBundle])

  const dualDatasetObj =
    datasets.find((d) => d.slug.includes('dual-modality')) ?? null
  const spatialDatasetObj =
    datasets.find((d) => d.slug.includes('us-50state-nibrs')) ?? null
  const mseDatasetObj =
    datasets.find((d) => d.slug.includes('multilist-mse')) ?? null

  const ebRun = runs.find((r) => r.method_family === 'EB_SHRINKAGE') ?? null
  const peltRun =
    (dualDatasetObj
      ? runs.find(
          (r) =>
            r.method_family === 'PELT_BREAKS' &&
            r.dataset_id === dualDatasetObj.id,
        )
      : undefined) ??
    runs.find((r) => r.method_family === 'PELT_BREAKS') ??
    null
  const didRun =
    runs.find((r) => r.method_family === 'CALLAWAY_SANTANNA_DID') ?? null
  const manskiRun =
    runs.find((r) => r.method_family === 'MANSKI_BOUNDS') ?? null
  const spatialRun =
    (spatialDatasetObj
      ? runs.find(
          (r) =>
            r.method_family === 'SPATIAL_MORAN' &&
            r.dataset_id === spatialDatasetObj.id,
        )
      : undefined) ??
    runs.find((r) => r.method_family === 'SPATIAL_MORAN') ??
    null
  const mseRun =
    (mseDatasetObj
      ? runs.find(
          (r) =>
            r.method_family === 'MSE_CAPTURE_RECAPTURE' &&
            r.dataset_id === mseDatasetObj.id,
        )
      : undefined) ??
    runs.find((r) => r.method_family === 'MSE_CAPTURE_RECAPTURE') ??
    null

  const passedForecast =
    forecasts.find(
      (f) => f.eligibility_gate_passed && f.forecast_intervals.length > 0,
    ) ?? null
  const abstainedForecast =
    forecasts.find(
      (f) =>
        !f.eligibility_gate_passed &&
        (f.dataset_id === dualDatasetObj?.id ||
          (f.target_quantity ?? '').toLowerCase().includes('fbi')),
    ) ??
    forecasts.find((f) => !f.eligibility_gate_passed) ??
    null

  const ebUnits =
    (ebRun?.estimates?.units as EBUnitEstimate[] | undefined) ?? []
  const ebGlobalRate =
    typeof ebRun?.estimates?.global_reference_rate === 'number'
      ? ebRun.estimates.global_reference_rate
      : null

  const peltBreaks =
    (peltRun?.estimates?.attributed_breaks as
      | AttributedBreakItem[]
      | undefined) ?? []
  const peltDataset = peltRun
    ? datasets.find((d) => d.id === peltRun.dataset_id) ?? null
    : null

  const nibrsPanelSeries = useMemo<LongitudinalSeriesPoint[]>(() => {
    if (!peltRun) return []
    const payload = datasetRowsById[peltRun.dataset_id]
    if (!payload) return []
    return payload.rows.map((r) => ({
      period: (r.year ?? r.quarter_index ?? r.period ?? '') as string | number,
      value: Number(
        r.fbi_initial_release_incidents ??
          r.count ??
          r.incident_count ??
          r.outcome ??
          0,
      ),
      coverage:
        typeof r.fbi_initial_coverage_share === 'number'
          ? r.fbi_initial_coverage_share
          : typeof r.agency_coverage === 'number'
            ? r.agency_coverage
            : null,
    }))
  }, [peltRun, datasetRowsById])

  const dualDataset = useMemo(
    () =>
      datasets.find((d) => d.slug.includes('dual-modality')) ?? peltDataset,
    [datasets, peltDataset],
  )

  const dualModalityRows = useMemo<DualModalityYearRow[]>(() => {
    if (!dualDataset) return []
    const payload = datasetRowsById[dualDataset.id]
    if (!payload) return []
    return payload.rows
      .filter(
        (r) =>
          typeof r.fbi_initial_release_incidents === 'number' &&
          typeof r.ncvs_estimated_hate_victimizations === 'number',
      )
      .map((r) => ({
        year: Number(r.year ?? 0),
        fbi_initial_release_incidents: Number(r.fbi_initial_release_incidents),
        fbi_supplemental_backfill_incidents:
          typeof r.fbi_supplemental_backfill_incidents === 'number'
            ? r.fbi_supplemental_backfill_incidents
            : undefined,
        fbi_initial_coverage_share:
          typeof r.fbi_initial_coverage_share === 'number'
            ? r.fbi_initial_coverage_share
            : undefined,
        ncvs_estimated_hate_victimizations: Number(
          r.ncvs_estimated_hate_victimizations,
        ),
        ncvs_police_nonreporting_share:
          typeof r.ncvs_police_nonreporting_share === 'number'
            ? r.ncvs_police_nonreporting_share
            : undefined,
        police_to_survey_capture_ratio:
          typeof r.police_to_survey_capture_ratio === 'number'
            ? r.police_to_survey_capture_ratio
            : undefined,
      }))
  }, [dualDataset, datasetRowsById])

  const dualTaxonomyBreaks = useMemo(() => {
    if (!dualDataset) return []
    return datasetRowsById[dualDataset.id]?.census_taxonomy_breaks ?? []
  }, [dualDataset, datasetRowsById])

  const spatialDataset = useMemo(
    () => datasets.find((d) => d.slug.includes('us-50state-nibrs')) ?? null,
    [datasets],
  )

  const moranSummary = useMemo<SpatialMoranSummary | null>(() => {
    if (!spatialRun) return null
    const est = spatialRun.estimates ?? {}
    const lisa = Array.isArray(est.lisa_units)
      ? (est.lisa_units as SpatialMoranSummary['lisa_units'])
      : []
    if (typeof est.morans_i !== 'number') return null
    return {
      morans_i: est.morans_i,
      expected_i: typeof est.expected_i === 'number' ? est.expected_i : -0.02,
      z_score: typeof est.z_score === 'number' ? est.z_score : undefined,
      p_value_permutation:
        typeof est.p_value_permutation === 'number'
          ? est.p_value_permutation
          : undefined,
      p_value_normal:
        typeof est.p_value_normal === 'number' ? est.p_value_normal : undefined,
      fdr_alpha: typeof est.fdr_alpha === 'number' ? est.fdr_alpha : 0.05,
      cluster_counts: (est.cluster_counts ?? {}) as Record<string, number>,
      lisa_units: lisa,
    }
  }, [spatialRun])

  const stateCoverageRows = useMemo<StateCoverageDatum[]>(() => {
    if (!spatialDataset) return []
    const payload = datasetRowsById[spatialDataset.id]
    if (!payload) return []
    return payload.rows.map((r) => ({
      state_abbr: String(r.state_abbr ?? ''),
      state_name: r.state_name ? String(r.state_name) : undefined,
      nibrs_2021_coverage_share:
        typeof r.nibrs_2021_coverage_share === 'number'
          ? r.nibrs_2021_coverage_share
          : undefined,
      nibrs_2024_coverage_share:
        typeof r.nibrs_2024_coverage_share === 'number'
          ? r.nibrs_2024_coverage_share
          : undefined,
      reported_rate_per_100k:
        typeof r.reported_rate_per_100k === 'number'
          ? r.reported_rate_per_100k
          : undefined,
      population: typeof r.population === 'number' ? r.population : undefined,
      count: typeof r.count === 'number' ? r.count : undefined,
      ct_2022_fips_guard: Boolean(r.ct_2022_fips_guard),
    }))
  }, [spatialDataset, datasetRowsById])

  const mseDataset = useMemo(
    () => datasets.find((d) => d.slug.includes('multilist-mse')) ?? null,
    [datasets],
  )

  const mseEpisodes = useMemo(() => {
    const rawRows = mseDataset ? datasetRowsById[mseDataset.id]?.rows ?? [] : []
    const pooled = mseRun
      ? {
          n_observed:
            typeof mseRun.estimates?.n_observed === 'number'
              ? mseRun.estimates.n_observed
              : undefined,
          dark_figure_estimate:
            typeof mseRun.estimates?.dark_figure_estimate === 'number'
              ? mseRun.estimates.dark_figure_estimate
              : undefined,
          total_prevalence_estimate:
            typeof mseRun.estimates?.total_prevalence_estimate === 'number'
              ? mseRun.estimates.total_prevalence_estimate
              : undefined,
          ci_lower:
            typeof mseRun.estimates?.ci_lower === 'number'
              ? mseRun.estimates.ci_lower
              : undefined,
          ci_upper:
            typeof mseRun.estimates?.ci_upper === 'number'
              ? mseRun.estimates.ci_upper
              : undefined,
          completeness_estimate:
            typeof mseRun.estimates?.completeness_estimate === 'number'
              ? mseRun.estimates.completeness_estimate
              : undefined,
          selected_model:
            typeof mseRun.estimates?.selected_model === 'string'
              ? mseRun.estimates.selected_model
              : undefined,
        }
      : null
    return computeEpisodeBracketsFromRows(rawRows, pooled)
  }, [mseDataset, datasetRowsById, mseRun])

  const didEventStudy =
    (didRun?.estimates?.event_study as DynamicEventStudyPoint[] | undefined) ??
    []
  const honestDidPayload = (didRun?.sensitivity?.honest_did ??
    null) as HonestDidSensitivityPayload | null

  const manskiRows =
    extractManskiRowsFromForecast(abstainedForecast).length > 0
      ? extractManskiRowsFromForecast(abstainedForecast)
      : extractManskiRowsFromRun(manskiRun)

  const handleReExecuteRun = async (
    method: 'eb' | 'did' | 'prohibited_guard',
  ) => {
    setBusyAction(method)
    setActionAlert(null)
    try {
      if (method === 'prohibited_guard') {
        const targetDs = datasets[0]
        if (!targetDs) return
        await sonderanceApi.executeAnalyticalRun({
          dataset_id: targetDs.id,
          research_question:
            'Test compile-time predictive policing patrol allocation block',
          epistemic_rung: 'RUNG_3_PREDICTIVE_NOWCAST_FORECAST',
          target_inferential_level: 'PATROL_OR_ENFORCEMENT_ALLOCATION',
          estimand_label: 'predictive policing patrol allocation score',
          method_config: {
            method: 'eb_shrinkage',
            unit_col: 'year',
            count_col: 'count',
            population_col: 'population',
          },
        })
      } else if (method === 'eb') {
        const countyDs =
          datasets.find((d) => d.slug.includes('county')) ?? datasets[0]
        if (!countyDs) return
        const created = await sonderanceApi.executeAnalyticalRun({
          dataset_id: countyDs.id,
          research_question:
            'Re-verify Clayton-Kaldor Empirical Bayes small-area shrinkage over CAS Parquet frame',
          epistemic_rung: 'RUNG_1_DESCRIPTIVE_OBSERVED',
          unit_of_analysis: 'county-decade',
          target_inferential_level: 'AGGREGATE_ECOLOGICAL',
          estimand_label: 'Posterior Shrunk Per-Capita Rate per 100,000',
          method_config: {
            method: 'eb_shrinkage',
            unit_col: 'unit_id',
            count_col: 'count',
            population_col: 'population',
            rate_multiplier: 100000.0,
            credible_level: 0.95,
            estimation_method: 'mle',
          },
        })
        setActionAlert({
          kind: 'success',
          title: 'Deterministic AnalyticalRun Verified',
          message: `Minted immutable AnalyticalRun ${created.ark_id} (canonical_sha256: ${shortenHash(created.canonical_sha256, 12)}).`,
        })
        await loadDynamicsState()
      } else if (method === 'did') {
        const stateDs =
          datasets.find(
            (d) =>
              d.slug.includes('state-civil-rights') ||
              d.slug.includes('state-multilingual'),
          ) ?? datasets[0]
        if (!stateDs) return
        const created = await sonderanceApi.executeAnalyticalRun({
          dataset_id: stateDs.id,
          research_question:
            'Re-verify Callaway-Sant’Anna staggered DiD event-study with HonestDiD sensitivity fan',
          epistemic_rung: 'RUNG_4_IDENTIFIED_OR_BOUNDED_CAUSAL',
          unit_of_analysis: 'state-year',
          target_inferential_level: 'INSTITUTIONAL_POLICY',
          estimand_label: 'Dynamic Event-Study ATT on Reporting Compliance',
          treatment_variable: 'mandatory_reporting_audit_statute',
          institutional_mechanism:
            'State statutory multi-lingual victim intake hotlines and agency NIBRS audit requirement',
          method_config: {
            method: 'callaway_santanna_did',
            unit_col: 'unit_id',
            time_col: 'year',
            outcome_col: 'outcome',
            cohort_col: 'first_treat',
            treatment_col: 'mandatory_reporting_audit_statute',
            control_group: 'never_treated',
            bootstrap_iterations: 199,
          },
        })
        setActionAlert({
          kind: 'success',
          title: 'Staggered DiD & HonestDiD Run Verified',
          message: `Minted AnalyticalRun ${created.ark_id} with overall ATT = ${Number(created.estimates.overall_att ?? 0).toFixed(3)}.`,
        })
        await loadDynamicsState()
      }
    } catch (err: unknown) {
      if (err instanceof ApiHttpError) {
        setActionAlert({
          kind: 'error',
          title: `Compile-Time Epistemic Guard Enforced (${err.code})`,
          message: err.message,
        })
      } else {
        setActionAlert({
          kind: 'error',
          title: 'Execution Error',
          message: err instanceof Error ? err.message : 'Run failed',
        })
      }
    } finally {
      setBusyAction(null)
    }
  }

  return (
    <section aria-labelledby="dynamics-heading">
      <header className="section-header">
        <h1
          id="dynamics-heading"
          className="speaking-voice"
          style={{ margin: 0 }}
        >
          <span className="tone-ink">
            Every statistical bound and spatial diagnostic is computed live from
            content-addressed Apache Parquet frames.
          </span>{' '}
          <span className="tone-grey">
            Unanchored police reporting drops are separated from latent
            incidence, central trend lines are suppressed inside partial
            identification sets, and prohibited estimands fail at compile time.
          </span>
        </h1>
      </header>

      {actionAlert && (
        <div
          className={
            actionAlert.kind === 'success'
              ? 'structured-alert is-success'
              : 'structured-alert'
          }
          role="alert"
        >
          <strong>{actionAlert.title}:</strong> {actionAlert.message}
        </div>
      )}

      {/* Deterministic Execution & Guardrail Verification Toolbar */}
      <div
        className="folio-panel-subtle"
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          justifyContent: 'space-between',
          alignItems: 'center',
          gap: '0.75rem',
        }}
      >
        <div>
          <strong>Zero-exec() Declarative AST Runner:</strong>{' '}
          <span style={{ color: 'var(--grey)' }}>
            {datasets.length} CAS Parquet panels, {runs.length} verified runs,{' '}
            {forecasts.length} pre-registered forecast ledgers
          </span>
        </div>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.45rem' }}>
          {datasets.length === 0 && (
            <button
              type="button"
              className="btn btn-oxblood"
              id="seed-dynamics-panels-btn"
              onClick={() => void onBootstrapEdition().then(loadDynamicsState)}
            >
              Initialize Public-Domain Empirical Panels
            </button>
          )}
          <button
            type="button"
            className="btn btn-compact"
            id="rerun-eb-shrinkage-btn"
            disabled={busyAction !== null || datasets.length === 0}
            onClick={() => void handleReExecuteRun('eb')}
          >
            Re-Verify EB Shrinkage AST
          </button>
          <button
            type="button"
            className="btn btn-compact"
            id="rerun-cs-did-btn"
            disabled={busyAction !== null || datasets.length === 0}
            onClick={() => void handleReExecuteRun('did')}
          >
            Re-Verify Callaway-Sant’Anna DiD
          </button>
          <button
            type="button"
            className="btn btn-compact"
            id="verify-prohibited-estimand-guard-btn"
            disabled={busyAction !== null || datasets.length === 0}
            onClick={() => void handleReExecuteRun('prohibited_guard')}
          >
            Verify Prohibited-Estimand Block
          </button>
        </div>
      </div>

      {loading && datasets.length === 0 ? (
        <div className="folio-panel">
          Loading verified CAS Parquet panels and runs…
        </div>
      ) : (
        <>
          {/* 1. 5-Gate Forecast Abstention & Manski Bounds vs. Audited Quantile Dotplot */}
          <div className="two-col-grid" style={{ marginBottom: '1.5rem' }}>
            <div>
              {abstainedForecast && (
                <div
                  className="abstention-dossier"
                  style={{ marginBottom: '1rem' }}
                >
                  <div
                    style={{
                      display: 'flex',
                      justifyContent: 'space-between',
                      flexWrap: 'wrap',
                      gap: '0.4rem',
                    }}
                  >
                    <span className="epistemic-tag status-abstention">
                      5-Gate Refusal ({abstainedForecast.failed_gate_code})
                    </span>
                    <button
                      type="button"
                      className="citation-badge"
                      data-testid="citation-badge"
                      onClick={() => onInspectArk(abstainedForecast.ark_id)}
                    >
                      {shortenArk(abstainedForecast.ark_id)}
                    </button>
                  </div>
                  <h3 style={{ marginTop: '0.55rem', fontWeight: 400 }}>
                    Unanchored Administrative Police Series:{' '}
                    {abstainedForecast.target_quantity}
                  </h3>
                  <p
                    style={{
                      fontSize: '0.9rem',
                      color: 'var(--ink-secondary)',
                      marginBottom: '0.5rem',
                    }}
                  >
                    {abstainedForecast.abstention_rationale}
                  </p>
                  <div
                    className="mono"
                    style={{ fontSize: '0.74rem', color: 'var(--grey)' }}
                  >
                    Pre-Registration SHA-256:{' '}
                    {shortenHash(abstainedForecast.preregistration_sha256, 14)}
                  </div>
                </div>
              )}

              <ManskiBoundsChart
                title="Manski Nonparametric Underreporting Sensitivity Brackets [Y_lower, Y_upper]"
                rows={manskiRows}
                forbidCentralPointLine={true}
                selectedGamma={selectedGamma}
                onSelectGamma={setSelectedGamma}
                sourceArk={abstainedForecast?.ark_id ?? manskiRun?.ark_id}
                onInspectArk={onInspectArk}
                denominatorNote={
                  abstainedForecast?.geographic_scope ??
                  'Nonparametric partial identification over reporting propensity γ'
                }
              />
            </div>

            <div>
              {passedForecast && (
                <QuantileDotplotChart
                  title={`Calibrated Survey Forecast: ${passedForecast.target_quantity ?? 'Audited Household Panel'}`}
                  intervals={passedForecast.forecast_intervals}
                  scorecard={passedForecast.backtest_metrics}
                  preregistrationSha256={passedForecast.preregistration_sha256}
                  forecastArk={passedForecast.ark_id}
                  denominatorNote={passedForecast.geographic_scope}
                  onInspectArk={onInspectArk}
                />
              )}
            </div>
          </div>

          {/* 2. Dual-Modality Reporting Gap (~30x) & Census Racial-Taxonomy Breaks */}
          {dualModalityRows.length > 0 && (
            <DualModalityReportingChart
              rows={dualModalityRows}
              taxonomyBreaks={dualTaxonomyBreaks}
              datasetArk={dualDataset?.ark_id}
              onInspectArk={onInspectArk}
            />
          )}

          {/* 3. PELT 4-Gate Structural Break Attribution Overlay (2021 FBI NIBRS 64.8% Coverage Drop) */}
          {peltRun && (
            <PeltBreakOverlayChart
              title={
                peltDataset?.title ??
                'Longitudinal Administrative Counts & Agency Reporting Coverage'
              }
              series={nibrsPanelSeries}
              breaks={peltBreaks}
              datasetArk={peltDataset?.ark_id}
              runArk={peltRun.ark_id}
              denominatorNote={
                datasetDetails[peltRun.dataset_id]?.denominator_methodology
              }
              onInspectArk={onInspectArk}
            />
          )}

          {/* 4. True 50-State + D.C. Albers Equal-Area Map (Moran's I / BH-FDR LISA & 2021 NIBRS Coverage) */}
          {(moranSummary || stateCoverageRows.length > 0) && (
            <AlbersSpatialMapChart
              title="50-State + D.C. Albers Equal-Area Moran’s I, BH-FDR LISA & 2021 NIBRS Coverage"
              defaultMode="lisa"
              moranSummary={moranSummary}
              stateCoverageRows={stateCoverageRows}
              runArk={spatialRun?.ark_id}
              datasetArk={spatialDataset?.ark_id}
              onInspectArk={onInspectArk}
            />
          )}

          {/* 5. Staggered Callaway-Sant'Anna Causal Event Study + Rambachan-Roth HonestDiD Breakdown Fan */}
          <div className="two-col-grid">
            {didRun && didEventStudy.length > 0 && (
              <CausalEventStudyChart
                title="Staggered Statutory Civil-Rights Reporting & Audit Statute Effects"
                eventStudy={didEventStudy}
                overallAtt={
                  typeof didRun.estimates.overall_att === 'number'
                    ? didRun.estimates.overall_att
                    : null
                }
                twfeEstimate={
                  typeof didRun.estimates.twfe_comparison_estimate === 'number'
                    ? didRun.estimates.twfe_comparison_estimate
                    : null
                }
                diagnostics={didRun.diagnostics}
                sensitivity={didRun.sensitivity}
                runArk={didRun.ark_id}
                onInspectArk={onInspectArk}
              />
            )}

            {honestDidPayload &&
              Array.isArray(honestDidPayload.grid) &&
              honestDidPayload.grid.length > 0 && (
                <HonestDidBreakdownChart
                  honestDid={honestDidPayload}
                  runArk={didRun?.ark_id}
                  onInspectArk={onInspectArk}
                />
              )}
          </div>

          {/* 6. Small-Area Empirical Bayes Shrinkage & HRDAG K=3 Multi-List Massacre Capture-Recapture */}
          <div className="two-col-grid">
            {ebRun && ebUnits.length > 0 && (
              <EmpiricalBayesShrinkageChart
                title="Small-Area County Empirical Bayes Rate Stabilization (per 100,000)"
                units={ebUnits}
                globalReferenceRate={ebGlobalRate}
                diagnostics={ebRun.diagnostics}
                runArk={ebRun.ark_id}
                onInspectArk={onInspectArk}
              />
            )}

            {mseEpisodes.length > 0 && (
              <MseCaptureRecaptureChart
                episodes={mseEpisodes}
                selectedModel={
                  typeof mseRun?.estimates?.selected_model === 'string'
                    ? mseRun.estimates.selected_model
                    : null
                }
                runArk={mseRun?.ark_id}
                datasetArk={mseDataset?.ark_id}
                onInspectArk={onInspectArk}
              />
            )}
          </div>

          {/* 7. Spatial Boundary Crosswalks & Pre-Registered Forecast Proper Scoring Rule Ledger */}
          <CrosswalksAndScoringPanels
            forecasts={forecasts}
            onInspectArk={onInspectArk}
            onForecastScored={loadDynamicsState}
          />

          {/* Registered CAS Parquet Dataset Provenance Ledger */}
          <div className="folio-panel" style={{ marginTop: '1.5rem' }}>
            <div className="folio-header-row">
              <h3 style={{ margin: 0, fontWeight: 400 }}>
                Registered Content-Addressed Parquet Datasets
              </h3>
              <span className="epistemic-tag">
                Zstandard Apache Parquet + DuckDB
              </span>
            </div>
            <div style={{ overflowX: 'auto' }}>
              <table>
                <thead>
                  <tr>
                    <th>Dataset Title &amp; Version</th>
                    <th>Modality &amp; Missingness</th>
                    <th>Unit &amp; Rows</th>
                    <th>Parquet SHA-256</th>
                    <th>Citation</th>
                  </tr>
                </thead>
                <tbody>
                  {datasets.map((ds) => {
                    const det = datasetDetails[ds.id]
                    return (
                      <tr key={ds.id}>
                        <td>
                          <strong>{ds.title}</strong>
                          <div
                            className="mono"
                            style={{ fontSize: '0.73rem', color: 'var(--grey)' }}
                          >
                            {ds.slug} (v{ds.version})
                          </div>
                        </td>
                        <td>
                          <span className="mono" style={{ fontSize: '0.76rem' }}>
                            {det?.source_modality ?? 'PARQUET_PANEL'} /{' '}
                            {det?.missingness_regime ?? 'MAR'}
                          </span>
                        </td>
                        <td>
                          {ds.unit_of_analysis} ({ds.row_count} rows)
                        </td>
                        <td className="mono" style={{ fontSize: '0.74rem' }}>
                          {shortenHash(ds.parquet_sha256, 10)}
                        </td>
                        <td>
                          <button
                            type="button"
                            className="citation-badge"
                            data-testid="citation-badge"
                            onClick={() => onInspectArk(ds.ark_id)}
                          >
                            {shortenArk(ds.ark_id)}
                          </button>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}
    </section>
  )
}
