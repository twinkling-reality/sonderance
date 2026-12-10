import { Suspense, lazy } from 'react'
import type {
  AnalyticalRunResponse,
  AttributedBreakItem,
  CensusTaxonomyBreakRecord,
  DatasetSummary,
  DynamicEventStudyPoint,
  EBUnitEstimate,
  R3CaseItem,
} from '../../api/types'
import type { CaseInquiryItem } from '../../data/caseInquiries'
import type { ResolvedUnderstandingResponse } from '../../generated/contracts'
import type { MseEpisodeBracket } from '../../utils/mseBrackets'
import type {
  GazetteerPlacePoint,
  SpatialMoranSummary,
  StateCoverageDatum,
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
import {
  PeltBreakOverlayChart,
  type LongitudinalSeriesPoint,
} from '../charts/PeltBreakOverlayChart'
import { QuadripartiteR3FirewallCard } from './QuadripartiteR3FirewallCard'
import { ViewBlockRenderer } from './ViewBlockRenderer'

const LazyAlbersSpatialMapChart = lazy(() =>
  import('../charts/AlbersSpatialMapChart').then((m) => ({
    default: m.AlbersSpatialMapChart,
  })),
)

const LazyCaseStratificationObservatory = lazy(() =>
  import('../explorer/CaseStratificationObservatory').then((m) => ({
    default: m.CaseStratificationObservatory,
  })),
)

interface InquiryVisualStageProps {
  response: ResolvedUnderstandingResponse
  activeInquiry: CaseInquiryItem | null
  matchedR3Case: R3CaseItem | null
  allNarrativeArks: string[]
  selectedGamma: number | null
  onSelectGamma: (gamma: number | null) => void
  onInspectArk: (arkId: string) => void
  onJumpToBlock: (blockId: string) => void
  focalRunForBlocks: AnalyticalRunResponse | null
  didRun: AnalyticalRunResponse | null
  peltRun: AnalyticalRunResponse | null
  spatialRun: AnalyticalRunResponse | null
  mseRun: AnalyticalRunResponse | null
  ebRun: AnalyticalRunResponse | null
  dualDataset: DatasetSummary | null
  spatialDataset: DatasetSummary | null
  mseDataset: DatasetSummary | null
  dualModalityRows: DualModalityYearRow[]
  dualTaxonomyBreaks: CensusTaxonomyBreakRecord[]
  moranSummary: SpatialMoranSummary | null
  stateCoverageRows: StateCoverageDatum[]
  allGazetteerPlaces: GazetteerPlacePoint[]
  mseEpisodes: MseEpisodeBracket[]
}

export function InquiryVisualStage({
  response,
  activeInquiry,
  matchedR3Case,
  allNarrativeArks,
  selectedGamma,
  onSelectGamma,
  onInspectArk,
  onJumpToBlock,
  focalRunForBlocks,
  didRun,
  peltRun,
  spatialRun,
  mseRun,
  ebRun,
  dualDataset,
  spatialDataset,
  mseDataset,
  dualModalityRows,
  dualTaxonomyBreaks,
  moranSummary,
  stateCoverageRows,
  allGazetteerPlaces,
  mseEpisodes,
}: InquiryVisualStageProps) {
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
            onSelectGamma={onSelectGamma}
            onInspectArk={onInspectArk}
            onJumpToBlock={onJumpToBlock}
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
      (didRun.estimates?.event_study as DynamicEventStudyPoint[] | undefined) ??
      []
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
      <Suspense
        fallback={
          <div className="folio-panel-subtle" role="status">
            Loading 50-state + D.C. USGS Albers Equal-Area cartography…
          </div>
        }
      >
        <LazyAlbersSpatialMapChart
          title="50-State + D.C. Cliff-Ord Moran’s I, BH-FDR Anselin LISA & 2021 NIBRS Coverage"
          defaultMode="lisa"
          gazetteerPlaces={allGazetteerPlaces}
          moranSummary={moranSummary}
          stateCoverageRows={stateCoverageRows}
          runArk={spatialRun?.ark_id}
          datasetArk={spatialDataset?.ark_id}
          onInspectArk={onInspectArk}
        />
      </Suspense>
    )
  }

  if (kind === 'mse_capture_recapture') {
    const timelineBlock = response.visible_view_blocks.find(
      (b) => 'mark_intent' in b && b.mark_intent === 'temporal_event_spans',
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
            onSelectGamma={onSelectGamma}
            onInspectArk={onInspectArk}
            onJumpToBlock={onJumpToBlock}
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

  if (kind === 'corpus_stratification') {
    return (
      <Suspense
        fallback={
          <div className="folio-panel-subtle" role="status">
            Loading corpus stratification &amp; anti-headline-bias observatory…
          </div>
        }
      >
        <LazyCaseStratificationObservatory
          onInspectArk={onInspectArk}
          defaultExpanded={false}
        />
      </Suspense>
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
          onSelectGamma={onSelectGamma}
          onInspectArk={onInspectArk}
          onJumpToBlock={onJumpToBlock}
          focalRun={focalRunForBlocks}
          moranSummary={moranSummary}
          stateCoverageRows={stateCoverageRows}
        />
      ))}
    </>
  )
}
