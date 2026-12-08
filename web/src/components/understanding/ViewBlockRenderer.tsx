import type {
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
import {
  formatNumber,
  relationshipStrokeStyle,
  shortenArk,
  shortenHash,
  spatialPrecisionRankAndLabel,
} from '../../utils/formatting'
import { CausalEventStudyChart } from '../charts/CausalEventStudyChart'
import {
  FuzzyTimelineChart,
  type FuzzyTimelineItem,
} from '../charts/FuzzyTimelineChart'
import {
  ManskiBoundsChart,
  type ManskiBracketRow,
} from '../charts/ManskiBoundsChart'
import {
  PeltBreakOverlayChart,
  type LongitudinalSeriesPoint,
} from '../charts/PeltBreakOverlayChart'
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
}

function renderGrammarBlock(
  block: GrammarVisualBlock,
  slice: ResolvedDataSlice | undefined,
  selectedGamma: number | null,
  onSelectGamma: (gamma: number) => void,
  onInspectArk: (arkId: string) => void,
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
        evidentiaryStatus: String(r.evidentiary_status ?? 'PRIMARY_CONTEMPORANEOUS'),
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
    return (
      <figure className="chart-figure" aria-label={block.title_semantic}>
        <div className="chart-caption-header">
          <div>
            <span className="section-kicker" style={{ marginBottom: '0.1rem' }}>
              9-Tier Spatial Precision Historical Gazetteer Projection
            </span>
            <h3 style={{ margin: 0 }}>{block.title_semantic}</h3>
          </div>
          <span className="epistemic-tag status-prussian">
            Uncertainty-Honest Halos (Zero False Exact Pins)
          </span>
        </div>

        <div className="chart-svg-wrap">
          <svg
            className="chart-svg"
            viewBox="0 0 760 270"
            role="group"
            aria-label={block.title_semantic}
          >
            <title>{block.title_semantic}</title>
            <desc>
              Spatial precision halo map projecting attested places across continental
              longitude/latitude bounds with explicit meter-scale uncertainty radii.
            </desc>
            <rect x="20" y="16" width="720" height="232" fill="hsl(37, 28%, 93%)" stroke="hsl(35, 18%, 76%)" />
            {[160, 300, 440, 580].map((gx) => (
              <line key={gx} x1={gx} y1="16" x2={gx} y2="248" stroke="hsl(35, 16%, 84%)" strokeDasharray="3 3" />
            ))}
            {[74, 132, 190].map((gy) => (
              <line key={gy} x1="20" y1={gy} x2="740" y2={gy} stroke="hsl(35, 16%, 84%)" strokeDasharray="3 3" />
            ))}
            {rows.map((r, idx) => {
              const lat = typeof r.latitude === 'number' ? r.latitude : 39
              const lon = typeof r.longitude === 'number' ? r.longitude : -105
              const px = Math.min(705, Math.max(55, ((lon + 126) / 60) * 680 + 30))
              const py = Math.min(225, Math.max(42, ((50 - lat) / 26) * 200 + 24))
              const uncMeters =
                typeof r.uncertainty_radius_meters === 'number'
                  ? r.uncertainty_radius_meters
                  : 12000
              const haloR = Math.min(46, Math.max(12, Math.log10(Math.max(uncMeters, 100)) * 9))
              const asrtArk = String(r.assertion_ark ?? '')
              return (
                <g
                  key={`${asrtArk}-${idx}`}
                  tabIndex={0}
                  role="button"
                  aria-label={`${String(r.place_name)}: precision ${String(r.spatial_precision)}, uncertainty radius ${uncMeters} meters`}
                  onClick={() => asrtArk && onInspectArk(asrtArk)}
                  style={{ cursor: 'pointer' }}
                >
                  <circle
                    cx={px}
                    cy={py}
                    r={haloR}
                    fill="rgba(27, 65, 95, 0.12)"
                    stroke="hsl(206, 58%, 24%)"
                    strokeWidth="1.4"
                    strokeDasharray="4 2"
                  />
                  <circle cx={px} cy={py} r={4} fill="hsl(8, 62%, 30%)" />
                  <text
                    x={px + 8}
                    y={py + 4}
                    fontSize="11"
                    fontWeight="600"
                    fill="hsl(215, 28%, 15%)"
                  >
                    {String(r.place_name ?? 'Attested Place').slice(0, 34)}
                  </text>
                </g>
              )
            })}
          </svg>
        </div>

        <div style={{ overflowX: 'auto', marginTop: '0.75rem' }}>
          <table>
            <thead>
              <tr>
                <th>Historical Toponym</th>
                <th>9-Tier Spatial Precision</th>
                <th>Uncertainty Radius</th>
                <th>EDTF</th>
                <th>Witness</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r, idx) => {
                const spInfo = spatialPrecisionRankAndLabel(String(r.spatial_precision ?? ''))
                const asrtArk = String(r.assertion_ark ?? '')
                return (
                  <tr key={`${asrtArk}-${idx}`}>
                    <td><strong>{String(r.place_name ?? 'Unlocated')}</strong></td>
                    <td>
                      <span className="epistemic-tag status-prussian">
                        {spInfo.tier} · {spInfo.label}
                      </span>
                    </td>
                    <td className="mono">
                      {typeof r.uncertainty_radius_meters === 'number'
                        ? `±${r.uncertainty_radius_meters.toLocaleString('en-US')} m`
                        : 'Territorial Polygon'}
                    </td>
                    <td className="mono">{String(r.valid_edtf ?? '—')}</td>
                    <td>
                      {asrtArk && (
                        <button
                          type="button"
                          className="citation-badge"
                          data-testid="citation-badge"
                          onClick={() => onInspectArk(asrtArk)}
                        >
                          {shortenArk(asrtArk)}
                        </button>
                      )}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      </figure>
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
    return (
      <CausalEventStudyChart
        title={block.title_semantic}
        eventStudy={esPoints}
        onInspectArk={onInspectArk}
      />
    )
  }

  if (
    block.mark_intent === 'regime_annotated_series' &&
    rows.length > 0 &&
    ('count' in rows[0] || 'outcome' in rows[0])
  ) {
    const xCol = block.encodings.x?.field ?? slice?.columns[0] ?? 'year'
    const yCol = block.encodings.y?.field ?? 'count'
    const series: LongitudinalSeriesPoint[] = rows.map((r, idx) => ({
      period: (r[xCol] ?? idx + 1) as string | number,
      value: Number(r[yCol] ?? r.count ?? r.outcome ?? 0),
      coverage: typeof r.agency_coverage === 'number' ? r.agency_coverage : null,
    }))
    return (
      <PeltBreakOverlayChart
        title={block.title_semantic}
        series={series}
        breaks={[]}
        denominatorNote={denomNote}
        onInspectArk={onInspectArk}
      />
    )
  }

  // Fallback general checksummed tabular + bar representation for summary metric slices
  return (
    <figure className="chart-figure" aria-label={block.title_semantic}>
      <div className="chart-caption-header">
        <div>
          <span className="section-kicker" style={{ marginBottom: '0.1rem' }}>
            Checksummed Resolved Data Slice ({block.mark_intent})
          </span>
          <h3 style={{ margin: 0 }}>{block.title_semantic}</h3>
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
  return (
    <section className="folio-panel" aria-label={block.title_semantic}>
      <div className="folio-header-row">
        <div>
          <span className="section-kicker" style={{ marginBottom: '0.1rem' }}>
            Bounded {block.max_verified_hops}-Hop Provenance Subgraph (Zero Embedding Edges)
          </span>
          <h3 style={{ margin: 0 }}>{block.title_semantic}</h3>
        </div>
        <span className="epistemic-tag status-prussian">
          Max Verified Hops: {block.max_verified_hops}
        </span>
      </div>

      <div style={{ overflowX: 'auto' }}>
        <table>
          <thead>
            <tr>
              <th>From Entity</th>
              <th>Typed Relation &amp; Semantics</th>
              <th>To Entity</th>
              <th>Hop</th>
              <th>Witness Spans / Chains</th>
              <th>EDTF</th>
              <th>Edge ARK</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r, idx) => {
              const sem = String(r.relationship_semantics ?? 'DIRECTLY_DOCUMENTED')
              const style = relationshipStrokeStyle(sem)
              const edgeArk = String(r.edge_ark ?? '')
              return (
                <tr key={`${edgeArk}-${idx}`}>
                  <td><strong>{String(r.from_entity_label ?? '')}</strong></td>
                  <td>
                    <div className="mono" style={{ fontSize: '0.76rem', fontWeight: 600 }}>
                      {String(r.relation_type ?? '')}
                    </div>
                    <div style={{ fontSize: '0.73rem', color: style.stroke }}>
                      {style.categoryLabel}
                    </div>
                  </td>
                  <td><strong>{String(r.to_entity_label ?? '')}</strong></td>
                  <td className="mono">{String(r.hop_depth ?? 1)}</td>
                  <td className="mono">
                    {String(r.supporting_span_count ?? 1)} span(s) /{' '}
                    {String(r.independent_chain_count ?? 1)} chain(s)
                  </td>
                  <td className="mono">{String(r.valid_edtf ?? '—')}</td>
                  <td>
                    {edgeArk && (
                      <button
                        type="button"
                        className="citation-badge"
                        data-testid="citation-badge"
                        onClick={() => onInspectArk(edgeArk)}
                      >
                        {shortenArk(edgeArk)}
                      </button>
                    )}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </section>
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
          <span className="section-kicker" style={{ marginBottom: '0.1rem' }}>
            Evidentiary Dispute Triptych (Anti-Flattening Plural Witness Comparison)
          </span>
          <h3 style={{ margin: 0 }}>{block.focal_question}</h3>
        </div>
        <span className="epistemic-tag status-contested">
          {rows.length} Competing Claims Preserved Without Averaging
        </span>
      </div>

      <div className="two-col-grid">
        {rows.map((r, idx) => {
          const ark = String(r.assertion_ark ?? '')
          const compMode = String(r.comprehension_mode ?? 'EVALUATED_HISTORICAL_ASSERTION')
          return (
            <article
              key={`${ark}-${idx}`}
              className="folio-panel-subtle"
              style={{ marginBottom: 0 }}
            >
              <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', gap: '0.4rem', marginBottom: '0.5rem' }}>
                <span
                  className={
                    compMode === 'SOURCE_INTENDED_MEANING'
                      ? 'epistemic-tag status-contested'
                      : 'epistemic-tag status-corroborated'
                  }
                >
                  {compMode === 'SOURCE_INTENDED_MEANING'
                    ? 'CRMinf I13 · Source-Intended Claim'
                    : 'CRMinf I2 · Evaluated Historical Assertion'}
                </span>
                {ark && (
                  <button
                    type="button"
                    className="citation-badge witness-span"
                    data-testid="citation-badge"
                    onClick={() => onInspectArk(ark)}
                  >
                    Inspect Witness · {shortenArk(ark)}
                  </button>
                )}
              </div>

              <p style={{ fontFamily: 'var(--font-serif)', fontSize: '0.98rem', marginBottom: '0.65rem' }}>
                {String(r.summary_statement ?? '')}
              </p>

              <div
                style={{
                  display: 'grid',
                  gridTemplateColumns: 'repeat(2, minmax(0, 1fr))',
                  gap: '0.4rem',
                  fontFamily: 'var(--font-sans)',
                  fontSize: '0.77rem',
                  color: 'var(--ink-secondary)',
                  borderTop: '1px solid var(--rule-hairline)',
                  paddingTop: '0.55rem',
                }}
              >
                <div>
                  <strong>Independent Chains:</strong>{' '}
                  <span className="mono">{String(r.independent_chain_count ?? 1)}</span>
                </div>
                <div>
                  <strong>Supporting Spans:</strong>{' '}
                  <span className="mono">{String(r.corroborating_span_count ?? 1)}</span>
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
      ) : block.block_type === 'relational_subgraph' || 'max_verified_hops' in block ? (
        renderRelationalSubgraphBlock(block, slice, onInspectArk)
      ) : block.block_type === 'evidentiary_dispute' || 'competing_assertion_ids' in block ? (
        renderEvidentiaryDisputeBlock(block, slice, onInspectArk)
      ) : (
        renderGrammarBlock(block, slice, selectedGamma, onSelectGamma, onInspectArk)
      )}
    </div>
  )
}
