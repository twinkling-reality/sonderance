import { useMemo, useState } from 'react'
import type {
  ForecastQuantileIntervalItem,
  RollingOriginScorecardItem,
} from '../../api/types'
import { formatNumber, shortenArk, shortenHash } from '../../utils/formatting'
import { ChartReadingCue } from './ChartReadingCue'

interface QuantileDotplotChartProps {
  title: string
  intervals: ForecastQuantileIntervalItem[]
  scorecard?: RollingOriginScorecardItem | null
  preregistrationSha256?: string | null
  forecastArk?: string | null
  denominatorNote?: string | null
  onInspectArk?: (arkId: string) => void
}

/**
 * Piecewise-linear interpolation of k equiprobable quantile dots p_i = (i - 0.5)/k
 * from verified backend quantile knots (q025, q10, q25, q50, q75, q90, q975)
 * per Kay, Kola, Hullman, & Munson (CHI 2016).
 */
function interpolateEquiprobableDots(
  iv: ForecastQuantileIntervalItem,
  dotCount: 20 | 50,
): number[] {
  const knots: ReadonlyArray<[number, number]> = [
    [0.025, iv.q025],
    [0.1, iv.q10],
    [0.25, iv.q25],
    [0.5, iv.q50],
    [0.75, iv.q75],
    [0.9, iv.q90],
    [0.975, iv.q975],
  ]

  const dots: number[] = []
  for (let i = 1; i <= dotCount; i += 1) {
    const p = (i - 0.5) / dotCount
    if (p <= knots[0][0]) {
      dots.push(knots[0][1])
    } else if (p >= knots[knots.length - 1][0]) {
      dots.push(knots[knots.length - 1][1])
    } else {
      for (let k = 0; k < knots.length - 1; k += 1) {
        const [p0, v0] = knots[k]
        const [p1, v1] = knots[k + 1]
        if (p >= p0 && p <= p1) {
          const t = (p - p0) / Math.max(p1 - p0, 1e-9)
          dots.push(v0 + t * (v1 - v0))
          break
        }
      }
    }
  }
  return dots
}

