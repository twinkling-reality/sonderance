import { useMemo, useState } from 'react'
import { formatNumber, shortenArk } from '../../utils/formatting'
import { ChartReadingCue } from './ChartReadingCue'

export interface DualModalityYearRow {
  year: number
  fbi_initial_release_incidents: number
  fbi_supplemental_backfill_incidents?: number
  fbi_initial_coverage_share?: number
  ncvs_estimated_hate_victimizations: number
  ncvs_police_nonreporting_share?: number
  police_to_survey_capture_ratio?: number
  ncvs_se?: number | null
  ncvs_ci95_lower?: number | null
  ncvs_ci95_upper?: number | null
  ncvs_nonreporting_se?: number | null
  ncvs_variance_method?: string | null
}

export interface CensusTaxonomyBreakItem {
  year: number
  edtf?: string
  code: string
  description: string
  comparability_impact?: string
}

interface DualModalityReportingChartProps {
  title?: string
  rows: DualModalityYearRow[]
  taxonomyBreaks: CensusTaxonomyBreakItem[]
  datasetArk?: string | null
  onInspectArk?: (arkId: string) => void
}

export function DualModalityReportingChart({
  title = 'Dual-Modality Reporting Gap (BJS NCVS vs. FBI UCR/NIBRS) & Census Racial-Taxonomy Breaks',
  rows,
  taxonomyBreaks,
  datasetArk,
  onInspectArk,
}: DualModalityReportingChartProps) {
  const sortedRows = useMemo(
    () => [...rows].sort((a, b) => a.year - b.year),
    [rows],
  )
  const sortedBreaks = useMemo(
    () => [...taxonomyBreaks].sort((a, b) => a.year - b.year),
    [taxonomyBreaks],
  )

  const [selectedYearIdx, setSelectedYearIdx] = useState<number>(
    Math.max(0, sortedRows.findIndex((r) => r.year === 2021)),
  )
  const [selectedBreakIdx, setSelectedBreakIdx] = useState<number>(
    Math.max(0, sortedBreaks.findIndex((b) => b.year === 2000)),
  )

  const activeRow = sortedRows[selectedYearIdx] ?? sortedRows[sortedRows.length - 1] ?? null
  const activeBreak = sortedBreaks[selectedBreakIdx] ?? sortedBreaks[0] ?? null

  const avgGapRatio = useMemo(() => {
    if (sortedRows.length === 0) return 0
    const ratios = sortedRows
      .filter((r) => r.fbi_initial_release_incidents > 0)
      .map((r) => r.ncvs_estimated_hate_victimizations / r.fbi_initial_release_incidents)
    return ratios.length > 0 ? ratios.reduce((a, b) => a + b, 0) / ratios.length : 0
  }, [sortedRows])

  const hasNcvsSurveyCi = useMemo(
    () =>
      sortedRows.some(
        (r) =>
          typeof r.ncvs_ci95_lower === 'number' &&
          typeof r.ncvs_ci95_upper === 'number' &&
          r.ncvs_ci95_upper > r.ncvs_ci95_lower,
      ),
    [sortedRows],
  )

  const width = 760
  const topHeight = 274
  const padLeft = 74
  const padRight = 32
  const padTop = 50
  const padBottom = 42
  const plotW = width - padLeft - padRight
  const plotH = topHeight - padTop - padBottom

  const maxY = useMemo(() => {
    let hi = 10000
    for (const r of sortedRows) {
      hi = Math.max(
        hi,
        r.ncvs_estimated_hate_victimizations,
        r.ncvs_ci95_upper ?? 0,
        r.fbi_initial_release_incidents,
        r.fbi_supplemental_backfill_incidents ?? 0,
      )
    }
    return hi * 1.12
  }, [sortedRows])

  const xForYearIdx = (idx: number): number => {
    if (sortedRows.length <= 1) return padLeft + plotW / 2
    return padLeft + (idx / (sortedRows.length - 1)) * plotW
  }

  const yToPx = (val: number): number =>
    padTop + plotH * (1 - Math.max(0, val) / Math.max(maxY, 1))

  const ncvsPath = sortedRows
    .map((r, i) => `${i === 0 ? 'M' : 'L'}${xForYearIdx(i).toFixed(1)},${yToPx(r.ncvs_estimated_hate_victimizations).toFixed(1)}`)
    .join(' ')

  const fbiPath = sortedRows
    .map((r, i) => `${i === 0 ? 'M' : 'L'}${xForYearIdx(i).toFixed(1)},${yToPx(r.fbi_initial_release_incidents).toFixed(1)}`)
    .join(' ')

  // Contiguous polygon segments for 95% BJS NCVS complex-survey confidence ribbon
  const ncvsCiRibbonPaths = useMemo(() => {
    const segments: Array<Array<{ idx: number; lo: number; hi: number }>> = []
    let cur: Array<{ idx: number; lo: number; hi: number }> = []
    for (let i = 0; i < sortedRows.length; i++) {
      const r = sortedRows[i]
      if (
        typeof r.ncvs_ci95_lower === 'number' &&
        typeof r.ncvs_ci95_upper === 'number' &&
        Number.isFinite(r.ncvs_ci95_lower) &&
        Number.isFinite(r.ncvs_ci95_upper) &&
        r.ncvs_ci95_upper > r.ncvs_ci95_lower
      ) {
        cur.push({ idx: i, lo: r.ncvs_ci95_lower, hi: r.ncvs_ci95_upper })
      } else if (cur.length > 0) {
        segments.push(cur)
        cur = []
      }
    }
    if (cur.length > 0) segments.push(cur)

    return segments
      .filter((seg) => seg.length >= 2)
      .map((seg) => {
        const upper = seg
          .map(
            (pt, j) =>
              `${j === 0 ? 'M' : 'L'}${xForYearIdx(pt.idx).toFixed(1)},${yToPx(pt.hi).toFixed(1)}`,
          )
          .join(' ')
        const lower = [...seg]
          .reverse()
          .map(
            (pt) =>
              `L${xForYearIdx(pt.idx).toFixed(1)},${yToPx(pt.lo).toFixed(1)}`,
          )
          .join(' ')
        return `${upper} ${lower} Z`
      })
  }, [sortedRows, maxY])

  // Shaded reporting-gap polygon between BJS NCVS survey prevalence and FBI police-recorded counts
  const gapAreaPath =
    sortedRows.length > 1
      ? `${ncvsPath} ${[...sortedRows]
          .reverse()
          .map((r, revIdx) => {
            const origIdx = sortedRows.length - 1 - revIdx
            return `L${xForYearIdx(origIdx).toFixed(1)},${yToPx(r.fbi_initial_release_incidents).toFixed(1)}`
          })
          .join(' ')} Z`
      : ''

  const yTicks = [0, 0.25, 0.5, 0.75, 1].map((t) => Math.round(t * maxY))

  // Collision-free X-axis year tick selection (>= 46px spacing; prioritizes first, 2021, and last)
  const visibleTickIndices = (() => {
    const selected = new Set<number>()
    const selectedXs: number[] = []
    const minSpacingPx = 46
    const tryAdd = (idx: number) => {
      if (idx < 0 || idx >= sortedRows.length || selected.has(idx)) return
      const px =
        sortedRows.length <= 1
          ? padLeft + plotW / 2
          : padLeft + (idx / (sortedRows.length - 1)) * plotW
      if (selectedXs.some((prevX) => Math.abs(prevX - px) < minSpacingPx)) return
      selected.add(idx)
      selectedXs.push(px)
    }
    tryAdd(0)
    const idx2021 = sortedRows.findIndex((r) => r.year === 2021)
    if (idx2021 >= 0) tryAdd(idx2021)
    tryAdd(sortedRows.length - 1)
    const stride = Math.max(1, Math.ceil(sortedRows.length / 8))
    for (let i = 0; i < sortedRows.length; i += stride) {
      tryAdd(i)
    }
    return selected
  })()

  // Bottom strip: 1870–2024 Census Racial-Taxonomy Regime Discontinuities
  const taxHeight = 114
  const minBreakYear = 1865
  const maxBreakYear = 2026
  const xForBreakYear = (yr: number): number =>
    padLeft + ((yr - minBreakYear) / (maxBreakYear - minBreakYear)) * plotW

  return (
    <figure
      className="chart-figure"
      aria-label={title}
      data-testid="dual-modality-reporting-chart"
    >
      <div className="chart-caption-header">
        <div>
          <h3 style={{ margin: 0 }}>{title}</h3>
          <div className="chart-subtitle">
            BJS NCVS probability-sampled household victimizations (with complex-survey 95% CI
            bands) versus voluntary FBI UCR/NIBRS police-recorded counts, paired with 1870–2022
            U.S. Census racial-taxonomy discontinuities
          </div>
        </div>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.35rem', alignItems: 'center' }}>
          <span className="epistemic-tag status-bounds">
            Mean Survey-to-Police Gap: ~{avgGapRatio.toFixed(1)}×
          </span>
          {hasNcvsSurveyCi && (
            <span className="epistemic-tag status-published">
              95% Taylor Survey CI
            </span>
          )}
          <span className="epistemic-tag status-stale">
            {sortedBreaks.length} Census Taxonomy Breaks (1870–2022)
          </span>
          {datasetArk && onInspectArk && (
            <button
              type="button"
              className="citation-badge witness-span"
              data-testid="citation-badge"
              onClick={() => onInspectArk(datasetArk)}
            >
              Panel {shortenArk(datasetArk)}
            </button>
          )}
        </div>
      </div>

      <ChartReadingCue
        tone="amber"
        lead="The shaded amber expanse is the unreported dark figure between household surveys and police logs."
        detail="The sage envelope around the BJS NCVS line shows design-consistent 95% Taylor-linearized survey uncertainty (pseudostratum/PSU); glide across any year to inspect sampling error alongside FBI police counts."
      />

      {/* Panel 1: Dual-Modality ~30x Reporting Gap SVG */}
      <div className="chart-svg-wrap">
        <svg
          className="chart-svg"
          viewBox={`0 0 ${width} ${topHeight}`}
          role="group"
          aria-label="BJS NCVS vs FBI UCR/NIBRS annual count gap"
        >
          <title>Dual-Modality BJS NCVS vs FBI UCR/NIBRS Reporting Gap</title>
          <desc>
            Compares annual BJS National Crime Victimization Survey household hate victimizations
            and complex-survey 95% confidence bands against police-recorded FBI UCR/NIBRS
            incidents, highlighting the shaded unreported gap and 2021 NIBRS participation drop.
          </desc>

          {yTicks.map((tv, idx) => {
            const py = yToPx(tv)
            return (
              <g key={idx}>
                <line
                  x1={padLeft}
                  y1={py}
                  x2={width - padRight}
                  y2={py}
                  stroke="var(--rule-subtle)"
                  strokeWidth="1"
                />
                <text
                  x={padLeft - 8}
                  y={py + 4}
                  textAnchor="end"
                  fontSize="10"
                  fill="var(--grey)"
                >
                  {tv >= 1000 ? `${Math.round(tv / 1000)}k` : String(tv)}
                </text>
              </g>
            )
          })}

          {gapAreaPath && (
            <path d={gapAreaPath} fill="var(--signal-amber)" fillOpacity="0.11" />
          )}

          {ncvsCiRibbonPaths.map((ribbonD, segIdx) => (
            <path
              key={`ncvs-ci-ribbon-${segIdx}`}
              d={ribbonD}
              fill="var(--signal-sage)"
              fillOpacity="0.18"
              data-testid="ncvs-survey-ci-ribbon"
            />
          ))}

          {ncvsPath && (
            <path
              d={ncvsPath}
              fill="none"
              stroke="var(--signal-sage)"
              strokeWidth="2.4"
              strokeLinejoin="round"
            />
          )}

          {fbiPath && (
            <path
              d={fbiPath}
              fill="none"
              stroke="var(--signal-oxblood)"
              strokeWidth="2.4"
              strokeLinejoin="round"
            />
          )}

          {/* Mid-chart gap annotation */}
          {sortedRows.length > 2 && (
            <text
              x={padLeft + plotW * 0.45}
              y={padTop + plotH * 0.56}
              textAnchor="middle"
              fontSize="11"
              fill="var(--signal-amber)"
            >
              Unreported &amp; Unclassified Dark Gap (~{avgGapRatio.toFixed(0)}× ratio)
            </text>
          )}

          {sortedRows.map((r, idx) => {
            const cx = xForYearIdx(idx)
            const yNcvs = yToPx(r.ncvs_estimated_hate_victimizations)
            const yFbi = yToPx(r.fbi_initial_release_incidents)
            const isSelected = idx === selectedYearIdx
            const is2021 = r.year === 2021
            const showTick = visibleTickIndices.has(idx)
            const laneW = plotW / Math.max(sortedRows.length, 1)

            return (
              <g
                key={r.year}
                tabIndex={0}
                role="button"
                aria-label={`${r.year}: BJS NCVS ${r.ncvs_estimated_hate_victimizations.toLocaleString('en-US')} victimizations vs FBI UCR/NIBRS ${r.fbi_initial_release_incidents.toLocaleString('en-US')} recorded incidents`}
                onMouseEnter={() => setSelectedYearIdx(idx)}
                onFocus={() => setSelectedYearIdx(idx)}
                onClick={() => {
                  setSelectedYearIdx(idx)
                  if (datasetArk && onInspectArk) onInspectArk(datasetArk)
                }}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault()
                    setSelectedYearIdx(idx)
                  }
                }}
                style={{ cursor: 'pointer' }}
              >
                <rect
                  x={cx - laneW / 2}
                  y={padTop}
                  width={Math.max(12, laneW)}
                  height={plotH}
                  fill="transparent"
                />
                {(isSelected || is2021) && (
                  <line
                    x1={cx}
                    y1={padTop}
                    x2={cx}
                    y2={topHeight - padBottom}
                    stroke={is2021 ? 'var(--signal-oxblood)' : 'var(--chart-crosshair)'}
                    strokeWidth={isSelected ? '1.4' : '1'}
                    strokeDasharray="4 3"
                  />
                )}
                <circle
                  cx={cx}
                  cy={yNcvs}
                  r={isSelected ? 5.2 : 3}
                  fill="var(--signal-sage)"
                  stroke="var(--bg-elevated)"
                  strokeWidth={isSelected ? 1.5 : 0}
                />
                <circle
                  cx={cx}
                  cy={yFbi}
                  r={isSelected ? 5.2 : 3}
                  fill="var(--signal-oxblood)"
                  stroke="var(--bg-elevated)"
                  strokeWidth={isSelected ? 1.5 : 0}
                />
                {is2021 && (
                  <text
                    x={cx - 6}
                    y={padTop - 9}
                    textAnchor="end"
                    fontSize="9.5"
                    fill="var(--signal-oxblood)"
                  >
                    2021 NIBRS 64.8% Cov
                  </text>
                )}
                {showTick && (
                  <text
                    x={cx}
                    y={topHeight - padBottom + 18}
                    textAnchor="middle"
                    fontSize="10"
                    fill={isSelected ? 'var(--ink)' : 'var(--grey)'}
                  >
                    {r.year}
                  </text>
                )}
              </g>
            )
          })}

          {/* Legend cleanly in top lane (y=14, 24px above 2021 NIBRS callout at y=41) */}
          <g transform={`translate(${padLeft + 4}, 14)`}>
            <line x1="0" y1="0" x2="18" y2="0" stroke="var(--signal-sage)" strokeWidth="2.4" />
            <text x="24" y="4" fontSize="10.2" fill="var(--ink)">
              BJS NCVS Household Survey (Independent of Police)
            </text>
            <line x1="340" y1="0" x2="358" y2="0" stroke="var(--signal-oxblood)" strokeWidth="2.4" />
            <text x="364" y="4" fontSize="10.2" fill="var(--ink)">
              FBI UCR / NIBRS Police-Recorded Counts
            </text>
          </g>
        </svg>
      </div>

      {/* Panel 2: 1870–2022 U.S. Census Racial-Taxonomy Regime Discontinuities Strip */}
      <div className="chart-svg-wrap" style={{ marginTop: '0.5rem' }}>
        <svg
          className="chart-svg"
          viewBox={`0 0 ${width} ${taxHeight}`}
          role="group"
          aria-label="1870 to 2022 U.S. Census racial taxonomy regime breaks"
          data-testid="census-taxonomy-breaks-strip"
        >
          <title>U.S. Census Racial-Taxonomy Regime Discontinuities (1870–2022)</title>
          <line
            x1={padLeft}
            y1={56}
            x2={width - padRight}
            y2={56}
            stroke="var(--rule-strong)"
            strokeWidth="1.5"
          />
          <text x={padLeft} y={20} fontSize="10.5" fill="var(--grey)">
            U.S. Census Racial-Category &amp; FIPS Denominator Regime Breaks (1870–2022)
          </text>

          {sortedBreaks.map((brk, idx) => {
            const bx = xForBreakYear(brk.year)
            const isSel = idx === selectedBreakIdx
            const staggerY = idx % 2 === 0 ? 40 : 82
            const shortTag =
              brk.year === 1870
                ? '1870 Chinese/Indian'
                : brk.year === 1930
                  ? '1930 Mexican'
                  : brk.year === 1940
                    ? '1940 Removed'
                    : brk.year === 1960
                      ? '1960 Self-Enum'
                      : brk.year === 1977
                        ? '1977 OMB-15'
                        : brk.year === 2000
                          ? '2000 Multirace'
                          : brk.year === 2020
                            ? '2020 DAS DP'
                            : `${brk.year} CT FIPS`
            return (
              <g
                key={brk.code}
                tabIndex={0}
                role="button"
                aria-label={`${brk.year} Census break ${brk.code}: ${brk.description}`}
                onFocus={() => setSelectedBreakIdx(idx)}
                onClick={() => setSelectedBreakIdx(idx)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault()
                    setSelectedBreakIdx(idx)
                  }
                }}
                style={{ cursor: 'pointer' }}
              >
                <line
                  x1={bx}
                  y1={46}
                  x2={bx}
                  y2={66}
                  stroke={isSel ? 'var(--signal-oxblood)' : 'var(--signal-prussian)'}
                  strokeWidth={isSel ? '2.4' : '1.6'}
                />
                <circle
                  cx={bx}
                  cy={56}
                  r={isSel ? 5 : 3.5}
                  fill={isSel ? 'var(--signal-oxblood)' : 'var(--signal-prussian)'}
                />
                <text
                  x={Math.min(width - padRight - 28, Math.max(padLeft + 28, bx))}
                  y={staggerY}
                  textAnchor="middle"
                  fontSize="9.5"
                  fill={isSel ? 'var(--ink)' : 'var(--grey)'}
                >
                  {shortTag}
                </text>
              </g>
            )
          })}
        </svg>
      </div>

      <div className="chart-controls-bar">
        {activeRow && (
          <div style={{ fontSize: '0.8rem' }}>
            <strong className="mono">{activeRow.year}</strong> — BJS NCVS:{' '}
            <span className="mono" style={{ color: 'var(--signal-sage)' }}>
              {Math.round(activeRow.ncvs_estimated_hate_victimizations).toLocaleString('en-US')}
            </span>
            {typeof activeRow.ncvs_se === 'number' &&
              activeRow.ncvs_se > 0 &&
              typeof activeRow.ncvs_ci95_lower === 'number' &&
              typeof activeRow.ncvs_ci95_upper === 'number' && (
                <span className="mono" style={{ color: 'var(--grey)' }}>
                  {' '}
                  (±{Math.round(activeRow.ncvs_se).toLocaleString('en-US')}; 95% CI [
                  {Math.round(activeRow.ncvs_ci95_lower).toLocaleString('en-US')}–
                  {Math.round(activeRow.ncvs_ci95_upper).toLocaleString('en-US')}])
                </span>
              )}{' '}
            vs. FBI UCR/NIBRS:{' '}
            <span className="mono" style={{ color: 'var(--signal-oxblood)' }}>
              {Math.round(activeRow.fbi_initial_release_incidents).toLocaleString('en-US')}
            </span>{' '}
            (Ratio:{' '}
            <span className="mono">
              {formatNumber(
                activeRow.ncvs_estimated_hate_victimizations /
                  Math.max(1, activeRow.fbi_initial_release_incidents),
                1,
              )}
              ×
            </span>
            {typeof activeRow.ncvs_police_nonreporting_share === 'number' &&
              `, Unreported to Police: ${Math.round(activeRow.ncvs_police_nonreporting_share * 100)}%${
                typeof activeRow.ncvs_nonreporting_se === 'number' &&
                activeRow.ncvs_nonreporting_se > 0
                  ? ` ±${(activeRow.ncvs_nonreporting_se * 100).toFixed(1)}pp`
                  : ''
              }`}
            )
          </div>
        )}
      </div>

      {activeBreak && (
        <div className="legal-divergence-callout" style={{ marginTop: '0.6rem' }}>
          <strong className="mono">
            {activeBreak.year} [{activeBreak.code}]
          </strong>
          : {activeBreak.description}
        </div>
      )}

      <figcaption className="chart-footnote">
        Observed FBI UCR/NIBRS counts capture only a small fraction of household hate
        victimizations measured independently by BJS NCVS; longitudinal rates across Census
        decades cannot be chained naively across racial-category and differential-privacy regime
        breaks.
      </figcaption>
    </figure>
  )
}
