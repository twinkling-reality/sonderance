import { useMemo, useState } from 'react'
import type { EBUnitEstimate } from '../../api/types'
import { formatNumber, shortenArk } from '../../utils/formatting'
import { ChartReadingCue } from './ChartReadingCue'

interface EmpiricalBayesShrinkageChartProps {
  title: string
  units: EBUnitEstimate[]
  globalReferenceRate?: number | null
  diagnostics?: Record<string, unknown>
  runArk?: string | null
  onInspectArk?: (arkId: string) => void
}

function resolveCredibleLower(u: EBUnitEstimate): number {
  return u.credible_lower ?? u.ci_lower ?? u.shrunk_rate
}

function resolveCredibleUpper(u: EBUnitEstimate): number {
  return u.credible_upper ?? u.ci_upper ?? u.shrunk_rate
}

function formatEbUnitLabel(raw: string): string {
  const compacted = raw
    .replace(/\bCounty,\s*New York\b/gi, 'Co., NY')
    .replace(/\bCounty,\s*([A-Z]{2})\b/g, 'Co., $1')
    .replace(/\bCounty\b/g, 'Co.')
    .trim()
  if (compacted.length <= 29) return compacted
  const fipsMatch = /\(\d{5}\)$/.exec(compacted)
  if (fipsMatch) {
    const suffix = ` ${fipsMatch[0]}`
    const maxStem = Math.max(8, 29 - suffix.length - 1)
    const stem = compacted.slice(0, compacted.length - fipsMatch[0].length).trim()
    return `${stem.slice(0, maxStem).trimEnd()}…${suffix}`
  }
  return `${compacted.slice(0, 28).trimEnd()}…`
}

