import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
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
import { computeEpisodeBracketsFromRows } from '../../utils/mseBrackets'
import {
  AlbersSpatialMapChart,
  type SpatialMoranSummary,
  type StateCoverageDatum,
} from '../charts/AlbersSpatialMapChart'
import { CausalEventStudyChart } from '../charts/CausalEventStudyChart'
import {
  CountySpatialMoranPanel,
  type CountyLisaUnitItem,
  type CountySpatialMoranPayload,
} from '../charts/CountySpatialMoranPanel'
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

interface MunicipalJurisdictionMeta {
  jurisdictionKey: string
  jurisdictionName: string
  censusRegion: string
  reportingScopeRegime: string
  completeYearCounts: Array<{ year: number; incidentCount: number }>
  excludedPartialYears: number[]
}

function cleanHorizonLabel(raw: Record<string, unknown>, idx: number): string {
  if (typeof raw.period === 'number' || typeof raw.period === 'string') {
    return String(raw.period)
  }
  if (typeof raw.year === 'number' || typeof raw.year === 'string') {
    return String(raw.year)
  }
  if (typeof raw.horizon_or_period === 'string' && raw.horizon_or_period.trim()) {
    return raw.horizon_or_period.replace(/\s*\(gamma=[^)]+\)\s*/i, '').trim()
  }
  if (typeof raw.label === 'string' && raw.label.trim()) {
    return raw.label.trim()
  }
  return `Horizon ${idx + 1}`
}

function extractManskiRowsFromForecast(
  fc: ForecastRegistrationResponse | null,
): ManskiBracketRow[] {
  if (!fc || !Array.isArray(fc.manski_bounds_fallback)) return []
  return fc.manski_bounds_fallback
    .map((item, idx) => {
      const raw = item as unknown as Record<string, unknown>
      const lower =
        typeof raw.bound_lower === 'number'
          ? raw.bound_lower
          : typeof raw.lower_bound === 'number'
            ? raw.lower_bound
            : null
      const upper =
        typeof raw.bound_upper === 'number'
          ? raw.bound_upper
          : typeof raw.upper_bound === 'number'
            ? raw.upper_bound
            : null
      if (lower === null || upper === null) return null
      const gamma =
        typeof raw.gamma_lower === 'number'
          ? raw.gamma_lower
          : typeof raw.gamma === 'number'
            ? raw.gamma
            : null
      return {
        label: cleanHorizonLabel(raw, idx),
        gamma,
        lower,
        upper,
      } satisfies ManskiBracketRow
    })
    .filter((row): row is ManskiBracketRow => row !== null)
}

