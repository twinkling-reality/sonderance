import { useEffect, useMemo, useRef, useState } from 'react'
import type { StewardshipHeaders } from '../../api/types'
import { CASE_INQUIRIES, type InquiryFacet } from '../../data/caseInquiries'
import { getInquiryGeoAnchor } from '../../data/inquiryGeoIndex'
import type { DisclosureDepth } from '../../generated/contracts'
import {
  DISCLOSURE_TIERS,
  epistemicBadgeLabel,
  formatNumber,
  shortenArk,
  shortenHash,
  splitSpeakingSentences,
} from '../../utils/formatting'
import type {
  SentinelMode,
  SonderanceTheme,
} from '../canvas/SentinelCanvas'
import { ArchivalGuideCanvas } from '../guide/ArchivalGuideCanvas'
import { resolveGuideState } from '../guide/guideStates'
import { CustomInquiryForm } from './CustomInquiryForm'
import { InquirySelectorPanel } from './InquirySelectorPanel'
import { InquiryVisualStage } from './InquiryVisualStage'
import { StalenessBanner } from './StalenessBanner'
import { useInquiryRunner } from './useInquiryRunner'
import { useUnderstandingCatalog } from './useUnderstandingCatalog'

interface UnderstandingReaderProps {
  stewardship: StewardshipHeaders
  editionReadyVersion: number
  theme: SonderanceTheme
  onInspectArk: (arkId: string) => void
  onOpenAtlas?: (inquiryId?: string) => void
  initialInquiryId?: string
  initialDepth?: DisclosureDepth
  externalQueryTrigger?: { id: number; text: string } | null
  onInquiryStateChange?: (
    inquiryId: string,
    depth: DisclosureDepth,
    mode?: 'push' | 'replace',
  ) => void
}

/**
 * Stage 3 — Companion-Led Editorial Reading Room.
 * Asymmetric two-column open-air layout: quiet sticky story index on the left,
 * sculpted living guide + active story + primary visualization immediately at
 * y = 0 on the right — ZERO stacked 900px menu walls, ZERO nested card boxes,
 * ZERO vertical colored bars, ZERO 18-pill hex walls.
 */