export function EmpiricalBayesShrinkageChart({
  title,
  units,
  globalReferenceRate,
  diagnostics,
  runArk,
  onInspectArk,
}: EmpiricalBayesShrinkageChartProps) {
  const [selectedUnitIdx, setSelectedUnitIdx] = useState<number>(0)

  const sortedUnits = useMemo(
    () => [...units].sort((a, b) => a.population - b.population),
    [units],
  )

  const maxRate = useMemo(() => {
    let hi = globalReferenceRate ?? 10
    for (const u of sortedUnits) {
      hi = Math.max(hi, u.crude_rate, resolveCredibleUpper(u))
    }
    return Math.max(hi * 1.1, 1)
  }, [sortedUnits, globalReferenceRate])

  const width = 796
  const rowHeight = 28
  const padTop = 34
  const padBottom = 46
  const padLeft = 220
  const padRight = 56
  const height = padTop + padBottom + Math.max(sortedUnits.length, 1) * rowHeight
  const plotW = width - padLeft - padRight

  const xToPx = (rate: number): number =>
    padLeft + (Math.max(0, rate) / maxRate) * plotW

  const ticks = [0, 0.25, 0.5, 0.75, 1].map((t) => t * maxRate)
  const activeUnit = sortedUnits[selectedUnitIdx] ?? sortedUnits[0]

  const moransI = diagnostics?.spatial_morans_i ?? diagnostics?.morans_i
  const denomMismatchAlert = diagnostics?.denominator_mismatch_alert

  return (
    <figure className="chart-figure" aria-label={title}>
      <div className="chart-caption-header">
        <div>
          <h3 style={{ margin: 0, fontWeight: 400 }}>{title}</h3>
          <div className="chart-subtitle">
            Clayton-Kaldor Poisson-Gamma Empirical Bayes variance stabilization for small-denominator
            counties
          </div>
        </div>
        <div style={{ display: 'flex', gap: '0.35rem', alignItems: 'center' }}>
          <span className="epistemic-tag status-prussian">
            95% Gamma Credible Intervals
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
        lead="Small counties swing wildly on raw rates; Empirical Bayes pulls tiny-denominator spikes back toward the prior."
        detail="Compare hollow squares (raw rates) against solid blue circles (stabilized posterior rates) — notice how weight w_i approaches 0 in the smallest counties."
      />

      {Boolean(denomMismatchAlert) && (
        <div className="legal-divergence-callout" style={{ marginBottom: '0.75rem' }}>
          <strong>Denominator-Mismatch Guard Alert:</strong> {String(denomMismatchAlert)}
        </div>
      )}

      <div className="chart-svg-wrap">
        <svg
          key={`eb-${sortedUnits.length}`}
          className="chart-svg"
          viewBox={`0 0 ${width} ${height}`}
          style={{ aspectRatio: `${width} / ${height}` }}
          role="group"
          aria-label={title}
          data-testid="eb-shrinkage-chart"
        >
          <title>{title}</title>
          <desc>
            Small-area county crude rates (hollow squares) pulled toward the global prior
            reference rate according to shrinkage weights w_i, showing posterior shrunk rates
            (filled circles) and 95% Gamma credible intervals.
          </desc>

          {ticks.map((tk, idx) => {
            const px = xToPx(tk)
            return (
              <g key={idx}>
                <line
                  x1={px}
                  y1={padTop}
                  x2={px}
                  y2={height - padBottom}
                  stroke="var(--rule)"
                  strokeWidth="1"
                />
                <text
                  x={px}
                  y={height - padBottom + 20}
                  textAnchor="middle"
                  fontSize="11"
                  fill="var(--grey)"
                >
                  {formatNumber(tk, 1)}
                </text>
              </g>
            )
          })}

          {typeof globalReferenceRate === 'number' && (
            <g>
              <line
                x1={xToPx(globalReferenceRate)}
                y1={padTop - 8}
                x2={xToPx(globalReferenceRate)}
                y2={height - padBottom}
                stroke="var(--signal-oxblood)"
                strokeWidth="1.6"
                strokeDasharray="5 3"
              />
              <text
                x={xToPx(globalReferenceRate) + 5}
                y={padTop - 10}
                fontSize="10.5"
                fontWeight="500"
                fill="var(--signal-oxblood)"
              >
                Prior μ = {globalReferenceRate.toFixed(2)}
              </text>
            </g>
          )}

          {sortedUnits.map((u, idx) => {
            const cy = padTop + idx * rowHeight + rowHeight / 2
            const xCrude = xToPx(u.crude_rate)
            const xShrunk = xToPx(u.shrunk_rate)
            const xLo = xToPx(resolveCredibleLower(u))
            const xHi = xToPx(resolveCredibleUpper(u))
            const isSelected = idx === selectedUnitIdx

            return (
              <g
                key={`${u.unit_id}-${idx}`}
                tabIndex={0}
                role="group"
                aria-label={`${u.unit_id} (population ${u.population.toLocaleString('en-US')}): crude rate ${u.crude_rate.toFixed(2)}, posterior shrunk rate ${u.shrunk_rate.toFixed(2)}, shrinkage weight ${u.shrinkage_weight.toFixed(2)}`}
                onMouseEnter={() => setSelectedUnitIdx(idx)}
                onFocus={() => setSelectedUnitIdx(idx)}
                onClick={() => setSelectedUnitIdx(idx)}
                style={{ cursor: 'pointer' }}
              >
                <rect
                  x={4}
                  y={cy - rowHeight / 2 + 2}
                  width={width - 8}
                  height={rowHeight - 4}
                  fill={isSelected ? 'var(--wash-neutral)' : 'transparent'}
                />
                <text
                  x={padLeft - 10}
                  y={cy + 4}
                  textAnchor="end"
                  fontSize="11"
                  fontWeight={isSelected ? '600' : '400'}
                  fill="var(--ink)"
                >
                  <title>{u.unit_id}</title>
                  {formatEbUnitLabel(u.unit_id)}
                </text>

                {/* 95% Gamma Credible Interval */}
                <line
                  x1={xLo}
                  y1={cy}
                  x2={xHi}
                  y2={cy}
                  stroke="var(--signal-prussian)"
                  strokeWidth="2"
                />
                <line x1={xLo} y1={cy - 4} x2={xLo} y2={cy + 4} stroke="var(--signal-prussian)" strokeWidth="1.5" />
                <line x1={xHi} y1={cy - 4} x2={xHi} y2={cy + 4} stroke="var(--signal-prussian)" strokeWidth="1.5" />

                {/* Shrinkage Displacement Vector from Crude -> Posterior Shrunk */}
                <line
                  x1={xCrude}
                  y1={cy}
                  x2={xShrunk}
                  y2={cy}
                  stroke="var(--signal-oxblood)"
                  strokeWidth="1.2"
                  strokeDasharray="2 2"
                />

                {/* Noisy Crude Rate (Hollow Square) */}
                <rect
                  x={xCrude - 3.8}
                  y={cy - 3.8}
                  width={7.6}
                  height={7.6}
                  fill="var(--bg-elevated)"
                  stroke="var(--signal-oxblood)"
                  strokeWidth="1.5"
                />

                {/* Stabilized Posterior Shrunk Rate (Filled Circle) */}
                <circle
                  cx={xShrunk}
                  cy={cy}
                  r={4.5}
                  fill="var(--signal-prussian)"
                />

                {/* Shrinkage weight w_i */}
                <text
                  x={width - 8}
                  y={cy + 4}
                  textAnchor="end"
                  fontSize="10"
                  fontFamily="var(--font-mono)"
                  fill="var(--grey)"
                >
                  w={u.shrinkage_weight.toFixed(2)}
                </text>
              </g>
            )
          })}
        </svg>
      </div>

      <div className="chart-controls-bar">
        {activeUnit && (
          <div>
            <strong>{activeUnit.unit_id}</strong> (Pop:{' '}
            {activeUnit.population.toLocaleString('en-US')}, Count: {activeUnit.count}) — Crude:{' '}
            <span className="mono">{activeUnit.crude_rate.toFixed(2)}</span> → Shrunk:{' '}
            <span className="mono">{activeUnit.shrunk_rate.toFixed(2)}</span> (95% CI [
            {resolveCredibleLower(activeUnit).toFixed(2)},{' '}
            {resolveCredibleUpper(activeUnit).toFixed(2)}])
          </div>
        )}
        <div className="mono" style={{ fontSize: '0.77rem' }}>
          {diagnostics?.crude_rate_variance !== undefined &&
          diagnostics?.shrunk_rate_variance !== undefined
            ? `Var(crude)=${formatNumber(diagnostics.crude_rate_variance, 2)} → Var(shrunk)=${formatNumber(diagnostics.shrunk_rate_variance, 2)}`
            : ''}
          {moransI !== undefined ? ` | Spatial Moran's I=${formatNumber(moransI, 3)}` : ''}
        </div>
      </div>

      <figcaption className="chart-footnote">
        Hollow oxblood squares denote raw per-100,000 crude rates; solid Prussian circles denote
        Clayton-Kaldor posterior rates weighted by <code>w_i</code> (preventing small-denominator
        rural counties from dominating outlier rankings).
      </figcaption>
    </figure>
  )
}
