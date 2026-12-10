import { useMemo, useState } from 'react'
import { formatNumber, shortenArk } from '../../utils/formatting'
import { ChartReadingCue } from './ChartReadingCue'

export interface CountyLisaUnitItem {
  unit_id: string
  county_fips?: string
  county_name?: string
  value: number
  z_deviation?: number
  spatial_lag?: number
  local_i: number
  p_value_fdr_bh: number
  cluster: string
}

export interface CountySpatialMoranPayload {
  morans_i: number
  expected_i: number
  z_score?: number
  p_value_permutation?: number
  p_value_normal?: number
  fdr_alpha?: number
  cluster_counts: Record<string, number>
  lisa_units: CountyLisaUnitItem[]
}

interface CountySpatialMoranPanelProps {
  title: string
  summary: CountySpatialMoranPayload
  disclaimer?: string | null
  runArk?: string | null
  datasetArk?: string | null
  onInspectArk?: (arkId: string) => void
}

const CLUSTER_COLORS: Record<string, string> = {
  HIGH_HIGH: 'var(--signal-oxblood)',
  LOW_LOW: 'var(--signal-prussian)',
  HIGH_LOW: 'var(--signal-amber)',
  LOW_HIGH: 'var(--signal-sage)',
  NOT_SIGNIFICANT: 'var(--grey)',
}

const CLUSTER_LABELS: Record<string, string> = {
  HIGH_HIGH: 'High-High Cluster',
  LOW_LOW: 'Low-Low Cluster',
  HIGH_LOW: 'High-Low Outlier',
  LOW_HIGH: 'Low-High Outlier',
  NOT_SIGNIFICANT: 'Not Significant (BH-FDR)',
}

const PAGE_SIZE = 12

