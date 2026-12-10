import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { ApiHttpError, sonderanceApi } from '../../api/client'
import type {
  AnalyticalRunResponse,
  AssertionDetailResponse,
  DatasetSummary,
  EntitySummary,
  ForecastRegistrationResponse,
  StewardshipHeaders,
} from '../../api/types'
import { CASE_INQUIRIES, type CaseInquiryItem } from '../../data/caseInquiries'
import type {
  DisclosureDepth,
  QueryModality,
  ResolvedUnderstandingResponse,
  UnderstandApiRequest,
} from '../../generated/contracts'

function resolveInquiryRequest(
  inq: CaseInquiryItem,
  catalog: {
    entities: EntitySummary[]
    assertions: AssertionDetailResponse[]
    datasets: DatasetSummary[]
    runs: AnalyticalRunResponse[]
    forecasts: ForecastRegistrationResponse[]
  },
  overrideDepth?: DisclosureDepth,
): {
  request: UnderstandApiRequest
  entityId: string | null
  datasetId: string | null
  runId: string | null
  forecastId: string | null
} {
  const matchedEnt = inq.preferEntityMatch
    ? catalog.entities.find((e) =>
        e.canonical_label
          .toLowerCase()
          .includes(inq.preferEntityMatch!.toLowerCase()),
      )
    : undefined
  const entId = matchedEnt?.id ?? null

  const matchedDs = inq.preferDatasetSlug
    ? catalog.datasets.find((d) => d.slug === inq.preferDatasetSlug)
    : undefined
  const dsId = matchedDs?.id ?? null

  const matchedRun = inq.preferRunMethod
    ? (matchedDs
        ? catalog.runs.find(
            (r) =>
              r.method_family === inq.preferRunMethod &&
              r.dataset_id === matchedDs.id,
          )
        : undefined) ??
      catalog.runs.find((r) => r.method_family === inq.preferRunMethod)
    : undefined
  const runId = matchedRun?.id ?? null

  let competingIds: string[] | undefined
  if (inq.modality === 'evidentiary_dispute' && entId) {
    const matchingAsrts = catalog.assertions.filter(
      (a) => a.subject_entity_id === entId,
    )
    if (matchingAsrts.length >= 2) {
      competingIds = matchingAsrts.slice(0, 2).map((a) => a.id)
    }
  }

  let fcId: string | null = null
  if (inq.modality === 'forecast_or_abstention') {
    const targetFc = inq.preferAbstainedForecast
      ? catalog.forecasts.find((f) => !f.eligibility_gate_passed) ??
        catalog.forecasts[0]
      : catalog.forecasts[0]
    fcId = targetFc?.id ?? null
  }

  // Fallback for the default historical inquiry when corpus entities exist but label wasn't matched
  const fallbackEntId =
    entId ??
    (inq.preferEntityMatch && !dsId && !runId
      ? catalog.entities[0]?.id ?? null
      : null)

  return {
    request: {
      query_text: inq.queryText,
      modality_hint: inq.modality,
      disclosure_depth: overrideDepth ?? inq.defaultDepth,
      focal_entity_id: fallbackEntId,
      focal_dataset_id: dsId,
      focal_analytical_run_id: runId,
      focal_forecast_id: fcId,
      competing_assertion_ids: competingIds,
    },
    entityId: fallbackEntId,
    datasetId: dsId,
    runId,
    forecastId: fcId,
  }
}

