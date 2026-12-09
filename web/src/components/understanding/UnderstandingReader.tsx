import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { ApiHttpError, sonderanceApi } from '../../api/client'
import type {
  AnalyticalRunResponse,
  AssertionDetailResponse,
  AttributedBreakItem,
  DatasetRowsResponse,
  DatasetSummary,
  DynamicEventStudyPoint,
  EBUnitEstimate,
  EntitySummary,
  ForecastRegistrationResponse,
  PlaceRecord,
  R3CaseItem,
  StewardshipHeaders,
} from '../../api/types'
import {
  CASE_INQUIRIES,
  INQUIRY_FACETS,
  type CaseInquiryItem,
  type InquiryFacet,
} from '../../data/caseInquiries'
import {
  QueryModality_VALUES,
  type DisclosureDepth,
  type QueryModality,
  type ResolvedUnderstandingResponse,
  type UnderstandApiRequest,
} from '../../generated/contracts'
import {
  DISCLOSURE_TIERS,
  epistemicBadgeClass,
  epistemicBadgeLabel,
  formatNumber,
  shortenArk,
  shortenHash,
  splitSpeakingSentences,
} from '../../utils/formatting'
import {
  SentinelCanvas,
  type SentinelMode,
  type SonderanceTheme,
} from '../canvas/SentinelCanvas'
import {
  AlbersSpatialMapChart,
  type GazetteerPlacePoint,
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
import { MseCaptureRecaptureChart } from '../charts/MseCaptureRecaptureChart'
import { computeEpisodeBracketsFromRows } from '../../utils/mseBrackets'
import {
  PeltBreakOverlayChart,
  type LongitudinalSeriesPoint,
} from '../charts/PeltBreakOverlayChart'
import { QuadripartiteR3FirewallCard } from './QuadripartiteR3FirewallCard'
import { StalenessBanner } from './StalenessBanner'
import { ViewBlockRenderer } from './ViewBlockRenderer'

interface UnderstandingReaderProps {
  stewardship: StewardshipHeaders
  editionReadyVersion: number
  theme: SonderanceTheme
  onInspectArk: (arkId: string) => void
}

function buildVincentChinDivergenceEnvelope(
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
        docket_category: 'Wayne County Circuit Court (Michigan State Manslaughter Plea)',
        filing_stage: 'CONVICTED_PLEA_SENTENCED_1983',
        statutory_framework: 'Michigan State Manslaughter (reduced from 2nd-degree murder)',
        note: 'Both assailants pleaded guilty to manslaughter and received 3 years probation and $3,000 fines with zero prison time.',
      },
      {
        docket_category: 'U.S. District Court (E.D. Mich. / S.D. Ohio) Federal Civil-Rights Prosecution',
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
        proceeding: 'Sixth Circuit Reversal & 1987 S.D. Ohio Retrial Acquittal (800 F.2d 1422)',
        outcome: 'ACQUITTED_FEDERAL_RETRIAL',
        divergence_note:
          'The 1987 federal acquittal under the narrow statutory nexus of 18 U.S.C. § 245 does not erase the documented homicide, racial slurs testified to by witnesses, or the historic sentencing disparity that galvanized Asian American civil-rights law.',
      },
    ],
    bias_motive_established_in_law: false,
    private_living_persons_redacted: true,
    disposition_last_verified_at: 'Historical Appellate Record (800 F.2d 1422, 1986; Retrial 1987)',
  }
}

