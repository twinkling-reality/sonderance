import { useCallback, useEffect, useMemo, useState } from 'react'
import { ApiHttpError, sonderanceApi } from '../../api/client'
import type {
  AnalyticalRunResponse,
  AssertionDetailResponse,
  DatasetSummary,
  EntitySummary,
  ForecastRegistrationResponse,
  StewardshipHeaders,
} from '../../api/types'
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
} from '../../utils/formatting'
import { StalenessBanner } from './StalenessBanner'
import { ViewBlockRenderer } from './ViewBlockRenderer'

interface ExemplarInquiry {
  id: string
  modality: QueryModality
  title: string
  queryText: string
  defaultDepth: DisclosureDepth
  preferEntityMatch?: string
  preferAbstainedForecast?: boolean
}

const EXEMPLAR_INQUIRIES: ReadonlyArray<ExemplarInquiry> = [
  {
    id: 'ex-chrono',
    modality: 'chronological',
    title: '1885 Rock Springs Massacre & 1887 Diplomatic Indemnity',
    queryText:
      'Reconstruct the verified chronology of the September 2, 1885 Rock Springs Massacre and subsequent Congressional indemnity under 24 Stat. 411.',
    defaultDepth: 'contextual',
    preferEntityMatch: 'rock springs',
  },
  {
    id: 'ex-dispute',
    modality: 'evidentiary_dispute',
    title: 'Competing Casualty Witness Accounts (Wire Reprints vs. Legation Memorial)',
    queryText:
      'Compare competing primary casualty accounts of the 1885 Rock Springs Massacre: Sept. 3 wire dispatches reporting 15 killed versus the Chinese Legation memorial enumerating 28 killed.',
    defaultDepth: 'scholarly',
    preferEntityMatch: 'rock springs',
  },
  {
    id: 'ex-spatial',
    modality: 'spatial',
    title: 'Sweetwater County & 1868 Fort Bridger Shoshone-Bannock Treaty Geography',
    queryText:
      'Map historical spatial precision tiers and diachronic Indigenous treaty boundaries overlapping Sweetwater County, Wyoming Territory.',
    defaultDepth: 'contextual',
    preferEntityMatch: 'rock springs',
  },
  {
    id: 'ex-relational',
    modality: 'relational',
    title: 'EO 9066, Topaz Incarceration & Korematsu Coram Nobis Lineage',
    queryText:
      'Trace documented institutional and legal lineage connecting Executive Order 9066, Topaz War Relocation Center, and Fred Korematsu.',
    defaultDepth: 'contextual',
    preferEntityMatch: 'executive order 9066',
  },
  {
    id: 'ex-causal',
    modality: 'statistical_causal',
    title: 'Staggered Civil-Rights Reporting Statute Effects (Callaway-Sant’Anna DiD)',
    queryText:
      'Evaluate staggered causal effects of state multi-lingual civil-rights victim reporting statutes and small-area variance stabilization.',
    defaultDepth: 'scholarly',
  },
  {
    id: 'ex-abstention',
    modality: 'forecast_or_abstention',
    title: '2027–2030 Police Incident Forecast Refusal & Manski Partial-ID Bounds',
    queryText:
      'Project 2027–2030 annual police-recorded bias incident counts and evaluate 5-Stage ForecastEligibilityGate identifiability.',
    defaultDepth: 'contextual',
    preferAbstainedForecast: true,
  },
]

interface UnderstandingReaderProps {
  stewardship: StewardshipHeaders
  editionReadyVersion: number
  onInspectArk: (arkId: string) => void
}

