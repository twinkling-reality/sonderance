import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { sonderanceApi } from '../../api/client'
import type {
  AnalyticalRunResponse,
  AssertionDetailResponse,
  DatasetRowsResponse,
  DatasetSummary,
  EntitySummary,
  ForecastRegistrationResponse,
  PlaceRecord,
  R3CaseItem,
  StewardshipHeaders,
} from '../../api/types'
import type { CaseInquiryItem } from '../../data/caseInquiries'
import { computeEpisodeBracketsFromRows } from '../../utils/mseBrackets'
import type {
  GazetteerPlacePoint,
  SpatialMoranSummary,
  StateCoverageDatum,
} from '../charts/AlbersSpatialMapChart'
import type { DualModalityYearRow } from '../charts/DualModalityReportingChart'

export function buildVincentChinDivergenceEnvelope(
  chinEntity: EntitySummary | undefined,
  chinAssertions: AssertionDetailResponse[],
): R3CaseItem {
  const leadSummary =
    chinAssertions[0]?.summary_statement ??
    'On June 19, 1982 in Highland Park, Michigan, Chinese American draftsman Vincent Chin was fatally beaten with a baseball bat; he died four days later on June 23, 1982, catalyzing a national pan-Asian American civil-rights coalition.'
  return {
    id: 'historical-divergence-vincent-chin-1982',
    event_entity_id: chinEntity?.id ?? 'vincent-chin-1982',
    event_ark_id: chinEntity?.ark_id ?? null,
    event_label:
      chinEntity?.canonical_label ??
      '1982 Killing of Vincent Chin & United States v. Ebens',
    documented_event_summary: leadSummary,
    official_charges: [
      {
        docket_category:
          'Wayne County Circuit Court (Michigan State Manslaughter Plea)',
        filing_stage: 'CONVICTED_PLEA_SENTENCED_1983',
        statutory_framework:
          'Michigan State Manslaughter (reduced from 2nd-degree murder)',
        note: 'Both assailants pleaded guilty to manslaughter and received 3 years probation and $3,000 fines with zero prison time.',
      },
      {
        docket_category:
          'U.S. District Court (E.D. Mich. / S.D. Ohio) Federal Civil-Rights Prosecution',
        filing_stage: 'TRIED_REVERSED_ACQUITTED_1987',
        statutory_framework: '18 U.S.C. § 245(b)(2)(F) (Federal Civil Rights)',
        note: 'Initial 1984 federal conviction of Ronald Ebens was reversed on evidentiary grounds by the Sixth Circuit (United States v. Ebens, 800 F.2d 1422), followed by acquittal on retrial in Cincinnati in 1987.',
      },
    ],
    alleged_motives: [
      {
        alleged_motive:
          'Witness testimony documented anti-Japanese slurs and resentment tied to Detroit auto-industry layoffs directed at Chin despite his Chinese American identity.',
        asserted_by:
          'American Citizens for Justice (ACJ) & Federal Civil-Rights Witness Record',
      },
      {
        alleged_motive:
          'Cross-community civil-rights mobilization connected Detroit Asian American organizers, Black civil-rights leaders, and labor allies to demand federal civil-rights accountability.',
        asserted_by: '1983–1987 Pan-Asian & Civil-Rights Coalition Archive',
      },
    ],
    adjudicated_findings: [
      {
        proceeding:
          'Sixth Circuit Reversal & 1987 S.D. Ohio Retrial Acquittal (800 F.2d 1422)',
        outcome: 'ACQUITTED_FEDERAL_RETRIAL',
        divergence_note:
          'The 1987 federal acquittal under the narrow statutory nexus of 18 U.S.C. § 245 does not erase the documented homicide, racial slurs testified to by witnesses, or the historic sentencing disparity that galvanized Asian American civil-rights law.',
      },
    ],
    bias_motive_established_in_law: false,
    private_living_persons_redacted: true,
    disposition_last_verified_at:
      'Historical Appellate Record (800 F.2d 1422, 1986; Retrial 1987)',
  }
}

export interface LoadedCatalogSnapshot {
  entities: EntitySummary[]
  assertions: AssertionDetailResponse[]
  datasets: DatasetSummary[]
  runs: AnalyticalRunResponse[]
  forecasts: ForecastRegistrationResponse[]
  r3Cases: R3CaseItem[]
  places: PlaceRecord[]
}