export function useInquiryRunner(options: {
  stewardship: StewardshipHeaders
  entities: EntitySummary[]
  assertions: AssertionDetailResponse[]
  datasets: DatasetSummary[]
  runs: AnalyticalRunResponse[]
  forecasts: ForecastRegistrationResponse[]
  catalogVersion: number
  ensureDatasetRowsLoaded: (datasetId: string | undefined) => Promise<void>
  initialInquiryId?: string
  initialDepth?: DisclosureDepth
  onInquiryStateChange?: (
    inquiryId: string,
    depth: DisclosureDepth,
    mode?: 'push' | 'replace',
  ) => void
}) {
  const {
    stewardship,
    entities,
    assertions,
    datasets,
    runs,
    forecasts,
    catalogVersion,
    ensureDatasetRowsLoaded,
    initialInquiryId,
    initialDepth,
    onInquiryStateChange,
  } = options

  const initialInquiryObj = useMemo(() => {
    if (initialInquiryId) {
      const found = CASE_INQUIRIES.find((c) => c.id === initialInquiryId)
      if (found) return found
    }
    return CASE_INQUIRIES[0]
  }, [initialInquiryId])

  const [activeInquiryId, setActiveInquiryId] = useState<string>(
    initialInquiryObj.id,
  )
  const [queryText, setQueryText] = useState<string>(initialInquiryObj.queryText)
  const [modalityHint, setModalityHint] = useState<QueryModality>(
    initialInquiryObj.modality,
  )
  const [selectedEntityId, setSelectedEntityId] = useState<string>('')
  const [selectedDatasetId, setSelectedDatasetId] = useState<string>('')
  const [selectedRunId, setSelectedRunId] = useState<string>('')
  const [selectedForecastId, setSelectedForecastId] = useState<string>('')
  const [activeDepth, setActiveDepth] = useState<DisclosureDepth>(
    initialDepth ?? initialInquiryObj.defaultDepth,
  )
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

  const stewardshipRef = useRef(stewardship)
  const activePlanRef = useRef<{ planId: string; depth: DisclosureDepth } | null>(
    null,
  )
  const prevTraumaAckRef = useRef(stewardship.acknowledgeTraumaGate)
  const mountedRef = useRef(true)
  const initialInquiryIdRef = useRef(initialInquiryId)
  const initialDepthRef = useRef(initialDepth)
  const catalogRef = useRef({ entities, assertions, datasets, runs, forecasts })

  useEffect(() => {
    mountedRef.current = true
    return () => {
      mountedRef.current = false
    }
  }, [])

  useEffect(() => {
    stewardshipRef.current = stewardship
  }, [stewardship])

  useEffect(() => {
    catalogRef.current = { entities, assertions, datasets, runs, forecasts }
  }, [entities, assertions, datasets, runs, forecasts])

  useEffect(() => {
    activePlanRef.current = response?.plan?.plan_id
      ? { planId: response.plan.plan_id, depth: activeDepth }
      : null
  }, [response?.plan?.plan_id, activeDepth])

  const executeInquiry = useCallback(
    async (req: UnderstandApiRequest) => {
      setLoading(true)
      setErrorMsg(null)
      try {
        const res = await sonderanceApi.compileUnderstanding(
          req,
          stewardshipRef.current,
        )
        if (!mountedRef.current) return
        setResponse(res)
        setActiveDepth(res.requested_depth)
      } catch (err: unknown) {
        if (!mountedRef.current) return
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
        if (mountedRef.current) {
          setLoading(false)
        }
      }
    },
    [],
  )

  // Re-fetch current plan when trauma-gate toggle changes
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

  // Compile initial (or URL deep-linked) inquiry whenever catalog reloads
  useEffect(() => {
    if (catalogVersion === 0) return
    const snapshot = catalogRef.current
    if (snapshot.entities.length === 0 && snapshot.datasets.length === 0) {
      return
    }

    const rockSprings = snapshot.entities.find((e) =>
      e.canonical_label.toLowerCase().includes('rock springs'),
    )
    const targetInq =
      (initialInquiryIdRef.current
        ? CASE_INQUIRIES.find((c) => c.id === initialInquiryIdRef.current)
        : undefined) ?? CASE_INQUIRIES[0]
    const targetDepth = initialDepthRef.current ?? targetInq.defaultDepth
    const resolved = resolveInquiryRequest(targetInq, snapshot, targetDepth)

    if (resolved.datasetId) {
      void ensureDatasetRowsLoaded(resolved.datasetId)
    }
    if (resolved.runId) {
      const matchedRun = snapshot.runs.find((r) => r.id === resolved.runId)
      if (matchedRun) void ensureDatasetRowsLoaded(matchedRun.dataset_id)
    }

    let cancelled = false
    void sonderanceApi
      .compileUnderstanding(resolved.request, stewardshipRef.current)
      .then((initialPlan) => {
        if (cancelled || !mountedRef.current) return
        setActiveInquiryId(targetInq.id)
        setQueryText(targetInq.queryText)
        setModalityHint(targetInq.modality)
        setSelectedEntityId(resolved.entityId ?? rockSprings?.id ?? '')
        setSelectedDatasetId(resolved.datasetId ?? '')
        setSelectedRunId(resolved.runId ?? '')
        setSelectedForecastId(resolved.forecastId ?? '')
        setResponse(initialPlan)
        setActiveDepth(initialPlan.requested_depth)
      })
      .catch((err: unknown) => {
        if (cancelled || !mountedRef.current) return
        if (err instanceof ApiHttpError) {
          setErrorMsg(`${err.code}: ${err.message}`)
        }
      })
    return () => {
      cancelled = true
    }
  }, [catalogVersion, ensureDatasetRowsLoaded])

  const handleSelectDepth = useCallback(
    async (
      nextDepth: DisclosureDepth,
      syncMode: 'push' | 'replace' = 'push',
    ) => {
      onInquiryStateChange?.(activeInquiryId, nextDepth, syncMode)
      const currentPlanId = activePlanRef.current?.planId
      if (!currentPlanId) {
        setActiveDepth(nextDepth)
        return
      }
      setSwitchingDepth(true)
      setErrorMsg(null)
      try {
        const updated = await sonderanceApi.getUnderstandingAtDepth(
          currentPlanId,
          nextDepth,
          stewardshipRef.current,
        )
        if (!mountedRef.current) return
        setResponse(updated)
        setActiveDepth(updated.requested_depth)
      } catch (err: unknown) {
        if (!mountedRef.current) return
        if (err instanceof ApiHttpError) {
          setErrorMsg(`${err.code}: ${err.message}`)
        }
      } finally {
        if (mountedRef.current) {
          setSwitchingDepth(false)
        }
      }
    },
    [activeInquiryId, onInquiryStateChange],
  )

  const handleSelectInquiry = useCallback(
    (
      inq: CaseInquiryItem,
      overrideDepth?: DisclosureDepth,
      syncMode: 'push' | 'replace' = 'push',
    ) => {
      const nextDepth = overrideDepth ?? inq.defaultDepth
      setActiveInquiryId(inq.id)
      setQueryText(inq.queryText)
      setModalityHint(inq.modality)
      setActiveDepth(nextDepth)
      setSelectedGamma(null)

      const resolved = resolveInquiryRequest(
        inq,
        { entities, assertions, datasets, runs, forecasts },
        nextDepth,
      )
      setSelectedEntityId(resolved.entityId ?? '')
      setSelectedDatasetId(resolved.datasetId ?? '')
      setSelectedRunId(resolved.runId ?? '')
      setSelectedForecastId(resolved.forecastId ?? '')

      if (resolved.datasetId) {
        void ensureDatasetRowsLoaded(resolved.datasetId)
      }
      if (resolved.runId) {
        const matchedRun = runs.find((r) => r.id === resolved.runId)
        if (matchedRun) void ensureDatasetRowsLoaded(matchedRun.dataset_id)
      }

      onInquiryStateChange?.(inq.id, nextDepth, syncMode)
      void executeInquiry(resolved.request)
    },
    [
      assertions,
      datasets,
      ensureDatasetRowsLoaded,
      entities,
      executeInquiry,
      forecasts,
      onInquiryStateChange,
      runs,
    ],
  )

  // Sync external URL history navigation (browser Back/Forward popstate) via async callbacks only
  useEffect(() => {
    initialInquiryIdRef.current = initialInquiryId
    if (
      !initialInquiryId ||
      initialInquiryId === activeInquiryId ||
      catalogVersion === 0
    ) {
      return
    }
    const target = CASE_INQUIRIES.find((c) => c.id === initialInquiryId)
    if (!target) return
    const nextDepth = initialDepth ?? target.defaultDepth
    const resolved = resolveInquiryRequest(target, catalogRef.current, nextDepth)
    if (resolved.datasetId) {
      void ensureDatasetRowsLoaded(resolved.datasetId)
    }

    let cancelled = false
    void sonderanceApi
      .compileUnderstanding(resolved.request, stewardshipRef.current)
      .then((res) => {
        if (cancelled || !mountedRef.current) return
        setActiveInquiryId(target.id)
        setQueryText(target.queryText)
        setModalityHint(target.modality)
        setSelectedEntityId(resolved.entityId ?? '')
        setSelectedDatasetId(resolved.datasetId ?? '')
        setSelectedRunId(resolved.runId ?? '')
        setSelectedForecastId(resolved.forecastId ?? '')
        setSelectedGamma(null)
        setResponse(res)
        setActiveDepth(res.requested_depth)
      })
      .catch(() => {
        // Non-fatal on history popstate
      })
    return () => {
      cancelled = true
    }
  }, [
    initialInquiryId,
    initialDepth,
    activeInquiryId,
    catalogVersion,
    ensureDatasetRowsLoaded,
  ])

  useEffect(() => {
    initialDepthRef.current = initialDepth
    const currentPlanId = activePlanRef.current?.planId
    if (
      !initialDepth ||
      initialDepth === activeDepth ||
      (initialInquiryId && initialInquiryId !== activeInquiryId) ||
      !currentPlanId
    ) {
      return
    }

    let cancelled = false
    void sonderanceApi
      .getUnderstandingAtDepth(
        currentPlanId,
        initialDepth,
        stewardshipRef.current,
      )
      .then((updated) => {
        if (cancelled || !mountedRef.current) return
        setResponse(updated)
        setActiveDepth(updated.requested_depth)
      })
      .catch(() => {
        // Non-fatal on history popstate
      })
    return () => {
      cancelled = true
    }
  }, [initialDepth, activeDepth, initialInquiryId, activeInquiryId])

  const handleCustomSubmit = useCallback(
    (e: React.FormEvent) => {
      e.preventDefault()
      if (!queryText.trim()) return
      setActiveInquiryId('custom')
      onInquiryStateChange?.('custom', activeDepth, 'push')
      void executeInquiry({
        query_text: queryText.trim(),
        modality_hint: modalityHint,
        disclosure_depth: activeDepth,
        focal_entity_id: selectedEntityId || null,
        focal_dataset_id: selectedDatasetId || null,
        focal_analytical_run_id: selectedRunId || null,
        focal_forecast_id: selectedForecastId || null,
      })
    },
    [
      activeDepth,
      executeInquiry,
      modalityHint,
      onInquiryStateChange,
      queryText,
      selectedDatasetId,
      selectedEntityId,
      selectedForecastId,
      selectedRunId,
    ],
  )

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

  const handleSimulateUpstreamRevision = useCallback(async () => {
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
        stewardshipRef.current,
      )
      if (!mountedRef.current) return
      setResponse(refreshed)
    } catch (err: unknown) {
      if (!mountedRef.current) return
      if (err instanceof ApiHttpError) {
        setErrorMsg(`${err.code}: ${err.message}`)
      }
    } finally {
      if (mountedRef.current) {
        setSimulatingRevision(false)
      }
    }
  }, [activeDepth, assertions, citedAssertionIdsInPlan, response])

  const handleRecompileFresh = useCallback(() => {
    void executeInquiry({
      query_text: response?.plan.query_text ?? queryText,
      modality_hint: response?.plan.primary_modality ?? modalityHint,
      disclosure_depth: activeDepth,
      focal_entity_id: selectedEntityId || null,
      focal_dataset_id: selectedDatasetId || null,
      focal_analytical_run_id: selectedRunId || null,
      focal_forecast_id: selectedForecastId || null,
    })
  }, [
    activeDepth,
    executeInquiry,
    modalityHint,
    queryText,
    response?.plan.primary_modality,
    response?.plan.query_text,
    selectedDatasetId,
    selectedEntityId,
    selectedForecastId,
    selectedRunId,
  ])

  const runCustomQueryText = useCallback(
    (nextText: string) => {
      const trimmed = nextText.trim()
      if (!trimmed) return
      setQueryText(trimmed)
      setActiveInquiryId('custom')
      onInquiryStateChange?.('custom', activeDepth, 'push')
      void executeInquiry({
        query_text: trimmed,
        modality_hint: modalityHint,
        disclosure_depth: activeDepth,
        focal_entity_id: null,
        focal_dataset_id: null,
        focal_analytical_run_id: null,
        focal_forecast_id: null,
      })
    },
    [activeDepth, executeInquiry, modalityHint, onInquiryStateChange],
  )

  return {
    activeInquiryId,
    activeInquiry,
    queryText,
    setQueryText,
    modalityHint,
    setModalityHint,
    selectedEntityId,
    setSelectedEntityId,
    selectedDatasetId,
    setSelectedDatasetId,
    selectedRunId,
    setSelectedRunId,
    selectedForecastId,
    setSelectedForecastId,
    activeDepth,
    selectedGamma,
    setSelectedGamma,
    response,
    loading,
    switchingDepth,
    simulatingRevision,
    errorMsg,
    citedAssertionIdsInPlan,
    handleSelectDepth,
    handleSelectInquiry,
    handleCustomSubmit,
    runCustomQueryText,
    handleSimulateUpstreamRevision,
    handleRecompileFresh,
  }
}