export function UnderstandingReader({
  stewardship,
  editionReadyVersion,
  theme,
  onInspectArk,
  onOpenAtlas,
  initialInquiryId,
  initialDepth,
  externalQueryTrigger,
  onInquiryStateChange,
}: UnderstandingReaderProps) {
  const [activeFacet, setActiveFacet] = useState<InquiryFacet>('All')
  const [showAllInquiries, setShowAllInquiries] = useState<boolean>(false)
  const [showCustomForm, setShowCustomForm] = useState<boolean>(false)
  const [hoveredSentinelMode, setHoveredSentinelMode] =
    useState<SentinelMode | null>(null)
  const [expandedCiteSegments, setExpandedCiteSegments] = useState<
    Record<string, boolean>
  >({})

  const catalog = useUnderstandingCatalog({
    stewardship,
    editionReadyVersion,
  })

  const runner = useInquiryRunner({
    stewardship,
    entities: catalog.entities,
    assertions: catalog.assertions,
    datasets: catalog.datasets,
    runs: catalog.runs,
    forecasts: catalog.forecasts,
    catalogVersion: catalog.catalogVersion,
    ensureDatasetRowsLoaded: catalog.ensureDatasetRowsLoaded,
    initialInquiryId,
    initialDepth,
    onInquiryStateChange,
  })

  const lastExternalTriggerIdRef = useRef<number>(0)
  useEffect(() => {
    if (
      externalQueryTrigger &&
      externalQueryTrigger.id !== lastExternalTriggerIdRef.current &&
      externalQueryTrigger.text.trim()
    ) {
      lastExternalTriggerIdRef.current = externalQueryTrigger.id
      runner.runCustomQueryText(externalQueryTrigger.text)
    }
  }, [externalQueryTrigger, runner])

  const { activeInquiry, response, activeDepth } = runner
  const {
    dualDataset,
    spatialDataset,
    mseDataset,
    ensureDatasetRowsLoaded,
    getMatchedR3Case,
  } = catalog

  useEffect(() => {
    if (!activeInquiry) return
    if (activeInquiry.visualKind === 'dual_modality_gap' && dualDataset) {
      void ensureDatasetRowsLoaded(dualDataset.id)
    } else if (
      (activeInquiry.visualKind === 'albers_spatial_lisa' ||
        activeInquiry.modality === 'spatial') &&
      spatialDataset
    ) {
      void ensureDatasetRowsLoaded(spatialDataset.id)
    } else if (
      activeInquiry.visualKind === 'mse_capture_recapture' &&
      mseDataset
    ) {
      void ensureDatasetRowsLoaded(mseDataset.id)
    }
  }, [
    activeInquiry,
    dualDataset,
    spatialDataset,
    mseDataset,
    ensureDatasetRowsLoaded,
  ])

  const guideState = useMemo(
    () =>
      resolveGuideState({
        activeInquiry,
        hoveredMode: hoveredSentinelMode,
        response,
        depth: activeDepth,
        isCompiling: runner.loading,
      }),
    [activeInquiry, hoveredSentinelMode, response, activeDepth, runner.loading],
  )

  const activeGeoAnchor = useMemo(
    () => (activeInquiry ? getInquiryGeoAnchor(activeInquiry.id) : null),
    [activeInquiry],
  )

  const visibleInquiries = useMemo(() => {
    if (activeFacet === 'All') {
      return showAllInquiries
        ? CASE_INQUIRIES
        : CASE_INQUIRIES.filter((item) => item.featuredInAll)
    }
    return CASE_INQUIRIES.filter((item) => item.facets.includes(activeFacet))
  }, [activeFacet, showAllInquiries])

  const allNarrativeArks = useMemo(() => {
    if (!response) return []
    const arks = new Set<string>()
    for (const seg of response.visible_narrative_segments) {
      for (const a of seg.assertion_arks ?? []) arks.add(a)
      for (const s of seg.evidence_span_arks ?? []) arks.add(s)
      for (const art of seg.artifact_arks ?? []) arks.add(art)
    }
    return Array.from(arks)
  }, [response])

  const handleJumpToBlock = (blockId: string) => {
    const el = document.getElementById(`block-${blockId}`)
    if (el) {
      el.scrollIntoView({ behavior: 'smooth', block: 'start' })
    } else if (activeDepth === 'summary') {
      void runner.handleSelectDepth('contextual')
    }
  }

  const matchedR3Case = useMemo(
    () => getMatchedR3Case(activeInquiry),
    [getMatchedR3Case, activeInquiry],
  )

  const focalRunForBlocks = useMemo(() => {
    if (runner.selectedRunId) {
      return catalog.runs.find((r) => r.id === runner.selectedRunId) ?? null
    }
    if (activeInquiry?.preferRunMethod) {
      return (
        catalog.runs.find(
          (r) => r.method_family === activeInquiry.preferRunMethod,
        ) ?? null
      )
    }
    if (response?.plan.primary_modality === 'statistical_causal') {
      return catalog.didRun ?? catalog.peltRun
    }
    return null
  }, [
    activeInquiry,
    catalog.runs,
    runner.selectedRunId,
    response,
    catalog.didRun,
    catalog.peltRun,
  ])

  const activeTitle =
    activeInquiry?.question ??
    response?.plan.query_text ??
    'Verified Historical & Empirical Synthesis'

  return (
    <section
      className="reader-codex-layout"
      aria-labelledby="understanding-heading"
    >
      {/* LEFT: Quiet Borderless Sticky Story Index Rail */}
      <InquirySelectorPanel
        activeFacet={activeFacet}
        onSelectFacet={setActiveFacet}
        visibleInquiries={visibleInquiries}
        activeInquiryId={runner.activeInquiryId}
        showAllInquiries={showAllInquiries}
        onToggleShowAll={() => setShowAllInquiries((v) => !v)}
        showCustomForm={showCustomForm}
        onToggleCustomForm={() => setShowCustomForm((v) => !v)}
        entityCount={catalog.entities.length}
        onHoverSentinelMode={setHoveredSentinelMode}
        onSelectInquiry={(inq) => runner.handleSelectInquiry(inq)}
      />

      {/* RIGHT: Open-Air Companion-Led Reading Stage (Immediately visible at y = 0!) */}
      <div className="reader-editorial-stage">
        {/* Companion-Led Story Header: Sculpted Guide Avatar speaking directly beside the story title */}
        <header className="story-companion-header">
          <div className="story-guide-avatar">
            <ArchivalGuideCanvas
              mode={guideState.mode}
              theme={theme}
              feeling={guideState.feeling}
              width={86}
              height={98}
              testId="sentinel-canvas"
            />
          </div>

          <div className="story-header-copy">
            <div className="story-context-bar">
              {activeGeoAnchor && (
                <span className="story-geo-text">
                  {activeGeoAnchor.regionLabel}{' '}
                  <span className="mono">{activeGeoAnchor.eraLabel}</span>
                </span>
              )}
              {activeGeoAnchor && onOpenAtlas && (
                <button
                  type="button"
                  className="story-atlas-link"
                  data-testid="reader-open-atlas-btn"
                  onClick={() => onOpenAtlas(activeInquiry?.id)}
                >
                  View on globe
                </button>
              )}
              {response?.plan.synthesis_ark_id && (
                <button
                  type="button"
                  className="source-ref-link"
                  data-testid="citation-badge"
                  onClick={() => onInspectArk(response.plan.synthesis_ark_id!)}
                >
                  Plan {shortenArk(response.plan.synthesis_ark_id)}
                </button>
              )}
            </div>

            <h1 id="understanding-heading" className="story-main-title">
              {activeTitle}
            </h1>

            <p className="story-guide-voice">{guideState.note}</p>
          </div>
        </header>

        {/* Collapsible Custom Question & Corpus Search (Hidden by Default) */}
        {showCustomForm && (
          <div className="story-custom-drawer">
            <CustomInquiryForm
              queryText={runner.queryText}
              onQueryTextChange={runner.setQueryText}
              modalityHint={runner.modalityHint}
              onModalityHintChange={runner.setModalityHint}
              selectedEntityId={runner.selectedEntityId}
              onSelectedEntityIdChange={runner.setSelectedEntityId}
              selectedDatasetId={runner.selectedDatasetId}
              onSelectedDatasetIdChange={runner.setSelectedDatasetId}
              selectedRunId={runner.selectedRunId}
              onSelectedRunIdChange={runner.setSelectedRunId}
              selectedForecastId={runner.selectedForecastId}
              onSelectedForecastIdChange={runner.setSelectedForecastId}
              entities={catalog.entities}
              datasets={catalog.datasets}
              runs={catalog.runs}
              forecasts={catalog.forecasts}
              loading={runner.loading}
              stewardship={stewardship}
              onSubmit={runner.handleCustomSubmit}
              onInspectArk={onInspectArk}
            />
          </div>
        )}

        {/* Slim Borderless Hairline Depth Dial (ZERO chunky gray block!) */}
        <div className="story-depth-bar">
          <div
            className="depth-underline-tabs"
            role="tablist"
            aria-label="Reading depth"
            data-testid="disclosure-depth-switcher"
          >
            {DISCLOSURE_TIERS.map((tier) => {
              const isSelected =
                (response ? response.requested_depth : activeDepth) ===
                tier.depth
              return (
                <button
                  key={tier.depth}
                  type="button"
                  id={`disclosure-tab-${tier.depth}`}
                  role="tab"
                  aria-selected={isSelected}
                  className={`depth-tab-btn ${isSelected ? 'is-active' : ''}`}
                  disabled={runner.switchingDepth}
                  onClick={() => void runner.handleSelectDepth(tier.depth)}
                >
                  <span className="depth-tab-code mono">{tier.code}</span>
                  <span>{tier.label}</span>
                </button>
              )
            })}
          </div>

          {response && (
            <span className="story-epistemic-status">
              {epistemicBadgeLabel(response.plan.epistemic_headline_badge)}
            </span>
          )}
        </div>

        {/* Quiet Single-Line Freshness Verification (Expands Only When Stale) */}
        {response && (
          <StalenessBanner
            freshnessBanner={response.freshness_banner}
            lineageManifest={response.plan.lineage_manifest}
            canSimulateUpstreamRevision={
              runner.citedAssertionIdsInPlan.length > 0
            }
            simulatingRevision={runner.simulatingRevision || runner.loading}
            onSimulateUpstreamRevision={() =>
              void runner.handleSimulateUpstreamRevision()
            }
            onRecompileFresh={runner.handleRecompileFresh}
            onInspectArk={onInspectArk}
          />
        )}

        {runner.errorMsg && (
          <div className="editorial-notice" role="alert">
            <strong>Notice:</strong> {runner.errorMsg}
          </div>
        )}

        {response && (
          <div className="story-body-flow">
            {/* Editorial Visual-First Reading Flow: Lead Takeaway -> Primary Visual Instrument -> Supporting Context */}
            <div
              className="narrative-ledger"
              aria-label="Verified narrative synthesis"
            >
              {response.visible_narrative_segments.map((seg, segIdx) => {
                const { lead, continuation } = splitSpeakingSentences(
                  seg.rendered_text,
                )
                const allRefs: Array<{
                  ark: string
                  kind: 'assertion' | 'span' | 'artifact'
                }> = [
                  ...(seg.assertion_arks ?? []).map((ark) => ({
                    ark,
                    kind: 'assertion' as const,
                  })),
                  ...(seg.evidence_span_arks ?? []).map((ark) => ({
                    ark,
                    kind: 'span' as const,
                  })),
                  ...(seg.artifact_arks ?? []).map((ark) => ({
                    ark,
                    kind: 'artifact' as const,
                  })),
                ]
                const isExpanded = Boolean(expandedCiteSegments[seg.segment_id])
                const visibleRefs = isExpanded ? allRefs : allRefs.slice(0, 3)
                const hiddenCount = allRefs.length - visibleRefs.length

                return (
                  <div key={seg.segment_id}>
                    <article className="narrative-segment">
                      <div className="narrative-meta-quiet">
                        <span>{epistemicBadgeLabel(seg.epistemic_status)}</span>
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
                          <dl
                            className="narrative-metric-strip"
                            aria-label="Measured figures"
                          >
                            {Object.entries(seg.resolved_metrics).map(
                              ([k, v]) => (
                                <div key={k}>
                                  <dt>{k.replace(/_/g, ' ')}</dt>
                                  <dd className="mono">{formatNumber(v, 3)}</dd>
                                </div>
                              ),
                            )}
                          </dl>
                        )}

                      {allRefs.length > 0 && (
                        <div className="narrative-sources-inline">
                          <span className="sources-inline-label">Sources</span>
                          {visibleRefs.map((ref, idx) => {
                            if (ref.kind === 'span') {
                              return (
                                <button
                                  key={`${ref.kind}-${ref.ark}`}
                                  type="button"
                                  className="source-ref-link witness-span"
                                  data-testid="citation-badge"
                                  onClick={() => onInspectArk(ref.ark)}
                                  title={`Inspect primary witness ${ref.ark}`}
                                >
                                  Witness Span ({shortenArk(ref.ark)})
                                </button>
                              )
                            }
                            if (ref.kind === 'artifact') {
                              return (
                                <button
                                  key={`${ref.kind}-${ref.ark}`}
                                  type="button"
                                  className="source-ref-link"
                                  data-testid="artifact-citation-badge"
                                  onClick={() => onInspectArk(ref.ark)}
                                  title={`Inspect data artifact ${ref.ark}`}
                                >
                                  Artifact ({shortenArk(ref.ark)})
                                </button>
                              )
                            }
                            return (
                              <button
                                key={`${ref.kind}-${ref.ark}`}
                                type="button"
                                className="source-ref-link"
                                data-testid="citation-badge"
                                onClick={() => onInspectArk(ref.ark)}
                                title={`Inspect archival assertion ${ref.ark}`}
                              >
                                Record {idx + 1} ({shortenArk(ref.ark)})
                              </button>
                            )
                          })}

                          {hiddenCount > 0 && (
                            <button
                              type="button"
                              className="sources-more-btn"
                              onClick={() =>
                                setExpandedCiteSegments((prev) => ({
                                  ...prev,
                                  [seg.segment_id]: true,
                                }))
                              }
                            >
                              +{hiddenCount} more
                            </button>
                          )}
                        </div>
                      )}
                    </article>

                    {/* Primary 1-2 Visual Instruments surface immediately after lead takeaway */}
                    {segIdx === 0 && (
                      <InquiryVisualStage
                        response={response}
                        activeInquiry={activeInquiry}
                        matchedR3Case={matchedR3Case}
                        allNarrativeArks={allNarrativeArks}
                        selectedGamma={runner.selectedGamma}
                        onSelectGamma={runner.setSelectedGamma}
                        onInspectArk={onInspectArk}
                        onJumpToBlock={handleJumpToBlock}
                        focalRunForBlocks={focalRunForBlocks}
                        didRun={catalog.didRun}
                        peltRun={catalog.peltRun}
                        spatialRun={catalog.spatialRun}
                        mseRun={catalog.mseRun}
                        ebRun={catalog.ebRun}
                        dualDataset={catalog.dualDataset}
                        spatialDataset={catalog.spatialDataset}
                        mseDataset={catalog.mseDataset}
                        dualModalityRows={catalog.dualModalityRows}
                        dualTaxonomyBreaks={catalog.dualTaxonomyBreaks}
                        moranSummary={catalog.moranSummary}
                        stateCoverageRows={catalog.stateCoverageRows}
                        allGazetteerPlaces={catalog.allGazetteerPlaces}
                        mseEpisodes={catalog.mseEpisodes}
                      />
                    )}
                  </div>
                )
              })}

              {response.visible_narrative_segments.length === 0 && (
                <InquiryVisualStage
                  response={response}
                  activeInquiry={activeInquiry}
                  matchedR3Case={matchedR3Case}
                  allNarrativeArks={allNarrativeArks}
                  selectedGamma={runner.selectedGamma}
                  onSelectGamma={runner.setSelectedGamma}
                  onInspectArk={onInspectArk}
                  onJumpToBlock={handleJumpToBlock}
                  focalRunForBlocks={focalRunForBlocks}
                  didRun={catalog.didRun}
                  peltRun={catalog.peltRun}
                  spatialRun={catalog.spatialRun}
                  mseRun={catalog.mseRun}
                  ebRun={catalog.ebRun}
                  dualDataset={catalog.dualDataset}
                  spatialDataset={catalog.spatialDataset}
                  mseDataset={catalog.mseDataset}
                  dualModalityRows={catalog.dualModalityRows}
                  dualTaxonomyBreaks={catalog.dualTaxonomyBreaks}
                  moranSummary={catalog.moranSummary}
                  stateCoverageRows={catalog.stateCoverageRows}
                  allGazetteerPlaces={catalog.allGazetteerPlaces}
                  mseEpisodes={catalog.mseEpisodes}
                />
              )}
            </div>

            {/* L3 Raw Primary Witnesses Ledger (Strictly at raw_evidence depth) */}
            {response.requested_depth === 'raw_evidence' && (
              <section
                className="raw-witnesses-ledger"
                data-testid="raw-evidence-witnesses-panel"
                aria-label="L3 Verbatim Primary Archival Witness Spans"
              >
                <div className="raw-witnesses-head">
                  <div>
                    <h3>
                      Verbatim primary witnesses (
                      {response.raw_evidence_witnesses?.length ?? 0})
                    </h3>
                    <p className="raw-witnesses-sub mono">
                      W3C dual selectors · plan digest{' '}
                      {shortenHash(response.response_sha256, 12)}
                    </p>
                  </div>
                </div>

                {(response.raw_evidence_witnesses?.length ?? 0) === 0 ? (
                  <p className="raw-witnesses-empty">
                    This statistical view binds directly to its content-addressed
                    data frames.
                  </p>
                ) : (
                  <div className="raw-witnesses-list">
                    {(response.raw_evidence_witnesses ?? []).map((w) => (
                      <article
                        key={w.evidence_span_id}
                        className="raw-witness-row"
                      >
                        <div className="raw-witness-top">
                          <strong>{w.source_title}</strong>
                          <button
                            type="button"
                            className="source-ref-link witness-span"
                            data-testid="citation-badge"
                            onClick={() => onInspectArk(w.span_ark_id)}
                          >
                            Open folio ({shortenArk(w.span_ark_id)})
                          </button>
                        </div>

                        <blockquote className="raw-witness-quote">
                          {w.exact_quote}
                        </blockquote>

                        <div className="raw-witness-meta mono">
                          Offsets [{w.char_start ?? 0}..
                          {w.char_end ?? w.exact_quote.length}] · IIIF{' '}
                          {w.iiif_xywh ?? 'folio-frame'} ·{' '}
                          {shortenHash(w.span_sha256, 12)}
                        </div>
                      </article>
                    ))}
                  </div>
                )}
              </section>
            )}
          </div>
        )}
      </div>
    </section>
  )
}