export function CountySpatialMoranPanel({
  title,
  summary,
  disclaimer,
  runArk,
  datasetArk,
  onInspectArk,
}: CountySpatialMoranPanelProps) {
  const [clusterFilter, setClusterFilter] = useState<string>('ALL')
  const [searchQuery, setSearchQuery] = useState<string>('')
  const [page, setPage] = useState<number>(0)

  const units = summary.lisa_units

  const defaultFocusId = useMemo(() => {
    const significant = units.find((u) => u.cluster !== 'NOT_SIGNIFICANT')
    return significant?.unit_id ?? units[0]?.unit_id ?? ''
  }, [units])

  const [selectedUnitId, setSelectedUnitId] = useState<string>('')
  const effectiveSelectedId =
    units.some((u) => u.unit_id === selectedUnitId)
      ? selectedUnitId
      : defaultFocusId

  const focusedUnit = useMemo(
    () => units.find((u) => u.unit_id === effectiveSelectedId) ?? units[0] ?? null,
    [units, effectiveSelectedId],
  )

  const filteredUnits = useMemo(() => {
    const q = searchQuery.trim().toLowerCase()
    return units
      .filter((u) => {
        if (clusterFilter !== 'ALL' && u.cluster !== clusterFilter) return false
        if (!q) return true
        const hay = `${u.county_name ?? ''} ${u.county_fips ?? u.unit_id} ${u.cluster}`.toLowerCase()
        return hay.includes(q)
      })
      .sort((a, b) => Math.abs(b.local_i) - Math.abs(a.local_i))
  }, [units, clusterFilter, searchQuery])

  const totalPages = Math.max(1, Math.ceil(filteredUnits.length / PAGE_SIZE))
  const safePage = Math.min(page, totalPages - 1)
  const pageUnits = filteredUnits.slice(
    safePage * PAGE_SIZE,
    safePage * PAGE_SIZE + PAGE_SIZE,
  )

  // Moran Scatterplot (z_deviation vs spatial_lag) geometry
  const width = 760
  const height = 310
  const padL = 68
  const padR = 36
  const padT = 26
  const padB = 46
  const plotW = width - padL - padR
  const plotH = height - padT - padB

  const scatterBounds = useMemo(() => {
    const xs = units.map((u) =>
      typeof u.z_deviation === 'number' ? u.z_deviation : u.value,
    )
    const ys = units.map((u) =>
      typeof u.spatial_lag === 'number' ? u.spatial_lag : u.local_i,
    )
    const minX = Math.min(-0.5, ...xs)
    const maxX = Math.max(0.5, ...xs)
    const minY = Math.min(-0.5, ...ys)
    const maxY = Math.max(0.5, ...ys)
    const padX = (maxX - minX) * 0.1
    const padY = (maxY - minY) * 0.12
    return {
      loX: minX - padX,
      hiX: maxX + padX,
      loY: minY - padY,
      hiY: maxY + padY,
    }
  }, [units])

  const scaleX = (x: number) =>
    padL +
    ((x - scatterBounds.loX) / Math.max(1e-9, scatterBounds.hiX - scatterBounds.loX)) *
      plotW
  const scaleY = (y: number) =>
    padT +
    plotH *
      (1 -
        (y - scatterBounds.loY) /
          Math.max(1e-9, scatterBounds.hiY - scatterBounds.loY))

  const zeroX = scaleX(0)
  const zeroY = scaleY(0)

  // Regression slope line y = Moran's I * x clamped to plot bounds
  const slopeLine = useMemo(() => {
    const x1 = scatterBounds.loX
    const x2 = scatterBounds.hiX
    const y1 = Math.max(
      scatterBounds.loY,
      Math.min(scatterBounds.hiY, summary.morans_i * x1),
    )
    const y2 = Math.max(
      scatterBounds.loY,
      Math.min(scatterBounds.hiY, summary.morans_i * x2),
    )
    return { x1, y1, x2, y2 }
  }, [scatterBounds, summary.morans_i])

  return (
    <figure
      className="chart-figure"
      aria-label={title}
      data-testid="county-spatial-moran-panel"
    >
      <div className="chart-caption-header">
        <div>
          <h3 style={{ margin: 0, fontWeight: 400 }}>{title}</h3>
          <div className="chart-subtitle">
            Global Moran’s I = {summary.morans_i.toFixed(3)} (E[I] ={' '}
            {summary.expected_i.toFixed(3)}
            {typeof summary.z_score === 'number'
              ? `, z = ${summary.z_score.toFixed(2)}`
              : ''}
            {typeof summary.p_value_permutation === 'number'
              ? `, perm p = ${summary.p_value_permutation.toFixed(3)}`
              : ''}
            ) across {units.length} counties with BH-FDR α ={' '}
            {(summary.fdr_alpha ?? 0.05).toFixed(2)}
          </div>
        </div>
        <div
          style={{
            display: 'flex',
            flexWrap: 'wrap',
            gap: '0.35rem',
            alignItems: 'center',
          }}
        >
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
        tone="prussian"
        lead="Upper-right counties (High-High) have elevated stabilized rates surrounded by elevated neighbors."
        detail="Click or hover any county dot to inspect its Empirical Bayes rate and BH-FDR significance — aggregate ecological measure only."
      />

      {/* Moran Scatterplot SVG */}
      <div className="chart-svg-wrap">
        <svg
          className="chart-svg"
          viewBox={`0 0 ${width} ${height}`}
          role="group"
          data-testid="county-moran-scatter-svg"
          aria-label={`Moran scatterplot across ${units.length} counties showing standardized Empirical Bayes rate versus spatial lag`}
        >
          <title>{title} — Moran Scatterplot</title>
          <rect
            x={padL}
            y={padT}
            width={plotW}
            height={plotH}
            fill="var(--bg)"
            stroke="var(--rule)"
          />
          {/* Quadrant axes */}
          <line
            x1={zeroX}
            y1={padT}
            x2={zeroX}
            y2={padT + plotH}
            stroke="var(--rule-strong)"
            strokeDasharray="4 3"
            strokeWidth="1.2"
          />
          <line
            x1={padL}
            y1={zeroY}
            x2={padL + plotW}
            y2={zeroY}
            stroke="var(--rule-strong)"
            strokeDasharray="4 3"
            strokeWidth="1.2"
          />
          {/* Quadrant Labels */}
          <text
            x={padL + plotW - 8}
            y={padT + 16}
            textAnchor="end"
            fontSize="10"
            fill="var(--signal-oxblood)"
          >
            High-High
          </text>
          <text
            x={padL + 8}
            y={padT + 16}
            textAnchor="start"
            fontSize="10"
            fill="var(--signal-sage)"
          >
            Low-High
          </text>
          <text
            x={padL + 8}
            y={padT + plotH - 8}
            textAnchor="start"
            fontSize="10"
            fill="var(--signal-prussian)"
          >
            Low-Low
          </text>
          <text
            x={padL + plotW - 8}
            y={padT + plotH - 8}
            textAnchor="end"
            fontSize="10"
            fill="var(--signal-amber)"
          >
            High-Low
          </text>

          {/* Moran's I slope line */}
          <line
            x1={scaleX(slopeLine.x1)}
            y1={scaleY(slopeLine.y1)}
            x2={scaleX(slopeLine.x2)}
            y2={scaleY(slopeLine.y2)}
            stroke="var(--signal-prussian)"
            strokeWidth="1.5"
            strokeOpacity="0.65"
          />

          {/* County points */}
          {units.map((u) => {
            const xVal =
              typeof u.z_deviation === 'number' ? u.z_deviation : u.value
            const yVal =
              typeof u.spatial_lag === 'number' ? u.spatial_lag : u.local_i
            const cx = scaleX(xVal)
            const cy = scaleY(yVal)
            const isFocused = focusedUnit?.unit_id === u.unit_id
            const isSig = u.cluster !== 'NOT_SIGNIFICANT'
            const fill = CLUSTER_COLORS[u.cluster] ?? 'var(--grey)'
            return (
              <g
                key={u.unit_id}
                tabIndex={0}
                role="button"
                aria-label={`${u.county_name ?? u.unit_id} (${u.unit_id}): EB rate ${formatNumber(u.value, 2)} per 100k, ${u.cluster}`}
                onClick={() => setSelectedUnitId(u.unit_id)}
                onFocus={() => setSelectedUnitId(u.unit_id)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault()
                    setSelectedUnitId(u.unit_id)
                  }
                }}
                style={{ cursor: 'pointer' }}
              >
                <circle
                  cx={cx}
                  cy={cy}
                  r={isFocused ? 6.5 : isSig ? 4.8 : 3.4}
                  fill={fill}
                  fillOpacity={isFocused ? 1 : isSig ? 0.9 : 0.58}
                  stroke={isFocused ? 'var(--ink)' : 'var(--bg-elevated)'}
                  strokeWidth={isFocused ? 2 : 1}
                />
                {isFocused && (
                  <text
                    x={Math.min(width - padR - 8, Math.max(padL + 8, cx))}
                    y={cy > padT + 28 ? cy - 11 : cy + 18}
                    textAnchor={
                      cx > width - padR - 85
                        ? 'end'
                        : cx < padL + 85
                          ? 'start'
                          : 'middle'
                    }
                    fontSize="10.5"
                    fontWeight="600"
                    fill="var(--ink)"
                  >
                    {u.county_name ?? u.unit_id} ({u.unit_id})
                  </text>
                )}
              </g>
            )
          })}

          {/* Axis Labels */}
          <text
            x={padL + plotW / 2}
            y={height - 10}
            textAnchor="middle"
            fontSize="10.5"
            fill="var(--grey)"
          >
            Standardized County Empirical Bayes Rate Deviation (z_i)
          </text>
          <text
            x={18}
            y={padT + plotH / 2}
            textAnchor="middle"
            fontSize="10.5"
            fill="var(--grey)"
            transform={`rotate(-90 18 ${padT + plotH / 2})`}
          >
            Queen-Contiguity Spatial Lag (W z_i)
          </text>
        </svg>
      </div>

      {/* Focused County Readout */}
      {focusedUnit && (
        <div
          className="folio-panel-subtle"
          data-testid="county-moran-readout"
          style={{
            marginTop: '0.65rem',
            marginBottom: '0.75rem',
            display: 'flex',
            justifyContent: 'space-between',
            flexWrap: 'wrap',
            gap: '0.45rem',
            alignItems: 'center',
          }}
        >
          <div>
            <strong>{focusedUnit.county_name ?? focusedUnit.unit_id}</strong>{' '}
            <span className="mono" style={{ fontSize: '0.76rem', color: 'var(--grey)' }}>
              (FIPS {focusedUnit.county_fips ?? focusedUnit.unit_id})
            </span>
          </div>
          <div className="mono" style={{ fontSize: '0.76rem', color: 'var(--ink-secondary)' }}>
            EB Rate: {formatNumber(focusedUnit.value, 2)}/100k | Local I:{' '}
            {focusedUnit.local_i.toFixed(3)} | BH-FDR p:{' '}
            {focusedUnit.p_value_fdr_bh.toFixed(4)} |{' '}
            <strong>{CLUSTER_LABELS[focusedUnit.cluster] ?? focusedUnit.cluster}</strong>
          </div>
        </div>
      )}

      {/* Filterable Paginated County Table */}
      <div
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          justifyContent: 'space-between',
          gap: '0.5rem',
          alignItems: 'end',
          marginBottom: '0.6rem',
        }}
      >
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem' }}>
          <label className="field-label" htmlFor="county-lisa-cluster-filter">
            <span>LISA Cluster</span>
            <select
              id="county-lisa-cluster-filter"
              value={clusterFilter}
              onChange={(e) => {
                setClusterFilter(e.target.value)
                setPage(0)
              }}
            >
              <option value="ALL">All clusters ({units.length})</option>
              {Object.entries(summary.cluster_counts).map(([cl, count]) => (
                <option key={cl} value={cl}>
                  {CLUSTER_LABELS[cl] ?? cl} ({count})
                </option>
              ))}
            </select>
          </label>
          <label className="field-label" htmlFor="county-lisa-search">
            <span>County or FIPS</span>
            <input
              id="county-lisa-search"
              type="search"
              placeholder="e.g. Kings, Erie, 36061…"
              value={searchQuery}
              onChange={(e) => {
                setSearchQuery(e.target.value)
                setPage(0)
              }}
            />
          </label>
        </div>

        <div style={{ display: 'flex', gap: '0.35rem', alignItems: 'center' }}>
          <span className="mono" style={{ fontSize: '0.75rem', color: 'var(--grey)' }}>
            Page {safePage + 1}/{totalPages} ({filteredUnits.length} counties)
          </span>
          <button
            type="button"
            className="btn btn-compact"
            disabled={safePage === 0}
            onClick={() => setPage((p) => Math.max(0, p - 1))}
          >
            Prev
          </button>
          <button
            type="button"
            className="btn btn-compact"
            disabled={safePage + 1 >= totalPages}
            onClick={() => setPage((p) => Math.min(totalPages - 1, p + 1))}
          >
            Next
          </button>
        </div>
      </div>

      <div style={{ overflowX: 'auto' }}>
        <table>
          <thead>
            <tr>
              <th>County &amp; FIPS</th>
              <th>EB Rate / 100k</th>
              <th>Spatial Lag (W z)</th>
              <th>Local Moran I</th>
              <th>BH-FDR p</th>
              <th>LISA Classification</th>
            </tr>
          </thead>
          <tbody>
            {pageUnits.map((u) => (
              <tr
                key={u.unit_id}
                onClick={() => setSelectedUnitId(u.unit_id)}
                style={{
                  cursor: 'pointer',
                  backgroundColor:
                    focusedUnit?.unit_id === u.unit_id
                      ? 'var(--bg-subtle)'
                      : undefined,
                }}
              >
                <td>
                  <strong>{u.county_name ?? u.unit_id}</strong>{' '}
                  <span className="mono" style={{ fontSize: '0.73rem', color: 'var(--grey)' }}>
                    {u.county_fips ?? u.unit_id}
                  </span>
                </td>
                <td className="mono">{formatNumber(u.value, 2)}</td>
                <td className="mono">
                  {typeof u.spatial_lag === 'number' ? u.spatial_lag.toFixed(3) : '—'}
                </td>
                <td className="mono">{u.local_i.toFixed(3)}</td>
                <td className="mono">{u.p_value_fdr_bh.toFixed(4)}</td>
                <td>
                  <span
                    className={
                      u.cluster === 'HIGH_HIGH'
                        ? 'epistemic-tag status-contested'
                        : u.cluster === 'LOW_LOW'
                          ? 'epistemic-tag status-prussian'
                          : u.cluster === 'NOT_SIGNIFICANT'
                            ? 'epistemic-tag'
                            : 'epistemic-tag status-corroborated'
                    }
                  >
                    {CLUSTER_LABELS[u.cluster] ?? u.cluster}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <figcaption className="chart-footnote">
        <strong>Ecological Anti-Stigma Guard:</strong>{' '}
        {disclaimer ??
          'County-level Global Moran’s I and BH-FDR Anselin LISA diagnostics measure aggregate reporting heterogeneity and spatial autocorrelation only (Robinson 1950; Lum & Isaac 2016) and are strictly prohibited from patrol allocation or neighborhood stigmatization.'}
      </figcaption>
    </figure>
  )
}
