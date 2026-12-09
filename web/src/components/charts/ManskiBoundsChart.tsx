import { useId, useMemo, useState } from 'react'
import { formatNumber, shortenArk } from '../../utils/formatting'

export interface ManskiBracketRow {
  label: string
  gamma: number | null
  lower: number
  upper: number
  assumptionTier?: string
}

interface ManskiBoundsChartProps {
  title: string
  rows: ManskiBracketRow[]
  forbidCentralPointLine?: boolean
  denominatorNote?: string | null
  selectedGamma?: number | null
  onSelectGamma?: (gamma: number) => void
  sourceArk?: string | null
  sliceSha256?: string | null
  onInspectArk?: (arkId: string) => void
}

export function ManskiBoundsChart({
  title,
  rows,
  forbidCentralPointLine = true,
  denominatorNote,
  selectedGamma,
  onSelectGamma,
  sourceArk,
  sliceSha256,
  onInspectArk,
}: ManskiBoundsChartProps) {
  const patternId = useId().replace(/:/g, '_')

  const availableGammas = useMemo(() => {
    const uniq = Array.from(
      new Set(
        rows
          .map((r) => r.gamma)
          .filter((g): g is number => typeof g === 'number' && Number.isFinite(g)),
      ),
    ).sort((a, b) => a - b)
    return uniq
  }, [rows])

  const [internalIdx, setInternalIdx] = useState<number>(0)
  const [focusedRowIdx, setFocusedRowIdx] = useState<number>(0)

  const activeGamma = useMemo(() => {
    if (availableGammas.length === 0) return null
    if (selectedGamma !== undefined && selectedGamma !== null) {
      let best = availableGammas[0]
      let minDiff = Math.abs(best - selectedGamma)
      for (const g of availableGammas) {
        const diff = Math.abs(g - selectedGamma)
        if (diff < minDiff) {
          best = g
          minDiff = diff
        }
      }
      return best
    }
    return availableGammas[Math.min(internalIdx, availableGammas.length - 1)]
  }, [availableGammas, internalIdx, selectedGamma])

  const activeSliderIndex =
    activeGamma !== null ? Math.max(0, availableGammas.indexOf(activeGamma)) : 0

  const { minY, maxY } = useMemo(() => {
    if (rows.length === 0) return { minY: 0, maxY: 1 }
    let lo = Infinity
    let hi = -Infinity
    for (const r of rows) {
      if (r.lower < lo) lo = r.lower
      if (r.upper > hi) hi = r.upper
    }
    if (!Number.isFinite(lo) || !Number.isFinite(hi)) return { minY: 0, maxY: 1 }
    const span = Math.max(hi - lo, Math.abs(hi) * 0.15, 1e-3)
    return {
      minY: Math.min(0, lo - span * 0.08),
      maxY: hi + span * 0.12,
    }
  }, [rows])

  const width = 760
  const height = 320
  const padLeft = 78
  const padRight = 34
  const padTop = 28
  const padBottom = 64
  const plotW = width - padLeft - padRight
  const plotH = height - padTop - padBottom

  const yToPx = (val: number): number => {
    const ratio = (val - minY) / Math.max(maxY - minY, 1e-9)
    return padTop + plotH * (1 - ratio)
  }

  const ticks = [0, 0.25, 0.5, 0.75, 1].map((t) => minY + t * (maxY - minY))

  // HARD INVARIANT: forbid_central_point_line === true suppresses ALL central lines, midpoints, and Gaussian gradients.
  const enforceNoCentralLine = forbidCentralPointLine !== false

  const activeRow =
    rows.find((r) => activeGamma !== null && r.gamma === activeGamma) ??
    rows[focusedRowIdx] ??
    rows[0]

  return (
    <figure className="chart-figure" aria-label={title}>
      <div className="chart-caption-header">
        <div>
          <h3 style={{ margin: 0, fontWeight: 400 }}>{title}</h3>
          <div className="chart-subtitle">
            Nonparametric partial-identification intervals (Manski 1990, 2003) without central point
            anchoring
          </div>
        </div>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.35rem', alignItems: 'center' }}>
          <span className="epistemic-tag status-bounds">
            Central Point Line Forbidden ({String(enforceNoCentralLine)})
          </span>
          {sourceArk && onInspectArk && (
            <button
              type="button"
              className="citation-badge"
              data-testid="citation-badge"
              onClick={() => onInspectArk(sourceArk)}
            >
              {shortenArk(sourceArk)}
            </button>
          )}
        </div>
      </div>

      {rows.length === 0 ? (
        <div className="folio-panel-subtle">
          No partial-identification bracket rows available for current slice filter.
        </div>
      ) : (
        <div className="chart-svg-wrap">
          <svg
            className="chart-svg"
            viewBox={`0 0 ${width} ${height}`}
            role="group"
            aria-label={title}
            data-testid="manski-bounds-chart"
            data-forbid-central-line={enforceNoCentralLine ? 'true' : 'false'}
          >
            <title>{title}</title>
            <desc>
              Nonparametric Manski partial-identification interval brackets showing lower and
              upper bounds without any central trend line or midpoint point estimate.
            </desc>

            <defs>
              <pattern
                id={`manski_hatch_${patternId}`}
                width="8"
                height="8"
                patternUnits="userSpaceOnUse"
                patternTransform="rotate(45)"
              >
                <rect width="8" height="8" fill="var(--chart-band-neutral)" />
                <rect width="2" height="8" fill="var(--chart-hatch-prussian)" />
              </pattern>
              <pattern
                id={`manski_hatch_active_${patternId}`}
                width="8"
                height="8"
                patternUnits="userSpaceOnUse"
                patternTransform="rotate(45)"
              >
                <rect width="8" height="8" fill="var(--wash-oxblood)" />
                <rect width="2.2" height="8" fill="var(--chart-hatch-oxblood)" />
              </pattern>
            </defs>

            {/* Horizontal reference rules using 1px architectural rects (zero central trend lines) */}
            {ticks.map((tv, idx) => {
              const py = yToPx(tv)
              return (
                <g key={idx}>
                  <rect
                    x={padLeft}
                    y={py}
                    width={plotW}
                    height={1}
                    fill="var(--rule)"
                  />
                  <text
                    x={padLeft - 10}
                    y={py + 4}
                    textAnchor="end"
                    fontSize="11"
                    fill="var(--grey)"
                  >
                    {formatNumber(tv, 2)}
                  </text>
                </g>
              )
            })}

            {/* Manski Ignorance Region Brackets [y_lower, y_upper] — NO midpoint mark */}
            {rows.map((row, idx) => {
              const slotW = plotW / Math.max(rows.length, 1)
              const boxW = Math.min(72, Math.max(24, slotW * 0.56))
              const cx = padLeft + slotW * idx + slotW / 2
              const x0 = cx - boxW / 2
              const yTop = yToPx(row.upper)
              const yBot = yToPx(row.lower)
              const bandH = Math.max(4, yBot - yTop)
              const isHighlighted =
                (activeGamma !== null && row.gamma === activeGamma) ||
                (activeGamma === null && idx === focusedRowIdx)

              const accentColor = isHighlighted
                ? 'var(--signal-oxblood)'
                : 'var(--signal-prussian)'

              return (
                <g
                  key={`${row.label}-${idx}`}
                  tabIndex={0}
                  role="group"
                  aria-label={`${row.label}: Manski identification interval from ${formatNumber(row.lower, 3)} to ${formatNumber(row.upper, 3)}`}
                  onFocus={() => setFocusedRowIdx(idx)}
                  onClick={() => {
                    setFocusedRowIdx(idx)
                    if (row.gamma !== null) {
                      const gIdx = availableGammas.indexOf(row.gamma)
                      if (gIdx >= 0) setInternalIdx(gIdx)
                      onSelectGamma?.(row.gamma)
                    }
                  }}
                  style={{ cursor: 'pointer' }}
                >
                  {/* Uniform Partial-Identification Ignorance Band */}
                  <rect
                    x={x0}
                    y={yTop}
                    width={boxW}
                    height={bandH}
                    fill={
                      isHighlighted
                        ? `url(#manski_hatch_active_${patternId})`
                        : `url(#manski_hatch_${patternId})`
                    }
                    stroke={accentColor}
                    strokeWidth={isHighlighted ? 2 : 1.25}
                  />
                  {/* Architectural Upper Bound Cap Bar */}
                  <rect
                    x={x0 - 4}
                    y={yTop - 2}
                    width={boxW + 8}
                    height={4}
                    fill={accentColor}
                  />
                  {/* Architectural Lower Bound Cap Bar */}
                  <rect
                    x={x0 - 4}
                    y={yBot - 2}
                    width={boxW + 8}
                    height={4}
                    fill={accentColor}
                  />
                  {/* Upper & Lower Bound Numeric Labels */}
                  <text
                    x={cx}
                    y={yTop - 7}
                    textAnchor="middle"
                    fontSize="10.5"
                    fontWeight={isHighlighted ? '600' : '400'}
                    fill={accentColor}
                  >
                    {formatNumber(row.upper, 2)}
                  </text>
                  <text
                    x={cx}
                    y={yBot + 14}
                    textAnchor="middle"
                    fontSize="10.5"
                    fontWeight={isHighlighted ? '600' : '400'}
                    fill={accentColor}
                  >
                    {formatNumber(row.lower, 2)}
                  </text>
                  {/* X-Axis Category / Assumption Label */}
                  <text
                    x={cx}
                    y={height - padBottom + 28}
                    textAnchor="middle"
                    fontSize="11"
                    fontWeight={isHighlighted ? '600' : '400'}
                    fill="var(--ink)"
                  >
                    {row.assumptionTier ??
                      (row.gamma !== null
                        ? `γ ≥ ${row.gamma.toFixed(2)}`
                        : row.label.slice(0, 16))}
                  </text>
                </g>
              )
            })}
          </svg>
        </div>
      )}

      <div className="chart-controls-bar">
        {availableGammas.length > 0 ? (
          <label
            htmlFor={`manski-gamma-slider-${patternId}`}
            style={{ display: 'flex', alignItems: 'center', gap: '0.75rem', flex: 1 }}
          >
            <span style={{ fontWeight: 500 }}>
              Reporting Propensity Floor (<code>sel_gamma</code>):{' '}
              <span className="mono" style={{ color: 'var(--signal-oxblood)' }}>
                γ = {activeGamma !== null ? activeGamma.toFixed(2) : '—'}
              </span>
            </span>
            <input
              id={`manski-gamma-slider-${patternId}`}
              type="range"
              data-testid="manski-gamma-slider"
              min={0}
              max={Math.max(0, availableGammas.length - 1)}
              step={1}
              value={activeSliderIndex}
              onChange={(e) => {
                const idx = Number(e.target.value)
                setInternalIdx(idx)
                const g = availableGammas[idx]
                if (g !== undefined) {
                  onSelectGamma?.(g)
                }
              }}
              style={{ maxWidth: '220px' }}
            />
          </label>
        ) : (
          <span style={{ fontWeight: 500 }}>
            Nested Identification Assumptions (Worst-Case ⊇ MTR ⊇ MTS ⊇ MTR+MIV)
          </span>
        )}

        {activeRow && (
          <div className="mono" style={{ fontSize: '0.78rem', color: 'var(--grey)' }}>
            Active Bracket: [{formatNumber(activeRow.lower, 3)},{' '}
            {formatNumber(activeRow.upper, 3)}] | Width:{' '}
            {formatNumber(activeRow.upper - activeRow.lower, 3)}
          </div>
        )}
      </div>

      <figcaption className="chart-footnote">
        <strong>Epistemic Invariant:</strong> Every value inside{' '}
        <code>[y_lower, y_upper]</code> is observationally equivalent under the maintained
        reporting assumptions. Central point lines and Gaussian fans are suppressed to prevent
        false point-estimate anchoring.
        {denominatorNote ? ` Denominator: ${denominatorNote}.` : ''}
        {sliceSha256 ? ` Slice SHA-256: ${sliceSha256.slice(0, 14)}…` : ''}
      </figcaption>
    </figure>
  )
}
