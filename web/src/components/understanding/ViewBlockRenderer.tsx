import { Suspense, lazy } from 'react'
import type {
  AnalyticalRunResponse,
  AttributedBreakItem,
  DynamicEventStudyPoint,
  ForecastQuantileIntervalItem,
} from '../../api/types'
import type {
  EvidentiaryDisputeBlock,
  GrammarVisualBlock,
  RelationalSubgraphBlock,
  ResolvedDataSlice,
  ViewBlock,
} from '../../generated/contracts'
import { formatNumber, shortenArk, shortenHash } from '../../utils/formatting'
import type {
  GazetteerPlacePoint,
  SpatialMoranSummary,
  StateCoverageDatum,
} from '../charts/AlbersSpatialMapChart'

const LazyAlbersSpatialMapChart = lazy(() =>
  import('../charts/AlbersSpatialMapChart').then((m) => ({
    default: m.AlbersSpatialMapChart,
  })),
)
import { CausalEventStudyChart } from '../charts/CausalEventStudyChart'
import {
  FuzzyTimelineChart,
  type FuzzyTimelineItem,
} from '../charts/FuzzyTimelineChart'
import {
  HonestDidBreakdownChart,
  type HonestDidSensitivityPayload,
} from '../charts/HonestDidBreakdownChart'
import {
  ManskiBoundsChart,
  type ManskiBracketRow,
} from '../charts/ManskiBoundsChart'
import {
  PeltBreakOverlayChart,
  type LongitudinalSeriesPoint,
} from '../charts/PeltBreakOverlayChart'
import {
  ProvenanceLineageDagChart,
  type ProvenanceEdgeRow,
} from '../charts/ProvenanceLineageDagChart'
import { QuantileDotplotChart } from '../charts/QuantileDotplotChart'
import { EpistemicAbstentionCard } from './EpistemicAbstentionCard'

interface ViewBlockRendererProps {
  block: ViewBlock
  slice: ResolvedDataSlice | undefined
  synthesisArkId?: string | null
  narrativeArks: string[]
  selectedGamma: number | null
  onSelectGamma: (gamma: number) => void
  onInspectArk: (arkId: string) => void
  onJumpToBlock: (blockId: string) => void
  focalRun?: AnalyticalRunResponse | null
  moranSummary?: SpatialMoranSummary | null
  stateCoverageRows?: StateCoverageDatum[]
}