function extractManskiRowsFromRun(
  run: AnalyticalRunResponse | null,
): ManskiBracketRow[] {
  if (!run) return []
  const annualBounds = run.estimates?.bounds
  if (Array.isArray(annualBounds) && annualBounds.length > 0) {
    const out: ManskiBracketRow[] = []
    for (let idx = 0; idx < annualBounds.length; idx++) {
      const pt = annualBounds[idx] as Record<string, unknown>
      const lower =
        typeof pt.lower_bound === 'number'
          ? pt.lower_bound
          : typeof pt.bound_lower === 'number'
            ? pt.bound_lower
            : null
      const upper =
        typeof pt.upper_bound === 'number'
          ? pt.upper_bound
          : typeof pt.bound_upper === 'number'
            ? pt.bound_upper
            : null
      if (lower !== null && upper !== null) {
        out.push({
          label: cleanHorizonLabel(pt, idx),
          gamma:
            typeof pt.gamma_lower === 'number'
              ? pt.gamma_lower
              : typeof pt.gamma === 'number'
                ? pt.gamma
                : null,
          lower,
          upper,
        })
      }
    }
    if (out.length > 0) return out
  }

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

function buildMunicipalJurisdictionIndex(
  rows: Array<Record<string, unknown>>,
): MunicipalJurisdictionMeta[] {
  const byKey = new Map<
    string,
    {
      jurisdictionKey: string
      jurisdictionName: string
      censusRegion: string
      reportingScopeRegime: string
      completeCountsByYear: Map<number, number>
      excludedPartialYears: Set<number>
    }
  >()

  for (const row of rows) {
    const jKey = String(row.jurisdiction_key ?? '').trim()
    if (!jKey) continue
    const yr = Number(row.year ?? 0)
    if (!Number.isFinite(yr) || yr <= 0) continue
    const cnt = Number(row.incident_count ?? 0)
    const isPartial = Boolean(row.is_partial_year_right_truncated)

    let entry = byKey.get(jKey)
    if (!entry) {
      entry = {
        jurisdictionKey: jKey,
        jurisdictionName: String(row.jurisdiction_name ?? jKey),
        censusRegion: String(row.census_region ?? ''),
        reportingScopeRegime: String(row.reporting_scope_regime ?? 'UNSPECIFIED_REGIME'),
        completeCountsByYear: new Map<number, number>(),
        excludedPartialYears: new Set<number>(),
      }
      byKey.set(jKey, entry)
    }

    if (isPartial) {
      entry.excludedPartialYears.add(yr)
    } else if (Number.isFinite(cnt)) {
      entry.completeCountsByYear.set(
        yr,
        (entry.completeCountsByYear.get(yr) ?? 0) + cnt,
      )
    }
  }

  return Array.from(byKey.values())
    .map((entry) => ({
      jurisdictionKey: entry.jurisdictionKey,
      jurisdictionName: entry.jurisdictionName,
      censusRegion: entry.censusRegion,
      reportingScopeRegime: entry.reportingScopeRegime,
      completeYearCounts: Array.from(entry.completeCountsByYear.entries())
        .sort((a, b) => a[0] - b[0])
        .map(([year, incidentCount]) => ({ year, incidentCount })),
      excludedPartialYears: Array.from(entry.excludedPartialYears).sort(
        (a, b) => a - b,
      ),
    }))
    .sort((a, b) => a.jurisdictionName.localeCompare(b.jurisdictionName))
}

function friendlyDatasetSelectorLabel(ds: DatasetSummary): string {
  if (ds.slug.includes('dual-modality')) {
    return 'National FBI UCR/NIBRS & BJS NCVS Panel'
  }
  if (ds.slug.includes('nyc_nypd')) {
    return 'NYC NYPD Five-Borough Panel (2019–2026 Q3)'
  }
  if (ds.slug.includes('ny_state_dcjs')) {
    return 'NYS DCJS 62-County Panel (2010–2024)'
  }
  if (ds.slug.includes('multi_region_municipal')) {
    return 'Multi-Region Municipal Bias Panels (2016–2026)'
  }
  if (ds.slug.includes('us-50state-nibrs')) {
    return '50-State + D.C. NIBRS & Spatial Panel'
  }
  if (ds.slug.includes('county-census-denominator')) {
    return 'Multi-Decade County Census Denominator Panel'
  }
  return ds.title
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
  const [hydratingDatasetIds, setHydratingDatasetIds] = useState<
    Record<string, boolean>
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

  // Panel dataset / slice selectors across National + Full-Catalog Regional panels
  const [selectedManskiDatasetId, setSelectedManskiDatasetId] =
    useState<string>('')
  const [selectedGamma, setSelectedGamma] = useState<number | null>(null)
  const [selectedPeltDatasetId, setSelectedPeltDatasetId] =
    useState<string>('')
  const [selectedNycBoroughFips, setSelectedNycBoroughFips] =
    useState<string>('CITYWIDE')
  const [selectedMunicipalJurisdiction, setSelectedMunicipalJurisdiction] =
    useState<string>('')
  const [selectedSpatialDatasetId, setSelectedSpatialDatasetId] =
    useState<string>('')
  const [selectedEbRunId, setSelectedEbRunId] = useState<string>('')

  const inFlightRowsRef = useRef<Set<string>>(new Set())

  const ensureDatasetRowsLoaded = useCallback(
    async (datasetId: string) => {
      if (
        !datasetId ||
        datasetRowsById[datasetId] ||
        inFlightRowsRef.current.has(datasetId)
      ) {
        return
      }
      inFlightRowsRef.current.add(datasetId)
      setHydratingDatasetIds((prev) => ({ ...prev, [datasetId]: true }))
      try {
        const rowsRes = await sonderanceApi.getDatasetRows(datasetId, 2000)
        setDatasetRowsById((prev) => ({ ...prev, [datasetId]: rowsRes }))
      } catch {
        // Leave graceful empty fallback if dataset rows cannot be fetched
      } finally {
        inFlightRowsRef.current.delete(datasetId)
        setHydratingDatasetIds((prev) => {
          const next = { ...prev }
          delete next[datasetId]
          return next
        })
      }
    },
    [datasetRowsById],
  )

  const fetchDynamicsBundle = useCallback(async () => {
    const [dsRes, runRes, fcRes] = await Promise.all([
      sonderanceApi.listDatasets(),
      sonderanceApi.listRuns(),
      sonderanceApi.listForecasts(),
    ])

    // Hydrate metadata for ALL registered datasets (including full 11-manifest catalog)
    const detailEntries = await Promise.all(
      dsRes.items.map(async (d) => {
        try {
          const det = await sonderanceApi.getDataset(d.id)
          return [d.id, det] as const
        } catch {
          return null
        }
      }),
    )

    // Pre-hydrate live CAS Parquet rows for core national panels + regional interactive panels
    const targetRowDatasets = dsRes.items.filter(
      (d) =>
        d.slug.includes('dual-modality') ||
        d.slug.includes('us-50state-nibrs') ||
        d.slug.includes('multilist-mse') ||
        d.slug.includes('nyc_nypd') ||
        d.slug.includes('ny_state_dcjs') ||
        d.slug.includes('multi_region_municipal'),
    )
    const rowEntries = await Promise.all(
      targetRowDatasets.map(async (d) => {
        try {
          const rowsRes = await sonderanceApi.getDatasetRows(d.id, 2000)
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

  const dualDatasetObj = useMemo(
    () => datasets.find((d) => d.slug.includes('dual-modality')) ?? null,
    [datasets],
  )
  const spatial50StateObj = useMemo(
    () => datasets.find((d) => d.slug.includes('us-50state-nibrs')) ?? null,
    [datasets],
  )
  const nycNypdObj = useMemo(
    () => datasets.find((d) => d.slug.includes('nyc_nypd')) ?? null,
    [datasets],
  )
  const nyDcjsObj = useMemo(
    () => datasets.find((d) => d.slug.includes('ny_state_dcjs')) ?? null,
    [datasets],
  )
  const municipalObj = useMemo(
    () =>
      datasets.find((d) => d.slug.includes('multi_region_municipal')) ?? null,
    [datasets],
  )
  const mseDatasetObj = useMemo(
    () => datasets.find((d) => d.slug.includes('multilist-mse')) ?? null,
    [datasets],
  )

  const municipalJurisdictions = useMemo(() => {
    if (!municipalObj) return []
    const payload = datasetRowsById[municipalObj.id]
    if (!payload) return []
    return buildMunicipalJurisdictionIndex(payload.rows)
  }, [municipalObj, datasetRowsById])

  const activeMunicipalMeta = useMemo(() => {
    if (municipalJurisdictions.length === 0) return null
    return (
      municipalJurisdictions.find(
        (m) => m.jurisdictionKey === selectedMunicipalJurisdiction,
      ) ?? municipalJurisdictions[0]
    )
  }, [municipalJurisdictions, selectedMunicipalJurisdiction])

  // --- 1. Manski Bounds & 5-Gate Abstention Regional Dataset Switcher ---
  const manskiCandidateDatasets = useMemo(() => {
    const ordered: DatasetSummary[] = []
    const seen = new Set<string>()
    const addIfPresent = (ds: DatasetSummary | null) => {
      if (ds && !seen.has(ds.id)) {
        seen.add(ds.id)
        ordered.push(ds)
      }
    }
    addIfPresent(dualDatasetObj)
    addIfPresent(nycNypdObj)
    addIfPresent(nyDcjsObj)
    addIfPresent(municipalObj)
    for (const fc of forecasts) {
      if (!fc.eligibility_gate_passed && fc.dataset_id) {
        addIfPresent(datasets.find((d) => d.id === fc.dataset_id) ?? null)
      }
    }
    for (const r of runs) {
      if (r.method_family === 'MANSKI_BOUNDS') {
        addIfPresent(datasets.find((d) => d.id === r.dataset_id) ?? null)
      }
    }
    return ordered
  }, [datasets, dualDatasetObj, nycNypdObj, nyDcjsObj, municipalObj, forecasts, runs])

  const activeManskiDataset = useMemo(
    () =>
      manskiCandidateDatasets.find((d) => d.id === selectedManskiDatasetId) ??
      manskiCandidateDatasets[0] ??
      null,
    [manskiCandidateDatasets, selectedManskiDatasetId],
  )

  const activeAbstainedForecast = useMemo(() => {
    if (activeManskiDataset) {
      const exact = forecasts.find(
        (f) =>
          !f.eligibility_gate_passed &&
          f.dataset_id === activeManskiDataset.id,
      )
      if (exact) return exact
    }
    if (!activeManskiDataset || activeManskiDataset.id === dualDatasetObj?.id) {
      return (
        forecasts.find(
          (f) =>
            !f.eligibility_gate_passed &&
            (f.dataset_id === dualDatasetObj?.id ||
              (f.target_quantity ?? '').toLowerCase().includes('fbi')),
        ) ??
        forecasts.find((f) => !f.eligibility_gate_passed) ??
        null
      )
    }
    return null
  }, [activeManskiDataset, dualDatasetObj, forecasts])

  const activeManskiRun = useMemo(() => {
    if (activeManskiDataset) {
      const exact = runs.find(
        (r) =>
          r.method_family === 'MANSKI_BOUNDS' &&
          r.dataset_id === activeManskiDataset.id,
      )
      if (exact) return exact
    }
    if (!activeManskiDataset || activeManskiDataset.id === dualDatasetObj?.id) {
      return runs.find((r) => r.method_family === 'MANSKI_BOUNDS') ?? null
    }
    return null
  }, [activeManskiDataset, dualDatasetObj, runs])

  const isManskiMunicipal =
    Boolean(municipalObj) && activeManskiDataset?.id === municipalObj?.id

  const activeManskiRows = useMemo<ManskiBracketRow[]>(() => {
    const fcRows = extractManskiRowsFromForecast(activeAbstainedForecast)
    if (fcRows.length > 0) return fcRows
    const runRows = extractManskiRowsFromRun(activeManskiRun)
    if (runRows.length > 0) return runRows

    // Within-regime nonparametric Manski underreporting bounds for single selected municipal jurisdiction
    if (isManskiMunicipal && activeMunicipalMeta) {
      const nonReportingRegimes = [0.35, 0.5, 0.65]
      const out: ManskiBracketRow[] = []
      for (const pt of activeMunicipalMeta.completeYearCounts) {
        for (const nonRep of nonReportingRegimes) {
          const reportingProb = 1 - nonRep
          out.push({
            label: String(pt.year),
            gamma: nonRep,
            lower: Math.round(pt.incidentCount),
            upper: Math.round((pt.incidentCount / reportingProb) * 100) / 100,
          })
        }
      }
      return out
    }
    return []
  }, [
    activeAbstainedForecast,
    activeManskiRun,
    isManskiMunicipal,
    activeMunicipalMeta,
  ])

  // --- 2. PELT Longitudinal Panel Regional Dataset Switcher ---
  const peltCandidateDatasets = useMemo(() => {
    const ordered: DatasetSummary[] = []
    const seen = new Set<string>()
    const addIfPresent = (ds: DatasetSummary | null) => {
      if (ds && !seen.has(ds.id)) {
        seen.add(ds.id)
        ordered.push(ds)
      }
    }
    addIfPresent(dualDatasetObj)
    addIfPresent(nycNypdObj)
    addIfPresent(nyDcjsObj)
    addIfPresent(municipalObj)
    for (const r of runs) {
      if (r.method_family === 'PELT_BREAKS') {
        addIfPresent(datasets.find((d) => d.id === r.dataset_id) ?? null)
      }
    }
    return ordered
  }, [datasets, dualDatasetObj, nycNypdObj, nyDcjsObj, municipalObj, runs])

  const activePeltDataset = useMemo(
    () =>
      peltCandidateDatasets.find((d) => d.id === selectedPeltDatasetId) ??
      peltCandidateDatasets[0] ??
      null,
    [peltCandidateDatasets, selectedPeltDatasetId],
  )

  const activePeltRun = useMemo(() => {
    if (!activePeltDataset) {
      return runs.find((r) => r.method_family === 'PELT_BREAKS') ?? null
    }
    return (
      runs.find(
        (r) =>
          r.method_family === 'PELT_BREAKS' &&
          r.dataset_id === activePeltDataset.id,
      ) ?? null
    )
  }, [activePeltDataset, runs])

  const nycBoroughOptions = useMemo(() => {
    if (!activePeltRun || !activePeltDataset?.slug.includes('nyc_nypd')) return []
    const rawPanels = activePeltRun.estimates?.borough_panels as
      | Record<
          string,
          {
            county_fips: string
            county_name: string
            annual_counts?: Array<{ year: number; incident_count: number }>
            attributed_breaks?: AttributedBreakItem[]
          }
        >
      | undefined
    if (!rawPanels || typeof rawPanels !== 'object') return []
    return Object.values(rawPanels).sort((a, b) =>
      a.county_name.localeCompare(b.county_name),
    )
  }, [activePeltRun, activePeltDataset])

  const activePeltSeriesAndBreaks = useMemo<{
    series: LongitudinalSeriesPoint[]
    breaks: AttributedBreakItem[]
    note: string | null
  }>(() => {
    if (!activePeltDataset) {
      return { series: [], breaks: [], note: null }
    }

    // Case A: NYC NYPD Five-Borough PELT Run (with complete years 2019-2025 & right-truncation guard)
    if (activePeltDataset.slug.includes('nyc_nypd')) {
      const diagNote =
        typeof activePeltRun?.diagnostics?.right_truncation_guard_note === 'string'
          ? activePeltRun.diagnostics.right_truncation_guard_note
          : 'Right-truncation guard: partial-year Q1–Q3 2026 observations are excluded from annual PELT segmentation.'
      if (selectedNycBoroughFips !== 'CITYWIDE') {
        const bp = nycBoroughOptions.find(
          (b) => b.county_fips === selectedNycBoroughFips,
        )
        if (bp && Array.isArray(bp.annual_counts)) {
          return {
            series: bp.annual_counts.map((pt) => ({
              period: pt.year,
              value: pt.incident_count,
              coverage: null,
            })),
            breaks: bp.attributed_breaks ?? [],
            note: `${bp.county_name} (FIPS ${bp.county_fips}) complete calendar years 2019–2025. ${diagNote}`,
          }
        }
      }
      const citywide = activePeltRun?.estimates?.citywide_annual_counts as
        | Array<{ year: number; incident_count: number }>
        | undefined
      if (Array.isArray(citywide) && citywide.length > 0) {
        return {
          series: citywide.map((pt) => ({
            period: pt.year,
            value: pt.incident_count,
            coverage: null,
          })),
          breaks:
            (activePeltRun?.estimates?.attributed_breaks as
              | AttributedBreakItem[]
              | undefined) ?? [],
          note: diagNote,
        }
      }
      // Fallback: aggregate hydrated Parquet rows by year <= 2025
      const rawRows = datasetRowsById[activePeltDataset.id]?.rows ?? []
      const byYr = new Map<number, number>()
      for (const r of rawRows) {
        const yr = Number(r.year ?? 0)
        if (yr >= 2019 && yr <= 2025) {
          byYr.set(yr, (byYr.get(yr) ?? 0) + Number(r.incident_count ?? 0))
        }
      }
      return {
        series: Array.from(byYr.entries())
          .sort((a, b) => a[0] - b[0])
          .map(([period, value]) => ({ period, value, coverage: null })),
        breaks: [],
        note: diagNote,
      }
    }

    // Case B: NY State DCJS 62-County Panel (2010–2024 statewide annual aggregation)
    if (activePeltDataset.slug.includes('ny_state_dcjs')) {
      const rawRows = datasetRowsById[activePeltDataset.id]?.rows ?? []
      const byYr = new Map<number, number>()
      for (const r of rawRows) {
        const yr = Number(r.year ?? 0)
        if (yr > 0) {
          byYr.set(yr, (byYr.get(yr) ?? 0) + Number(r.total_incidents ?? 0))
        }
      }
      const knownBreaks =
        datasetRowsById[activePeltDataset.id]?.known_measurement_breaks ??
        datasetDetails[activePeltDataset.id]?.known_measurement_breaks ??
        []
      const sorted = Array.from(byYr.entries()).sort((a, b) => a[0] - b[0])
      const pseudoBreaks: AttributedBreakItem[] = knownBreaks
        .map((kb): AttributedBreakItem | null => {
          const yr = Number(kb.year ?? 0)
          const idx = sorted.findIndex(([y]) => y === yr)
          if (idx < 0) return null
          return {
            break_index: idx,
            break_period: yr,
            pre_mean: idx > 0 ? sorted[idx - 1][1] : sorted[idx][1],
            post_mean: sorted[idx][1],
            relative_change:
              idx > 0 && sorted[idx - 1][1] > 0
                ? (sorted[idx][1] - sorted[idx - 1][1]) / sorted[idx - 1][1]
                : 0,
            classification: 'DOCUMENTED_MEASUREMENT_REGIME_SHIFT',
            matched_known_break_label: String(
              kb.code ?? kb.description ?? 'Documented DCJS Reporting Break',
            ),
            rationale: String(kb.description ?? ''),
          }
        })
        .filter((b): b is AttributedBreakItem => b !== null)

      return {
        series: sorted.map(([period, value]) => ({
          period,
          value,
          coverage: null,
        })),
        breaks: pseudoBreaks,
        note: 'Aggregated across all 62 New York counties (2010–2024 NY State DCJS certified annual counts). Administrative reporting changes remain MNAR.',
      }
    }

    // Case C: Multi-Region Municipal Bias Panels (strict within-regime single jurisdiction!)
    if (activePeltDataset.slug.includes('multi_region_municipal')) {
      if (!activeMunicipalMeta) {
        return { series: [], breaks: [], note: null }
      }
      const partialNote =
        activeMunicipalMeta.excludedPartialYears.length > 0
          ? ` Right-truncation guard excluded partial year(s): ${activeMunicipalMeta.excludedPartialYears.join(', ')}.`
          : ''
      return {
        series: activeMunicipalMeta.completeYearCounts.map((pt) => ({
          period: pt.year,
          value: pt.incidentCount,
          coverage: null,
        })),
        breaks: [],
        note: `Strict within-regime view for ${activeMunicipalMeta.jurisdictionName} (${activeMunicipalMeta.reportingScopeRegime}). Raw municipal counts are never pooled across incompatible statutory/non-criminal bias definitions.${partialNote}`,
      }
    }

    // Default Case D: National Dual-Modality FBI/NCVS PELT Run
    const payload = datasetRowsById[activePeltDataset.id]
    const series: LongitudinalSeriesPoint[] = payload
      ? payload.rows.map((r) => ({
          period: (r.year ?? r.quarter_index ?? r.period ?? '') as
            | string
            | number,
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
      : []

    return {
      series,
      breaks:
        (activePeltRun?.estimates?.attributed_breaks as
          | AttributedBreakItem[]
          | undefined) ?? [],
      note: null,
    }
  }, [
    activePeltDataset,
    activePeltRun,
    selectedNycBoroughFips,
    nycBoroughOptions,
    datasetRowsById,
    datasetDetails,
    activeMunicipalMeta,
  ])

  // --- 3. Spatial Moran / LISA Panel Switcher (50-State Albers vs NY 62-County DCJS) ---
  const spatialCandidateDatasets = useMemo(() => {
    const ordered: DatasetSummary[] = []
    const seen = new Set<string>()
    const addIfPresent = (ds: DatasetSummary | null) => {
      if (ds && !seen.has(ds.id)) {
        seen.add(ds.id)
        ordered.push(ds)
      }
    }
    addIfPresent(spatial50StateObj)
    for (const r of runs) {
      if (r.method_family === 'SPATIAL_MORAN') {
        addIfPresent(datasets.find((d) => d.id === r.dataset_id) ?? null)
      }
    }
    return ordered
  }, [datasets, spatial50StateObj, runs])

  const activeSpatialDataset = useMemo(
    () =>
      spatialCandidateDatasets.find((d) => d.id === selectedSpatialDatasetId) ??
      spatialCandidateDatasets[0] ??
      null,
    [spatialCandidateDatasets, selectedSpatialDatasetId],
  )

  const activeSpatialRun = useMemo(() => {
    if (!activeSpatialDataset) {
      return runs.find((r) => r.method_family === 'SPATIAL_MORAN') ?? null
    }
    return (
      runs.find(
        (r) =>
          r.method_family === 'SPATIAL_MORAN' &&
          r.dataset_id === activeSpatialDataset.id,
      ) ?? null
    )
  }, [activeSpatialDataset, runs])

  const isCountySpatialRun = useMemo(() => {
    if (!activeSpatialRun) return false
    const lisa = activeSpatialRun.estimates?.lisa_units as
      | Array<Record<string, unknown>>
      | undefined
    if (Array.isArray(lisa) && lisa.length > 0) {
      const sampleId = String(lisa[0]?.unit_id ?? '')
      if (/^\d{5}$/.test(sampleId) || Boolean(lisa[0]?.county_fips)) return true
    }
    return Boolean(activeSpatialDataset?.slug.includes('ny_state_dcjs'))
  }, [activeSpatialRun, activeSpatialDataset])

  const stateMoranSummary = useMemo<SpatialMoranSummary | null>(() => {
    if (!activeSpatialRun || isCountySpatialRun) return null
    const est = activeSpatialRun.estimates ?? {}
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
  }, [activeSpatialRun, isCountySpatialRun])

  const countyMoranPayload = useMemo<CountySpatialMoranPayload | null>(() => {
    if (!activeSpatialRun || !isCountySpatialRun) return null
    const est = activeSpatialRun.estimates ?? {}
    const lisa = Array.isArray(est.lisa_units)
      ? (est.lisa_units as CountyLisaUnitItem[])
      : []
    if (typeof est.morans_i !== 'number' || lisa.length === 0) return null
    return {
      morans_i: est.morans_i,
      expected_i: typeof est.expected_i === 'number' ? est.expected_i : -0.016,
      z_score: typeof est.z_score === 'number' ? est.z_score : undefined,
      p_value_permutation:
        typeof est.p_value_permutation === 'number'
          ? est.p_value_permutation
          : undefined,
      p_value_normal:
        typeof est.p_value_normal === 'number' ? est.p_value_normal : undefined,
      fdr_alpha:
        typeof activeSpatialRun.uncertainty?.fdr_alpha === 'number'
          ? activeSpatialRun.uncertainty.fdr_alpha
          : 0.05,
      cluster_counts: (est.cluster_counts ?? {}) as Record<string, number>,
      lisa_units: lisa,
    }
  }, [activeSpatialRun, isCountySpatialRun])

  const stateCoverageRows = useMemo<StateCoverageDatum[]>(() => {
    if (!spatial50StateObj) return []
    const payload = datasetRowsById[spatial50StateObj.id]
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
  }, [spatial50StateObj, datasetRowsById])

  // --- 4. Dual-Modality, DiD, Empirical Bayes (Unstructured & BYM2), MSE (BMA) & Extended Runs ---
  const ebRuns = useMemo(
    () =>
      runs.filter(
        (r) =>
          r.method_family === 'EB_SHRINKAGE' ||
          r.method_family === 'BYM2_SPATIAL_EB',
      ),
    [runs],
  )
  const activeEbRun = useMemo(
    () => ebRuns.find((r) => r.id === selectedEbRunId) ?? ebRuns[0] ?? null,
    [ebRuns, selectedEbRunId],
  )

  const didRun = useMemo(
    () => runs.find((r) => r.method_family === 'CALLAWAY_SANTANNA_DID') ?? null,
    [runs],
  )
  const sdidRun = useMemo(
    () => runs.find((r) => r.method_family === 'SYNTHETIC_DID') ?? null,
    [runs],
  )
  const hawkesRun = useMemo(
    () => runs.find((r) => r.method_family === 'HAWKES_CONTAGION') ?? null,
    [runs],
  )
  const duncanDavisRun = useMemo(
    () =>
      runs.find((r) => r.method_family === 'DUNCAN_DAVIS_ECOLOGICAL_BOUNDS') ??
      null,
    [runs],
  )
  const mseRun = useMemo(
    () =>
      runs.find(
        (r) =>
          r.method_family === 'MSE_CAPTURE_RECAPTURE' &&
          r.diagnostics?.selection_criterion === 'bma',
      ) ??
      (mseDatasetObj
        ? runs.find(
            (r) =>
              r.method_family === 'MSE_CAPTURE_RECAPTURE' &&
              r.dataset_id === mseDatasetObj.id,
          )
        : undefined) ??
      runs.find((r) => r.method_family === 'MSE_CAPTURE_RECAPTURE') ??
      null,
    [runs, mseDatasetObj],
  )

  const passedForecast = useMemo(
    () =>
      forecasts.find(
        (f) => f.eligibility_gate_passed && f.forecast_intervals.length > 0,
      ) ?? null,
    [forecasts],
  )

  const ebUnits = useMemo(() => {
    const raw = (activeEbRun?.estimates?.units as Array<Record<string, unknown>> | undefined) ?? []
    return raw.map((u) => ({
      unit_id: String(u.county_name ? `${u.county_name} (${u.unit_id})` : u.unit_id ?? 'unit'),
      count: Number(u.count ?? 0),
      population: Number(u.population ?? 0),
      crude_rate: Number(u.crude_rate ?? 0),
      shrunk_rate: Number(
        u.bym2_shrunk_rate ?? u.shrunk_rate ?? u.shrunk_posterior_mean_rate ?? 0,
      ),
      shrinkage_weight: Number(u.shrinkage_weight ?? 0),
      credible_lower:
        typeof u.credible_lower === 'number'
          ? u.credible_lower
          : typeof u.ci_lower === 'number'
            ? u.ci_lower
            : undefined,
      credible_upper:
        typeof u.credible_upper === 'number'
          ? u.credible_upper
          : typeof u.ci_upper === 'number'
            ? u.ci_upper
            : undefined,
    })) satisfies EBUnitEstimate[]
  }, [activeEbRun])

  const ebGlobalRate =
    typeof activeEbRun?.estimates?.global_reference_rate === 'number'
      ? activeEbRun.estimates.global_reference_rate
      : null

  const dualModalityRows = useMemo<DualModalityYearRow[]>(() => {
    if (!dualDatasetObj) return []
    const payload = datasetRowsById[dualDatasetObj.id]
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
        ncvs_se: typeof r.ncvs_se === 'number' ? r.ncvs_se : null,
        ncvs_ci95_lower:
          typeof r.ncvs_ci95_lower === 'number' ? r.ncvs_ci95_lower : null,
        ncvs_ci95_upper:
          typeof r.ncvs_ci95_upper === 'number' ? r.ncvs_ci95_upper : null,
        ncvs_nonreporting_se:
          typeof r.ncvs_nonreporting_se === 'number'
            ? r.ncvs_nonreporting_se
            : null,
        ncvs_variance_method:
          typeof r.ncvs_variance_method === 'string'
            ? r.ncvs_variance_method
            : null,
      }))
  }, [dualDatasetObj, datasetRowsById])

  const dualTaxonomyBreaks = useMemo(() => {
    if (!dualDatasetObj) return []
    return datasetRowsById[dualDatasetObj.id]?.census_taxonomy_breaks ?? []
  }, [dualDatasetObj, datasetRowsById])

  const mseEpisodes = useMemo(() => {
    const rawRows = mseDatasetObj
      ? datasetRowsById[mseDatasetObj.id]?.rows ?? []
      : []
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
            typeof mseRun.uncertainty?.ci_lower === 'number'
              ? mseRun.uncertainty.ci_lower
              : typeof mseRun.estimates?.ci_lower === 'number'
                ? mseRun.estimates.ci_lower
                : undefined,
          ci_upper:
            typeof mseRun.uncertainty?.ci_upper === 'number'
              ? mseRun.uncertainty.ci_upper
              : typeof mseRun.estimates?.ci_upper === 'number'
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
  }, [mseDatasetObj, datasetRowsById, mseRun])

  const didEventStudy =
    (didRun?.estimates?.event_study as DynamicEventStudyPoint[] | undefined) ??
    []
  const honestDidPayload = (didRun?.sensitivity?.honest_did ??
    null) as HonestDidSensitivityPayload | null

  // Hydrate Parquet rows on demand if an active panel dataset isn't loaded yet
  useEffect(() => {
    const candidateIds = [
      activeManskiDataset?.id,
      activePeltDataset?.id,
      activeSpatialDataset?.id,
    ].filter((id): id is string => Boolean(id))

    let cancelled = false
    for (const dsId of candidateIds) {
      if (datasetRowsById[dsId] || inFlightRowsRef.current.has(dsId)) continue
      inFlightRowsRef.current.add(dsId)
      void sonderanceApi
        .getDatasetRows(dsId, 2000)
        .then((rowsRes) => {
          if (!cancelled) {
            setDatasetRowsById((prev) => ({ ...prev, [dsId]: rowsRes }))
          }
        })
        .catch(() => {})
        .finally(() => {
          inFlightRowsRef.current.delete(dsId)
        })
    }
    return () => {
      cancelled = true
    }
  }, [
    activeManskiDataset,
    activePeltDataset,
    activeSpatialDataset,
    datasetRowsById,
  ])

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
          datasets.find((d) => d.slug.includes('county-census')) ??
          datasets.find((d) => d.slug.includes('county')) ??
          datasets[0]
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
            Honest statistical ranges across {datasets.length > 0 ? datasets.length : 'live'} public datasets.
          </span>{' '}
          <span className="tone-grey">
            Reporting drops are separated from real shifts, central trend lines
            stay hidden inside partial-identification brackets, and unsafe
            forecasts are blocked before they render.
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
          {/* 1. 5-Gate Forecast Abstention & Manski Bounds (with Regional Switcher) vs. Audited Quantile Dotplot */}
          <div className="two-col-grid" style={{ marginBottom: '1.5rem' }}>
            <div>
              {manskiCandidateDatasets.length > 0 && (
                <div
                  className="folio-panel-subtle"
                  style={{
                    marginBottom: '0.75rem',
                    display: 'flex',
                    flexWrap: 'wrap',
                    gap: '0.6rem',
                    alignItems: 'end',
                  }}
                >
                  <label
                    className="field-label"
                    htmlFor="manski-dataset-selector"
                    style={{ flex: '1 1 240px' }}
                  >
                    <span>Manski Partial-ID Panel (National &amp; Regional)</span>
                    <select
                      id="manski-dataset-selector"
                      data-testid="manski-dataset-selector"
                      value={activeManskiDataset?.id ?? ''}
                      onChange={(e) => {
                        const nextId = e.target.value
                        setSelectedManskiDatasetId(nextId)
                        setSelectedGamma(null)
                        void ensureDatasetRowsLoaded(nextId)
                      }}
                    >
                      {manskiCandidateDatasets.map((ds) => (
                        <option key={ds.id} value={ds.id}>
                          {friendlyDatasetSelectorLabel(ds)}
                        </option>
                      ))}
                    </select>
                  </label>

                  {isManskiMunicipal && municipalJurisdictions.length > 0 && (
                    <label
                      className="field-label"
                      htmlFor="manski-municipal-jurisdiction-select"
                      style={{ flex: '1 1 210px' }}
                    >
                      <span>Within-Regime Jurisdiction</span>
                      <select
                        id="manski-municipal-jurisdiction-select"
                        data-testid="manski-municipal-jurisdiction-select"
                        value={activeMunicipalMeta?.jurisdictionKey ?? ''}
                        onChange={(e) => {
                          setSelectedMunicipalJurisdiction(e.target.value)
                          setSelectedGamma(null)
                        }}
                      >
                        {municipalJurisdictions.map((m) => (
                          <option key={m.jurisdictionKey} value={m.jurisdictionKey}>
                            {m.jurisdictionName} ({m.censusRegion})
                          </option>
                        ))}
                      </select>
                    </label>
                  )}
                </div>
              )}

              {activeAbstainedForecast && (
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
                      5-Gate Refusal ({activeAbstainedForecast.failed_gate_code})
                    </span>
                    <button
                      type="button"
                      className="citation-badge"
                      data-testid="citation-badge"
                      onClick={() => onInspectArk(activeAbstainedForecast.ark_id)}
                    >
                      {shortenArk(activeAbstainedForecast.ark_id)}
                    </button>
                  </div>
                  <h3 style={{ marginTop: '0.55rem', fontWeight: 400 }}>
                    Unanchored Administrative Police Series:{' '}
                    {activeAbstainedForecast.target_quantity}
                  </h3>
                  <p
                    style={{
                      fontSize: '0.9rem',
                      color: 'var(--ink-secondary)',
                      marginBottom: '0.5rem',
                    }}
                  >
                    {activeAbstainedForecast.abstention_rationale}
                  </p>
                  <div
                    className="mono"
                    style={{ fontSize: '0.74rem', color: 'var(--grey)' }}
                  >
                    Pre-Registration SHA-256:{' '}
                    {shortenHash(activeAbstainedForecast.preregistration_sha256, 14)}
                  </div>
                </div>
              )}

              {isManskiMunicipal && activeMunicipalMeta && (
                <div
                  className="legal-divergence-callout"
                  data-testid="municipal-comparability-guardrail"
                  style={{ marginBottom: '0.75rem' }}
                >
                  <strong>Reporting-Scope Comparability Guardrail:</strong>{' '}
                  {activeMunicipalMeta.jurisdictionName} operates under{' '}
                  <code>{activeMunicipalMeta.reportingScopeRegime}</code>. Counts are
                  bounded strictly within this jurisdiction (never pooled across criminal-only vs.
                  criminal + non-criminal bias regimes).
                  {activeMunicipalMeta.excludedPartialYears.length > 0 && (
                    <>
                      {' '}
                      Right-truncated partial year(s){' '}
                      <code>{activeMunicipalMeta.excludedPartialYears.join(', ')}</code>{' '}
                      excluded.
                    </>
                  )}
                </div>
              )}

              {activeManskiDataset && hydratingDatasetIds[activeManskiDataset.id] ? (
                <div className="folio-panel-subtle" role="status">
                  Hydrating Apache Parquet rows for {activeManskiDataset.title}…
                </div>
              ) : (
                <ManskiBoundsChart
                  title={
                    isManskiMunicipal && activeMunicipalMeta
                      ? `Manski Underreporting Brackets: ${activeMunicipalMeta.jurisdictionName}`
                      : activeManskiDataset && activeManskiDataset.id !== dualDatasetObj?.id
                        ? `Manski Partial-ID Brackets: ${friendlyDatasetSelectorLabel(activeManskiDataset)}`
                        : 'Manski Nonparametric Underreporting Sensitivity Brackets [Y_lower, Y_upper]'
                  }
                  rows={activeManskiRows}
                  forbidCentralPointLine={true}
                  selectedGamma={selectedGamma}
                  onSelectGamma={setSelectedGamma}
                  sourceArk={
                    activeAbstainedForecast?.ark_id ??
                    activeManskiRun?.ark_id ??
                    activeManskiDataset?.ark_id
                  }
                  onInspectArk={onInspectArk}
                  denominatorNote={
                    activeAbstainedForecast?.geographic_scope ??
                    (activeManskiDataset
                      ? datasetDetails[activeManskiDataset.id]?.denominator_methodology
                      : null) ??
                    'Nonparametric partial identification over reporting propensity γ'
                  }
                />
              )}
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
              datasetArk={dualDatasetObj?.ark_id}
              onInspectArk={onInspectArk}
            />
          )}

          {/* 3. PELT 4-Gate Structural Break Attribution Overlay (with National + Regional Dataset Switcher) */}
          {activePeltDataset && (
            <div style={{ marginBottom: '1.5rem' }}>
              {peltCandidateDatasets.length > 0 && (
                <div
                  className="folio-panel-subtle"
                  style={{
                    marginBottom: '0.6rem',
                    display: 'flex',
                    flexWrap: 'wrap',
                    gap: '0.65rem',
                    alignItems: 'end',
                  }}
                >
                  <label
                    className="field-label"
                    htmlFor="pelt-dataset-selector"
                    style={{ flex: '1 1 280px' }}
                  >
                    <span>PELT Longitudinal Panel (National &amp; Regional)</span>
                    <select
                      id="pelt-dataset-selector"
                      data-testid="pelt-dataset-selector"
                      value={activePeltDataset.id}
                      onChange={(e) => {
                        const nextId = e.target.value
                        setSelectedPeltDatasetId(nextId)
                        setSelectedNycBoroughFips('CITYWIDE')
                        void ensureDatasetRowsLoaded(nextId)
                      }}
                    >
                      {peltCandidateDatasets.map((ds) => (
                        <option key={ds.id} value={ds.id}>
                          {friendlyDatasetSelectorLabel(ds)}
                        </option>
                      ))}
                    </select>
                  </label>

                  {activePeltDataset.slug.includes('nyc_nypd') &&
                    nycBoroughOptions.length > 0 && (
                      <label
                        className="field-label"
                        htmlFor="pelt-nyc-borough-select"
                        style={{ flex: '0 1 220px' }}
                      >
                        <span>NYC Geographic Scope</span>
                        <select
                          id="pelt-nyc-borough-select"
                          data-testid="pelt-nyc-borough-select"
                          value={selectedNycBoroughFips}
                          onChange={(e) => setSelectedNycBoroughFips(e.target.value)}
                        >
                          <option value="CITYWIDE">All Five Boroughs (Citywide)</option>
                          {nycBoroughOptions.map((bp) => (
                            <option key={bp.county_fips} value={bp.county_fips}>
                              {bp.county_name} ({bp.county_fips})
                            </option>
                          ))}
                        </select>
                      </label>
                    )}

                  {activePeltDataset.slug.includes('multi_region_municipal') &&
                    municipalJurisdictions.length > 0 && (
                      <label
                        className="field-label"
                        htmlFor="pelt-municipal-jurisdiction-select"
                        style={{ flex: '0 1 260px' }}
                      >
                        <span>Within-Regime Jurisdiction</span>
                        <select
                          id="pelt-municipal-jurisdiction-select"
                          data-testid="pelt-municipal-jurisdiction-select"
                          value={activeMunicipalMeta?.jurisdictionKey ?? ''}
                          onChange={(e) =>
                            setSelectedMunicipalJurisdiction(e.target.value)
                          }
                        >
                          {municipalJurisdictions.map((m) => (
                            <option key={m.jurisdictionKey} value={m.jurisdictionKey}>
                              {m.jurisdictionName} ({m.censusRegion})
                            </option>
                          ))}
                        </select>
                      </label>
                    )}
                </div>
              )}

              {activePeltSeriesAndBreaks.note && (
                <div
                  className="folio-panel-subtle"
                  data-testid="pelt-regional-guard-note"
                  style={{ marginBottom: '0.6rem', fontSize: '0.84rem', color: 'var(--ink-secondary)' }}
                >
                  {activePeltSeriesAndBreaks.note}
                </div>
              )}

              {hydratingDatasetIds[activePeltDataset.id] &&
              activePeltSeriesAndBreaks.series.length === 0 ? (
                <div className="folio-panel-subtle" role="status">
                  Hydrating Apache Parquet series for {activePeltDataset.title}…
                </div>
              ) : (
                <PeltBreakOverlayChart
                  title={
                    activePeltDataset.slug.includes('multi_region_municipal') &&
                    activeMunicipalMeta
                      ? `${activeMunicipalMeta.jurisdictionName} Longitudinal Bias Series (${activeMunicipalMeta.reportingScopeRegime})`
                      : activePeltDataset.title
                  }
                  series={activePeltSeriesAndBreaks.series}
                  breaks={activePeltSeriesAndBreaks.breaks}
                  datasetArk={activePeltDataset.ark_id}
                  runArk={activePeltRun?.ark_id}
                  denominatorNote={
                    datasetDetails[activePeltDataset.id]?.denominator_methodology
                  }
                  onInspectArk={onInspectArk}
                />
              )}
            </div>
          )}

          {/* 4. Spatial Moran's I & BH-FDR LISA (50-State Albers Map <-> NY 62-County DCJS Switcher) */}
          {(stateMoranSummary || countyMoranPayload || stateCoverageRows.length > 0) && (
            <div style={{ marginBottom: '1.5rem' }}>
              {spatialCandidateDatasets.length > 0 && (
                <div
                  className="folio-panel-subtle"
                  style={{
                    marginBottom: '0.6rem',
                    display: 'flex',
                    flexWrap: 'wrap',
                    gap: '0.65rem',
                    alignItems: 'end',
                  }}
                >
                  <label
                    className="field-label"
                    htmlFor="spatial-dataset-selector"
                    style={{ flex: '1 1 300px' }}
                  >
                    <span>Spatial Moran / BH-FDR LISA Panel</span>
                    <select
                      id="spatial-dataset-selector"
                      data-testid="spatial-dataset-selector"
                      value={activeSpatialDataset?.id ?? ''}
                      onChange={(e) => {
                        const nextId = e.target.value
                        setSelectedSpatialDatasetId(nextId)
                        void ensureDatasetRowsLoaded(nextId)
                      }}
                    >
                      {spatialCandidateDatasets.map((ds) => (
                        <option key={ds.id} value={ds.id}>
                          {friendlyDatasetSelectorLabel(ds)}
                        </option>
                      ))}
                    </select>
                  </label>
                </div>
              )}

              {isCountySpatialRun && countyMoranPayload ? (
                <CountySpatialMoranPanel
                  title="New York State 62-County Global Moran’s I & BH-FDR Anselin LISA (2024 DCJS)"
                  summary={countyMoranPayload}
                  disclaimer={
                    typeof activeSpatialRun?.diagnostics
                      ?.anti_stigma_ecological_disclaimer === 'string'
                      ? activeSpatialRun.diagnostics
                          .anti_stigma_ecological_disclaimer
                      : null
                  }
                  runArk={activeSpatialRun?.ark_id}
                  datasetArk={activeSpatialDataset?.ark_id}
                  onInspectArk={onInspectArk}
                />
              ) : (
                <AlbersSpatialMapChart
                  title="50-State + D.C. Albers Equal-Area Moran’s I, BH-FDR LISA & 2021 NIBRS Coverage"
                  defaultMode="lisa"
                  moranSummary={stateMoranSummary}
                  stateCoverageRows={stateCoverageRows}
                  runArk={activeSpatialRun?.ark_id}
                  datasetArk={spatial50StateObj?.ark_id}
                  onInspectArk={onInspectArk}
                />
              )}
            </div>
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

          {/* 6. Small-Area Empirical Bayes (Clayton-Kaldor & BYM2 Spatial) & 4-List HRDAG BMA Capture-Recapture */}
          <div className="two-col-grid">
            {activeEbRun && ebUnits.length > 0 && (
              <div>
                {ebRuns.length > 1 && (
                  <div
                    className="folio-panel-subtle"
                    style={{ marginBottom: '0.6rem' }}
                  >
                    <label className="field-label" htmlFor="eb-dataset-selector">
                      <span>Small-Area Empirical Bayes Estimator (Unstructured &amp; BYM2 Spatial)</span>
                      <select
                        id="eb-dataset-selector"
                        data-testid="eb-dataset-selector"
                        value={activeEbRun.id}
                        onChange={(e) => setSelectedEbRunId(e.target.value)}
                      >
                        {ebRuns.map((run) => {
                          const ds = datasets.find((d) => d.id === run.dataset_id)
                          const isBym2 = run.method_family === 'BYM2_SPATIAL_EB'
                          const rhoVal =
                            typeof run.estimates?.spatial_mixing_rho === 'number'
                              ? ` (BYM2 ICAR ρ=${run.estimates.spatial_mixing_rho.toFixed(2)})`
                              : ''
                          return (
                            <option key={run.id} value={run.id}>
                              {isBym2
                                ? `BYM2 Spatial EB: ${ds ? friendlyDatasetSelectorLabel(ds) : run.ark_id}${rhoVal}`
                                : `Clayton–Kaldor EB: ${ds ? friendlyDatasetSelectorLabel(ds) : run.ark_id}`}
                            </option>
                          )
                        })}
                      </select>
                    </label>
                  </div>
                )}
                <EmpiricalBayesShrinkageChart
                  title={
                    activeEbRun.method_family === 'BYM2_SPATIAL_EB'
                      ? `NY 62-County 2024 BYM2 Spatial Empirical Bayes (ICAR ρ=${
                          typeof activeEbRun.estimates?.spatial_mixing_rho === 'number'
                            ? activeEbRun.estimates.spatial_mixing_rho.toFixed(2)
                            : '—'
                        })`
                      : datasets
                            .find((d) => d.id === activeEbRun.dataset_id)
                            ?.slug.includes('ny_state_dcjs')
                        ? 'NY 62-County 2024 Empirical Bayes Rate Stabilization (per 100,000)'
                        : 'Small-Area County Empirical Bayes Rate Stabilization (per 100,000)'
                  }
                  units={ebUnits.slice(0, 18)}
                  globalReferenceRate={ebGlobalRate}
                  diagnostics={activeEbRun.diagnostics}
                  runArk={activeEbRun.ark_id}
                  onInspectArk={onInspectArk}
                />
              </div>
            )}

            {mseEpisodes.length > 0 && (
              <MseCaptureRecaptureChart
                episodes={mseEpisodes}
                selectedModel={
                  typeof mseRun?.estimates?.selected_model === 'string'
                    ? mseRun.estimates.selected_model
                    : typeof mseRun?.diagnostics?.selected_model === 'string'
                      ? mseRun.diagnostics.selected_model
                      : null
                }
                selectionCriterion={
                  typeof mseRun?.diagnostics?.selection_criterion === 'string'
                    ? mseRun.diagnostics.selection_criterion
                    : null
                }
                bmaWeights={
                  (mseRun?.diagnostics?.bma_posterior_model_weights as
                    | Record<string, number>
                    | undefined) ?? null
                }
                bmaInclusionProbabilities={
                  (mseRun?.diagnostics?.bma_inclusion_probabilities as
                    | Record<string, number>
                    | undefined) ?? null
                }
                betweenModelVarianceShare={
                  typeof (
                    mseRun?.diagnostics?.sparse_overlap_diagnostics as
                      | Record<string, unknown>
                      | undefined
                  )?.between_model_variance_share === 'number'
                    ? Number(
                        (
                          mseRun?.diagnostics?.sparse_overlap_diagnostics as Record<
                            string,
                            unknown
                          >
                        ).between_model_variance_share,
                      )
                    : null
                }
                runArk={mseRun?.ark_id}
                datasetArk={mseDatasetObj?.ark_id}
                onInspectArk={onInspectArk}
              />
            )}
          </div>

          {/* 6B. Extended Live-Harvested Econometric & Falsification Suite (Synthetic DiD, Hawkes Shock Falsification, Duncan-Davis Bounds) */}
          {(sdidRun || hawkesRun || duncanDavisRun) && (
            <div
              className="folio-panel"
              data-testid="extended-empirical-estimators-panel"
              style={{ marginTop: '1.5rem', marginBottom: '1.5rem' }}
            >
              <div className="folio-header-row" style={{ marginBottom: '0.85rem' }}>
                <div>
                  <h3 style={{ margin: 0, fontWeight: 400 }}>
                    Extended Empirical &amp; Sensitivity Suite
                  </h3>
                  <div style={{ fontSize: '0.84rem', color: 'var(--grey)' }}>
                    Synthetic DiD + E-Value/Rosenbaum sensitivity, CA DOJ 300-month Hawkes
                    clustering with mandatory reporting-shock falsification, and CA+NY 120-county
                    deterministic ecological bounds
                  </div>
                </div>
              </div>

              <div style={{ overflowX: 'auto' }}>
                <table>
                  <thead>
                    <tr>
                      <th>Estimator &amp; Empirical Panel</th>
                      <th>Primary Estimate / Bounded Range</th>
                      <th>Formal Sensitivity &amp; Falsification Diagnostics</th>
                      <th>Citation</th>
                    </tr>
                  </thead>
                  <tbody>
                    {sdidRun && (
                      <tr data-testid="sdid-summary-row">
                        <td>
                          <strong>Synthetic DiD (Arkhangelsky et al. 2021)</strong>
                          <div style={{ fontSize: '0.78rem', color: 'var(--grey)' }}>
                            51-Jurisdiction FBI CDE Statutory Cohort (2019 adopters vs. 40
                            never-treated donors, 2010–2025)
                          </div>
                        </td>
                        <td className="mono" style={{ fontSize: '0.8rem' }}>
                          ATT ={' '}
                          {typeof sdidRun.estimates.att === 'number'
                            ? `${sdidRun.estimates.att >= 0 ? '+' : ''}${sdidRun.estimates.att.toFixed(3)}`
                            : '—'}{' '}
                          per 100k
                          <div style={{ color: 'var(--grey)', fontSize: '0.74rem' }}>
                            Placebo SE:{' '}
                            {typeof sdidRun.uncertainty.std_error === 'number'
                              ? sdidRun.uncertainty.std_error.toFixed(3)
                              : '—'}{' '}
                            | 95% CI [
                            {typeof sdidRun.uncertainty.ci_lower === 'number'
                              ? sdidRun.uncertainty.ci_lower.toFixed(2)
                              : '—'}
                            ,{' '}
                            {typeof sdidRun.uncertainty.ci_upper === 'number'
                              ? sdidRun.uncertainty.ci_upper.toFixed(2)
                              : '—'}
                            ]
                          </div>
                        </td>
                        <td style={{ fontSize: '0.78rem' }}>
                          <span className="mono">
                            E-Value:{' '}
                            {typeof sdidRun.diagnostics.e_value_point === 'number'
                              ? sdidRun.diagnostics.e_value_point.toFixed(2)
                              : '—'}{' '}
                            (CI:{' '}
                            {typeof sdidRun.diagnostics.e_value_ci === 'number'
                              ? sdidRun.diagnostics.e_value_ci.toFixed(2)
                              : '—'}
                            ) | Rosenbaum Γ*:{' '}
                            {typeof sdidRun.diagnostics.rosenbaum_critical_gamma === 'number'
                              ? sdidRun.diagnostics.rosenbaum_critical_gamma.toFixed(2)
                              : '—'}
                          </span>
                          <div style={{ color: 'var(--grey)', fontSize: '0.74rem' }}>
                            Reporting-capture expansion conflates statutory compliance (p_it) with
                            latent incidence.
                          </div>
                        </td>
                        <td>
                          <button
                            type="button"
                            className="citation-badge"
                            data-testid="citation-badge"
                            onClick={() => onInspectArk(sdidRun.ark_id)}
                          >
                            {shortenArk(sdidRun.ark_id)}
                          </button>
                        </td>
                      </tr>
                    )}

                    {hawkesRun && (
                      <tr data-testid="hawkes-falsification-summary-row">
                        <td>
                          <strong>Hawkes Clustering + Reporting-Shock Falsification</strong>
                          <div style={{ fontSize: '0.78rem', color: 'var(--grey)' }}>
                            CA DOJ OpenJustice 300-Month Anti-Asian Series (2001–2025;{' '}
                            {Number(hawkesRun.estimates.n_anti_asian_events_2001_2025 ?? 0).toLocaleString(
                              'en-US',
                            )}{' '}
                            incidents)
                          </div>
                        </td>
                        <td className="mono" style={{ fontSize: '0.8rem' }}>
                          Unadj. α ={' '}
                          {typeof hawkesRun.estimates.unadjusted_branching_ratio_alpha === 'number'
                            ? hawkesRun.estimates.unadjusted_branching_ratio_alpha.toFixed(3)
                            : '—'}{' '}
                          → Shock-Adj. α ={' '}
                          {typeof hawkesRun.estimates.shock_adjusted_branching_ratio_alpha ===
                          'number'
                            ? hawkesRun.estimates.shock_adjusted_branching_ratio_alpha.toFixed(3)
                            : '—'}
                          <div style={{ color: 'var(--grey)', fontSize: '0.74rem' }}>
                            Pre-2020 α ={' '}
                            {typeof hawkesRun.estimates.pre_2020_baseline_alpha === 'number'
                              ? hawkesRun.estimates.pre_2020_baseline_alpha.toFixed(3)
                              : '—'}{' '}
                            | Post-2020 α ={' '}
                            {typeof hawkesRun.estimates.post_2020_regime_alpha === 'number'
                              ? hawkesRun.estimates.post_2020_regime_alpha.toFixed(3)
                              : '—'}
                          </div>
                        </td>
                        <td style={{ fontSize: '0.78rem' }}>
                          <span className="mono">
                            Shock Confounding:{' '}
                            {hawkesRun.estimates.reporting_shock_confounding_detected
                              ? 'FLAGGED (COVID / AB 485)'
                              : 'Not Detected'}
                          </span>
                          <div style={{ color: 'var(--grey)', fontSize: '0.74rem' }}>
                            PELT annual breaks:{' '}
                            {Array.isArray(hawkesRun.diagnostics.pelt_annual_break_years) &&
                            hawkesRun.diagnostics.pelt_annual_break_years.length > 0
                              ? hawkesRun.diagnostics.pelt_annual_break_years.join(', ')
                              : 'None'}
                            ; administrative reporting surges are never mislabeled as contagion.
                          </div>
                        </td>
                        <td>
                          <button
                            type="button"
                            className="citation-badge"
                            data-testid="citation-badge"
                            onClick={() => onInspectArk(hawkesRun.ark_id)}
                          >
                            {shortenArk(hawkesRun.ark_id)}
                          </button>
                        </td>
                      </tr>
                    )}

                    {duncanDavisRun && (
                      <tr data-testid="duncan-davis-summary-row">
                        <td>
                          <strong>Duncan &amp; Davis (1953) 2×2 Ecological Bounds</strong>
                          <div style={{ fontSize: '0.78rem', color: 'var(--grey)' }}>
                            CA DOJ + NY DCJS 120-County 2024 Panel (Robinson 1950 Anti-Stigma Guard)
                          </div>
                        </td>
                        <td className="mono" style={{ fontSize: '0.8rem' }}>
                          Group Rate ∈ [
                          {typeof duncanDavisRun.estimates.aggregate_group_lower === 'number'
                            ? duncanDavisRun.estimates.aggregate_group_lower.toFixed(3)
                            : '—'}
                          ,{' '}
                          {typeof duncanDavisRun.estimates.aggregate_group_upper === 'number'
                            ? duncanDavisRun.estimates.aggregate_group_upper.toFixed(3)
                            : '—'}
                          ]
                          <div style={{ color: 'var(--grey)', fontSize: '0.74rem' }}>
                            Complement ∈ [
                            {typeof duncanDavisRun.estimates.aggregate_complement_lower === 'number'
                              ? duncanDavisRun.estimates.aggregate_complement_lower.toFixed(3)
                              : '—'}
                            ,{' '}
                            {typeof duncanDavisRun.estimates.aggregate_complement_upper === 'number'
                              ? duncanDavisRun.estimates.aggregate_complement_upper.toFixed(3)
                              : '—'}
                            ]
                          </div>
                        </td>
                        <td style={{ fontSize: '0.78rem' }}>
                          <span className="mono">forbid_central_point_line = true</span>
                          <div style={{ color: 'var(--grey)', fontSize: '0.74rem' }}>
                            Deterministic accounting bounds over{' '}
                            {String(duncanDavisRun.estimates.counties_with_nonzero_incidents ?? '—')}{' '}
                            active counties; zero individual-level extrapolation.
                          </div>
                        </td>
                        <td>
                          <button
                            type="button"
                            className="citation-badge"
                            data-testid="citation-badge"
                            onClick={() => onInspectArk(duncanDavisRun.ark_id)}
                          >
                            {shortenArk(duncanDavisRun.ark_id)}
                          </button>
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          )}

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
                Registered Content-Addressed Parquet Datasets ({datasets.length})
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
