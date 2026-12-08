import { useCallback, useEffect, useState } from 'react'
import { ApiHttpError, sonderanceApi } from '../../api/client'
import type {
  AnalyticalRunResponse,
  AttributedBreakItem,
  DatasetDetail,
  DatasetSummary,
  DynamicEventStudyPoint,
  EBUnitEstimate,
  ForecastRegistrationResponse,
} from '../../api/types'
import { shortenArk, shortenHash } from '../../utils/formatting'
import { CausalEventStudyChart } from '../charts/CausalEventStudyChart'
import { EmpiricalBayesShrinkageChart } from '../charts/EmpiricalBayesShrinkageChart'
import {
  ManskiBoundsChart,
  type ManskiBracketRow,
} from '../charts/ManskiBoundsChart'
import {
  PeltBreakOverlayChart,
  type LongitudinalSeriesPoint,
} from '../charts/PeltBreakOverlayChart'
import { QuantileDotplotChart } from '../charts/QuantileDotplotChart'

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
  const [datasetDetails, setDatasetDetails] = useState<Record<string, DatasetDetail>>({})
  const [runs, setRuns] = useState<AnalyticalRunResponse[]>([])
  const [forecasts, setForecasts] = useState<ForecastRegistrationResponse[]>([])
  const [nibrsPanelSeries, setNibrsPanelSeries] = useState<LongitudinalSeriesPoint[]>([])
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
      dsRes.items.slice(0, 6).map(async (d) => {
        const det = await sonderanceApi.getDataset(d.id)
        return [d.id, det] as const
      }),
    )

    let parsedSeries: LongitudinalSeriesPoint[] = []
    const peltRunItem = runRes.items.find((r) => r.method_family === 'PELT_BREAKS')
    if (peltRunItem) {
      try {
        const planRes = await sonderanceApi.compileUnderstanding({
          query_text:
            'Inspect underlying longitudinal dataset panel and measurement coverage breaks',
          modality_hint: 'statistical_causal',
          disclosure_depth: 'scholarly',
          focal_analytical_run_id: peltRunItem.id,
          focal_dataset_id: peltRunItem.dataset_id,
        })
        const panelSlice = planRes.resolved_data_slices.underlying_dataset_panel
        if (panelSlice && panelSlice.rows.length > 0) {
          parsedSeries = panelSlice.rows.map((r) => ({
            period: (r.year ?? r.quarter_index ?? r.period ?? '') as string | number,
            value: Number(r.count ?? r.incident_count ?? r.outcome ?? 0),
            coverage:
              typeof r.agency_coverage === 'number' ? r.agency_coverage : null,
          }))
        }
      } catch {
        // Non-fatal if slice compilation not yet ready
      }
    }

    return {
      datasets: dsRes.items,
      runs: runRes.items,
      forecasts: fcRes.items,
      details: Object.fromEntries(detailEntries),
      parsedSeries,
    }
  }, [])

  const applyDynamicsBundle = useCallback(
    (bundle: Awaited<ReturnType<typeof fetchDynamicsBundle>>) => {
      setDatasets(bundle.datasets)
      setRuns(bundle.runs)
      setForecasts(bundle.forecasts)
      setDatasetDetails(bundle.details)
      if (bundle.parsedSeries.length > 0) {
        setNibrsPanelSeries(bundle.parsedSeries)
      }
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

  const ebRun = runs.find((r) => r.method_family === 'EB_SHRINKAGE') ?? null
  const peltRun = runs.find((r) => r.method_family === 'PELT_BREAKS') ?? null
  const didRun =
    runs.find((r) => r.method_family === 'CALLAWAY_SANTANNA_DID') ?? null
  const manskiRun = runs.find((r) => r.method_family === 'MANSKI_BOUNDS') ?? null

  const passedForecast =
    forecasts.find(
      (f) => f.eligibility_gate_passed && f.forecast_intervals.length > 0,
    ) ?? null
  const abstainedForecast =
    forecasts.find((f) => !f.eligibility_gate_passed) ?? null

  const ebUnits = ((ebRun?.estimates?.units as EBUnitEstimate[] | undefined) ?? [])
  const ebGlobalRate =
    typeof ebRun?.estimates?.global_reference_rate === 'number'
      ? ebRun.estimates.global_reference_rate
      : null

  const peltBreaks =
    (peltRun?.estimates?.attributed_breaks as AttributedBreakItem[] | undefined) ?? []
  const peltDataset = peltRun
    ? datasets.find((d) => d.id === peltRun.dataset_id) ?? null
    : null

  const didEventStudy =
    (didRun?.estimates?.event_study as DynamicEventStudyPoint[] | undefined) ?? []

  const manskiRows =
    extractManskiRowsFromForecast(abstainedForecast).length > 0
      ? extractManskiRowsFromForecast(abstainedForecast)
      : extractManskiRowsFromRun(manskiRun)

  const handleReExecuteRun = async (method: 'eb' | 'did' | 'prohibited_guard') => {
    setBusyAction(method)
    setActionAlert(null)
    try {
      if (method === 'prohibited_guard') {
        const targetDs = datasets[0]
        if (!targetDs) return
        // Intentionally demonstrate Ring 0 compile-time ProhibitedEstimandError guard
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
          unit_of_analysis: 'county-year',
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
          datasets.find((d) => d.slug.includes('state-multilingual')) ?? datasets[0]
        if (!stateDs) return
        const created = await sonderanceApi.executeAnalyticalRun({
          dataset_id: stateDs.id,
          research_question:
            'Re-verify Callaway-Sant’Anna staggered DiD event-study with multiplier bootstrap sup-t bands',
          epistemic_rung: 'RUNG_4_IDENTIFIED_OR_BOUNDED_CAUSAL',
          unit_of_analysis: 'state-year',
          target_inferential_level: 'INSTITUTIONAL_POLICY',
          estimand_label: 'Dynamic Event-Study ATT on Reporting Completeness',
          treatment_variable: 'statutory_language_access_act',
          institutional_mechanism:
            'State statutory multi-lingual victim intake hotlines and agency NIBRS audit requirement',
          method_config: {
            method: 'callaway_santanna_did',
            unit_col: 'unit_id',
            time_col: 'year',
            outcome_col: 'outcome',
            cohort_col: 'first_treat',
            control_group: 'never_treated',
            bootstrap_iterations: 199,
          },
        })
        setActionAlert({
          kind: 'success',
          title: 'Staggered DiD Run Verified',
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
        <span className="section-kicker">
          Section II · Observation-Aware Econometrics &amp; Abstention-First Forecasting
        </span>
        <h1 id="dynamics-heading">
          Honest Quantitative &amp; Partial-Identification Uncertainty Grammar
        </h1>
        <p className="section-lede">
          Every chart below is materialized directly from Zstandard-compressed Apache Parquet
          frames and zero-<code>exec()</code> declarative <code>AnalyticalRun</code> ASTs—separating
          unanchored administrative reporting drops from latent societal incidence and suppressing
          false point-estimate lines inside Manski bounds.
        </p>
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
      <div className="folio-panel-subtle" style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center', gap: '0.75rem' }}>
        <div>
          <strong>Zero-exec() Declarative AST Runner:</strong>{' '}
          <span style={{ color: 'var(--ink-secondary)' }}>
            {datasets.length} CAS Parquet dataset(s) · {runs.length} verified run(s) ·{' '}
            {forecasts.length} pre-registered forecast ledger(s)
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
            Verify Prohibited-Estimand Static Block
          </button>
        </div>
      </div>

      {loading && datasets.length === 0 ? (
        <div className="folio-panel">Loading verified CAS Parquet panels and runs…</div>
      ) : (
        <>
          {/* 1. Side-by-Side 5-Gate Forecast Comparison: Abstention + Manski Bounds vs. Audited Quantile Dotplot */}
          <div className="two-col-grid" style={{ marginBottom: '1.5rem' }}>
            <div>
              {abstainedForecast && (
                <div className="abstention-dossier" style={{ marginBottom: '1rem' }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: '0.4rem' }}>
                    <span className="epistemic-tag status-abstention">
                      5-Gate Refusal · {abstainedForecast.failed_gate_code}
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
                  <h3 style={{ marginTop: '0.55rem' }}>
                    Unanchored Administrative Police Series:{' '}
                    {abstainedForecast.target_quantity}
                  </h3>
                  <p style={{ fontSize: '0.9rem', color: 'var(--ink-secondary)', marginBottom: '0.5rem' }}>
                    {abstainedForecast.abstention_rationale}
                  </p>
                  <div className="mono" style={{ fontSize: '0.74rem', color: 'var(--ink-muted)' }}>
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

          {/* 2. PELT 4-Gate Structural Break Attribution Overlay (2021 FBI NIBRS 64.8% Coverage Drop) */}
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

          {/* 3. Small-Area Empirical Bayes Shrinkage & Staggered Callaway-Sant'Anna Causal Event Study */}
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

            {didRun && didEventStudy.length > 0 && (
              <CausalEventStudyChart
                title="Staggered Statutory Civil-Rights Reporting Act Effects"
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
          </div>

          {/* Registered CAS Parquet Dataset Provenance Ledger */}
          <div className="folio-panel" style={{ marginTop: '1.5rem' }}>
            <div className="folio-header-row">
              <h3>Registered Content-Addressed Parquet Datasets</h3>
              <span className="epistemic-tag">Zstandard Apache Parquet + DuckDB</span>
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
                          <div className="mono" style={{ fontSize: '0.73rem', color: 'var(--ink-muted)' }}>
                            {ds.slug} · v{ds.version}
                          </div>
                        </td>
                        <td>
                          <span className="mono" style={{ fontSize: '0.76rem' }}>
                            {det?.source_modality ?? 'PARQUET_PANEL'} ·{' '}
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