function renderGrammarBlock(
  block: GrammarVisualBlock,
  slice: ResolvedDataSlice | undefined,
  selectedGamma: number | null,
  onSelectGamma: (gamma: number) => void,
  onInspectArk: (arkId: string) => void,
  focalRun?: AnalyticalRunResponse | null,
  moranSummary?: SpatialMoranSummary | null,
  stateCoverageRows?: StateCoverageDatum[],
) {
  const rows = slice?.rows ?? []
  const denomNote =
    block.encodings.y?.denominator_note ??
    block.encodings.y_lower?.denominator_note ??
    null

  if (
    block.mark_intent === 'manski_bounds_bracket' ||
    block.uncertainty_semantics === 'partial_identification_manski_bounds'
  ) {
    const loField = block.encodings.y_lower?.field ?? 'bound_lower'
    const hiField = block.encodings.y_upper?.field ?? 'bound_upper'
    const xField = block.encodings.x?.field ?? 'horizon_or_period'
    const gammaField = block.sensitivity_parameter_field ?? 'gamma_lower'

    const manskiRows: ManskiBracketRow[] = rows.map((r, idx) => ({
      label: String(r[xField] ?? r.metric ?? `Bracket ${idx + 1}`),
      gamma:
        typeof r[gammaField] === 'number'
          ? (r[gammaField] as number)
          : typeof r.gamma === 'number'
            ? (r.gamma as number)
            : null,
      lower: Number(r[loField] ?? r.lower_bound ?? r.bound_lower ?? 0),
      upper: Number(r[hiField] ?? r.upper_bound ?? r.bound_upper ?? 0),
    }))

    return (
      <ManskiBoundsChart
        title={block.title_semantic}
        rows={manskiRows}
        forbidCentralPointLine={block.forbid_central_point_line !== false}
        denominatorNote={denomNote}
        selectedGamma={selectedGamma}
        onSelectGamma={onSelectGamma}
        sliceSha256={slice?.slice_sha256}
        onInspectArk={onInspectArk}
      />
    )
  }

  if (
    block.mark_intent === 'quantile_dotplot' ||
    block.mark_intent === 'distribution_interval_strip'
  ) {
    const ivs: ForecastQuantileIntervalItem[] = rows.map((r, idx) => ({
      horizon_step: Number(r.horizon_step ?? idx + 1),
      q025: Number(r.q025 ?? 0),
      q10: Number(r.q10 ?? 0),
      q25: Number(r.q25 ?? 0),
      q50: Number(r.q50 ?? 0),
      q75: Number(r.q75 ?? 0),
      q90: Number(r.q90 ?? 0),
      q975: Number(r.q975 ?? 0),
    }))
    return (
      <QuantileDotplotChart
        title={block.title_semantic}
        intervals={ivs}
        denominatorNote={denomNote}
        onInspectArk={onInspectArk}
      />
    )
  }

  if (block.mark_intent === 'temporal_event_spans') {
    const timelineItems: FuzzyTimelineItem[] = rows.map((r) => {
      const minS = Number(r.valid_min_start ?? 688649)
      const maxE = Number(r.valid_max_end ?? minS)
      return {
        assertionArk: String(r.assertion_ark ?? ''),
        subjectLabel: String(r.subject_label ?? 'Historical Entity'),
        predicate: String(r.predicate ?? 'proposition'),
        summaryStatement: String(r.summary_statement ?? r.subject_label ?? ''),
        validEdtf: String(r.valid_edtf ?? ''),
        minStart: minS,
        maxStart: Number(r.valid_max_start ?? minS),
        minEnd: Number(r.valid_min_end ?? maxE),
        maxEnd: maxE,
        evidentiaryStatus: String(
          r.evidentiary_status ?? 'PRIMARY_CONTEMPORANEOUS',
        ),
      }
    })
    return (
      <FuzzyTimelineChart
        title={block.title_semantic}
        items={timelineItems}
        onInspectArk={onInspectArk}
      />
    )
  }

  if (block.mark_intent === 'choropleth_boundary_layer') {
    const gazetteerPlaces: GazetteerPlacePoint[] = rows.map((r) => ({
      placeName: String(r.place_name ?? 'Attested Place'),
      spatialPrecision: String(
        r.spatial_precision ?? 'COUNTY_OR_ADMIN_DISTRICT_POLYGON',
      ),
      uncertaintyRadiusMeters:
        typeof r.uncertainty_radius_meters === 'number'
          ? r.uncertainty_radius_meters
          : null,
      latitude: typeof r.latitude === 'number' ? r.latitude : null,
      longitude: typeof r.longitude === 'number' ? r.longitude : null,
      validEdtf: r.valid_edtf ? String(r.valid_edtf) : undefined,
      assertionArk: r.assertion_ark ? String(r.assertion_ark) : undefined,
      placeArk: r.place_ark ? String(r.place_ark) : undefined,
    }))

    return (
      <Suspense
        fallback={
          <div className="folio-panel-subtle" role="status">
            Loading 50-state + D.C. USGS Albers Equal-Area cartography…
          </div>
        }
      >
        <LazyAlbersSpatialMapChart
          title={block.title_semantic}
          defaultMode={gazetteerPlaces.length > 0 ? 'gazetteer' : 'lisa'}
          gazetteerPlaces={gazetteerPlaces}
          moranSummary={moranSummary}
          stateCoverageRows={stateCoverageRows}
          runArk={focalRun?.ark_id ?? null}
          onInspectArk={onInspectArk}
        />
      </Suspense>
    )
  }

  if (
    block.mark_intent === 'did_event_study_coefficients' &&
    rows.length > 0 &&
    'relative_time' in rows[0]
  ) {
    const esPoints: DynamicEventStudyPoint[] = rows.map((r) => ({
      relative_time: Number(r.relative_time ?? 0),
      att: Number(r.att ?? 0),
      bootstrap_se: Number(r.bootstrap_se ?? 0),
      pointwise_ci_lower: Number(r.pointwise_ci_lower ?? r.att ?? 0),
      pointwise_ci_upper: Number(r.pointwise_ci_upper ?? r.att ?? 0),
      simultaneous_ci_lower: Number(r.simultaneous_ci_lower ?? r.att ?? 0),
      simultaneous_ci_upper: Number(r.simultaneous_ci_upper ?? r.att ?? 0),
    }))
    const honestDidPayload = (focalRun?.sensitivity?.honest_did ??
      null) as HonestDidSensitivityPayload | null

    return (
      <div>
        <CausalEventStudyChart
          title={block.title_semantic}
          eventStudy={esPoints}
          overallAtt={
            typeof focalRun?.estimates?.overall_att === 'number'
              ? focalRun.estimates.overall_att
              : null
          }
          twfeEstimate={
            typeof focalRun?.estimates?.twfe_comparison_estimate === 'number'
              ? focalRun.estimates.twfe_comparison_estimate
              : null
          }
          diagnostics={focalRun?.diagnostics}
          sensitivity={focalRun?.sensitivity}
          runArk={focalRun?.ark_id ?? null}
          onInspectArk={onInspectArk}
        />
        {honestDidPayload &&
          Array.isArray(honestDidPayload.grid) &&
          honestDidPayload.grid.length > 0 && (
            <HonestDidBreakdownChart
              honestDid={honestDidPayload}
              runArk={focalRun?.ark_id ?? null}
              onInspectArk={onInspectArk}
            />
          )}
      </div>
    )
  }

  if (
    block.mark_intent === 'regime_annotated_series' &&
    rows.length > 0 &&
    ('count' in rows[0] ||
      'outcome' in rows[0] ||
      'fbi_initial_release_incidents' in rows[0])
  ) {
    const xCol = block.encodings.x?.field ?? slice?.columns[0] ?? 'year'
    const yCol =
      block.encodings.y?.field ??
      ('fbi_initial_release_incidents' in rows[0]
        ? 'fbi_initial_release_incidents'
        : 'count')
    const series: LongitudinalSeriesPoint[] = rows.map((r, idx) => ({
      period: (r[xCol] ?? idx + 1) as string | number,
      value: Number(
        r[yCol] ??
          r.fbi_initial_release_incidents ??
          r.count ??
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
    const breaks =
      (focalRun?.estimates?.attributed_breaks as
        | AttributedBreakItem[]
        | undefined) ?? []
    return (
      <PeltBreakOverlayChart
        title={block.title_semantic}
        series={series}
        breaks={breaks}
        runArk={focalRun?.ark_id ?? null}
        denominatorNote={denomNote}
        onInspectArk={onInspectArk}
      />
    )
  }

  // Fallback general checksummed tabular representation for summary metric slices
  return (
    <figure className="chart-figure" aria-label={block.title_semantic}>
      <div className="chart-caption-header">
        <div>
          <h3 style={{ margin: 0, fontWeight: 400 }}>{block.title_semantic}</h3>
          <div className="chart-subtitle">
            Checksummed resolved data slice ({block.mark_intent})
          </div>
        </div>
        {slice && (
          <span className="epistemic-tag">
            slice_sha256: {shortenHash(slice.slice_sha256, 8)}
          </span>
        )}
      </div>

      <div style={{ overflowX: 'auto' }}>
        <table>
          <thead>
            <tr>
              {(slice?.columns ?? []).map((col) => (
                <th key={col}>{col}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((r, rIdx) => (
              <tr key={rIdx}>
                {(slice?.columns ?? []).map((col) => {
                  const cell = r[col]
                  if (typeof cell === 'string' && cell.startsWith('ark:/')) {
                    return (
                      <td key={col}>
                        <button
                          type="button"
                          className="citation-badge"
                          data-testid="citation-badge"
                          onClick={() => onInspectArk(cell)}
                        >
                          {shortenArk(cell)}
                        </button>
                      </td>
                    )
                  }
                  return <td key={col}>{formatNumber(cell, 4)}</td>
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </figure>
  )
}

function renderRelationalSubgraphBlock(
  block: RelationalSubgraphBlock,
  slice: ResolvedDataSlice | undefined,
  onInspectArk: (arkId: string) => void,
) {
  const rows = slice?.rows ?? []
  const edges: ProvenanceEdgeRow[] = rows.map((r) => ({
    edge_ark: r.edge_ark ? String(r.edge_ark) : undefined,
    from_entity_label: String(r.from_entity_label ?? 'Origin Entity'),
    to_entity_label: String(r.to_entity_label ?? 'Linked Entity'),
    relation_type: String(r.relation_type ?? 'documented_relation'),
    relationship_semantics: String(
      r.relationship_semantics ?? 'DIRECTLY_DOCUMENTED',
    ),
    hop_depth: typeof r.hop_depth === 'number' ? r.hop_depth : 1,
    supporting_span_count:
      typeof r.supporting_span_count === 'number'
        ? r.supporting_span_count
        : 1,
    independent_chain_count:
      typeof r.independent_chain_count === 'number'
        ? r.independent_chain_count
        : 1,
    valid_edtf: r.valid_edtf ? String(r.valid_edtf) : undefined,
  }))

  return (
    <ProvenanceLineageDagChart
      title={block.title_semantic}
      maxVerifiedHops={block.max_verified_hops}
      edges={edges}
      onInspectArk={onInspectArk}
    />
  )
}

function renderEvidentiaryDisputeBlock(
  block: EvidentiaryDisputeBlock,
  slice: ResolvedDataSlice | undefined,
  onInspectArk: (arkId: string) => void,
) {
  const rows = slice?.rows ?? []
  return (
    <section
      className="folio-panel"
      aria-label={`Evidentiary Dispute Triptych: ${block.focal_question}`}
    >
      <div className="folio-header-row">
        <div>
          <h3 style={{ margin: 0, fontWeight: 400 }}>{block.focal_question}</h3>
          <div className="chart-subtitle">
            Evidentiary dispute triptych preserving plural primary witnesses without averaging
          </div>
        </div>
        <span className="epistemic-tag status-contested">
          {rows.length} Competing Claims Preserved Without Averaging
        </span>
      </div>

      <div className="two-col-grid">
        {rows.map((r, idx) => {
          const ark = String(r.assertion_ark ?? '')
          const compMode = String(
            r.comprehension_mode ?? 'EVALUATED_HISTORICAL_ASSERTION',
          )
          return (
            <article
              key={`${ark}-${idx}`}
              className="folio-panel-subtle"
              style={{ marginBottom: 0 }}
            >
              <div
                style={{
                  display: 'flex',
                  flexWrap: 'wrap',
                  justifyContent: 'space-between',
                  gap: '0.4rem',
                  marginBottom: '0.5rem',
                }}
              >
                <span
                  className={
                    compMode === 'SOURCE_INTENDED_MEANING'
                      ? 'epistemic-tag status-contested'
                      : 'epistemic-tag status-corroborated'
                  }
                >
                  {compMode === 'SOURCE_INTENDED_MEANING'
                    ? 'CRMinf I13 Source-Intended Claim'
                    : 'CRMinf I2 Evaluated Historical Assertion'}
                </span>
                {ark && (
                  <button
                    type="button"
                    className="citation-badge witness-span"
                    data-testid="citation-badge"
                    onClick={() => onInspectArk(ark)}
                  >
                    Inspect Witness ({shortenArk(ark)})
                  </button>
                )}
              </div>

              <p
                style={{
                  fontFamily: 'var(--font-serif)',
                  fontSize: '0.98rem',
                  marginBottom: '0.65rem',
                }}
              >
                {String(r.summary_statement ?? '')}
              </p>

              <div
                style={{
                  display: 'grid',
                  gridTemplateColumns: 'repeat(2, minmax(0, 1fr))',
                  gap: '0.4rem',
                  fontFamily: 'var(--font-sans)',
                  fontSize: '0.77rem',
                  color: 'var(--grey)',
                  borderTop: '1px solid var(--rule)',
                  paddingTop: '0.55rem',
                }}
              >
                <div>
                  <strong>Independent Chains:</strong>{' '}
                  <span className="mono">
                    {String(r.independent_chain_count ?? 1)}
                  </span>
                </div>
                <div>
                  <strong>Supporting Spans:</strong>{' '}
                  <span className="mono">
                    {String(r.corroborating_span_count ?? 1)}
                  </span>
                </div>
                <div>
                  <strong>Recording Lag (T2−T1):</strong>{' '}
                  <span className="mono">
                    {r.temporal_recording_lag_days !== null &&
                    r.temporal_recording_lag_days !== undefined
                      ? `${String(r.temporal_recording_lag_days)} day(s)`
                      : 'Contemporaneous'}
                  </span>
                </div>
                <div>
                  <strong>Custody Institution:</strong>{' '}
                  {String(r.institutional_custody_bias ?? 'Public Archive')}
                </div>
              </div>
            </article>
          )
        })}
      </div>
    </section>
  )
}

export function ViewBlockRenderer({
  block,
  slice,
  synthesisArkId,
  narrativeArks,
  selectedGamma,
  onSelectGamma,
  onInspectArk,
  onJumpToBlock,
  focalRun,
  moranSummary,
  stateCoverageRows,
}: ViewBlockRendererProps) {
  return (
    <div id={`block-${block.block_id}`}>
      {block.block_type === 'abstention_diagnostic' || 'failed_gate' in block ? (
        <EpistemicAbstentionCard
          block={block}
          synthesisArkId={synthesisArkId}
          citationArks={narrativeArks}
          onInspectArk={onInspectArk}
          onJumpToFallbackBounds={onJumpToBlock}
        />
      ) : block.block_type === 'relational_subgraph' ||
        'max_verified_hops' in block ? (
        renderRelationalSubgraphBlock(block, slice, onInspectArk)
      ) : block.block_type === 'evidentiary_dispute' ||
        'competing_assertion_ids' in block ? (
        renderEvidentiaryDisputeBlock(block, slice, onInspectArk)
      ) : (
        renderGrammarBlock(
          block,
          slice,
          selectedGamma,
          onSelectGamma,
          onInspectArk,
          focalRun,
          moranSummary,
          stateCoverageRows,
        )
      )}
    </div>
  )
}
