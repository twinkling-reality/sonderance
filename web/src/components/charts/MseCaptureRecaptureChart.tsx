import { useMemo, useState } from 'react'
import { formatNumber, shortenArk } from '../../utils/formatting'
import type { MseEpisodeBracket } from '../../utils/mseBrackets'
import { ChartReadingCue } from './ChartReadingCue'

interface MseCaptureRecaptureChartProps {
  title?: string
  episodes: MseEpisodeBracket[]
  selectedModel?: string | null
  selectionCriterion?: string | null
  bmaWeights?: Record<string, number> | null
  bmaInclusionProbabilities?: Record<string, number> | null
  betweenModelVarianceShare?: number | null
  runArk?: string | null
  datasetArk?: string | null
  onInspectArk?: (arkId: string) => void
}

export function MseCaptureRecaptureChart({
  title = 'HRDAG Capture-Recapture (MSE) Observed vs. Bounded Dark-Figure Casualty Intervals',
  episodes,
  selectedModel,
  selectionCriterion,
  bmaWeights,
  bmaInclusionProbabilities,
  betweenModelVarianceShare,
  runArk,
  datasetArk,
  onInspectArk,
}: MseCaptureRecaptureChartProps) {
  const [selectedIdx, setSelectedIdx] = useState<number>(Math.max(0, episodes.length - 1))

  const topBmaWeights = useMemo(() => {
    if (!bmaWeights) return []
    return Object.entries(bmaWeights)
      .filter(([, w]) => typeof w === 'number' && w > 0.005)
      .sort((a, b) => b[1] - a[1])
      .slice(0, 4)
  }, [bmaWeights])

  const topPips = useMemo(() => {
    if (!bmaInclusionProbabilities) return []
    return Object.entries(bmaInclusionProbabilities)
      .filter(([, p]) => typeof p === 'number' && p >= 0.15)
      .sort((a, b) => b[1] - a[1])
      .slice(0, 4)
  }, [bmaInclusionProbabilities])

  const maxX = useMemo(() => {
    let hi = 20
    for (const ep of episodes) {
      hi = Math.max(hi, ep.ciUpper, ep.totalEstimate, ep.nObserved)
    }
    return hi * 1.12
  }, [episodes])

  const width = 760
  const rowH = 52
  const padLeft = 228
  const padRight = 74
  const padTop = 34
  const padBottom = 46
  const height = padTop + padBottom + Math.max(episodes.length, 1) * rowH
  const plotW = width - padLeft - padRight

  const xToPx = (val: number): number =>
    padLeft + (Math.max(0, val) / Math.max(maxX, 1)) * plotW

  const ticks = [0, 0.25, 0.5, 0.75, 1].map((t) => Math.round(t * maxX))
  const active = episodes[selectedIdx] ?? episodes[0] ?? null

  return (
    <figure
      className="chart-figure"
      aria-label={title}
      data-testid="mse-capture-recapture-chart"
    >
      <div className="chart-caption-header">
        <div>
          <h3 style={{ margin: 0 }}>{title}</h3>
          <div className="chart-subtitle">
            Observed multi-list archival counts compared against bounded HRDAG capture-recapture
            dark-figure prevalence intervals [ci_lower, ci_upper]
          </div>
        </div>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.35rem', alignItems: 'center' }}>
          {selectedModel && (
            <span className="epistemic-tag status-prussian">
              {selectionCriterion === 'bma' ? 'BMA Ensemble' : 'Model'}: {selectedModel}
            </span>
          )}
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
              Lists {shortenArk(datasetArk)}
            </button>
          )}
        </div>
      </div>

      <ChartReadingCue
        tone="oxblood"
        lead="Green bars show people named across surviving lists; crimson brackets bound how many were missed by all lists."
        detail="Bayesian Model Averaging (BMA) averages across identifiable pairwise log-linear graphs so model-selection uncertainty is included directly inside the 95% credible interval."
      />

      <div className="chart-svg-wrap">
        <svg className="chart-svg" viewBox={`0 0 ${width} ${height}`} role="group" aria-label={title}>
          <title>{title}</title>
          <desc>
            Horizontal interval chart contrasting observed multi-list counts against bounded
            capture-recapture 95% dark-figure prevalence intervals.
          </desc>

          {ticks.map((tv, idx) => {
            const px = xToPx(tv)
            return (
              <g key={idx}>
                <line
                  x1={px}
                  y1={padTop}
                  x2={px}
                  y2={height - padBottom}
                  stroke="var(--rule-subtle)"
                  strokeWidth="1"
                />
                <text
                  x={px}
                  y={height - padBottom + 18}
                  textAnchor="middle"
                  fontSize="10"
                  fill="var(--grey)"
                >
                  {tv}
                </text>
              </g>
            )
          })}

          {episodes.map((ep, idx) => {
            const cy = padTop + idx * rowH + rowH / 2
            const xObs = xToPx(ep.nObserved)
            const xLo = xToPx(ep.ciLower)
            const xHi = xToPx(ep.ciUpper)
            const isSel = idx === selectedIdx
            const isPooled = ep.label.toLowerCase().includes('pooled')

            return (
              <g
                key={`${ep.label}-${idx}`}
                tabIndex={0}
                role="group"
                aria-label={`${ep.label}: observed ${ep.nObserved}, bounded 95% prevalence interval ${ep.ciLower.toFixed(1)} to ${ep.ciUpper.toFixed(1)}`}
                onMouseEnter={() => setSelectedIdx(idx)}
                onFocus={() => setSelectedIdx(idx)}
                onClick={() => {
                  setSelectedIdx(idx)
                  if (runArk && onInspectArk) onInspectArk(runArk)
                }}
                style={{ cursor: 'pointer' }}
              >
                <rect
                  x={4}
                  y={cy - rowH / 2 + 4}
                  width={width - 8}
                  height={rowH - 8}
                  fill={isSel ? 'var(--bg-subtle)' : 'transparent'}
                />

                <text
                  x={padLeft - 12}
                  y={cy + 4}
                  textAnchor="end"
                  fontSize="11"
                  fill={isSel ? 'var(--ink)' : 'var(--grey)'}
                >
                  {ep.label.slice(0, 34)}
                </text>

                {/* Observed Multi-List Count Bar */}
                <rect
                  x={padLeft}
                  y={cy - 9}
                  width={Math.max(2, xObs - padLeft)}
                  height={18}
                  fill={isPooled ? 'var(--signal-prussian)' : 'var(--signal-sage)'}
                  fillOpacity="0.34"
                  stroke={isPooled ? 'var(--signal-prussian)' : 'var(--signal-sage)'}
                  strokeWidth="1.2"
                />

                {/* Dark-Figure Bounded Prevalence Interval [ciLower, ciUpper] */}
                <rect
                  x={xLo}
                  y={cy - 6}
                  width={Math.max(4, xHi - xLo)}
                  height={12}
                  fill="var(--wash-oxblood)"
                  stroke="var(--signal-oxblood)"
                  strokeWidth={isSel ? 1.8 : 1.2}
                />
                {/* Interval Caps */}
                <rect x={xLo - 1.5} y={cy - 10} width={3} height={20} fill="var(--signal-oxblood)" />
                <rect x={xHi - 1.5} y={cy - 10} width={3} height={20} fill="var(--signal-oxblood)" />

                <text
                  x={Math.min(width - 66, xHi + 8)}
                  y={cy + 4}
                  fontSize="9.8"
                  fill="var(--ink)"
                >
                  [{Math.round(ep.ciLower)}, {Math.round(ep.ciUpper)}]
                </text>
              </g>
            )
          })}

          {/* Legend left-aligned with generous right margin inside 760px viewBox */}
          <g transform="translate(16, 14)">
            <rect
              x="0"
              y="-8"
              width="14"
              height="10"
              fill="var(--signal-sage)"
              fillOpacity="0.36"
              stroke="var(--signal-sage)"
            />
            <text x="20" y="1" fontSize="10" fill="var(--grey)">
              Observed Unique Records Across Lists
            </text>
            <rect
              x="252"
              y="-8"
              width="18"
              height="10"
              fill="var(--wash-oxblood)"
              stroke="var(--signal-oxblood)"
            />
            <text x="276" y="1" fontSize="10" fill="var(--grey)">
              Bounded 95% Total Prevalence Interval [ci_lower, ci_upper]
            </text>
          </g>
        </svg>
      </div>

      {active && (
        <div className="chart-controls-bar">
          <div>
            <strong>{active.label}</strong> — Observed:{' '}
            <span className="mono">{formatNumber(active.nObserved, 0)}</span> | Dark-Figure Est.:{' '}
            <span className="mono">{formatNumber(active.darkFigureEstimate, 1)}</span> | 95%
            Bounded Prevalence:{' '}
            <span className="mono" style={{ color: 'var(--signal-oxblood)' }}>
              [{formatNumber(active.ciLower, 1)}, {formatNumber(active.ciUpper, 1)}]
            </span>{' '}
            | Completeness:{' '}
            <span className="mono">{(active.completenessEstimate * 100).toFixed(1)}%</span>
          </div>
          {active.listTotals && (
            <div className="mono" style={{ fontSize: '0.74rem', color: 'var(--grey)' }}>
              Lists: Press={active.listTotals.press} | Commission={active.listTotals.commission} |
              Registry={active.listTotals.registry}
            </div>
          )}
        </div>
      )}

      {topBmaWeights.length > 0 && (
        <div
          className="folio-panel-subtle"
          data-testid="mse-bma-posterior-summary"
          style={{ marginTop: '0.55rem', fontSize: '0.78rem', color: 'var(--ink-secondary)' }}
        >
          <strong>BMA Posterior Model Weights:</strong>{' '}
          <span className="mono">
            {topBmaWeights.map(([m, w]) => `${m} (${(w * 100).toFixed(1)}%)`).join(' · ')}
          </span>
          {topPips.length > 0 && (
            <>
              {' '}
              | <strong>Interaction PIPs:</strong>{' '}
              <span className="mono">
                {topPips.map(([k, p]) => `${k}=${(p * 100).toFixed(0)}%`).join(', ')}
              </span>
            </>
          )}
          {typeof betweenModelVarianceShare === 'number' && (
            <>
              {' '}
              | <strong>Model-Selection Variance Share:</strong>{' '}
              <span className="mono">{(betweenModelVarianceShare * 100).toFixed(1)}%</span>
            </>
          )}
        </div>
      )}

      <figcaption className="chart-footnote">
        HRDAG Multiple Systems Estimation (Lum, Price, &amp; Banks 2013) models archival
        under-enumeration from overlap across independent lists via Bayesian Model Averaging
        without equating single-list counts to true total casualties.
      </figcaption>
    </figure>
  )
}
