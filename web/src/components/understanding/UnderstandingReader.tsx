import { useEffect, useMemo, useRef, useState } from 'react'
import type { StewardshipHeaders } from '../../api/types'
import { CASE_INQUIRIES, type InquiryFacet } from '../../data/caseInquiries'
import { getInquiryGeoAnchor } from '../../data/inquiryGeoIndex'
import type { DisclosureDepth } from '../../generated/contracts'
import {
  DISCLOSURE_TIERS,
  epistemicBadgeClass,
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
import { GuideCompanionDock } from '../guide/GuideCompanionDock'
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

  const heroSpeakingLead = useMemo(() => {
    if (guideState.mode === 'sphere') {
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
  }, [guideState.mode])

  return (
    <section aria-labelledby="understanding-heading">
      {/* Serene Editorial Hero Stage: Two-Tone Speaking Lead + Living Archival Guide Companion (Zero DOM Remounts) */}
      <div className="v19-stage-hero">
        <div className="v19-stage-lead-col">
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

          {activeGeoAnchor && onOpenAtlas && (
            <div className="stage-geo-ribbon">
              <span className="stage-geo-location mono">
                {activeGeoAnchor.regionLabel} · {activeGeoAnchor.eraLabel}
              </span>
              <button
                type="button"
                className="stage-atlas-jump-btn"
                data-testid="reader-open-atlas-btn"
                onClick={() => onOpenAtlas(activeInquiry?.id)}
              >
                <kbd className="keycap keycap-sm">G</kbd>
                <span>Locate on Globe / Flat Atlas</span>
              </button>
            </div>
          )}
        </div>

        <GuideCompanionDock
          mode={guideState.mode}
          theme={theme}
          feeling={guideState.feeling}
          note={guideState.note}
          size={172}
          testId="sentinel-canvas"
        />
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
        onSelectInquiry={(inq) => runner.handleSelectInquiry(inq)}
      />

      {/* Collapsible Custom Inquiry & Full-Text Corpus Lookup Drawer (Hidden by Default) */}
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
              disabled={runner.switchingDepth}
              onClick={() => void runner.handleSelectDepth(tier.depth)}
            >
              <span className="disclosure-tier-code">{tier.code}</span>
              <span className="disclosure-tier-label">{tier.label}</span>
              <span className="disclosure-tier-sub">{tier.subtitle}</span>
            </button>
          )
        })}
      </div>

      {runner.errorMsg && (
        <div className="structured-alert" role="alert">
          <strong>Kernel Plan Verification / API Notice:</strong>{' '}
          {runner.errorMsg}
        </div>
      )}

      {response && (
        <div>
          {/* Quiet Single-Line Lineage Verification Strip (Expands Only When Stale) */}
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

          {/* Monograph Synthesis & Progressive Visual Stage */}
          <div className="folio-panel reading-dossier-panel">
            <div className="folio-header-row">
              <div>
                <div className="dossier-status-row">
                  <span
                    className={epistemicBadgeClass(
                      response.plan.epistemic_headline_badge,
                    )}
                  >
                    {epistemicBadgeLabel(response.plan.epistemic_headline_badge)}
                  </span>
                  <span className="epistemic-tag">
                    {response.plan.primary_modality.replace(/_/g, ' ')}
                  </span>
                </div>
                <h2 className="dossier-title">
                  {activeInquiry?.question ??
                    response.plan.query_text ??
                    'Verified Understanding Synthesis'}
                </h2>
              </div>

              <div className="dossier-custody-col">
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
                const hasCitations =
                  (seg.assertion_arks?.length ?? 0) > 0 ||
                  (seg.evidence_span_arks?.length ?? 0) > 0 ||
                  (seg.artifact_arks?.length ?? 0) > 0
                return (
                  <article key={seg.segment_id} className="narrative-segment">
                    <div className="narrative-segment-meta">
                      <span className={epistemicBadgeClass(seg.epistemic_status)}>
                        {epistemicBadgeLabel(seg.epistemic_status)}
                      </span>
                      <span className="mono narrative-depth-label">
                        {seg.min_disclosure_depth.replace(/_/g, ' ')}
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
                              {k.replace(/_/g, ' ')}:{' '}
                              <strong>{formatNumber(v, 3)}</strong>
                            </span>
                          ))}
                        </div>
                      )}

                    {hasCitations && (
                      <div className="narrative-citations-row">
                        <span className="narrative-citations-lbl">
                          Primary Witnesses:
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
                        {(seg.artifact_arks ?? []).map((ark) => (
                          <button
                            key={ark}
                            type="button"
                            className="citation-badge"
                            data-testid="artifact-citation-badge"
                            onClick={() => onInspectArk(ark)}
                            title={`Inspect quantitative artifact ${ark}`}
                          >
                            Artifact ({shortenArk(ark)})
                          </button>
                        ))}
                      </div>
                    )}
                  </article>
                )
              })}
            </div>

            {/* Strictly 1-2 Progressive Visual Instruments Matched to Active Inquiry */}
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
                      L3 replication and paleographic audit layer with W3C
                      selectors and SHA-256 hashes (plan digest{' '}
                      {shortenHash(response.response_sha256, 12)})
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
