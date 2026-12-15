import { useState } from 'react'
import type { AttributedBreakItem } from '../../api/types'
import { formatNumber, shortenArk } from '../../utils/formatting'
import { ChartReadingCue } from './ChartReadingCue'

export interface LongitudinalSeriesPoint {
  period: string | number
  value: number
  coverage?: number | null
}

interface PeltBreakOverlayChartProps {
  title: string
  series: LongitudinalSeriesPoint[]
  breaks: AttributedBreakItem[]
  datasetArk?: string | null
  runArk?: string | null
  denominatorNote?: string | null
  onInspectArk?: (arkId: string) => void
}

export function PeltBreakOverlayChart({
  title,
  series,
  breaks,
  datasetArk,
  runArk,
  denominatorNote,
  onInspectArk,
}: PeltBreakOverlayChartProps) {
  const [hoveredIdx, setHoveredIdx] = useState<number | null>(null)
  const [clickedBreak, setClickedBreak] = useState<AttributedBreakItem | null>(
    null,
  )
  const validClickedBreak =
    clickedBreak &&
    breaks.some(
      (b) =>
        String(b.break_period) === String(clickedBreak.break_period) &&
        b.classification === clickedBreak.classification,
    )
      ? clickedBreak
      : null
  const selectedBreak =
    validClickedBreak ??
    breaks.find(
      (b) =>
        b.classification.includes('MEASUREMENT_COVERAGE_BREAK') ||
        String(b.break_period) === '2021',
    ) ??
    breaks[0] ??
    null
  const setSelectedBreak = setClickedBreak

  const width = 760
  const height = 310
  const padLeft = 68
  const padRight = 56
  const padTop = 34
  const padBottom = 56
  const plotW = width - padLeft - padRight
  const plotH = height - padTop - padBottom

  const maxVal = Math.max(
    1,
    ...series.map((s) => s.value),
  ) * 1.12

  const xForIndex = (idx: number): number => {
    if (series.length <= 1) return padLeft + plotW / 2
    return padLeft + (idx / (series.length - 1)) * plotW
  }

  const yForValue = (val: number): number =>
    padTop + plotH * (1 - Math.max(0, val) / maxVal)

  const yForCoverage = (cov: number): number =>
    padTop + plotH * (1 - Math.max(0, Math.min(1, cov)))

  const linePoints = series
    .map((pt, idx) => `${xForIndex(idx)},${yForValue(pt.value)}`)
    .join(' ')

  const areaPath =
    series.length > 1
      ? `M ${xForIndex(0)},${height - padBottom} ` +
        series.map((pt, idx) => `L ${xForIndex(idx)},${yForValue(pt.value)}`).join(' ') +
        ` L ${xForIndex(series.length - 1)},${height - padBottom} Z`
      : ''

  const hasCoverage = series.some(
    (pt) => typeof pt.coverage === 'number' && Number.isFinite(pt.coverage),
  )
  const coveragePoints = hasCoverage
    ? series
        .map((pt, idx) => `${xForIndex(idx)},${yForCoverage(pt.coverage ?? 1)}`)
        .join(' ')
    : ''

  const yTicks = [0, 0.25, 0.5, 0.75, 1].map((t) => t * maxVal)
  const activePoint = hoveredIdx !== null ? (series[hoveredIdx] ?? null) : null

  return (
    <figure className="chart-figure" aria-label={title}>
      <div className="chart-caption-header">
        <div>
          <h3 style={{ margin: 0, fontWeight: 400 }}>{title}</h3>
          <div className="chart-subtitle">
            PELT structural break detection with 4-gate measurement-coverage attribution
          </div>
        </div>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.35rem', alignItems: 'center' }}>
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
          {datasetArk && onInspectArk && (
            <button
              type="button"
              className="citation-badge witness-span"
              data-testid="citation-badge"
              onClick={() => onInspectArk(datasetArk)}
            >
              Dataset {shortenArk(datasetArk)}
            </button>
          )}
        </div>
      </div>

      <ChartReadingCue
        tone="oxblood"
        lead="Not every sharp drop or jump in police numbers is a real change on the street."
        detail="Dashed crimson lines flag administrative reporting breaks (like the 2021 FBI NIBRS drop to 64.8% coverage), while solid green lines mark corroborated societal shifts."
      />

      <div className="chart-svg-wrap">
        <svg
          className="chart-svg"
          viewBox={`0 0 ${width} ${height}`}
          role="group"
          aria-label={title}
          data-testid="pelt-break-chart"
        >
          <title>{title}</title>
          <desc>
            Longitudinal series overlaid with PELT 4-Gate attributed structural break markers,
            separating measurement coverage drops (such as the 2021 FBI SRS-to-NIBRS transition)
            from corroborated societal shifts.
          </desc>

          {yTicks.map((tv, idx) => {
            const py = yForValue(tv)
            return (
              <g key={idx}>
                <line
                  x1={padLeft}
                  y1={py}
                  x2={width - padRight}
                  y2={py}
                  stroke="var(--rule)"
                  strokeWidth="1"
                />
                <text
                  x={padLeft - 8}
                  y={py + 4}
                  textAnchor="end"
                  fontSize="10.5"
                  fill="var(--grey)"
                >
                  {formatNumber(Math.round(tv), 0)}
                </text>
              </g>
            )
          })}

          {areaPath && (
            <path d={areaPath} fill="var(--signal-prussian)" fillOpacity="0.075" />
          )}

          {hasCoverage && (
            <>
              <polyline
                fill="none"
                stroke="var(--signal-amber)"
                strokeWidth="1.8"
                strokeDasharray="4 3"
                points={coveragePoints}
              />
              <text
                x={width - 6}
                y={padTop + 8}
                textAnchor="end"
                fontSize="10"
                fill="var(--signal-amber)"
              >
                100% Cov
              </text>
              <text
                x={width - 6}
                y={padTop + plotH * 0.352}
                textAnchor="end"
                fontSize="10"
                fill="var(--signal-amber)"
              >
                64.8% Cov
              </text>
            </>
          )}

          {series.length > 1 && (
            <polyline
              fill="none"
              stroke="var(--signal-prussian)"
              strokeWidth="2.4"
              strokeLinejoin="round"
              points={linePoints}
            />
          )}

          {series.map((pt, idx) => {
            const cx = xForIndex(idx)
            const cy = yForValue(pt.value)
            const isHovered = hoveredIdx === idx
            const tickStep = Math.max(1, Math.ceil(series.length / 8))
            const showLabel =
              series.length <= 12 ||
              (idx % tickStep === 0 && series.length - 1 - idx >= Math.ceil(tickStep * 0.6)) ||
              idx === series.length - 1
            const laneW = plotW / Math.max(series.length, 1)
            return (
              <g
                key={`${pt.period}-${idx}`}
                onMouseEnter={() => setHoveredIdx(idx)}
                onMouseLeave={() => setHoveredIdx(null)}
                style={{ cursor: 'pointer' }}
              >
                <rect
                  x={cx - laneW / 2}
                  y={padTop}
                  width={Math.max(12, laneW)}
                  height={plotH}
                  fill="transparent"
                />
                {isHovered && (
                  <line
                    x1={cx}
                    y1={padTop}
                    x2={cx}
                    y2={height - padBottom}
                    stroke="var(--chart-crosshair)"
                    strokeWidth="1.1"
                    strokeDasharray="3 3"
                  />
                )}
                <circle
                  cx={cx}
                  cy={cy}
                  r={isHovered ? 5 : 3.3}
                  fill="var(--signal-prussian)"
                  stroke={isHovered ? 'var(--bg-elevated)' : 'none'}
                  strokeWidth={isHovered ? 1.5 : 0}
                />
                {showLabel && (
                  <text
                    x={cx}
                    y={height - padBottom + 20}
                    textAnchor="middle"
                    fontSize="10.5"
                    fill={isHovered ? 'var(--ink)' : 'var(--grey)'}
                  >
                    {String(pt.period)}
                  </text>
                )}
              </g>
            )
          })}

          {/* PELT 4-Gate Attributed Structural Break Vertical Markers */}
          {(() => {
            const placedBadgeXs: number[] = []
            const prioritizedIndices = breaks
              .map((_, i) => i)
              .sort((a, b) => {
                const ba = breaks[a]
                const bb = breaks[b]
                const score = (brk: typeof ba) =>
                  (selectedBreak?.break_period === brk.break_period ? 4 : 0) +
                  (brk.matched_known_break_label ? 3 : 0) +
                  (String(brk.break_period) === '2021' ? 2 : 0)
                return score(bb) - score(ba)
              })
            const showBadgeSet = new Set<number>()
            for (const bIdx of prioritizedIndices) {
              const brk = breaks[bIdx]
              const matchIdx = series.findIndex(
                (s) => String(s.period) === String(brk.break_period),
              )
              const idx =
                matchIdx >= 0
                  ? matchIdx
                  : Math.min(Math.max(0, brk.break_index), Math.max(0, series.length - 1))
              const bx = Math.min(width - padRight - 92, Math.max(padLeft + 92, xForIndex(idx)))
              if (placedBadgeXs.every((px) => Math.abs(px - bx) >= 190)) {
                placedBadgeXs.push(bx)
                showBadgeSet.add(bIdx)
              }
            }

            return breaks.map((brk, bIdx) => {
              const matchIdx = series.findIndex(
                (s) => String(s.period) === String(brk.break_period),
              )
              const idx =
                matchIdx >= 0
                  ? matchIdx
                  : Math.min(Math.max(0, brk.break_index), Math.max(0, series.length - 1))
              const bx = xForIndex(idx)
              const isMeasurementWarning =
                brk.classification.includes('MEASUREMENT') ||
                brk.classification.includes('ADMINISTRATIVE') ||
                brk.classification.includes('AMBIGUOUS')
              const markerColor = isMeasurementWarning
                ? 'var(--signal-oxblood)'
                : 'var(--signal-sage)'
              const showBadge = showBadgeSet.has(bIdx)

              return (
                <g
                  key={`${brk.break_period}-${bIdx}`}
                  data-testid="pelt-break-marker"
                  tabIndex={0}
                  role="button"
                  aria-label={`Structural break at ${brk.break_period}: ${brk.classification}`}
                  onClick={() => {
                    setSelectedBreak(brk)
                    if (datasetArk && onInspectArk) {
                      onInspectArk(datasetArk)
                    }
                  }}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' || e.key === ' ') {
                      e.preventDefault()
                      setSelectedBreak(brk)
                      if (datasetArk && onInspectArk) {
                        onInspectArk(datasetArk)
                      }
                    }
                  }}
                  style={{ cursor: 'pointer' }}
                >
                  <line
                    x1={bx}
                    y1={padTop - (showBadge ? 8 : 0)}
                    x2={bx}
                    y2={height - padBottom}
                    stroke={markerColor}
                    strokeWidth={showBadge ? '2.2' : '1.5'}
                    strokeOpacity={showBadge ? 1 : 0.65}
                    strokeDasharray={isMeasurementWarning ? '6 3' : undefined}
                  />
                  {showBadge && (
                    <>
                      <rect
                        x={Math.min(width - padRight - 184, Math.max(padLeft, bx - 92))}
                        y={padTop - 24}
                        width={184}
                        height={20}
                        rx={3}
                        fill={isMeasurementWarning ? 'var(--wash-oxblood)' : 'var(--wash-sage)'}
                        stroke={markerColor}
                        strokeWidth="1"
                      />
                      <text
                        x={Math.min(width - padRight - 92, Math.max(padLeft + 92, bx))}
                        y={padTop - 10}
                        textAnchor="middle"
                        fontSize="9"
                        fontWeight="600"
                        fill={markerColor}
                      >
                        {String(brk.break_period)}{' '}
                        {isMeasurementWarning ? 'MEASUREMENT BREAK' : 'SOCIETAL SHIFT'}
                      </text>
                    </>
                  )}
                </g>
              )
            })
          })()}
        </svg>
      </div>

      {activePoint && (
        <div className="chart-controls-bar">
          <div className="mono" style={{ fontSize: '0.78rem', color: 'var(--ink)' }}>
            Period {String(activePoint.period)} — Value:{' '}
            <strong>{formatNumber(activePoint.value, 0)}</strong>
            {typeof activePoint.coverage === 'number'
              ? ` | Agency Coverage: ${(activePoint.coverage * 100).toFixed(1)}%`
              : ''}
          </div>
          <span style={{ fontSize: '0.75rem', color: 'var(--grey)' }}>
            Hover any period or click a break marker to audit attribution
          </span>
        </div>
      )}

      {selectedBreak && (
        <div
          className={
            selectedBreak.classification.includes('MEASUREMENT') ||
            selectedBreak.classification.includes('ADMINISTRATIVE')
              ? 'legal-divergence-callout'
              : 'folio-panel-subtle'
          }
          style={{ marginTop: '0.6rem', marginBottom: 0 }}
        >
          <strong>
            4-Gate Attribution [{String(selectedBreak.break_period)} |{' '}
            <code>{selectedBreak.classification}</code>]:
          </strong>{' '}
          {selectedBreak.matched_known_break_label
            ? `${selectedBreak.matched_known_break_label}. `
            : ''}
          {selectedBreak.rationale ??
            `Pre-regime mean ${formatNumber(selectedBreak.pre_mean, 1)} → Post-regime mean ${formatNumber(selectedBreak.post_mean, 1)} (Δ ${(selectedBreak.relative_change * 100).toFixed(1)}%).`}
        </div>
      )}

      <figcaption className="chart-footnote">
        Dashed oxblood vertical markers flag administrative or agency-participation measurement
        breaks (e.g., 2021 FBI SRS-to-NIBRS drop to 64.8% coverage, dashed amber curve); solid
        markers denote corroborated substantive regime shifts.
        {denominatorNote ? ` Denominator: ${denominatorNote.replace(/\.+$/, '')}.` : ''}
      </figcaption>
    </figure>
  )
}
