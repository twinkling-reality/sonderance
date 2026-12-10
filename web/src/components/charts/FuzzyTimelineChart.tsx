import { useMemo } from 'react'
import {
  ordinalToDecimalYear,
  ordinalToIsoDate,
  shortenArk,
} from '../../utils/formatting'
import { ChartReadingCue } from './ChartReadingCue'

export interface FuzzyTimelineItem {
  assertionArk: string
  subjectLabel: string
  predicate: string
  summaryStatement: string
  validEdtf: string
  minStart: number
  maxStart: number
  minEnd: number
  maxEnd: number
  setSemantics?: string
  evidentiaryStatus?: string
  epistemicEffectiveEdtf?: string | null
  versionNumber?: number
}

interface FuzzyTimelineChartProps {
  title: string
  items: FuzzyTimelineItem[]
  onInspectArk: (arkId: string) => void
}

export function FuzzyTimelineChart({
  title,
  items,
  onInspectArk,
}: FuzzyTimelineChartProps) {
  const { minYr, maxYr } = useMemo(() => {
    if (items.length === 0) return { minYr: 1860, maxYr: 2026 }
    let lo = Infinity
    let hi = -Infinity
    for (const it of items) {
      const y1 = ordinalToDecimalYear(it.minStart)
      const y2 =
        it.maxEnd >= 3_000_000
          ? Math.max(y1 + 5, 1990)
          : ordinalToDecimalYear(it.maxEnd)
      lo = Math.min(lo, y1)
      hi = Math.max(hi, y2)
    }
    const span = Math.max(hi - lo, 10)
    return {
      minYr: Math.floor(lo - span * 0.06),
      maxYr: Math.ceil(hi + span * 0.08),
    }
  }, [items])

  const width = 780
  const rowH = 38
  const padLeft = 205
  const padRight = 38
  const padTop = 32
  const padBottom = 42
  const height = padTop + padBottom + Math.max(items.length, 1) * rowH
  const plotW = width - padLeft - padRight

  const yrToPx = (yr: number): number =>
    padLeft + ((yr - minYr) / Math.max(maxYr - minYr, 1e-6)) * plotW

  const ticks = [0, 0.2, 0.4, 0.6, 0.8, 1].map((t) =>
    Math.round(minYr + t * (maxYr - minYr)),
  )

  return (
    <figure className="chart-figure" aria-label={title}>
      <div className="chart-caption-header">
        <div>
          <h3 style={{ margin: 0, fontWeight: 400 }}>{title}</h3>
          <div className="chart-subtitle">
            Quad-temporal proleptic Gregorian 4-bound EDTF intervals separating core duration from
            archival uncertainty
          </div>
        </div>
        <span className="epistemic-tag status-prussian">
          ISO 8601-2:2019 EDTF (Core vs. Set Uncertainty)
        </span>
      </div>

      <ChartReadingCue
        lead="Solid bars show dates confirmed by primary witnesses; shaded ramps or brackets show where surviving records leave start or end dates uncertain."
        detail="Click any row's ARK badge to inspect the verbatim record that dates that event."
      />

      <div className="chart-svg-wrap">
        <svg
          className="chart-svg"
          viewBox={`0 0 ${width} ${height}`}
          role="group"
          aria-label={title}
          data-testid="fuzzy-timeline-chart"
        >
          <title>{title}</title>
          <desc>
            Proleptic Gregorian 4-bound fuzzy timeline separating guaranteed continuous intervals
            from onset/offset uncertainty ramps and discrete ONE_OF_SET brackets.
          </desc>

          {ticks.map((yr, idx) => {
            const px = yrToPx(yr)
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
                  {yr}
                </text>
              </g>
            )
          })}

          {items.map((item, idx) => {
            const cy = padTop + idx * rowH + rowH / 2
            const xMinS = yrToPx(ordinalToDecimalYear(item.minStart))
            const xMaxS = yrToPx(ordinalToDecimalYear(item.maxStart))
            const cappedMaxEnd =
              item.maxEnd >= 3_000_000
                ? maxYr
                : ordinalToDecimalYear(item.maxEnd)
            const cappedMinEnd =
              item.minEnd >= 3_000_000
                ? maxYr
                : ordinalToDecimalYear(item.minEnd)
            const xMinE = yrToPx(cappedMinEnd)
            const xMaxE = yrToPx(cappedMaxEnd)

            const isOneOfSet =
              item.setSemantics === 'ONE_OF_SET' || item.maxStart > item.minEnd
            const isContested =
              item.evidentiaryStatus === 'SINGLE_SOURCE_UNCORROBORATED' ||
              item.evidentiaryStatus === 'CONTESTED_MULTI_PERSPECTIVE'
            const barColor = isContested
              ? 'var(--signal-oxblood)'
              : 'var(--signal-prussian)'

            return (
              <g
                key={`${item.assertionArk}-${idx}`}
                tabIndex={0}
                role="button"
                aria-label={`${item.subjectLabel} (${item.validEdtf}): ${item.summaryStatement}. Click to inspect primary witness.`}
                onClick={() => onInspectArk(item.assertionArk)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault()
                    onInspectArk(item.assertionArk)
                  }
                }}
                style={{ cursor: 'pointer' }}
              >
                <text
                  x={padLeft - 10}
                  y={cy - 2}
                  textAnchor="end"
                  fontSize="10.5"
                  fontWeight="500"
                  fill="var(--ink)"
                >
                  {item.subjectLabel.length > 26
                    ? `${item.subjectLabel.slice(0, 25)}…`
                    : item.subjectLabel}
                </text>
                <text
                  x={padLeft - 10}
                  y={cy + 11}
                  textAnchor="end"
                  fontSize="9.2"
                  fontFamily="var(--font-mono)"
                  fill="var(--grey)"
                >
                  {item.validEdtf.length > 22 ? `${item.validEdtf.slice(0, 21)}…` : item.validEdtf}
                  {item.versionNumber && item.versionNumber > 1 ? ` (v${item.versionNumber})` : ''}
                </text>

                {isOneOfSet ? (
                  <>
                    {/* ONE_OF_SET discrete bracket [a..b] */}
                    <rect
                      x={xMinS}
                      y={cy - 6}
                      width={Math.max(8, xMaxE - xMinS)}
                      height={12}
                      fill="var(--wash-oxblood)"
                      stroke={barColor}
                      strokeWidth="1.4"
                      strokeDasharray="3 2"
                    />
                  </>
                ) : (
                  <>
                    {/* Outer onset/offset uncertainty span [min_start, max_end] */}
                    <rect
                      x={xMinS}
                      y={cy - 4}
                      width={Math.max(5, xMaxE - xMinS)}
                      height={8}
                      fill="var(--wash-prussian)"
                    />
                    {/* Guaranteed active core [max_start, min_end] */}
                    <rect
                      x={xMaxS}
                      y={cy - 6}
                      width={Math.max(5, xMinE - xMaxS)}
                      height={12}
                      fill={barColor}
                      rx={1.5}
                    />
                  </>
                )}

                {(() => {
                  const rightEdge = Math.max(xMaxE, xMinS)
                  const placeLeftOfBar = rightEdge > width - padRight - 96
                  return (
                    <text
                      x={
                        placeLeftOfBar
                          ? Math.max(padLeft + 92, xMinS - 7)
                          : rightEdge + 7
                      }
                      y={cy + 4}
                      textAnchor={placeLeftOfBar ? 'end' : 'start'}
                      fontSize="9.2"
                      fontFamily="var(--font-mono)"
                      fill="var(--grey)"
                    >
                      {shortenArk(item.assertionArk).slice(-14)}
                    </text>
                  )
                })()}
              </g>
            )
          })}
        </svg>
      </div>

      <figcaption className="chart-footnote">
        Solid bars span the guaranteed continuous core{' '}
        <code>
          [{items[0] ? ordinalToIsoDate(items[0].maxStart) : 'max_start'} ..{' '}
          {items[0] ? ordinalToIsoDate(items[0].minEnd) : 'min_end'}]
        </code>
        ; washed shoulders depict EDTF onset/offset imprecision; dashed brackets indicate
        Level-2 <code>ONE_OF_SET</code> archival uncertainty. Click any interval to open its
        primary witness in the split-screen drawer.
      </figcaption>
    </figure>
  )
}