export function QuantileDotplotChart({
  title,
  intervals,
  scorecard,
  preregistrationSha256,
  forecastArk,
  denominatorNote,
  onInspectArk,
}: QuantileDotplotChartProps) {
  const [dotResolution, setDotResolution] = useState<20 | 50>(20)
  const [selectedStep, setSelectedStep] = useState<number>(0)

  const stepDots = useMemo(
    () =>
      intervals.map((iv) => ({
        iv,
        dots: interpolateEquiprobableDots(iv, dotResolution),
      })),
    [intervals, dotResolution],
  )

  const { minVal, maxVal } = useMemo(() => {
    if (intervals.length === 0) return { minVal: 0, maxVal: 100 }
    let lo = Infinity
    let hi = -Infinity
    for (const iv of intervals) {
      if (iv.q025 < lo) lo = iv.q025
      if (iv.q975 > hi) hi = iv.q975
    }
    const span = Math.max(hi - lo, 1)
    return {
      minVal: Math.max(0, lo - span * 0.1),
      maxVal: hi + span * 0.12,
    }
  }, [intervals])

  const width = 760
  const height = 310
  const padLeft = 64
  const padRight = 36
  const padTop = 32
  const padBottom = 52
  const plotW = width - padLeft - padRight
  const plotH = height - padTop - padBottom

  const xToPx = (v: number): number =>
    padLeft + ((v - minVal) / Math.max(maxVal - minVal, 1e-9)) * plotW

  const xTicks = [0, 0.25, 0.5, 0.75, 1].map((t) => minVal + t * (maxVal - minVal))

  return (
    <figure className="chart-figure" aria-label={title}>
      <div className="chart-caption-header">
        <div>
          <h3 style={{ margin: 0, fontWeight: 400 }}>{title}</h3>
          <div className="chart-subtitle">
            Discrete equiprobable frequency quantile dotplot (Kay et al. 2016) passing all 5 forecast
            eligibility gates
          </div>
        </div>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.35rem', alignItems: 'center' }}>
          <button
            type="button"
            className={
              dotResolution === 20 ? 'btn btn-primary btn-compact' : 'btn btn-compact'
            }
            onClick={() => setDotResolution(20)}
          >
            20 Dots (5% each)
          </button>
          <button
            type="button"
            className={
              dotResolution === 50 ? 'btn btn-primary btn-compact' : 'btn btn-compact'
            }
            onClick={() => setDotResolution(50)}
          >
            50 Dots (2% each)
          </button>
          {forecastArk && onInspectArk && (
            <button
              type="button"
              className="citation-badge"
              data-testid="citation-badge"
              onClick={() => onInspectArk(forecastArk)}
            >
              {shortenArk(forecastArk)}
            </button>
          )}
        </div>
      </div>

      <ChartReadingCue
        tone="sage"
        lead={`Imagine ${dotResolution} equally likely futures — each dot is a ${(100 / dotResolution).toFixed(0)}% chance.`}
        detail="Only series that pass all 5 Forecast Eligibility Gates unlock discrete frequency dotplots; highlighted blue dots span the central 80% range."
      />

      <div className="chart-svg-wrap">
        <svg
          className="chart-svg"
          viewBox={`0 0 ${width} ${height}`}
          role="group"
          aria-label={title}
          data-testid="quantile-dotplot"
        >
          <title>{title}</title>
          <desc>
            Discrete {dotResolution}-dot equiprobable predictive quantile distributions across
            forecast horizons h+1 through h+{intervals.length}.
          </desc>

          {/* Vertical quantitative gridlines */}
          {xTicks.map((xt, idx) => {
            const px = xToPx(xt)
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
                  {formatNumber(xt, 1)}
                </text>
              </g>
            )
          })}

          {stepDots.map(({ iv, dots }, rowIdx) => {
            const rowH = plotH / Math.max(stepDots.length, 1)
            const baseY = padTop + rowH * (rowIdx + 1) - 10
            const binWidthPx = 11
            const binCounts = new Map<number, number>()
            const isSelected = rowIdx === selectedStep

            return (
              <g
                key={iv.horizon_step}
                tabIndex={0}
                role="group"
                aria-label={`Horizon h+${iv.horizon_step}: 95% predictive interval ${formatNumber(iv.q025, 1)} to ${formatNumber(iv.q975, 1)}, median ${formatNumber(iv.q50, 1)}`}
                onMouseEnter={() => setSelectedStep(rowIdx)}
                onFocus={() => setSelectedStep(rowIdx)}
                onClick={() => setSelectedStep(rowIdx)}
                style={{ cursor: 'pointer' }}
              >
                <line
                  x1={padLeft}
                  y1={baseY + 4}
                  x2={width - padRight}
                  y2={baseY + 4}
                  stroke="var(--rule-strong)"
                  strokeWidth="1"
                />
                {/* 80% interval bar under dots */}
                <line
                  x1={xToPx(iv.q10)}
                  y1={baseY + 4}
                  x2={xToPx(iv.q90)}
                  y2={baseY + 4}
                  stroke="var(--signal-prussian)"
                  strokeWidth="3"
                />
                <text
                  x={padLeft - 10}
                  y={baseY - 4}
                  textAnchor="end"
                  fontSize="12"
                  fontWeight={isSelected ? '600' : '400'}
                  fill="var(--ink)"
                >
                  h+{iv.horizon_step}
                </text>

                {dots.map((dVal, dIdx) => {
                  const rawX = xToPx(dVal)
                  const binKey = Math.round(rawX / binWidthPx)
                  const stackOrder = binCounts.get(binKey) ?? 0
                  binCounts.set(binKey, stackOrder + 1)
                  const radius = dotResolution === 20 ? 4.4 : 3.2
                  const cy = baseY - radius - stackOrder * (radius * 2.15)
                  const inCentral80 = dVal >= iv.q10 && dVal <= iv.q90
                  return (
                    <circle
                      key={dIdx}
                      cx={binKey * binWidthPx}
                      cy={Math.max(padTop + 4, cy)}
                      r={radius}
                      fill={
                        inCentral80
                          ? 'var(--signal-prussian)'
                          : 'var(--grey)'
                      }
                      fillOpacity={inCentral80 ? 1 : 0.55}
                      stroke="var(--bg-elevated)"
                      strokeWidth="0.8"
                    />
                  )
                })}
              </g>
            )
          })}
        </svg>
      </div>

      {scorecard && (
        <div
          className="folio-panel-subtle"
          style={{ marginTop: '0.75rem', marginBottom: 0, padding: '0.75rem 1rem' }}
          aria-label="Rolling-Origin Cross-Validation Scorecard"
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
            <div>
              <strong>Candidate CRPS:</strong>{' '}
              <span className="mono">{scorecard.candidate_crps.toFixed(3)}</span>
            </div>
            <div>
              <strong>Seasonal Naive CRPS:</strong>{' '}
              <span className="mono">{scorecard.seasonal_naive_crps.toFixed(3)}</span>
            </div>
            <div>
              <strong>Drift Baseline CRPS:</strong>{' '}
              <span className="mono">{scorecard.drift_crps.toFixed(3)}</span>
            </div>
            <div>
              <strong>80% / 95% Coverage:</strong>{' '}
              <span className="mono">
                {(scorecard.empirical_coverage_80 * 100).toFixed(1)}% /{' '}
                {(scorecard.empirical_coverage_95 * 100).toFixed(1)}%
              </span>
            </div>
            {preregistrationSha256 && (
              <div>
                <strong>Pre-Reg SHA-256:</strong>{' '}
                <code>{shortenHash(preregistrationSha256, 10)}</code>
              </div>
            )}
          </div>
        </div>
      )}

      <figcaption className="chart-footnote">
        Each circle represents a 1-in-{dotResolution} (
        {(100 / dotResolution).toFixed(0)}%) equiprobable outcome under zero-lookahead rolling-origin
        calibration. Highlighted dots lie inside the central 80% interval <code>[q10, q90]</code>.
        {denominatorNote ? ` Denominator: ${denominatorNote}.` : ''}
      </figcaption>
    </figure>
  )
}