export function useUnderstandingCatalog(options: {
  stewardship: StewardshipHeaders
  editionReadyVersion: number
  enabled?: boolean
}) {
  const { stewardship, editionReadyVersion, enabled = true } = options

  const [entities, setEntities] = useState<EntitySummary[]>([])
  const [assertions, setAssertions] = useState<AssertionDetailResponse[]>([])
  const [datasets, setDatasets] = useState<DatasetSummary[]>([])
  const [runs, setRuns] = useState<AnalyticalRunResponse[]>([])
  const [forecasts, setForecasts] = useState<ForecastRegistrationResponse[]>([])
  const [r3Cases, setR3Cases] = useState<R3CaseItem[]>([])
  const [places, setPlaces] = useState<PlaceRecord[]>([])
  const [datasetRowsById, setDatasetRowsById] = useState<
    Record<string, DatasetRowsResponse>
  >({})
  const [catalogVersion, setCatalogVersion] = useState<number>(0)

  const stewardshipRef = useRef(stewardship)
  const datasetRowsRef = useRef(datasetRowsById)

  useEffect(() => {
    stewardshipRef.current = stewardship
  }, [stewardship])

  useEffect(() => {
    datasetRowsRef.current = datasetRowsById
  }, [datasetRowsById])

  const ensureDatasetRowsLoaded = useCallback(
    async (datasetId: string | undefined) => {
      if (!datasetId) return
      if (datasetRowsRef.current[datasetId]) return
      try {
        const res = await sonderanceApi.getDatasetRows(datasetId, 500)
        setDatasetRowsById((prev) => ({ ...prev, [datasetId]: res }))
      } catch {
        // Non-fatal in isolated mock tests
      }
    },
    [],
  )

  useEffect(() => {
    if (!enabled) return
    let mounted = true
    const permissiveHeaders: StewardshipHeaders = {
      ...stewardshipRef.current,
      acknowledgeTraumaGate: true,
    }

    Promise.all([
      sonderanceApi.listEntities(permissiveHeaders),
      sonderanceApi.listAssertions(permissiveHeaders),
      sonderanceApi.listDatasets(),
      sonderanceApi.listRuns(),
      sonderanceApi.listForecasts(),
      sonderanceApi.listR3Cases().catch(() => ({ items: [], count: 0 })),
      sonderanceApi.listPlaces().catch(() => ({ items: [], count: 0 })),
    ])
      .then(([entRes, asrtRes, dsRes, runRes, fcRes, r3Res, placeRes]) => {
        if (!mounted) return
        setEntities(entRes.items ?? [])
        setAssertions(asrtRes.items ?? [])
        setDatasets(dsRes.items ?? [])
        setRuns(runRes.items ?? [])
        setForecasts(fcRes.items ?? [])
        setR3Cases(r3Res.items ?? [])
        setPlaces(placeRes.items ?? [])
        setCatalogVersion((v) => v + 1)
      })
      .catch(() => {
        // Non-fatal during startup
      })

    return () => {
      mounted = false
    }
  }, [editionReadyVersion, enabled])

  const dualDataset = useMemo(
    () =>
      datasets.find(
        (d) => d.slug === 'dual-modality-fbi-cde-bjs-ncvs-national',
      ) ?? null,
    [datasets],
  )
  const spatialDataset = useMemo(
    () =>
      datasets.find(
        (d) => d.slug === 'us-50state-nibrs-coverage-and-spatial-panel',
      ) ?? null,
    [datasets],
  )
  const mseDataset = useMemo(
    () =>
      datasets.find(
        (d) => d.slug === 'historical-massacre-multilist-mse-panel',
      ) ?? null,
    [datasets],
  )

  const didRun = useMemo(
    () => runs.find((r) => r.method_family === 'CALLAWAY_SANTANNA_DID') ?? null,
    [runs],
  )
  const peltRun = useMemo(
    () =>
      (dualDataset
        ? runs.find(
            (r) =>
              r.method_family === 'PELT_BREAKS' &&
              r.dataset_id === dualDataset.id,
          )
        : undefined) ??
      runs.find((r) => r.method_family === 'PELT_BREAKS') ??
      null,
    [runs, dualDataset],
  )
  const spatialRun = useMemo(
    () =>
      (spatialDataset
        ? runs.find(
            (r) =>
              r.method_family === 'SPATIAL_MORAN' &&
              r.dataset_id === spatialDataset.id,
          )
        : undefined) ??
      runs.find((r) => r.method_family === 'SPATIAL_MORAN') ??
      null,
    [runs, spatialDataset],
  )
  const mseRun = useMemo(
    () =>
      (mseDataset
        ? runs.find(
            (r) =>
              r.method_family === 'MSE_CAPTURE_RECAPTURE' &&
              r.dataset_id === mseDataset.id,
          )
        : undefined) ??
      runs.find((r) => r.method_family === 'MSE_CAPTURE_RECAPTURE') ??
      null,
    [runs, mseDataset],
  )
  const ebRun = useMemo(
    () => runs.find((r) => r.method_family === 'EB_SHRINKAGE') ?? null,
    [runs],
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

  const allGazetteerPlaces = useMemo<GazetteerPlacePoint[]>(() => {
    return places
      .filter((p) => p.locations.length > 0)
      .map((p) => ({
        placeName: p.canonical_name,
        spatialPrecision:
          p.locations[0].spatial_precision ??
          'COUNTY_OR_ADMIN_DISTRICT_POLYGON',
        uncertaintyRadiusMeters: p.locations[0].uncertainty_radius_meters,
        latitude: p.locations[0].latitude,
        longitude: p.locations[0].longitude,
        validEdtf: p.locations[0].valid_edtf ?? undefined,
        placeArk: p.ark_id,
      }))
  }, [places])

  const getMatchedR3Case = useCallback(
    (activeInquiry: CaseInquiryItem | null): R3CaseItem | null => {
      if (activeInquiry?.visualKind !== 'r3_firewall') return null
      if (activeInquiry.r3MatchKeyword) {
        const kw = activeInquiry.r3MatchKeyword.toLowerCase()
        const found = r3Cases.find(
          (c) =>
            c.event_label.toLowerCase().includes(kw) ||
            c.documented_event_summary.toLowerCase().includes(kw),
        )
        if (found) return found
      }
      if (activeInquiry.id === 'inq-vincent-chin-1982') {
        const chinEnt = entities.find((e) =>
          e.canonical_label.toLowerCase().includes('vincent chin'),
        )
        const chinAsrts = chinEnt
          ? assertions.filter((a) => a.subject_entity_id === chinEnt.id)
          : []
        return buildVincentChinDivergenceEnvelope(chinEnt, chinAsrts)
      }
      return r3Cases[0] ?? null
    },
    [r3Cases, entities, assertions],
  )

  const dualModalityRows = useMemo<DualModalityYearRow[]>(() => {
    if (!dualDataset) return []
    const payload = datasetRowsById[dualDataset.id]
    if (!payload) return []
    return payload.rows.map((r) => ({
      year: Number(r.year ?? 0),
      fbi_initial_release_incidents: Number(
        r.fbi_initial_release_incidents ?? 0,
      ),
      fbi_supplemental_backfill_incidents:
        typeof r.fbi_supplemental_backfill_incidents === 'number'
          ? r.fbi_supplemental_backfill_incidents
          : undefined,
      fbi_initial_coverage_share:
        typeof r.fbi_initial_coverage_share === 'number'
          ? r.fbi_initial_coverage_share
          : undefined,
      ncvs_estimated_hate_victimizations: Number(
        r.ncvs_estimated_hate_victimizations ?? 0,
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

  return {
    entities,
    assertions,
    datasets,
    runs,
    forecasts,
    r3Cases,
    places,
    datasetRowsById,
    catalogVersion,
    ensureDatasetRowsLoaded,
    didRun,
    peltRun,
    spatialRun,
    mseRun,
    ebRun,
    dualDataset,
    spatialDataset,
    mseDataset,
    moranSummary,
    stateCoverageRows,
    allGazetteerPlaces,
    getMatchedR3Case,
    dualModalityRows,
    dualTaxonomyBreaks,
    mseEpisodes,
  }
}
