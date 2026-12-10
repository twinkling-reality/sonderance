import { useEffect, useMemo, useState } from 'react'
import type { StewardshipHeaders } from '../../api/types'
import { CASE_INQUIRIES, type InquiryFacet } from '../../data/caseInquiries'
import type { DisclosureDepth } from '../../generated/contracts'
import {
  DISCLOSURE_TIERS,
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
import { CustomInquiryForm } from './CustomInquiryForm'
import { InquirySelectorPanel } from './InquirySelectorPanel'
import { InquiryVisualStage } from './InquiryVisualStage'
import { StalenessBanner } from './StalenessBanner'
import { useInquiryRunner } from './useInquiryRunner'
import { useUnderstandingCatalog } from './useUnderstandingCatalog'

const DEPTH_TONES: Record<DisclosureDepth, 'blue' | 'red' | 'yellow' | 'green'> = {
  summary: 'blue',
  contextual: 'green',
  scholarly: 'yellow',
  raw_evidence: 'red',
}

interface UnderstandingReaderProps {
  stewardship: StewardshipHeaders
  editionReadyVersion: number
  theme: SonderanceTheme
  onInspectArk: (arkId: string) => void
  initialInquiryId?: string
  initialDepth?: DisclosureDepth
  externalQuery?: string | null
  onExternalQueryConsumed?: () => void
  onActiveInquiryLabelChange?: (label: string) => void
  onInquiryStateChange?: (
    inquiryId: string,
    depth: DisclosureDepth,
    mode?: 'push' | 'replace',
  ) => void
}

export function UnderstandingReader({
  stewardship,
  editionReadyVersion,
  theme,
  onInspectArk,
  initialInquiryId,
  initialDepth,
  externalQuery,
  onExternalQueryConsumed,
  onActiveInquiryLabelChange,
  onInquiryStateChange,
}: UnderstandingReaderProps) {
  const [activeFacet, setActiveFacet] = useState<InquiryFacet>('All')
  const [showAllInquiries, setShowAllInquiries] = useState<boolean>(false)
  const [showCustomForm, setShowCustomForm] = useState<boolean>(false)
  const [hoveredSentinelMode, setHoveredSentinelMode] =
    useState<SentinelMode | null>(null)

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

  const { activeInquiry, response, activeDepth } = runner
  const {
    dualDataset,
    spatialDataset,
    mseDataset,
    ensureDatasetRowsLoaded,
    getMatchedR3Case,
  } = catalog

  // Notify parent breadcrumb when active inquiry changes
  useEffect(() => {
    if (!onActiveInquiryLabelChange) return
    const label = activeInquiry
      ? activeInquiry.shortMeta.replaceAll(' — ', ' · ')
      : 'Custom Inquiry'
    onActiveInquiryLabelChange(label)
  }, [activeInquiry, onActiveInquiryLabelChange])

  // Handle inquiries submitted from Siterra's "/" AskOverlay or SetupStage custom question
  useEffect(() => {
    if (!externalQuery || !externalQuery.trim()) return
    const q = externalQuery.trim()
    const matched = CASE_INQUIRIES.find(
      (c) =>
        c.question.toLowerCase() === q.toLowerCase() ||
        c.queryText.toLowerCase() === q.toLowerCase(),
    )
    if (matched) {
      runner.handleSelectInquiry(matched)
    } else {
      runner.runDirectQuery(q)
    }
    onExternalQueryConsumed?.()
  }, [externalQuery, onExternalQueryConsumed, runner])

  // Eagerly load CAS Parquet rows whenever the active inquiry needs live tabular frames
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

  const displaySentinelMode: SentinelMode =
    hoveredSentinelMode ??
    activeInquiry?.sentinelMode ??
    (runner.modalityHint === 'statistical_causal' ||
    runner.modalityHint === 'forecast_or_abstention'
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

  return (
    <section
      className="siterra-reader"
      aria-labelledby="understanding-heading"
    >
      {/* Calm Two-Column Siterra Editorial Lead + Persistent WebGL1 SentinelCanvas */}
      <div className="siterra-reader-hero">
        <div className="siterra-reader-lead-col">
          {response && (
            <div className="siterra-reader-status-line">
              <span className="siterra-status-dot is-fresh" aria-hidden="true" />
              <span>
                {epistemicBadgeLabel(response.plan.epistemic_headline_badge)}
              </span>
              {activeInquiry?.shortMeta && (
                <>
                  <span className="siterra-crumb-sep" aria-hidden="true">
                    /
                  </span>
                  <span className="mono">{activeInquiry.shortMeta}</span>
                </>
              )}
            </div>
          )}

          <h1
            id="understanding-heading"
            className="siterra-reader-title"
          >
            {activeInquiry?.question ??
              response?.plan.query_text ??
              'Every historical proposition is chained to primary witnesses and verifiable archival custody.'}
          </h1>

          {/* Quiet Borderless Depth Strip + Switch Inquiry Trigger */}
          <div className="siterra-reader-controls">
            <div
              className="siterra-depth-strip"
              role="tablist"
              aria-label="Monotonic progressive disclosure depth"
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
                    className="siterra-lens-link siterra-depth-tab"
                    data-tone={DEPTH_TONES[tier.depth]}
                    data-active={isSelected ? '' : undefined}
                    disabled={runner.switchingDepth}
                    onClick={() => void runner.handleSelectDepth(tier.depth)}
                  >
                    <span className="siterra-lens-dot" aria-hidden="true" />
                    <span className="mono">{tier.code}</span>
                    <span>{tier.label}</span>
                  </button>
                )
              })}
            </div>

            <div className="siterra-reader-actions">
              <button
                type="button"
                className="siterra-quiet-toggle"
                aria-expanded={showCustomForm}
                onClick={() => setShowCustomForm((v) => !v)}
              >
                {showCustomForm ? 'Close custom scope' : 'Custom inquiry & scope'}
              </button>
            </div>
          </div>
        </div>

        <div className="v19-sentinel-wrap">
          <SentinelCanvas
            mode={displaySentinelMode}
            theme={theme}
            width={168}
            height={168}
          />
          <span className="v19-sentinel-caption">
            {displaySentinelMode === 'human'
              ? 'Archival witness'
              : 'Partial bounds'}
          </span>
        </div>
      </div>

      {/* Collapsible Custom Inquiry & Full-Text Corpus Lookup Drawer */}
      {showCustomForm && (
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
      )}

      {runner.errorMsg && (
        <div className="structured-alert" role="alert">
          <strong>Kernel Plan Verification Notice:</strong> {runner.errorMsg}
        </div>
      )}

      {response && (
        <div className="siterra-synthesis-stage">
          {/* Quiet Single-Line Verification Strip (Expands only when stale) */}
          <StalenessBanner
            freshnessBanner={response.freshness_banner}
            lineageManifest={response.plan.lineage_manifest}
            canSimulateUpstreamRevision={
              runner.citedAssertionIdsInPlan.length > 0
            }
            simulatingRevision={runner.simulatingRevision}
            onSimulateUpstreamRevision={() =>
              void runner.handleSimulateUpstreamRevision()
            }
            onRecompileFresh={runner.handleRecompileFresh}
            onInspectArk={onInspectArk}
          />

          {/* Siterra Readout Grid: Borderless Left Kicker + Calm Two-Tone Prose */}
          <div
            className="siterra-readout-ledger narrative-ledger"
            aria-label="Verified narrative synthesis segments"
          >
            {response.visible_narrative_segments.map((seg, idx) => {
              const { lead, continuation } = splitSpeakingSentences(
                seg.rendered_text,
              )
              const hasCitations =
                (seg.assertion_arks?.length ?? 0) > 0 ||
                (seg.evidence_span_arks?.length ?? 0) > 0 ||
                (seg.artifact_arks?.length ?? 0) > 0
              const statusLabel = epistemicBadgeLabel(seg.epistemic_status)
              const isLead = idx === 0

              return (
                <article
                  key={seg.segment_id}
                  className={`narrative-segment siterra-readout-row ${isLead ? 'is-lead' : ''}`}
                >
                  <div className="siterra-readout-kicker">
                    <span
                      className="siterra-readout-dot"
                      data-status={seg.epistemic_status}
                      aria-hidden="true"
                    />
                    <span className="siterra-readout-label">{statusLabel}</span>
                    <span className="siterra-readout-depth mono">
                      {seg.min_disclosure_depth}
                    </span>
                  </div>

                  <div className="siterra-readout-content">
                    <p
                      className={
                        isLead
                          ? 'siterra-readout-answer'
                          : 'siterra-readout-prose'
                      }
                    >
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
                          className="siterra-metric-inline-row"
                          aria-label="Server-interpolated Kernel metrics"
                        >
                          {Object.entries(seg.resolved_metrics).map(([k, v]) => (
                            <div key={k} className="siterra-metric-pair">
                              <dt>{k.replaceAll('_', ' ')}</dt>
                              <dd className="mono">{formatNumber(v, 3)}</dd>
                            </div>
                          ))}
                        </dl>
                      )}

                    {hasCitations && (
                      <div className="siterra-inline-citations">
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
                        {(seg.artifact_arks ?? []).map((ark) => (
                          <button
                            key={ark}
                            type="button"
                            className="citation-badge"
                            data-testid="artifact-citation-badge"
                            onClick={() => onInspectArk(ark)}
                            title={`Inspect quantitative artifact ${ark}`}
                          >
                            Artifact · {shortenArk(ark)}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                </article>
              )
            })}
          </div>

          {/* Strictly 1-2 Progressive Visual Instruments in Clean Frosted Editorial Stage */}
          <div className="siterra-visual-instrument-stage">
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
          </div>

          {/* L3 Raw Evidence Witnesses (Strictly at raw_evidence depth) */}
          {response.requested_depth === 'raw_evidence' && (
            <section
              className="siterra-raw-witnesses"
              data-testid="raw-evidence-witnesses-panel"
              aria-label="L3 Verbatim Primary Archival Witness Spans"
            >
              <div className="siterra-raw-witnesses-head">
                <h2>
                  Verbatim primary-source witnesses (
                  {response.raw_evidence_witnesses?.length ?? 0})
                </h2>
                <span className="mono">
                  W3C Dual Selectors · SHA-256 Verified
                </span>
              </div>

              {(response.raw_evidence_witnesses?.length ?? 0) === 0 ? (
                <p className="tone-grey">
                  Quantitative plan binds directly to content-addressed Parquet
                  frames.
                </p>
              ) : (
                <div className="siterra-witness-list">
                  {(response.raw_evidence_witnesses ?? []).map((w) => (
                    <article
                      key={w.evidence_span_id}
                      className="siterra-excerpt-paper"
                    >
                      <div className="siterra-excerpt-top">
                        <strong>{w.source_title}</strong>
                        <button
                          type="button"
                          className="citation-badge witness-span"
                          data-testid="citation-badge"
                          onClick={() => onInspectArk(w.span_ark_id)}
                        >
                          Open custody folio · {shortenArk(w.span_ark_id)}
                        </button>
                      </div>
                      <blockquote className="siterra-excerpt-quote">
                        {w.exact_quote}
                      </blockquote>
                      <div className="siterra-excerpt-meta mono">
                        <span>{shortenArk(w.source_ark_id)}</span>
                        <span>span: {shortenHash(w.span_sha256, 12)}</span>
                        <span>
                          source: {shortenHash(w.source_content_sha256, 12)}
                        </span>
                      </div>
                    </article>
                  ))}
                </div>
              )}
            </section>
          )}

          {/* Quiet Cryptographic Footnote (Zero clutter above the fold) */}
          <footer className="siterra-plan-footnote mono">
            <span>
              {response.plan.primary_modality} / {response.plan.planner_mode}
            </span>
            <span>digest {shortenHash(response.response_sha256, 12)}</span>
          </footer>
        </div>
      )}

      {/* Quiet Below-the-Fold Inquiry Index (Siterra bare gliding rows, zero boxes) */}
      <div className="siterra-inquiry-index-band">
        <div className="siterra-index-heading">
          <span className="tone-ink">Continue investigating</span>
          <span className="tone-grey">
            Select another historical archive, legal firewall, or econometric panel
          </span>
        </div>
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
          onSelectInquiry={(inq) => {
            runner.handleSelectInquiry(inq)
            window.scrollTo({ top: 0, behavior: 'smooth' })
          }}
        />
      </div>
    </section>
  )
}