export function UnderstandingReader({
  stewardship,
  editionReadyVersion,
  theme,
  onInspectArk,
}: UnderstandingReaderProps) {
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

  const [activeFacet, setActiveFacet] = useState<InquiryFacet>('All')
  const [showAllInquiries, setShowAllInquiries] = useState<boolean>(false)
  const [showCustomForm, setShowCustomForm] = useState<boolean>(false)

  const [activeInquiryId, setActiveInquiryId] = useState<string>(
    CASE_INQUIRIES[0].id,
  )
  const [hoveredSentinelMode, setHoveredSentinelMode] =
    useState<SentinelMode | null>(null)

  const [queryText, setQueryText] = useState<string>(CASE_INQUIRIES[0].queryText)
  const [modalityHint, setModalityHint] =
    useState<QueryModality>('chronological')
  const [selectedEntityId, setSelectedEntityId] = useState<string>('')
  const [selectedDatasetId, setSelectedDatasetId] = useState<string>('')
  const [selectedRunId, setSelectedRunId] = useState<string>('')
  const [selectedForecastId, setSelectedForecastId] = useState<string>('')
  const [activeDepth, setActiveDepth] = useState<DisclosureDepth>('contextual')
  const [selectedGamma, setSelectedGamma] = useState<number | null>(null)

  const [response, setResponse] =
    useState<ResolvedUnderstandingResponse | null>(null)
  const [loading, setLoading] = useState<boolean>(false)
  const [switchingDepth, setSwitchingDepth] = useState<boolean>(false)
  const [simulatingRevision, setSimulatingRevision] = useState<boolean>(false)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)

  const activeInquiry = useMemo(
    () => CASE_INQUIRIES.find((c) => c.id === activeInquiryId) ?? null,
    [activeInquiryId],
  )

  const displaySentinelMode: SentinelMode =
    hoveredSentinelMode ??
    activeInquiry?.sentinelMode ??
    (modalityHint === 'statistical_causal' ||
    modalityHint === 'forecast_or_abstention'
      ? 'sphere'
      : 'human')

  const visibleInquiries = useMemo(() => {
    if (activeFacet === 'All') {
      return showAllInquiries
        ? CASE_INQUIRIES
        : CASE_INQUIRIES.filter((item) => item.featuredInAll)
    }
    return CASE_INQUIRIES.filter((item) => item.facets.includes(activeFacet))
  }, [activeFacet, showAllInquiries])

  const ensureDatasetRowsLoaded = useCallback(
    async (datasetId: string | undefined) => {
      if (!datasetId) return
      if (datasetRowsById[datasetId]) return
      try {
        const res = await sonderanceApi.getDatasetRows(datasetId, 500)
        setDatasetRowsById((prev) => ({ ...prev, [datasetId]: res }))
      } catch {
        // Non-fatal in isolated mock tests
      }
    },
    [datasetRowsById],
  )

  const executeInquiry = useCallback(
    async (req: UnderstandApiRequest) => {
      setLoading(true)
      setErrorMsg(null)
      try {
        const res = await sonderanceApi.compileUnderstanding(req, stewardship)
        setResponse(res)
        setActiveDepth(res.requested_depth)
      } catch (err: unknown) {
        if (err instanceof ApiHttpError) {
          setErrorMsg(`${err.code}: ${err.message}`)
        } else {
          setErrorMsg(
            err instanceof Error
              ? err.message
              : 'Failed to compile UnderstandingPlan.',
          )
        }
      } finally {
        setLoading(false)
      }
    },
    [stewardship],
  )

  const stewardshipRef = useRef(stewardship)
  const activePlanRef = useRef<{ planId: string; depth: DisclosureDepth } | null>(null)
  const prevTraumaAckRef = useRef(stewardship.acknowledgeTraumaGate)

  useEffect(() => {
    stewardshipRef.current = stewardship
  }, [stewardship])

  useEffect(() => {
    activePlanRef.current = response?.plan?.plan_id
      ? { planId: response.plan.plan_id, depth: activeDepth }
      : null
  }, [response?.plan?.plan_id, activeDepth])

  useEffect(() => {
    if (prevTraumaAckRef.current === stewardship.acknowledgeTraumaGate) {
      return
    }
    prevTraumaAckRef.current = stewardship.acknowledgeTraumaGate
    const activePlan = activePlanRef.current
    if (!activePlan) return

    let cancelled = false
    void sonderanceApi
      .getUnderstandingAtDepth(activePlan.planId, activePlan.depth, stewardship)
      .then((updated) => {
        if (!cancelled) {
          setResponse(updated)
        }
      })
      .catch(() => {
        // Non-fatal if active plan is not yet persisted in mock mode
      })
    return () => {
      cancelled = true
    }
  }, [stewardship])

  useEffect(() => {
    let mounted = true
    const currentStewardship = stewardshipRef.current
    const permissiveHeaders: StewardshipHeaders = {
      ...currentStewardship,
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
      .then(
        async ([entRes, asrtRes, dsRes, runRes, fcRes, r3Res, placeRes]) => {
          if (!mounted) return
          const entItems = entRes.items ?? []
          const asrtItems = asrtRes.items ?? []
          const dsItems = dsRes.items ?? []
          const runItems = runRes.items ?? []
          const fcItems = fcRes.items ?? []
          const r3Items = r3Res.items ?? []
          const placeItems = placeRes.items ?? []
          setEntities(entItems)
          setAssertions(asrtItems)
          setDatasets(dsItems)
          setRuns(runItems)
          setForecasts(fcItems)
          setR3Cases(r3Items)
          setPlaces(placeItems)

          const rockSprings = entItems.find((e) =>
            e.canonical_label.toLowerCase().includes('rock springs'),
          )
          if (rockSprings) {
            setSelectedEntityId(rockSprings.id)
          }

          if (entItems.length > 0 || dsItems.length > 0) {
            try {
              const initialPlan = await sonderanceApi.compileUnderstanding(
                {
                  query_text: CASE_INQUIRIES[0].queryText,
                  modality_hint: 'chronological',
                  disclosure_depth: 'contextual',
                  focal_entity_id:
                    rockSprings?.id ?? entItems[0]?.id ?? null,
                },
                stewardshipRef.current,
              )
              if (!mounted) return
              setResponse(initialPlan)
              setActiveDepth(initialPlan.requested_depth)
            } catch (err: unknown) {
              if (!mounted) return
              if (err instanceof ApiHttpError) {
                setErrorMsg(`${err.code}: ${err.message}`)
              }
            }
          }
        },
      )
      .catch(() => {
        // Non-fatal during startup
      })

    return () => {
      mounted = false
    }
  }, [editionReadyVersion])

  const handleSelectDepth = async (nextDepth: DisclosureDepth) => {
    if (!response?.plan?.plan_id) {
      setActiveDepth(nextDepth)
      return
    }
    setSwitchingDepth(true)
    setErrorMsg(null)
    try {
      const updated = await sonderanceApi.getUnderstandingAtDepth(
        response.plan.plan_id,
        nextDepth,
        stewardship,
      )
      setResponse(updated)
      setActiveDepth(updated.requested_depth)
    } catch (err: unknown) {
      if (err instanceof ApiHttpError) {
        setErrorMsg(`${err.code}: ${err.message}`)
      }
    } finally {
      setSwitchingDepth(false)
    }
  }

  const handleSelectInquiry = (inq: CaseInquiryItem) => {
    setActiveInquiryId(inq.id)
    setQueryText(inq.queryText)
    setModalityHint(inq.modality)
    setActiveDepth(inq.defaultDepth)
    setSelectedGamma(null)

    const matchedEnt = inq.preferEntityMatch
      ? entities.find((e) =>
          e.canonical_label
            .toLowerCase()
            .includes(inq.preferEntityMatch!.toLowerCase()),
        )
      : undefined
    const entId = matchedEnt?.id ?? null
    if (matchedEnt) setSelectedEntityId(matchedEnt.id)

    const matchedDs = inq.preferDatasetSlug
      ? datasets.find((d) => d.slug === inq.preferDatasetSlug)
      : undefined
    const dsId = matchedDs?.id ?? null
    if (matchedDs) {
      setSelectedDatasetId(matchedDs.id)
      void ensureDatasetRowsLoaded(matchedDs.id)
    }

    const matchedRun = inq.preferRunMethod
      ? runs.find((r) => r.method_family === inq.preferRunMethod)
      : undefined
    const runId = matchedRun?.id ?? null
    if (matchedRun) {
      setSelectedRunId(matchedRun.id)
      void ensureDatasetRowsLoaded(matchedRun.dataset_id)
    }

    let competingIds: string[] | undefined
    if (inq.modality === 'evidentiary_dispute' && entId) {
      const matchingAsrts = assertions.filter(
        (a) => a.subject_entity_id === entId,
      )
      if (matchingAsrts.length >= 2) {
        competingIds = matchingAsrts.slice(0, 2).map((a) => a.id)
      }
    }

    let fcId: string | null = null
    if (inq.modality === 'forecast_or_abstention') {
      const targetFc = inq.preferAbstainedForecast
        ? forecasts.find((f) => !f.eligibility_gate_passed) ?? forecasts[0]
        : forecasts[0]
      fcId = targetFc?.id ?? null
      if (fcId) setSelectedForecastId(fcId)
    }

    void executeInquiry({
      query_text: inq.queryText,
      modality_hint: inq.modality,
      disclosure_depth: inq.defaultDepth,
      focal_entity_id: entId,
      focal_dataset_id: dsId,
      focal_analytical_run_id: runId,
      focal_forecast_id: fcId,
      competing_assertion_ids: competingIds,
    })
  }

  const handleCustomSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    if (!queryText.trim()) return
    setActiveInquiryId('custom')
    void executeInquiry({
      query_text: queryText.trim(),
      modality_hint: modalityHint,
      disclosure_depth: activeDepth,
      focal_entity_id: selectedEntityId || null,
      focal_dataset_id: selectedDatasetId || null,
      focal_analytical_run_id: selectedRunId || null,
      focal_forecast_id: selectedForecastId || null,
    })
  }

  const citedAssertionIdsInPlan = useMemo(() => {
    if (!response) return []
    const ids = new Set<string>()
    for (const run of response.plan.narrative_runs) {
      for (const aid of run.assertion_ids ?? []) {
        ids.add(aid)
      }
    }
    return Array.from(ids)
  }, [response])

  const handleSimulateUpstreamRevision = async () => {
    if (!response || citedAssertionIdsInPlan.length === 0) return
    const targetAssertionId = citedAssertionIdsInPlan[0]
    const matched = assertions.find((a) => a.id === targetAssertionId)
    if (!matched) return

    setSimulatingRevision(true)
    setErrorMsg(null)
    try {
      await sonderanceApi.reviseAssertion(targetAssertionId, {
        updated_summary_statement: matched.summary_statement,
        revised_by: 'sonderance_lineage_audit_verifier',
        reviewed_by: 'sonderance_editorial_board',
        change_rationale:
          'Archival collation re-verification bump to audit downstream Universal Lineage DAG staleness.',
      })
      const refreshed = await sonderanceApi.getUnderstandingAtDepth(
        response.plan.plan_id,
        activeDepth,
        stewardship,
      )
      setResponse(refreshed)
    } catch (err: unknown) {
      if (err instanceof ApiHttpError) {
        setErrorMsg(`${err.code}: ${err.message}`)
      }
    } finally {
      setSimulatingRevision(false)
    }
  }

  const handleRecompileFresh = () => {
    void executeInquiry({
      query_text: response?.plan.query_text ?? queryText,
      modality_hint: response?.plan.primary_modality ?? modalityHint,
      disclosure_depth: activeDepth,
      focal_entity_id: selectedEntityId || null,
      focal_dataset_id: selectedDatasetId || null,
      focal_analytical_run_id: selectedRunId || null,
      focal_forecast_id: selectedForecastId || null,
    })
  }

  const allNarrativeArks = useMemo(() => {
    if (!response) return []
    const arks = new Set<string>()
    for (const seg of response.visible_narrative_segments) {
      for (const a of seg.assertion_arks ?? []) arks.add(a)
      for (const s of seg.evidence_span_arks ?? []) arks.add(s)
    }
    return Array.from(arks)
  }, [response])

  const handleJumpToBlock = (blockId: string) => {
    const el = document.getElementById(`block-${blockId}`)
    if (el) {
      el.scrollIntoView({ behavior: 'smooth', block: 'start' })
    } else if (activeDepth === 'summary') {
      void handleSelectDepth('contextual')
    }
  }

  // Live backend data lookup helpers for matched specialty visual instruments
  const didRun = useMemo(
    () => runs.find((r) => r.method_family === 'CALLAWAY_SANTANNA_DID') ?? null,
    [runs],
  )
  const peltRun = useMemo(
    () => runs.find((r) => r.method_family === 'PELT_BREAKS') ?? null,
    [runs],
  )
  const spatialRun = useMemo(
    () => runs.find((r) => r.method_family === 'SPATIAL_MORAN') ?? null,
    [runs],
  )
  const mseRun = useMemo(
    () => runs.find((r) => r.method_family === 'MSE_CAPTURE_RECAPTURE') ?? null,
    [runs],
  )
  const ebRun = useMemo(
    () => runs.find((r) => r.method_family === 'EB_SHRINKAGE') ?? null,
    [runs],
  )

  const dualDataset = useMemo(
    () =>
      datasets.find((d) => d.slug === 'dual-modality-fbi-cde-bjs-ncvs-national') ??
      null,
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

  // Eagerly fetch dataset rows whenever active inquiry needs live Parquet rows
  useEffect(() => {
    if (!activeInquiry) return
    let targetDatasetId: string | null = null
    if (activeInquiry.visualKind === 'dual_modality_gap' && dualDataset) {
      targetDatasetId = dualDataset.id
    } else if (
      (activeInquiry.visualKind === 'albers_spatial_lisa' ||
        activeInquiry.modality === 'spatial') &&
      spatialDataset
    ) {
      targetDatasetId = spatialDataset.id
    } else if (
      activeInquiry.visualKind === 'mse_capture_recapture' &&
      mseDataset
    ) {
      targetDatasetId = mseDataset.id
    }
    if (!targetDatasetId || datasetRowsById[targetDatasetId]) return

    let cancelled = false
    const dsId = targetDatasetId
    void sonderanceApi
      .getDatasetRows(dsId, 500)
      .then((res) => {
        if (cancelled) return
        setDatasetRowsById((prev) => ({ ...prev, [dsId]: res }))
      })
      .catch(() => {
        // Non-fatal in isolated mock tests
      })

    return () => {
      cancelled = true
    }
  }, [activeInquiry, dualDataset, spatialDataset, mseDataset, datasetRowsById])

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

  const matchedR3Case = useMemo<R3CaseItem | null>(() => {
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
  }, [activeInquiry, r3Cases, entities, assertions])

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

  const focalRunForBlocks = useMemo(() => {
    if (activeInquiry?.preferRunMethod) {
      return (
        runs.find((r) => r.method_family === activeInquiry.preferRunMethod) ??
        null
      )
    }
    if (selectedRunId) {
      return runs.find((r) => r.id === selectedRunId) ?? null
    }
    if (response?.plan.primary_modality === 'statistical_causal') {
      return didRun ?? peltRun
    }
    return null
  }, [activeInquiry, runs, selectedRunId, response, didRun, peltRun])

  // Calm v19 two-tone editorial speaking lead without duplicating narrative synthesis text
  const heroSpeakingLead = useMemo(() => {
    if (displaySentinelMode === 'sphere') {
      return {
        lead: 'Quantitative intervals here are bound to immutable Parquet frames and explicit reporting assumptions.',
        continuation:
          'When agency coverage drops or parallel trends cannot be guaranteed, Sonderance shows partial-identification brackets or abstains rather than inventing point forecasts.',
      }
    }
    return {
      lead: 'Every historical proposition below is chained to verbatim primary witnesses and verifiable archival custody.',
      continuation:
        'Select any community or legal-lineage inquiry to inspect plural records, statutory firewalls, and uncertainty-honest geography.',
    }
  }, [displaySentinelMode])

  // Render strictly 1-2 modality-matched visual instruments below the spoken synthesis
  const renderProgressiveVisuals = () => {
    if (!response) return null
    const kind = activeInquiry?.visualKind ?? 'plan_blocks'

    if (kind === 'r3_firewall') {
      const relationalBlock =
        response.visible_view_blocks.find(
          (b) =>
            b.block_type === 'relational_subgraph' || 'max_verified_hops' in b,
        ) ?? response.visible_view_blocks[0]

      return (
        <div>
          {matchedR3Case && (
            <QuadripartiteR3FirewallCard
              r3Case={matchedR3Case}
              witnessArks={allNarrativeArks}
              onInspectArk={onInspectArk}
            />
          )}
          {relationalBlock && (
            <ViewBlockRenderer
              block={relationalBlock}
              slice={
                'data_binding_id' in relationalBlock &&
                relationalBlock.data_binding_id
                  ? response.resolved_data_slices[relationalBlock.data_binding_id]
                  : undefined
              }
              synthesisArkId={response.plan.synthesis_ark_id}
              narrativeArks={allNarrativeArks}
              selectedGamma={selectedGamma}
              onSelectGamma={setSelectedGamma}
              onInspectArk={onInspectArk}
              onJumpToBlock={handleJumpToBlock}
              focalRun={focalRunForBlocks}
              moranSummary={moranSummary}
              stateCoverageRows={stateCoverageRows}
            />
          )}
        </div>
      )
    }

    if (kind === 'honest_did_causal' && didRun) {
      const eventStudy =
        (didRun.estimates?.event_study as
          | DynamicEventStudyPoint[]
          | undefined) ?? []
      const honestDid = (didRun.sensitivity?.honest_did ??
        null) as HonestDidSensitivityPayload | null
      return (
        <div>
          {eventStudy.length > 0 && (
            <CausalEventStudyChart
              title="Staggered State Civil-Rights Reporting & Audit Statute Effects"
              eventStudy={eventStudy}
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
          {honestDid &&
            Array.isArray(honestDid.grid) &&
            honestDid.grid.length > 0 && (
              <HonestDidBreakdownChart
                honestDid={honestDid}
                runArk={didRun.ark_id}
                onInspectArk={onInspectArk}
              />
            )}
        </div>
      )
    }

    if (kind === 'dual_modality_gap') {
      const peltSeries: LongitudinalSeriesPoint[] = dualModalityRows.map((r) => ({
        period: r.year,
        value: r.fbi_initial_release_incidents,
        coverage: r.fbi_initial_coverage_share ?? null,
      }))
      const peltBreaks =
        (peltRun?.estimates?.attributed_breaks as
          | AttributedBreakItem[]
          | undefined) ?? []
      return (
        <div>
          {dualModalityRows.length > 0 && (
            <DualModalityReportingChart
              rows={dualModalityRows}
              taxonomyBreaks={dualTaxonomyBreaks}
              datasetArk={dualDataset?.ark_id}
              onInspectArk={onInspectArk}
            />
          )}
          {peltRun && peltSeries.length > 0 && (
            <PeltBreakOverlayChart
              title="FBI UCR/NIBRS Longitudinal Series & 2021 Participation Drop Attribution"
              series={peltSeries}
              breaks={peltBreaks}
              datasetArk={dualDataset?.ark_id}
              runArk={peltRun.ark_id}
              onInspectArk={onInspectArk}
            />
          )}
        </div>
      )
    }

    if (kind === 'albers_spatial_lisa') {
      return (
        <AlbersSpatialMapChart
          title="50-State + D.C. Cliff-Ord Moran’s I, BH-FDR Anselin LISA & 2021 NIBRS Coverage"
          defaultMode="lisa"
          gazetteerPlaces={allGazetteerPlaces}
          moranSummary={moranSummary}
          stateCoverageRows={stateCoverageRows}
          runArk={spatialRun?.ark_id}
          datasetArk={spatialDataset?.ark_id}
          onInspectArk={onInspectArk}
        />
      )
    }

    if (kind === 'mse_capture_recapture') {
      const timelineBlock = response.visible_view_blocks.find(
        (b) =>
          'mark_intent' in b && b.mark_intent === 'temporal_event_spans',
      )
      return (
        <div>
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
          {timelineBlock && (
            <ViewBlockRenderer
              block={timelineBlock}
              slice={
                'data_binding_id' in timelineBlock &&
                timelineBlock.data_binding_id
                  ? response.resolved_data_slices[timelineBlock.data_binding_id]
                  : undefined
              }
              synthesisArkId={response.plan.synthesis_ark_id}
              narrativeArks={allNarrativeArks}
              selectedGamma={selectedGamma}
              onSelectGamma={setSelectedGamma}
              onInspectArk={onInspectArk}
              onJumpToBlock={handleJumpToBlock}
            />
          )}
        </div>
      )
    }

    if (kind === 'eb_shrinkage' && ebRun) {
      const ebUnits =
        (ebRun.estimates?.units as EBUnitEstimate[] | undefined) ?? []
      const ebGlobalRate =
        typeof ebRun.estimates?.global_reference_rate === 'number'
          ? ebRun.estimates.global_reference_rate
          : null
      return (
        <EmpiricalBayesShrinkageChart
          title="Small-Area County Empirical Bayes Rate Stabilization (per 100,000)"
          units={ebUnits}
          globalReferenceRate={ebGlobalRate}
          diagnostics={ebRun.diagnostics}
          runArk={ebRun.ark_id}
          onInspectArk={onInspectArk}
        />
      )
    }

    // Default progressive disclosure: summon strictly the 1-2 matched ViewBlocks compiled for this inquiry
    return (
      <>
        {response.visible_view_blocks.slice(0, 2).map((blk) => (
          <ViewBlockRenderer
            key={blk.block_id}
            block={blk}
            slice={
              'data_binding_id' in blk && blk.data_binding_id
                ? response.resolved_data_slices[blk.data_binding_id]
                : undefined
            }
            synthesisArkId={response.plan.synthesis_ark_id}
            narrativeArks={allNarrativeArks}
            selectedGamma={selectedGamma}
            onSelectGamma={setSelectedGamma}
            onInspectArk={onInspectArk}
            onJumpToBlock={handleJumpToBlock}
            focalRun={focalRunForBlocks}
            moranSummary={moranSummary}
            stateCoverageRows={stateCoverageRows}
          />
        ))}
      </>
    )
  }

  return (
    <section aria-labelledby="understanding-heading">
      {/* v19 Calm Hero Stage: Two-Tone Speaking Lead + Persistent Dual-Mode SentinelCanvas (Zero Remounts) */}
      <div className="v19-stage-hero">
        <div>
          <h1
            id="understanding-heading"
            className="speaking-voice"
            style={{ margin: 0 }}
          >
            <span className="tone-ink">{heroSpeakingLead.lead}</span>
            {heroSpeakingLead.continuation && (
              <>
                {' '}
                <span className="tone-grey">
                  {heroSpeakingLead.continuation}
                </span>
              </>
            )}
          </h1>
        </div>

        <div className="v19-sentinel-wrap">
          <SentinelCanvas
            mode={displaySentinelMode}
            theme={theme}
            width={196}
            height={196}
          />
          <span className="v19-sentinel-caption">
            {displaySentinelMode === 'human'
              ? 'Archival human witness'
              : 'Quantitative partial bounds'}
          </span>
        </div>
      </div>

      {/* 8-Facet Progressive Multi-Community & Quantitative Case Selector */}
      <div
        className="facet-rail"
        role="group"
        aria-label="Community and quantitative inquiry facets"
        data-testid="inquiry-facet-rail"
      >
        {INQUIRY_FACETS.map((facet) => (
          <button
            key={facet}
            type="button"
            className="facet-pill"
            aria-pressed={activeFacet === facet}
            onClick={() => setActiveFacet(facet)}
          >
            {facet}
          </button>
        ))}
      </div>

      <div
        className="case-question-list"
        role="group"
        aria-label="Plain-language research inquiries"
        onMouseLeave={() => setHoveredSentinelMode(null)}
      >
        {visibleInquiries.map((inq) => {
          const isActive = activeInquiryId === inq.id
          return (
            <button
              key={inq.id}
              type="button"
              id={inq.domId}
              data-testid={inq.testId}
              className={`case-question-row ${isActive ? 'active' : ''}`}
              aria-pressed={isActive}
              onMouseEnter={() => setHoveredSentinelMode(inq.sentinelMode)}
              onFocus={() => setHoveredSentinelMode(inq.sentinelMode)}
              onBlur={() => setHoveredSentinelMode(null)}
              onClick={() => handleSelectInquiry(inq)}
            >
              <span className="case-question-text">{inq.question}</span>
              <span className="case-question-meta">{inq.shortMeta}</span>
            </button>
          )
        })}
      </div>

      <div className="case-selector-footer">
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem', alignItems: 'center' }}>
          {activeFacet === 'All' && (
            <button
              type="button"
              className="btn btn-compact"
              data-testid="toggle-all-inquiries-btn"
              onClick={() => setShowAllInquiries((v) => !v)}
            >
              {showAllInquiries
                ? 'Show concise featured set (8)'
                : `Browse all ${CASE_INQUIRIES.length} multi-community inquiries`}
            </button>
          )}
          <span className="mono" style={{ fontSize: '0.73rem', color: 'var(--grey)' }}>
            {entities.length > 0
              ? `${entities.length} verified corpus entities loaded`
              : `${CASE_INQUIRIES.length} curated inquiries`}
          </span>
        </div>

        <button
          type="button"
          className="btn btn-compact"
          aria-expanded={showCustomForm}
          onClick={() => setShowCustomForm((v) => !v)}
        >
          {showCustomForm ? 'Hide custom inquiry' : 'Custom inquiry & scope'}
        </button>
      </div>

      {/* Collapsible Custom Inquiry & Artifact Scope Form (Hidden by Default) */}
      {showCustomForm && (
        <form
          className="folio-panel-subtle"
          onSubmit={handleCustomSubmit}
          aria-label="Custom UnderstandingPlan inquiry compiler"
        >
          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'minmax(0, 1fr) auto',
              gap: '0.75rem',
              alignItems: 'end',
              marginBottom: '0.75rem',
            }}
          >
            <label className="field-label" htmlFor="understanding-query-input">
              <span>Scholarly Inquiry or Research Question</span>
              <input
                id="understanding-query-input"
                type="text"
                value={queryText}
                onChange={(e) => setQueryText(e.target.value)}
                placeholder="Ask a historical, spatial, relational, contested, causal, or forecast-eligibility question…"
              />
            </label>
            <button
              type="submit"
              id="compile-understanding-btn"
              className="btn btn-primary"
              disabled={loading}
            >
              {loading ? 'Compiling…' : 'Compile Verified Plan'}
            </button>
          </div>

          <div className="form-grid">
            <label className="field-label" htmlFor="modality-hint-select">
              <span>Modality Classification</span>
              <select
                id="modality-hint-select"
                value={modalityHint}
                onChange={(e) =>
                  setModalityHint(e.target.value as QueryModality)
                }
              >
                {QueryModality_VALUES.map((m) => (
                  <option key={m} value={m}>
                    {m}
                  </option>
                ))}
              </select>
            </label>

            <label className="field-label" htmlFor="focal-entity-select">
              <span>Focal Historical Entity</span>
              <select
                id="focal-entity-select"
                value={selectedEntityId}
                onChange={(e) => setSelectedEntityId(e.target.value)}
              >
                <option value="">Auto-select from corpus</option>
                {entities.map((ent) => (
                  <option key={ent.id} value={ent.id}>
                    {ent.canonical_label} ({ent.entity_type})
                  </option>
                ))}
              </select>
            </label>

            <label className="field-label" htmlFor="focal-dataset-select">
              <span>Focal Statistical Dataset</span>
              <select
                id="focal-dataset-select"
                value={selectedDatasetId}
                onChange={(e) => setSelectedDatasetId(e.target.value)}
              >
                <option value="">Auto-select Parquet panel</option>
                {datasets.map((ds) => (
                  <option key={ds.id} value={ds.id}>
                    {ds.title} (v{ds.version})
                  </option>
                ))}
              </select>
            </label>

            <label className="field-label" htmlFor="focal-run-select">
              <span>Focal Econometric Run</span>
              <select
                id="focal-run-select"
                value={selectedRunId}
                onChange={(e) => setSelectedRunId(e.target.value)}
              >
                <option value="">Latest verified run</option>
                {runs.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.method_family} ({shortenArk(r.ark_id)})
                  </option>
                ))}
              </select>
            </label>

            <label className="field-label" htmlFor="focal-forecast-select">
              <span>Focal Forecast Registration</span>
              <select
                id="focal-forecast-select"
                value={selectedForecastId}
                onChange={(e) => setSelectedForecastId(e.target.value)}
              >
                <option value="">Latest forecast ledger</option>
                {forecasts.map((fc) => (
                  <option key={fc.id} value={fc.id}>
                    {fc.eligibility_gate_passed
                      ? 'ELIGIBLE'
                      : fc.failed_gate_code}{' '}
                    — {fc.target_quantity ?? shortenArk(fc.ark_id)}
                  </option>
                ))}
              </select>
            </label>
          </div>
        </form>
      )}

      {/* 4-Tier Monotonic Progressive Disclosure Switcher */}
      <div
        className="disclosure-switcher"
        role="tablist"
        aria-label="Monotonic progressive disclosure depth"
        data-testid="disclosure-depth-switcher"
      >
        {DISCLOSURE_TIERS.map((tier) => {
          const isSelected =
            (response ? response.requested_depth : activeDepth) === tier.depth
          return (
            <button
              key={tier.depth}
              type="button"
              id={`disclosure-tab-${tier.depth}`}
              role="tab"
              aria-selected={isSelected}
              className="disclosure-tab"
              disabled={switchingDepth}
              onClick={() => void handleSelectDepth(tier.depth)}
            >
              <span className="disclosure-tier-code">{tier.code}</span>
              <span className="disclosure-tier-label">{tier.label}</span>
              <span
                style={{
                  fontFamily: 'var(--font-sans)',
                  fontSize: '0.72rem',
                  opacity: isSelected ? 0.88 : 0.72,
                }}
              >
                {tier.subtitle}
              </span>
            </button>
          )
        })}
      </div>

      {errorMsg && (
        <div className="structured-alert" role="alert">
          <strong>Kernel Plan Verification / API Notice:</strong> {errorMsg}
        </div>
      )}

      {response && (
        <div>
          {/* Universal Lineage DAG Freshness / Staleness Banner */}
          <StalenessBanner
            freshnessBanner={response.freshness_banner}
            lineageManifest={response.plan.lineage_manifest}
            canSimulateUpstreamRevision={citedAssertionIdsInPlan.length > 0}
            simulatingRevision={simulatingRevision}
            onSimulateUpstreamRevision={() =>
              void handleSimulateUpstreamRevision()
            }
            onRecompileFresh={handleRecompileFresh}
            onInspectArk={onInspectArk}
          />

          {/* Monograph Synthesis & Progressive Visual Stage */}
          <div className="folio-panel">
            <div className="folio-header-row">
              <div>
                <div
                  style={{
                    display: 'flex',
                    flexWrap: 'wrap',
                    gap: '0.4rem',
                    marginBottom: '0.35rem',
                  }}
                >
                  <span
                    className={epistemicBadgeClass(
                      response.plan.epistemic_headline_badge,
                    )}
                  >
                    {epistemicBadgeLabel(response.plan.epistemic_headline_badge)}
                  </span>
                  <span className="epistemic-tag">
                    Modality: {response.plan.primary_modality}
                  </span>
                  <span className="epistemic-tag">
                    Planner: {response.plan.planner_mode}
                  </span>
                </div>
                <h2 style={{ margin: 0, fontWeight: 300 }}>
                  {activeInquiry?.question ??
                    response.plan.query_text ??
                    'Verified Understanding Synthesis'}
                </h2>
              </div>

              <div style={{ textAlign: 'right' }}>
                {response.plan.synthesis_ark_id && (
                  <button
                    type="button"
                    className="citation-badge"
                    data-testid="citation-badge"
                    onClick={() => onInspectArk(response.plan.synthesis_ark_id!)}
                  >
                    Plan {shortenArk(response.plan.synthesis_ark_id)}
                  </button>
                )}
                <div
                  className="mono"
                  style={{
                    fontSize: '0.72rem',
                    color: 'var(--grey)',
                    marginTop: '0.2rem',
                  }}
                >
                  response_sha256: {shortenHash(response.response_sha256, 12)}
                </div>
              </div>
            </div>

            {/* Spoken Two-Tone Narrative Segments */}
            <div
              className="narrative-ledger"
              aria-label="Verified narrative synthesis segments"
            >
              {response.visible_narrative_segments.map((seg) => {
                const { lead, continuation } = splitSpeakingSentences(
                  seg.rendered_text,
                )
                return (
                  <article key={seg.segment_id} className="narrative-segment">
                    <div
                      style={{
                        display: 'flex',
                        flexWrap: 'wrap',
                        justifyContent: 'space-between',
                        alignItems: 'center',
                        gap: '0.4rem',
                        marginBottom: '0.4rem',
                      }}
                    >
                      <span className={epistemicBadgeClass(seg.epistemic_status)}>
                        {epistemicBadgeLabel(seg.epistemic_status)}
                      </span>
                      <span
                        className="mono"
                        style={{ fontSize: '0.72rem', color: 'var(--grey)' }}
                      >
                        Depth: {seg.min_disclosure_depth}
                      </span>
                    </div>

                    <p className="narrative-prose">
                      <span className="tone-ink">{lead}</span>
                      {continuation && (
                        <>
                          {' '}
                          <span className="tone-grey">{continuation}</span>
                        </>
                      )}
                    </p>

                    {seg.resolved_metrics &&
                      Object.keys(seg.resolved_metrics).length > 0 && (
                        <div
                          className="metric-chip-row"
                          aria-label="Server-interpolated Kernel metrics"
                        >
                          {Object.entries(seg.resolved_metrics).map(([k, v]) => (
                            <span key={k} className="metric-chip">
                              {k}: <strong>{formatNumber(v, 3)}</strong>
                            </span>
                          ))}
                        </div>
                      )}

                    {((seg.assertion_arks?.length ?? 0) > 0 ||
                      (seg.evidence_span_arks?.length ?? 0) > 0) && (
                      <div
                        style={{
                          marginTop: '0.55rem',
                          display: 'flex',
                          flexWrap: 'wrap',
                          alignItems: 'center',
                          gap: '0.3rem',
                        }}
                      >
                        <span
                          style={{
                            fontFamily: 'var(--font-sans)',
                            fontSize: '0.74rem',
                            fontWeight: 500,
                            color: 'var(--grey)',
                            marginRight: '0.2rem',
                          }}
                        >
                          Primary Citations:
                        </span>
                        {(seg.assertion_arks ?? []).map((ark) => (
                          <button
                            key={ark}
                            type="button"
                            className="citation-badge"
                            data-testid="citation-badge"
                            onClick={() => onInspectArk(ark)}
                            title={`Inspect assertion dossier ${ark}`}
                          >
                            Assertion ({shortenArk(ark)})
                          </button>
                        ))}
                        {(seg.evidence_span_arks ?? []).map((ark) => (
                          <button
                            key={ark}
                            type="button"
                            className="citation-badge witness-span"
                            data-testid="citation-badge"
                            onClick={() => onInspectArk(ark)}
                            title={`Inspect primary witness span ${ark}`}
                          >
                            Witness Span ({shortenArk(ark)})
                          </button>
                        ))}
                      </div>
                    )}
                  </article>
                )
              })}
            </div>

            {/* Strictly 1-2 Progressive Visual Instruments Matched to Active Inquiry */}
            {renderProgressiveVisuals()}

            {/* L3 Raw Evidence Witnesses Table (Strictly at raw_evidence depth) */}
            {response.requested_depth === 'raw_evidence' && (
              <section
                className="folio-panel-subtle"
                style={{ marginTop: '1.25rem', marginBottom: 0 }}
                data-testid="raw-evidence-witnesses-panel"
                aria-label="L3 Verbatim Primary Archival Witness Spans"
              >
                <div className="folio-header-row">
                  <div>
                    <h3 style={{ margin: 0, fontWeight: 400 }}>
                      Verbatim Primary-Source Witness Spans (
                      {response.raw_evidence_witnesses?.length ?? 0})
                    </h3>
                    <div className="chart-subtitle">
                      L3 replication and paleographic audit layer with W3C selectors and SHA-256
                      hashes
                    </div>
                  </div>
                  <span className="epistemic-tag status-corroborated">
                    W3C Dual Selectors + SHA-256 Verified
                  </span>
                </div>

                {(response.raw_evidence_witnesses?.length ?? 0) === 0 ? (
                  <p
                    style={{
                      fontSize: '0.86rem',
                      color: 'var(--grey)',
                      margin: 0,
                    }}
                  >
                    Quantitative plan binds directly to content-addressed
                    Parquet frames (see checksummed slice digests above).
                  </p>
                ) : (
                  <div
                    style={{
                      display: 'flex',
                      flexDirection: 'column',
                      gap: '0.75rem',
                    }}
                  >
                    {(response.raw_evidence_witnesses ?? []).map((w) => (
                      <article
                        key={w.evidence_span_id}
                        className="folio-panel"
                        style={{ marginBottom: 0, padding: '1rem' }}
                      >
                        <div
                          style={{
                            display: 'flex',
                            flexWrap: 'wrap',
                            justifyContent: 'space-between',
                            gap: '0.4rem',
                            marginBottom: '0.4rem',
                          }}
                        >
                          <strong>{w.source_title}</strong>
                          <div
                            style={{
                              display: 'flex',
                              gap: '0.3rem',
                              flexWrap: 'wrap',
                            }}
                          >
                            <button
                              type="button"
                              className="citation-badge witness-span"
                              data-testid="citation-badge"
                              onClick={() => onInspectArk(w.span_ark_id)}
                            >
                              Open Split-Screen Folio ({shortenArk(w.span_ark_id)})
                            </button>
                          </div>
                        </div>

                        <blockquote
                          className="diplomatic-quote-box"
                          style={{ margin: '0.4rem 0' }}
                        >
                          {w.exact_quote}
                        </blockquote>

                        <div
                          className="mono"
                          style={{ fontSize: '0.73rem', color: 'var(--grey)' }}
                        >
                          Offsets [{w.char_start ?? 0}..
                          {w.char_end ?? w.exact_quote.length}] | IIIF:{' '}
                          {w.iiif_xywh ?? 'folio-frame'} | span_sha256:{' '}
                          {shortenHash(w.span_sha256, 12)}
                        </div>
                      </article>
                    ))}
                  </div>
                )}
              </section>
            )}
          </div>
        </div>
      )}
    </section>
  )
}