export function UnderstandingReader({
  stewardship,
  editionReadyVersion,
  onInspectArk,
}: UnderstandingReaderProps) {
  const [entities, setEntities] = useState<EntitySummary[]>([])
  const [assertions, setAssertions] = useState<AssertionDetailResponse[]>([])
  const [datasets, setDatasets] = useState<DatasetSummary[]>([])
  const [runs, setRuns] = useState<AnalyticalRunResponse[]>([])
  const [forecasts, setForecasts] = useState<ForecastRegistrationResponse[]>([])

  const [activeExemplarId, setActiveExemplarId] = useState<string>('ex-chrono')
  const [queryText, setQueryText] = useState<string>(EXEMPLAR_INQUIRIES[0].queryText)
  const [modalityHint, setModalityHint] = useState<QueryModality>('chronological')
  const [selectedEntityId, setSelectedEntityId] = useState<string>('')
  const [selectedDatasetId, setSelectedDatasetId] = useState<string>('')
  const [selectedRunId, setSelectedRunId] = useState<string>('')
  const [selectedForecastId, setSelectedForecastId] = useState<string>('')
  const [activeDepth, setActiveDepth] = useState<DisclosureDepth>('contextual')
  const [selectedGamma, setSelectedGamma] = useState<number | null>(null)

  const [response, setResponse] = useState<ResolvedUnderstandingResponse | null>(
    null,
  )
  const [loading, setLoading] = useState<boolean>(false)
  const [switchingDepth, setSwitchingDepth] = useState<boolean>(false)
  const [simulatingRevision, setSimulatingRevision] = useState<boolean>(false)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)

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

  useEffect(() => {
    let mounted = true
    const permissiveHeaders: StewardshipHeaders = {
      ...stewardship,
      acknowledgeTraumaGate: true,
    }

    Promise.all([
      sonderanceApi.listEntities(permissiveHeaders),
      sonderanceApi.listAssertions(permissiveHeaders),
      sonderanceApi.listDatasets(),
      sonderanceApi.listRuns(),
      sonderanceApi.listForecasts(),
    ])
      .then(async ([entRes, asrtRes, dsRes, runRes, fcRes]) => {
        if (!mounted) return
        setEntities(entRes.items)
        setAssertions(asrtRes.items)
        setDatasets(dsRes.items)
        setRuns(runRes.items)
        setForecasts(fcRes.items)

        const rockSprings = entRes.items.find((e) =>
          e.canonical_label.toLowerCase().includes('rock springs'),
        )
        if (rockSprings) {
          setSelectedEntityId(rockSprings.id)
        }
        if (entRes.items.length > 0 || dsRes.items.length > 0) {
          try {
            const initialPlan = await sonderanceApi.compileUnderstanding(
              {
                query_text: EXEMPLAR_INQUIRIES[0].queryText,
                modality_hint: 'chronological',
                disclosure_depth: 'contextual',
                focal_entity_id:
                  rockSprings?.id ?? entRes.items[0]?.id ?? null,
              },
              stewardship,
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
      })
      .catch(() => {
        // Non-fatal during startup
      })

    return () => {
      mounted = false
    }
  }, [editionReadyVersion, stewardship])

  // Switch progressive disclosure tier via GET /api/v1/understand/{plan_id}?depth=... (zero planner re-invocation!)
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

  const handleSelectExemplar = (ex: ExemplarInquiry) => {
    setActiveExemplarId(ex.id)
    setQueryText(ex.queryText)
    setModalityHint(ex.modality)
    setActiveDepth(ex.defaultDepth)
    setSelectedGamma(null)

    const matchedEnt = ex.preferEntityMatch
      ? entities.find((e) =>
          e.canonical_label
            .toLowerCase()
            .includes(ex.preferEntityMatch!.toLowerCase()),
        )
      : undefined

    const entId = matchedEnt?.id ?? selectedEntityId ?? entities[0]?.id ?? null
    if (matchedEnt) setSelectedEntityId(matchedEnt.id)

    let competingIds: string[] | undefined
    if (ex.modality === 'evidentiary_dispute' && entId) {
      const matchingAsrts = assertions.filter(
        (a) => a.subject_entity_id === entId,
      )
      if (matchingAsrts.length >= 2) {
        competingIds = matchingAsrts.slice(0, 2).map((a) => a.id)
      }
    }

    let fcId: string | null = null
    if (ex.modality === 'forecast_or_abstention') {
      const targetFc = ex.preferAbstainedForecast
        ? forecasts.find((f) => !f.eligibility_gate_passed) ?? forecasts[0]
        : forecasts[0]
      fcId = targetFc?.id ?? null
      if (fcId) setSelectedForecastId(fcId)
    }

    let runId: string | null = null
    if (ex.modality === 'statistical_causal') {
      const didRun =
        runs.find((r) => r.method_family === 'CALLAWAY_SANTANNA_DID') ?? runs[0]
      runId = didRun?.id ?? null
      if (runId) setSelectedRunId(runId)
    }

    void executeInquiry({
      query_text: ex.queryText,
      modality_hint: ex.modality,
      disclosure_depth: ex.defaultDepth,
      focal_entity_id:
        ex.modality === 'chronological' ||
        ex.modality === 'spatial' ||
        ex.modality === 'relational' ||
        ex.modality === 'evidentiary_dispute'
          ? entId
          : null,
      competing_assertion_ids: competingIds,
      focal_analytical_run_id: runId,
      focal_forecast_id: fcId,
    })
  }

  const handleCustomSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    if (!queryText.trim()) return
    setActiveExemplarId('custom')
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
      // Re-fetch existing persisted UnderstandingPlan -> surfaces live STALE_DEPENDENCY!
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
      // Fallback bounds block unlocks monotonically at L1 (contextual)
      void handleSelectDepth('contextual')
    }
  }

  return (
    <section aria-labelledby="understanding-heading">
      <header className="section-header">
        <span className="section-kicker">
          Section I · Zero-Hallucination UnderstandingPlan v1 Monograph Reader
        </span>
        <h1 id="understanding-heading">
          Evidence-Chained Historical &amp; Quantitative Synthesis
        </h1>
        <p className="section-lede">
          Every proposition below is bound to immutable primary-source witness digests and
          server-interpolated metric pointers. Select an inquiry across all six research
          modalities or submit a custom scholarly question, then step monotonically from{' '}
          <strong>L0 Summary</strong> to <strong>L3 Raw Archival Witness Spans</strong>.
        </p>
      </header>

      {/* Curated 6-Modality Exemplar Strip */}
      <div className="exemplar-strip" role="group" aria-label="Curated exemplar research inquiries">
        {EXEMPLAR_INQUIRIES.map((ex) => (
          <button
            key={ex.id}
            type="button"
            id={`exemplar-${ex.modality}-btn`}
            className={`exemplar-card ${activeExemplarId === ex.id ? 'active' : ''}`}
            onClick={() => handleSelectExemplar(ex)}
          >
            <span className="exemplar-modality">{ex.modality.replace(/_/g, ' ')}</span>
            <span className="exemplar-title">{ex.title}</span>
          </button>
        ))}
      </div>

      {/* Custom Inquiry & Focal Artifact Form */}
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
            {loading ? 'Compiling & Verifying…' : 'Compile Verified Plan'}
          </button>
        </div>

        <div className="form-grid">
          <label className="field-label" htmlFor="modality-hint-select">
            <span>Modality Classification</span>
            <select
              id="modality-hint-select"
              value={modalityHint}
              onChange={(e) => setModalityHint(e.target.value as QueryModality)}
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
                  {r.method_family} · {shortenArk(r.ark_id)}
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
                  {fc.eligibility_gate_passed ? 'ELIGIBLE' : fc.failed_gate_code} ·{' '}
                  {fc.target_quantity ?? shortenArk(fc.ark_id)}
                </option>
              ))}
            </select>
          </label>
        </div>
      </form>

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
            onSimulateUpstreamRevision={() => void handleSimulateUpstreamRevision()}
            onRecompileFresh={handleRecompileFresh}
            onInspectArk={onInspectArk}
          />

          {/* Monograph Synthesis Header Metadata */}
          <div className="folio-panel">
            <div className="folio-header-row">
              <div>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.4rem', marginBottom: '0.35rem' }}>
                  <span className={epistemicBadgeClass(response.plan.epistemic_headline_badge)}>
                    {epistemicBadgeLabel(response.plan.epistemic_headline_badge)}
                  </span>
                  <span className="epistemic-tag">
                    Modality: {response.plan.primary_modality}
                  </span>
                  <span className="epistemic-tag">
                    Layout: {response.plan.layout_intent}
                  </span>
                  <span className="epistemic-tag">
                    Planner: {response.plan.planner_mode}
                  </span>
                </div>
                <h2 style={{ margin: 0 }}>
                  {response.plan.query_text ?? 'Verified Understanding Synthesis'}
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
                <div className="mono" style={{ fontSize: '0.72rem', color: 'var(--ink-muted)', marginTop: '0.2rem' }}>
                  response_sha256: {shortenHash(response.response_sha256, 12)}
                </div>
              </div>
            </div>

            {/* Server-Interpolated AnchoredTextRun Narrative Segments */}
            <div className="narrative-ledger" aria-label="Verified narrative synthesis segments">
              {response.visible_narrative_segments.map((seg) => (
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
                    <span className="mono" style={{ fontSize: '0.72rem', color: 'var(--ink-muted)' }}>
                      Unlocked at depth: {seg.min_disclosure_depth}
                    </span>
                  </div>

                  <p className="narrative-prose">{seg.rendered_text}</p>

                  {/* Resolved Server-Interpolated Metric Callouts */}
                  {seg.resolved_metrics &&
                    Object.keys(seg.resolved_metrics).length > 0 && (
                      <div className="metric-chip-row" aria-label="Server-interpolated Kernel metrics">
                        {Object.entries(seg.resolved_metrics).map(([k, v]) => (
                          <span key={k} className="metric-chip">
                            {k}: <strong>{formatNumber(v, 3)}</strong>
                          </span>
                        ))}
                      </div>
                    )}

                  {/* Clickable ARK Citation Badges -> Immediately Opens Split-Screen Evidence Drawer */}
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
                          fontWeight: 600,
                          color: 'var(--ink-muted)',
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
                          Assertion · {shortenArk(ark)}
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
                          Witness Span · {shortenArk(ark)}
                        </button>
                      ))}
                    </div>
                  )}
                </article>
              ))}
            </div>

            {/* Visible ViewBlocks (Charts, Abstention Dossier, Dispute Triptych, Subgraph) */}
            {response.visible_view_blocks.map((blk) => (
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
              />
            ))}

            {/* L3 Raw Evidence Witnesses Table (Populated strictly at raw_evidence depth) */}
            {response.requested_depth === 'raw_evidence' && (
              <section
                className="folio-panel-subtle"
                style={{ marginTop: '1.25rem', marginBottom: 0 }}
                data-testid="raw-evidence-witnesses-panel"
                aria-label="L3 Verbatim Primary Archival Witness Spans"
              >
                <div className="folio-header-row">
                  <div>
                    <span className="section-kicker" style={{ marginBottom: '0.1rem' }}>
                      L3 Replication &amp; Paleographic Audit Layer
                    </span>
                    <h3 style={{ margin: 0 }}>
                      Verbatim Primary-Source Witness Spans (
                      {response.raw_evidence_witnesses?.length ?? 0})
                    </h3>
                  </div>
                  <span className="epistemic-tag status-corroborated">
                    W3C Dual Selectors + SHA-256 Verified
                  </span>
                </div>

                {(response.raw_evidence_witnesses?.length ?? 0) === 0 ? (
                  <p style={{ fontSize: '0.86rem', color: 'var(--ink-muted)', margin: 0 }}>
                    Quantitative plan binds directly to content-addressed Parquet frames (see
                    checksummed slice digests above).
                  </p>
                ) : (
                  <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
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
                          <div style={{ display: 'flex', gap: '0.3rem', flexWrap: 'wrap' }}>
                            <button
                              type="button"
                              className="citation-badge witness-span"
                              data-testid="citation-badge"
                              onClick={() => onInspectArk(w.span_ark_id)}
                            >
                              Open Split-Screen Folio · {shortenArk(w.span_ark_id)}
                            </button>
                            <button
                              type="button"
                              className="citation-badge"
                              data-testid="citation-badge"
                              onClick={() => onInspectArk(w.source_ark_id)}
                            >
                              Source · {shortenArk(w.source_ark_id)}
                            </button>
                          </div>
                        </div>
                        <blockquote className="diplomatic-quote-box" style={{ margin: '0.4rem 0' }}>
                          “{w.exact_quote}”
                        </blockquote>
                        <div className="mono" style={{ fontSize: '0.73rem', color: 'var(--ink-muted)' }}>
                          Offsets [{w.char_start ?? 0}..{w.char_end ?? w.exact_quote.length}] ·
                          span_sha256: {shortenHash(w.span_sha256, 12)} · source_sha256:{' '}
                          {shortenHash(w.source_content_sha256, 12)}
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
