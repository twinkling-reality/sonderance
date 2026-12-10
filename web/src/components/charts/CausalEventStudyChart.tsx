import { useState } from 'react'
import type { DynamicEventStudyPoint } from '../../api/types'
import { formatNumber, shortenArk } from '../../utils/formatting'
import { ChartReadingCue } from './ChartReadingCue'

interface CausalEventStudyChartProps {
  title: string
  eventStudy: DynamicEventStudyPoint[]
  overallAtt?: number | null
  twfeEstimate?: number | null
  diagnostics?: Record<string, unknown>
  sensitivity?: Record<string, unknown>
  runArk?: string | null
  onInspectArk?: (arkId: string) => void
}

export function CausalEventStudyChart({
  title,
  eventStudy,
  overallAtt,
  twfeEstimate,
  diagnostics,
  sensitivity,
  runArk,
  onInspectArk,
}: CausalEventStudyChartProps) {
  const [focusedIdx, setFocusedIdx] = useState<number | null>(null)
  const width = 760
  const height = 310
  const padLeft = 68
  const padRight = 36
  const padTop = 28
  const padBottom = 56
  const plotW = width - padLeft - padRight
  const plotH = height - padTop - padBottom

  const sorted = [...eventStudy].sort((a, b) => a.relative_time - b.relative_time)

  let minY = -0.5
  let maxY = 1.0
  for (const pt of sorted) {
    minY = Math.min(minY, pt.simultaneous_ci_lower)
    maxY = Math.max(maxY, pt.simultaneous_ci_upper)
  }
  const ySpan = Math.max(maxY - minY, 0.5)
  minY -= ySpan * 0.1
  maxY += ySpan * 0.12

  const xForIdx = (idx: number): number => {
    if (sorted.length <= 1) return padLeft + plotW / 2
    return padLeft + (idx / (sorted.length - 1)) * plotW
  }

  const yToPx = (val: number): number =>
    padTop + plotH * (1 - (val - minY) / Math.max(maxY - minY, 1e-9))

  const zeroY = yToPx(0)
  const yTicks = [minY, 0, maxY]

  const ovb = (sensitivity?.cinelli_hazlett_ovb ?? null) as Record<string, unknown> | null
  const honestDid = (sensitivity?.honest_did ?? null) as Record<string, unknown> | null
  const negWeightShare = diagnostics?.twfe_negative_weight_share
  const pretrendP = diagnostics?.pretrend_wald_pvalue
  const postStartIdx = sorted.findIndex((p) => p.relative_time >= 0)
  const postZoneX = postStartIdx >= 0 ? xForIdx(postStartIdx) - 14 : null
  const activePt =
    focusedIdx !== null ? (sorted[focusedIdx] ?? null) : (sorted[postStartIdx] ?? sorted[0] ?? null)

  return (
    <figure className="chart-figure" aria-label={title}>
      <div className="chart-caption-header">
        <div>
          <h3 style={{ margin: 0, fontWeight: 400 }}>{title}</h3>
          <div className="chart-subtitle">
            Callaway &amp; Sant’Anna (2021) staggered DiD dynamic event-study with simultaneous sup-t
            uniform bands
          </div>
        </div>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.35rem', alignItems: 'center' }}>
          <span className="epistemic-tag status-prussian">
            Simultaneous sup-t Uniform Bands
          </span>
          {runArk && onInspectArk && (
            <button
              type="button"
              className="citation-badge"
              data-testid="citation-badge"
              onClick={() => onInspectArk(runArk)}
            >
              {shortenArk(runArk)}
            </button>
          )}
        </div>
      </div>

      <ChartReadingCue
        tone="prussian"
        lead="Hollow pre-policy markers should sit near zero; solid blue post-policy markers show change after enactment."
        detail="Hover or focus any year relative to adoption (e) to inspect both narrow pointwise and wider simultaneous sup-t uncertainty bands."
      />

      <div className="chart-svg-wrap">
        <svg
          className="chart-svg"
          viewBox={`0 0 ${width} ${height}`}
          role="group"
          aria-label={title}
          data-testid="causal-event-study-chart"
        >
          <title>{title}</title>
          <desc>
            Dynamic event-study treatment effect estimates across relative event time e with
            simultaneous sup-t outer bands and pointwise 95% inner intervals.
          </desc>

          {/* Subtle shaded post-enactment policy zone */}
          {postZoneX !== null && (
            <rect
              x={postZoneX}
              y={padTop}
              width={Math.max(0, width - padRight - postZoneX)}
              height={plotH}
              fill="var(--wash-prussian)"
              fillOpacity="0.34"
            />
          )}

          {yTicks.map((tv, idx) => {
            const py = yToPx(tv)
            return (
              <g key={idx}>
                <line
                  x1={padLeft}
                  y1={py}
                  x2={width - padRight}
                  y2={py}
                  stroke={tv === 0 ? 'var(--rule-strong)' : 'var(--rule)'}
                  strokeWidth={tv === 0 ? '1.4' : '1'}
                  strokeDasharray={tv === 0 ? '5 3' : undefined}
                />
                <text
                  x={padLeft - 8}
                  y={py + 4}
                  textAnchor="end"
                  fontSize="10.5"
                  fill="var(--grey)"
                >
                  {formatNumber(tv, 2)}
                </text>
              </g>
            )
          })}

          {sorted.map((pt, idx) => {
            const cx = xForIdx(idx)
            const isPost = pt.relative_time >= 0
            const isActive = activePt?.relative_time === pt.relative_time
            const color = isPost ? 'var(--signal-prussian)' : 'var(--grey)'
            const simTop = yToPx(pt.simultaneous_ci_upper)
            const simBot = yToPx(pt.simultaneous_ci_lower)
            const pwTop = yToPx(pt.pointwise_ci_upper)
            const pwBot = yToPx(pt.pointwise_ci_lower)
            const attY = yToPx(pt.att)
            const laneW = plotW / Math.max(sorted.length, 1)

            return (
              <g
                key={pt.relative_time}
                tabIndex={0}
                role="group"
                aria-label={`Event time e=${pt.relative_time}: ATT=${pt.att.toFixed(3)}, simultaneous sup-t band [${pt.simultaneous_ci_lower.toFixed(3)}, ${pt.simultaneous_ci_upper.toFixed(3)}]`}
                onMouseEnter={() => setFocusedIdx(idx)}
                onFocus={() => setFocusedIdx(idx)}
                style={{ cursor: 'pointer' }}
              >
                <rect
                  x={cx - laneW / 2}
                  y={padTop}
                  width={Math.max(16, laneW)}
                  height={plotH}
                  fill={isActive ? 'var(--table-row-hover)' : 'transparent'}
                />
                {pt.relative_time === 0 && (
                  <>
                    <line
                      x1={cx - 14}
                      y1={padTop}
                      x2={cx - 14}
                      y2={height - padBottom}
                      stroke="var(--signal-oxblood)"
                      strokeWidth="1.2"
                      strokeDasharray="3 3"
                    />
                    <text
                      x={cx - 10}
                      y={padTop + 12}
                      fontSize="9.5"
                      fill="var(--signal-oxblood)"
                    >
                      Statute Enacted →
                    </text>
                  </>
                )}
                {/* Simultaneous sup-t outer whisker */}
                <line
                  x1={cx}
                  y1={simTop}
                  x2={cx}
                  y2={simBot}
                  stroke={color}
                  strokeWidth={isActive ? '1.8' : '1.4'}
                  opacity={isActive ? '0.9' : '0.65'}
                />
                <line x1={cx - 5} y1={simTop} x2={cx + 5} y2={simTop} stroke={color} strokeWidth="1.4" />
                <line x1={cx - 5} y1={simBot} x2={cx + 5} y2={simBot} stroke={color} strokeWidth="1.4" />

                {/* Pointwise 95% inner bar */}
                <line
                  x1={cx}
                  y1={pwTop}
                  x2={cx}
                  y2={pwBot}
                  stroke={color}
                  strokeWidth={isActive ? '4.2' : '3.2'}
                />

                {/* Point estimate */}
                <circle
                  cx={cx}
                  cy={attY}
                  r={isActive ? 5.4 : 4.4}
                  fill={isPost ? color : 'var(--bg-elevated)'}
                  stroke={color}
                  strokeWidth="2"
                />

                <text
                  x={cx}
                  y={height - padBottom + 20}
                  textAnchor="middle"
                  fontSize="10.5"
                  fontWeight={isActive || isPost ? '500' : '400'}
                  fill={isActive ? 'var(--ink)' : 'var(--grey)'}
                >
                  e={pt.relative_time >= 0 ? `+${pt.relative_time}` : pt.relative_time}
                </text>
              </g>
            )
          })}

          <g>
            <rect
              x={width - padRight - 148}
              y={zeroY + 4}
              width={144}
              height={16}
              rx={2}
              fill="var(--bg-elevated)"
              fillOpacity="0.92"
            />
            <text
              x={width - padRight - 8}
              y={zeroY + 15}
              textAnchor="end"
              fontSize="9.8"
              fill="var(--grey)"
            >
              θ = 0 (No Effect Baseline)
            </text>
          </g>
        </svg>
      </div>

      {activePt && (
        <div className="chart-controls-bar">
          <div className="mono" style={{ fontSize: '0.78rem', color: 'var(--ink)' }}>
            Selected Event Time e={activePt.relative_time >= 0 ? `+${activePt.relative_time}` : activePt.relative_time} | ATT:{' '}
            <strong>{activePt.att.toFixed(3)}</strong> | Simultaneous sup-t Band: [
            {activePt.simultaneous_ci_lower.toFixed(3)},{' '}
            {activePt.simultaneous_ci_upper.toFixed(3)}]
          </div>
          <span style={{ fontSize: '0.76rem', color: 'var(--grey)' }}>
            {activePt.relative_time < 0
              ? 'Pre-treatment parallel-trends check'
              : 'Post-adoption dynamic policy estimate'}
          </span>
        </div>
      )}

      <div
        className="folio-panel-subtle"
        style={{ marginTop: '0.7rem', marginBottom: 0, padding: '0.75rem 1rem' }}
      >
        <div
          style={{
            display: 'flex',
            flexWrap: 'wrap',
            justifyContent: 'space-between',
            gap: '0.75rem',
            fontSize: '0.8rem',
          }}
        >
          {typeof overallAtt === 'number' && (
            <div>
              <strong>Post-Treatment ATT:</strong>{' '}
              <span className="mono">{overallAtt.toFixed(3)}</span>
            </div>
          )}
          {typeof twfeEstimate === 'number' && (
            <div>
              <strong>Classic TWFE Comparison:</strong>{' '}
              <span className="mono">{twfeEstimate.toFixed(3)}</span>
              {typeof negWeightShare === 'number' && (
                <span className="mono" style={{ color: 'var(--signal-oxblood)' }}>
                  {' '}
                  (Neg-Weight Share: {(negWeightShare * 100).toFixed(1)}%)
                </span>
              )}
            </div>
          )}
          {typeof pretrendP === 'number' && (
            <div>
              <strong>Pre-Trend Joint Wald p:</strong>{' '}
              <span className="mono">{pretrendP.toFixed(3)}</span>
            </div>
          )}
          {ovb && (
            <div>
              <strong>Cinelli-Hazlett RV_q,α:</strong>{' '}
              <span className="mono">
                {formatNumber(
                  ovb.rv_q_alpha ?? ovb.robustness_value_q_alpha ?? ovb.rv_q,
                  3,
                )}
              </span>
            </div>
          )}
          {honestDid && (
            <div>
              <strong>Rambachan-Roth HonestDiD M̄*:</strong>{' '}
              <span className="mono">
                {formatNumber(
                  honestDid.breakdown_m_star ??
                    honestDid.breakdown_m_bar ??
                    honestDid.m_bar_star,
                  2,
                )}
              </span>
            </div>
          )}
        </div>
      </div>

      <figcaption className="chart-footnote">
        Hollow neutral markers denote pre-treatment leads (<code>e &lt; 0</code>) testing parallel
        trends; filled signal markers denote post-adoption dynamic effects (<code>e ≥ 0</code>)
        free of staggered TWFE negative-weight contamination.
      </figcaption>
    </figure>
  )
}
