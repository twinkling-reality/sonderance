import { useId, useMemo, useState } from 'react'
import { formatNumber, shortenArk } from '../../utils/formatting'
import { ChartReadingCue } from './ChartReadingCue'

export interface HonestDidGridPointItem {
  m_bar: number
  identified_set_lower: number
  identified_set_upper: number
  ci_lower: number
  ci_upper: number
  ci_width?: number
  worst_case_bias?: number
  includes_zero: boolean
}

export interface HonestDidSensitivityPayload {
  restriction: string
  alpha?: number
  confidence_level?: number
  target_estimate: number
  baseline_se?: number
  max_pretrend_violation?: number
  breakdown_m_star: number | null
  breakdown_is_unbounded?: boolean
  forbid_central_point_line?: boolean
  grid: HonestDidGridPointItem[]
}

interface HonestDidBreakdownChartProps {
  title?: string
  honestDid: HonestDidSensitivityPayload
  runArk?: string | null
  onInspectArk?: (arkId: string) => void
}

export function HonestDidBreakdownChart({
  title = 'Rambachan–Roth HonestDiD Parallel-Trends Breakdown Fan',
  honestDid,
  runArk,
  onInspectArk,
}: HonestDidBreakdownChartProps) {
  const patternId = useId().replace(/:/g, '_')
  const [selectedIdx, setSelectedIdx] = useState<number>(0)

  const grid = useMemo(
    () => [...(honestDid.grid ?? [])].sort((a, b) => a.m_bar - b.m_bar),
    [honestDid.grid],
  )

  const { minY, maxY } = useMemo(() => {
    let lo = 0
    let hi = 0
    for (const pt of grid) {
      lo = Math.min(lo, pt.ci_lower, pt.identified_set_lower)
      hi = Math.max(hi, pt.ci_upper, pt.identified_set_upper)
    }
    const span = Math.max(hi - lo, 1)
    return {
      minY: lo - span * 0.12,
      maxY: hi + span * 0.14,
    }
  }, [grid])

  const width = 760
  const height = 310
  const padLeft = 72
  const padRight = 32
  const padTop = 30
  const padBottom = 56
  const plotW = width - padLeft - padRight
  const plotH = height - padTop - padBottom

  const yToPx = (val: number): number =>
    padTop + plotH * (1 - (val - minY) / Math.max(maxY - minY, 1e-9))

  const zeroY = yToPx(0)
  const ticks = [minY, 0, (minY + maxY) / 2, maxY].filter(
    (v, i, arr) => i === 0 || Math.abs(v - arr[i - 1]) > (maxY - minY) * 0.08,
  )

  // HARD INVARIANT: forbid_central_point_line is strictly enforced (zero central path/line/circle!)
  const enforceNoCentralLine = honestDid.forbid_central_point_line !== false
  const activePt = grid[selectedIdx] ?? grid[0] ?? null

  return (
    <figure className="chart-figure" aria-label={title}>
      <div className="chart-caption-header">
        <div>
          <h3 style={{ margin: 0 }}>{title}</h3>
          <div className="chart-subtitle">
            Partial-identification sets and robust 95% confidence brackets across parallel-trends
            violation magnitude M̄ ({honestDid.restriction.replace(/_/g, ' ')})
          </div>
        </div>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.35rem', alignItems: 'center' }}>
          <span className="epistemic-tag status-bounds">
            Breakdown M̄* ={' '}
            {honestDid.breakdown_is_unbounded
              ? 'Unbounded (> max grid)'
              : honestDid.breakdown_m_star !== null && honestDid.breakdown_m_star !== undefined
                ? formatNumber(honestDid.breakdown_m_star, 2)
                : '0.00'}
          </span>
          <span className="epistemic-tag status-prussian">
            Central Point Line Forbidden ({String(enforceNoCentralLine)})
          </span>
          {runArk && onInspectArk && (
            <button
              type="button"
              className="citation-badge"
              data-testid="citation-badge"
              onClick={() => onInspectArk(runArk)}
            >
              Run {shortenArk(runArk)}
            </button>
          )}
        </div>
      </div>

      <ChartReadingCue
        tone="prussian"
        lead="Read left to right to stress-test whether the policy effect holds up."
        detail="Each step relaxes the parallel-trends assumption by M̄. Blue brackets stay safely away from zero; crimson brackets cross zero, marking the breakdown limit M̄*."
      />

      <div className="chart-svg-wrap">
        <svg
          className="chart-svg"
          viewBox={`0 0 ${width} ${height}`}
          role="group"
          aria-label={title}
          data-testid="honest-did-chart"
          data-forbid-central-line={enforceNoCentralLine ? 'true' : 'false'}
        >
          <title>{title}</title>
          <desc>
            Rambachan and Roth (2023) HonestDiD sensitivity brackets across M_bar showing
            identified-set intervals and robust confidence brackets without any central point line.
          </desc>

          <defs>
            <pattern
              id={`hd_hatch_${patternId}`}
              width="7"
              height="7"
              patternUnits="userSpaceOnUse"
              patternTransform="rotate(45)"
            >
              <rect width="7" height="7" fill="var(--chart-band-neutral)" />
              <rect width="2" height="7" fill="var(--chart-hatch-prussian)" />
            </pattern>
            <pattern
              id={`hd_hatch_break_${patternId}`}
              width="7"
              height="7"
              patternUnits="userSpaceOnUse"
              patternTransform="rotate(45)"
            >
              <rect width="7" height="7" fill="var(--wash-oxblood)" />
              <rect width="2" height="7" fill="var(--chart-hatch-oxblood)" />
            </pattern>
          </defs>

          {/* Horizontal reference rules using 1px architectural rects (zero central <line>/<path>!) */}
          {ticks.map((tv, idx) => {
            const py = yToPx(tv)
            const isZero = Math.abs(tv) < 1e-6
            return (
              <g key={idx}>
                <rect
                  x={padLeft}
                  y={py}
                  width={plotW}
                  height={isZero ? 1.5 : 1}
                  fill={isZero ? 'var(--rule-strong)' : 'var(--rule-subtle)'}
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

          <text x={padLeft + 6} y={zeroY - 6} fontSize="10" fill="var(--grey)">
            θ = 0 (Sign Breakdown Boundary)
          </text>

          {/* Bracket columns per M_bar value: outer robust CI + inner identified set (NO central line or dot!) */}
          {grid.map((pt, idx) => {
            const slotW = plotW / Math.max(grid.length, 1)
            const cx = padLeft + slotW * idx + slotW / 2
            const outerW = Math.min(46, Math.max(20, slotW * 0.42))
            const innerW = Math.max(12, outerW * 0.62)

            const ciTop = yToPx(pt.ci_upper)
            const ciBot = yToPx(pt.ci_lower)
            const idTop = yToPx(pt.identified_set_upper)
            const idBot = yToPx(pt.identified_set_lower)

            const crossedZero = pt.includes_zero
            const accent = crossedZero ? 'var(--signal-oxblood)' : 'var(--signal-prussian)'
            const isSelected = idx === selectedIdx

            return (
              <g
                key={pt.m_bar}
                tabIndex={0}
                role="group"
                aria-label={`M_bar = ${pt.m_bar.toFixed(2)}: identified set [${pt.identified_set_lower.toFixed(2)}, ${pt.identified_set_upper.toFixed(2)}], 95% robust CI [${pt.ci_lower.toFixed(2)}, ${pt.ci_upper.toFixed(2)}], ${crossedZero ? 'includes zero' : 'excludes zero'}`}
                onMouseEnter={() => setSelectedIdx(idx)}
                onFocus={() => setSelectedIdx(idx)}
                onClick={() => setSelectedIdx(idx)}
                style={{ cursor: 'pointer' }}
              >
                <rect
                  x={padLeft + slotW * idx + 2}
                  y={padTop}
                  width={Math.max(8, slotW - 4)}
                  height={plotH}
                  fill={isSelected ? 'var(--table-row-hover)' : 'transparent'}
                />
                {/* Outer 95% robust confidence interval envelope */}
                <rect
                  x={cx - outerW / 2}
                  y={ciTop}
                  width={outerW}
                  height={Math.max(3, ciBot - ciTop)}
                  fill={crossedZero ? 'var(--wash-oxblood)' : 'var(--wash-prussian)'}
                  stroke={accent}
                  strokeWidth={isSelected ? 1.8 : 1}
                  strokeDasharray="3 2"
                />

                {/* Outer CI caps */}
                <rect x={cx - outerW / 2 - 3} y={ciTop - 1.5} width={outerW + 6} height={3} fill={accent} />
                <rect x={cx - outerW / 2 - 3} y={ciBot - 1.5} width={outerW + 6} height={3} fill={accent} />

                {/* Inner identified-set partial-identification bracket (uniformly hatched, zero midpoint!) */}
                <rect
                  x={cx - innerW / 2}
                  y={idTop}
                  width={innerW}
                  height={Math.max(4, idBot - idTop)}
                  fill={
                    crossedZero
                      ? `url(#hd_hatch_break_${patternId})`
                      : `url(#hd_hatch_${patternId})`
                  }
                  stroke={accent}
                  strokeWidth={isSelected ? 2 : 1.4}
                />

                {/* X-axis label */}
                <text
                  x={cx}
                  y={height - padBottom + 20}
                  textAnchor="middle"
                  fontSize="10.5"
                  fill={isSelected ? 'var(--ink)' : 'var(--grey)'}
                >
                  M̄={pt.m_bar.toFixed(2)}
                </text>
                <text
                  x={cx}
                  y={height - padBottom + 34}
                  textAnchor="middle"
                  fontSize="9"
                  fill={accent}
                >
                  {crossedZero ? 'Includes 0' : 'Robust ≠ 0'}
                </text>
              </g>
            )
          })}
        </svg>
      </div>

      <div className="chart-controls-bar">
        {activePt && (
          <div className="mono" style={{ fontSize: '0.78rem', color: 'var(--ink)' }}>
            M̄ = {activePt.m_bar.toFixed(2)} | Identified Set: [
            {formatNumber(activePt.identified_set_lower, 3)},{' '}
            {formatNumber(activePt.identified_set_upper, 3)}] | 95% Robust CI: [
            {formatNumber(activePt.ci_lower, 3)}, {formatNumber(activePt.ci_upper, 3)}]
          </div>
        )}
        <div style={{ fontSize: '0.78rem', color: 'var(--grey)' }}>
          Max observed pre-trend violation:{' '}
          <span className="mono">{formatNumber(honestDid.max_pretrend_violation ?? 0, 3)}</span>
        </div>
      </div>

      <figcaption className="chart-footnote">
        Hatched inner bands denote the Rambachan–Roth identified set across post-treatment trend
        violations up to M̄ × max pre-trend; dashed outer brackets show (1 − α) robust confidence
        sets. Central point lines are strictly suppressed (<code>forbid_central_point_line: true</code>).
      </figcaption>
    </figure>
  )
}
