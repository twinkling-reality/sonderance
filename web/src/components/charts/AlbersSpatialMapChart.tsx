import { useId, useMemo, useRef, useState } from 'react'
import {
  HISTORICAL_TREATY_POLYGONS,
  US_ALBERS_STATES,
} from '../../data/usAlbersStates'
import { WORLD_CONTINENTS } from '../../data/worldAtlasGeometry'
import {
  formatNumber,
  shortenArk,
  spatialPrecisionRankAndLabel,
} from '../../utils/formatting'
import {
  normalizeLon,
  projectMorphed,
  ringsToMorphedSvgPath,
  type GlobeViewParams,
} from '../atlas/atlasProjections'
import { ChartReadingCue } from './ChartReadingCue'

export interface GazetteerPlacePoint {
  placeName: string
  spatialPrecision: string
  uncertaintyRadiusMeters: number | null
  latitude: number | null
  longitude: number | null
  validEdtf?: string
  assertionArk?: string
  placeArk?: string
}

export interface LisaStateUnit {
  unit_id: string
  value: number
  z_deviation: number
  spatial_lag: number
  local_i: number
  p_value_fdr_bh: number
  cluster: 'HIGH_HIGH' | 'LOW_LOW' | 'HIGH_LOW' | 'LOW_HIGH' | 'NOT_SIGNIFICANT' | string
}

export interface StateCoverageDatum {
  state_abbr: string
  state_name?: string
  nibrs_2021_coverage_share?: number
  nibrs_2024_coverage_share?: number
  reported_rate_per_100k?: number
  population?: number
  count?: number
  ct_2022_fips_guard?: boolean
}

export interface SpatialMoranSummary {
  morans_i: number
  expected_i: number
  z_score?: number
  p_value_permutation?: number
  p_value_normal?: number
  fdr_alpha?: number
  cluster_counts?: Record<string, number>
  lisa_units: LisaStateUnit[]
}

export type AlbersMapMode = 'gazetteer' | 'lisa' | 'nibrs_coverage'

interface AlbersSpatialMapChartProps {
  title: string
  subtitle?: string
  defaultMode?: AlbersMapMode
  gazetteerPlaces?: GazetteerPlacePoint[]
  moranSummary?: SpatialMoranSummary | null
  stateCoverageRows?: StateCoverageDatum[]
  runArk?: string | null
  datasetArk?: string | null
  onInspectArk?: (arkId: string) => void
}

function lisaClusterColor(cluster: string): string {
  switch (cluster) {
    case 'HIGH_HIGH':
      return 'var(--signal-oxblood)'
    case 'LOW_LOW':
      return 'var(--signal-prussian)'
    case 'HIGH_LOW':
      return 'var(--signal-amber)'
    case 'LOW_HIGH':
      return 'var(--signal-violet)'
    default:
      return 'var(--map-land-fill)'
  }
}

function lisaClusterLabel(cluster: string): string {
  switch (cluster) {
    case 'HIGH_HIGH':
      return 'High-High (BH-FDR)'
    case 'LOW_LOW':
      return 'Low-Low (BH-FDR)'
    case 'HIGH_LOW':
      return 'High-Low Outlier'
    case 'LOW_HIGH':
      return 'Low-High Outlier'
    default:
      return 'Not Significant'
  }
}

function coverageColor(cov: number | undefined): string {
  if (cov === undefined || !Number.isFinite(cov)) return 'var(--map-land-fill)'
  if (cov < 0.35) return 'var(--signal-oxblood)'
  if (cov < 0.70) return 'var(--signal-amber)'
  if (cov < 0.90) return 'var(--signal-prussian)'
  return 'var(--signal-sage)'
}

export function AlbersSpatialMapChart({
  title,
  subtitle,
  defaultMode,
  gazetteerPlaces = [],
  moranSummary = null,
  stateCoverageRows = [],
  runArk,
  datasetArk,
  onInspectArk,
}: AlbersSpatialMapChartProps) {
  const hasEcological = Boolean(moranSummary && moranSummary.lisa_units.length > 0)
  const hasCoverage = stateCoverageRows.length > 0
  const hasGazetteer = gazetteerPlaces.length > 0

  const resolvedDefault: AlbersMapMode =
    defaultMode ??
    (hasGazetteer && !hasEcological
      ? 'gazetteer'
      : hasEcological
        ? 'lisa'
        : hasCoverage
          ? 'nibrs_coverage'
          : 'gazetteer')

  const uid = useId().replace(/:/g, '_')
  const [mode, setMode] = useState<AlbersMapMode>(resolvedDefault)
  const [projectionMode, setProjectionMode] = useState<'flat' | 'globe'>('flat')
  const [rotLon, setRotLon] = useState<number>(-96.5)
  const [rotLat, setRotLat] = useState<number>(37.5)
  const [selectedStateAbbr, setSelectedStateAbbr] = useState<string | null>(null)
  const [selectedTreatyId, setSelectedTreatyId] = useState<string | null>(null)
  const [selectedPlaceIdx, setSelectedPlaceIdx] = useState<number>(0)

  const dragRef = useRef<{
    active: boolean
    startX: number
    startY: number
    startLon: number
    startLat: number
  }>({ active: false, startX: 0, startY: 0, startLon: -96.5, startLat: 37.5 })

  const morphT = projectionMode === 'flat' ? 1 : 0
  const globeParams = useMemo<GlobeViewParams>(
    () => ({ rotLon, rotLat, cx: 480, cy: 298, radius: 248 }),
    [rotLon, rotLat],
  )

  const worldBackdropPaths = useMemo(
    () =>
      projectionMode === 'globe'
        ? WORLD_CONTINENTS.map((c) => ({
            id: c.id,
            d: ringsToMorphedSvgPath(c.rings, 0, globeParams),
          })).filter((c) => c.d.length > 0)
        : [],
    [globeParams, projectionMode],
  )

  const statePaths = useMemo(
    () =>
      US_ALBERS_STATES.map((st) => {
        const pt = projectMorphed(st.centroid[1], st.centroid[0], morphT, globeParams)
        return {
          ...st,
          d: ringsToMorphedSvgPath(st.rings, morphT, globeParams),
          xy: [pt.x, pt.y] as [number, number],
          visible: pt.visible,
        }
      }),
    [globeParams, morphT],
  )

  const treatyPaths = useMemo(
    () =>
      HISTORICAL_TREATY_POLYGONS.map((tp) => {
        const pt = projectMorphed(tp.centroid[1], tp.centroid[0], morphT, globeParams)
        return {
          ...tp,
          d: ringsToMorphedSvgPath(tp.rings, morphT, globeParams),
          xy: [pt.x, pt.y] as [number, number],
          visible: pt.visible,
        }
      }),
    [globeParams, morphT],
  )

  const lisaByAbbr = useMemo(() => {
    const map = new Map<string, LisaStateUnit>()
    for (const u of moranSummary?.lisa_units ?? []) {
      map.set(u.unit_id.toUpperCase(), u)
    }
    return map
  }, [moranSummary])

  const covByAbbr = useMemo(() => {
    const map = new Map<string, StateCoverageDatum>()
    for (const row of stateCoverageRows) {
      map.set(row.state_abbr.toUpperCase(), row)
    }
    return map
  }, [stateCoverageRows])

  const projectedPlaces = useMemo(
    () =>
      gazetteerPlaces
        .filter((p) => typeof p.latitude === 'number' && typeof p.longitude === 'number')
        .map((p) => {
          const pt = projectMorphed(p.latitude!, p.longitude!, morphT, globeParams)
          const uncMeters = p.uncertaintyRadiusMeters ?? 12000
          const haloR = Math.min(44, Math.max(11, Math.log10(Math.max(uncMeters, 100)) * 8.4))
          return { ...p, px: pt.x, py: pt.y, haloR, visible: pt.visible }
        }),
    [gazetteerPlaces, globeParams, morphT],
  )

  const compactPlaceLabel = (name: string): string => {
    const firstPart = name.split(',')[0].split('(')[0].trim()
    if (firstPart.length <= 20) return firstPart
    const words = firstPart.split(/\s+/)
    let acc = ''
    for (const w of words) {
      const next = acc ? `${acc} ${w}` : w
      if (next.length > 19) break
      acc = next
    }
    return acc ? `${acc}…` : `${firstPart.slice(0, 18)}…`
  }

  // Strict 2D bounding-box collision resolver so ZERO Gazetteer labels collide with each other,
  // treaty labels, map edges, insets, or the legend. Unlabeled halos remain clickable/focusable.
  const placeLabelLayout = useMemo(() => {
    type Box = { x1: number; y1: number; x2: number; y2: number }
    const occupied: Box[] = [
      // Alaska & Hawaii insets, D.C. callout, bottom-right legend
      { x1: 18, y1: 414, x2: 246, y2: 584 },
      { x1: 248, y1: 468, x2: 394, y2: 584 },
      { x1: 828, y1: 300, x2: 902, y2: 332 },
      { x1: 548, y1: 502, x2: 952, y2: 548 },
      // Treaty polygon labels
      ...treatyPaths.map((tp) => ({
        x1: tp.xy[0] - 46,
        y1: tp.xy[1] - 14,
        x2: tp.xy[0] + 46,
        y2: tp.xy[1] + 8,
      })),
    ]

    const overlaps = (a: Box, b: Box) =>
      !(a.x2 < b.x1 || a.x1 > b.x2 || a.y2 < b.y1 || a.y1 > b.y2)

    const out: Array<{ visible: boolean; x: number; y: number; text: string; boxW: number }> =
      projectedPlaces.map((pl) => ({
        visible: false,
        x: pl.px,
        y: pl.py - pl.haloR - 8,
        text: compactPlaceLabel(pl.placeName),
        boxW: 80,
      }))

    // Evaluate selected place first so active selection is always labeled cleanly
    const order = projectedPlaces
      .map((_, idx) => idx)
      .sort((a, b) => (a === selectedPlaceIdx ? -1 : b === selectedPlaceIdx ? 1 : a - b))

    for (const idx of order) {
      const pl = projectedPlaces[idx]
      if (!pl.visible) continue
      const label = compactPlaceLabel(pl.placeName)
      const boxW = Math.max(54, label.length * 6.2 + 12)
      const halfW = boxW / 2
      const candidates: Array<[number, number]> = [
        [pl.px, pl.py - pl.haloR - 10],
        [pl.px, pl.py + pl.haloR + 16],
        [pl.px + pl.haloR + halfW + 8, pl.py + 4],
        [pl.px - pl.haloR - halfW - 8, pl.py + 4],
      ]

      for (const [cx, cy] of candidates) {
        const clampedX = Math.max(halfW + 14, Math.min(946 - halfW, cx))
        const clampedY = Math.max(22, Math.min(498, cy))
        const box: Box = {
          x1: clampedX - halfW - 3,
          y1: clampedY - 12,
          x2: clampedX + halfW + 3,
          y2: clampedY + 5,
        }
        if (!occupied.some((prev) => overlaps(prev, box))) {
          occupied.push(box)
          out[idx] = { visible: true, x: clampedX, y: clampedY, text: label, boxW }
          break
        }
      }
    }
    return out
  }, [projectedPlaces, treatyPaths, selectedPlaceIdx])

  const selectedStateInfo = selectedStateAbbr
    ? {
        feature: statePaths.find((s) => s.abbr === selectedStateAbbr) ?? null,
        lisa: lisaByAbbr.get(selectedStateAbbr) ?? null,
        cov: covByAbbr.get(selectedStateAbbr) ?? null,
      }
    : null

  const activeTreaty = treatyPaths.find((t) => t.id === selectedTreatyId) ?? null
  const activePlace = projectedPlaces[selectedPlaceIdx] ?? null

  return (
    <figure
      className="chart-figure"
      aria-label={title}
      data-testid="albers-spatial-map"
      data-map-mode={mode}
      data-map-projection={projectionMode}
    >
      <div className="chart-caption-header">
        <div>
          <h3 style={{ margin: 0 }}>{title}</h3>
          <div className="chart-subtitle">
            {subtitle ??
              (mode === 'gazetteer'
                ? '50-State + D.C. Albers Equal-Area Projection with 9-tier uncertainty halos and Indigenous treaty territories (zero false exact pins)'
                : mode === 'lisa'
                  ? 'Aggregate ecological state-level Cliff-Ord Global Moran’s I and Benjamini-Hochberg FDR Anselin LISA diagnostics'
                  : '2021 FBI SRS-to-NIBRS state agency participation coverage and Census CT-2022 FIPS denominator guards')}
          </div>
        </div>

        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.45rem', alignItems: 'center' }}>
          <div className="mode-switch-group" role="group" aria-label="Projection view">
            <button
              type="button"
              className="mode-switch-btn"
              aria-pressed={projectionMode === 'flat'}
              onClick={() => setProjectionMode('flat')}
            >
              Flat Albers
            </button>
            <button
              type="button"
              className="mode-switch-btn"
              aria-pressed={projectionMode === 'globe'}
              onClick={() => setProjectionMode('globe')}
            >
              Globe 3D
            </button>
          </div>

          {(hasGazetteer || hasEcological || hasCoverage) && (
            <div className="mode-switch-group" role="group" aria-label="Cartographic layer mode">
              <button
                type="button"
                className="mode-switch-btn"
                aria-pressed={mode === 'gazetteer'}
                onClick={() => setMode('gazetteer')}
              >
                Gazetteer &amp; Treaties
              </button>
              {hasEcological && (
                <button
                  type="button"
                  className="mode-switch-btn"
                  aria-pressed={mode === 'lisa'}
                  onClick={() => setMode('lisa')}
                >
                  Moran’s I / LISA
                </button>
              )}
              {hasCoverage && (
                <button
                  type="button"
                  className="mode-switch-btn"
                  aria-pressed={mode === 'nibrs_coverage'}
                  onClick={() => setMode('nibrs_coverage')}
                >
                  2021 NIBRS Coverage
                </button>
              )}
            </div>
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
              Panel {shortenArk(datasetArk)}
            </button>
          )}
        </div>
      </div>

      <ChartReadingCue
        tone={mode === 'nibrs_coverage' ? 'oxblood' : mode === 'gazetteer' ? 'violet' : 'prussian'}
        lead={
          mode === 'gazetteer'
            ? 'Dashed halos reflect archival geographic uncertainty instead of false GPS pins.'
            : mode === 'nibrs_coverage'
              ? 'Deep crimson states fell below 35% FBI agency coverage during the 2021 NIBRS transition.'
              : 'Colored states mark statistically significant aggregate reporting clusters (BH-FDR corrected).'
        }
        detail="Click any state, treaty territory, or halo to inspect details, or toggle between Flat Albers Equal-Area and draggable Globe 3D."
      />

      {/* Diagnostic summary pills for ecological & coverage modes */}
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.4rem', marginBottom: '0.75rem' }}>
        {mode === 'gazetteer' && (
          <>
            <span className="epistemic-tag status-prussian">
              {projectionMode === 'globe' ? 'Orthographic 3D Globe' : 'Albers Equal-Area Conic'} (50 States + D.C.)
            </span>
            <span className="epistemic-tag status-violet">
              3 Diachronic Treaty Polygons (1848, 1866, 1868)
            </span>
          </>
        )}
        {mode === 'lisa' && moranSummary && (
          <>
            <span className="epistemic-tag status-prussian">
              Global Moran’s I = {formatNumber(moranSummary.morans_i, 3)} (E[I] ={' '}
              {formatNumber(moranSummary.expected_i, 3)})
            </span>
            {typeof moranSummary.p_value_permutation === 'number' && (
              <span className="epistemic-tag">
                Perm. p = {formatNumber(moranSummary.p_value_permutation, 3)}
              </span>
            )}
            <span className="epistemic-tag status-stale">
              CT-2022 FIPS Guard: 09001–09015 → 09110–09190
            </span>
            <span className="epistemic-tag status-corroborated">
              Aggregate Ecological Scope Only (Sub-Municipal Blocked)
            </span>
          </>
        )}
        {mode === 'nibrs_coverage' && (
          <>
            <span className="epistemic-tag status-abstention">
              2021 NIBRS Coverage Drop: 64.8% National (CA 14%, FL 18%, NY 28%, PA 32%)
            </span>
            <span className="epistemic-tag status-stale">
              Census Denominator &amp; CT-2022 FIPS Guard Active
            </span>
          </>
        )}
      </div>

      <div className="chart-svg-wrap">
        <svg
          className="chart-svg"
          viewBox="0 0 960 600"
          role="group"
          aria-label={title}
          data-testid="albers-usa-svg"
          onPointerDown={(e) => {
            if (projectionMode !== 'globe') return
            if ((e.target as HTMLElement)?.closest('[role="button"]')) return
            dragRef.current = {
              active: true,
              startX: e.clientX,
              startY: e.clientY,
              startLon: rotLon,
              startLat: rotLat,
            }
            e.currentTarget.setPointerCapture(e.pointerId)
          }}
          onPointerMove={(e) => {
            if (!dragRef.current.active || projectionMode !== 'globe') return
            setRotLon(normalizeLon(dragRef.current.startLon - (e.clientX - dragRef.current.startX) * 0.28))
            setRotLat(Math.max(-60, Math.min(68, dragRef.current.startLat + (e.clientY - dragRef.current.startY) * 0.28)))
          }}
          onPointerUp={(e) => {
            dragRef.current.active = false
            if (e.currentTarget.hasPointerCapture(e.pointerId)) {
              e.currentTarget.releasePointerCapture(e.pointerId)
            }
          }}
          style={{ cursor: projectionMode === 'globe' ? 'grab' : 'default' }}
        >
          <title>{title}</title>
          <desc>
            Zero-CDN 50-state plus District of Columbia Albers Equal-Area Conic and Orthographic
            3D Globe projection supporting historical uncertainty halos, diachronic Indigenous
            treaty boundaries, aggregate Moran’s I and BH-FDR LISA cluster classifications, and
            2021 NIBRS agency participation coverage.
          </desc>

          {projectionMode === 'globe' && (
            <>
              <defs>
                <radialGradient id={`emb_ocean_${uid}`} cx="42%" cy="38%" r="64%">
                  <stop offset="0%" stopColor="var(--atlas-ocean-inner)" />
                  <stop offset="100%" stopColor="var(--atlas-ocean-outer)" />
                </radialGradient>
                <clipPath id={`emb_clip_${uid}`}>
                  <circle cx={globeParams.cx} cy={globeParams.cy} r={globeParams.radius} />
                </clipPath>
              </defs>
              <circle
                cx={globeParams.cx}
                cy={globeParams.cy}
                r={globeParams.radius}
                fill={`url(#emb_ocean_${uid})`}
                stroke="var(--atlas-rim-warm)"
                strokeWidth="1.3"
              />
              <g clipPath={`url(#emb_clip_${uid})`} aria-hidden="true">
                {worldBackdropPaths.map((c) => (
                  <path
                    key={c.id}
                    d={c.d}
                    fill="var(--atlas-world-land)"
                    stroke="var(--atlas-world-stroke)"
                    strokeWidth="0.7"
                  />
                ))}
              </g>
            </>
          )}

          {/* Subtle Inset Frame Separators for Alaska & Hawaii (Flat Albers mode) */}
          {projectionMode === 'flat' && (
            <>
              <rect
                x="24"
                y="416"
                width="216"
                height="160"
                rx="3"
                fill="none"
                stroke="var(--rule)"
                strokeDasharray="3 3"
              />
              <text x="34" y="566" fontSize="10" fill="var(--grey)">
                Alaska (Albers Inset)
              </text>
              <rect
                x="252"
                y="470"
                width="136"
                height="106"
                rx="3"
                fill="none"
                stroke="var(--rule)"
                strokeDasharray="3 3"
              />
              <text x="262" y="484" fontSize="10" fill="var(--grey)">
                Hawaii (Inset)
              </text>
            </>
          )}

          {/* 50 States + D.C. Albers Base & Choropleth Layer */}
          <g data-testid="albers-states-layer">
            {statePaths.map((st) => {
              const lisa = lisaByAbbr.get(st.abbr)
              const cov = covByAbbr.get(st.abbr)
              let fill = 'var(--map-land-fill)'
              let fillOpacity = 1

              if (mode === 'lisa' && lisa) {
                fill = lisaClusterColor(lisa.cluster)
                fillOpacity = lisa.cluster === 'NOT_SIGNIFICANT' ? 1 : 0.72
              } else if (mode === 'nibrs_coverage' && cov) {
                fill = coverageColor(cov.nibrs_2021_coverage_share)
                fillOpacity = 0.76
              }

              const isSelected = selectedStateAbbr === st.abbr
              const ariaSummary =
                mode === 'lisa' && lisa
                  ? `${st.name} (${st.abbr}): LISA ${lisaClusterLabel(lisa.cluster)}, rate ${formatNumber(lisa.value, 2)} per 100k, BH-FDR p=${formatNumber(lisa.p_value_fdr_bh, 3)}`
                  : mode === 'nibrs_coverage' && cov
                    ? `${st.name} (${st.abbr}): 2021 NIBRS coverage ${Math.round((cov.nibrs_2021_coverage_share ?? 0) * 100)}%, 2024 coverage ${Math.round((cov.nibrs_2024_coverage_share ?? 0) * 100)}%`
                    : `${st.name} (${st.abbr})`

              return (
                <g
                  key={st.abbr}
                  data-state-abbr={st.abbr}
                  tabIndex={0}
                  role="button"
                  aria-label={ariaSummary}
                  onClick={() => {
                    setSelectedStateAbbr(st.abbr)
                    if (runArk && onInspectArk && mode !== 'gazetteer') {
                      onInspectArk(runArk)
                    }
                  }}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' || e.key === ' ') {
                      e.preventDefault()
                      setSelectedStateAbbr(st.abbr)
                      if (runArk && onInspectArk && mode !== 'gazetteer') {
                        onInspectArk(runArk)
                      }
                    }
                  }}
                  style={{ cursor: 'pointer' }}
                >
                  <path
                    d={st.d}
                    fill={fill}
                    fillOpacity={fillOpacity}
                    stroke={isSelected ? 'var(--ink)' : 'var(--map-land-stroke)'}
                    strokeWidth={isSelected ? 2 : 0.9}
                  />
                  {/* CT-2022 Census Planning-Region FIPS Guard indicator */}
                  {st.abbr === 'CT' && mode !== 'gazetteer' && (
                    <circle
                      cx={st.xy[0]}
                      cy={st.xy[1]}
                      r={4.2}
                      fill="var(--signal-amber)"
                      stroke="var(--bg-elevated)"
                      strokeWidth="1.2"
                    />
                  )}
                </g>
              )
            })}
          </g>

          {/* District of Columbia Explicit Callout Marker (Always Selectable) */}
          {(() => {
            const dcState = statePaths.find((s) => s.abbr === 'DC')
            if (!dcState) return null
            const lisa = lisaByAbbr.get('DC')
            const cov = covByAbbr.get('DC')
            const dcFill =
              mode === 'lisa' && lisa
                ? lisaClusterColor(lisa.cluster)
                : mode === 'nibrs_coverage' && cov
                  ? coverageColor(cov.nibrs_2021_coverage_share)
                  : 'var(--signal-prussian)'
            return (
              <g
                data-state-abbr="DC-callout"
                tabIndex={0}
                role="button"
                aria-label="District of Columbia (DC) callout marker"
                onClick={() => setSelectedStateAbbr('DC')}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault()
                    setSelectedStateAbbr('DC')
                  }
                }}
                style={{ cursor: 'pointer' }}
              >
                <line
                  x1={dcState.xy[0]}
                  y1={dcState.xy[1]}
                  x2={838}
                  y2={316}
                  stroke="var(--rule-strong)"
                  strokeWidth="0.9"
                  strokeDasharray="2 2"
                />
                <circle
                  cx={846}
                  cy={316}
                  r={7}
                  fill={dcFill}
                  stroke="var(--ink)"
                  strokeWidth="1"
                />
                <text x={858} y={320} fontSize="10.5" fill="var(--ink)">
                  D.C.
                </text>
              </g>
            )
          })()}

          {/* Historical Gazetteer Mode: Indigenous Treaty Polygons + 9-Tier Uncertainty Halos */}
          {mode === 'gazetteer' && (
            <>
              <g data-testid="treaty-polygons-layer">
                {treatyPaths.map((tp) => {
                  const isSel = selectedTreatyId === tp.id
                  return (
                    <g
                      key={tp.id}
                      data-treaty-id={tp.id}
                      tabIndex={0}
                      role="button"
                      aria-label={`${tp.label} (${tp.edtf}, ${tp.statuteRef})`}
                      onClick={() => setSelectedTreatyId(isSel ? null : tp.id)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter' || e.key === ' ') {
                          e.preventDefault()
                          setSelectedTreatyId(isSel ? null : tp.id)
                        }
                      }}
                      style={{ cursor: 'pointer' }}
                    >
                      <path
                        d={tp.d}
                        fill="var(--signal-violet)"
                        fillOpacity={isSel ? 0.28 : 0.14}
                        stroke="var(--signal-violet)"
                        strokeWidth={isSel ? 2.1 : 1.3}
                        strokeDasharray="6 3"
                      />
                      <rect
                        x={tp.xy[0] - 38}
                        y={tp.xy[1] - 11}
                        width={76}
                        height={15}
                        rx={2}
                        fill="var(--bg-elevated)"
                        fillOpacity="0.88"
                      />
                      <text
                        x={tp.xy[0]}
                        y={tp.xy[1]}
                        textAnchor="middle"
                        fontSize="9.2"
                        fill="var(--signal-violet)"
                      >
                        {tp.edtf.slice(0, 4)} Treaty
                      </text>
                    </g>
                  )
                })}
              </g>

              <g data-testid="gazetteer-halos-layer">
                {projectedPlaces.map((pl, idx) => {
                  const lbl = placeLabelLayout[idx]
                  const isSel = idx === selectedPlaceIdx
                  const witnessArk = pl.assertionArk ?? pl.placeArk
                  return (
                    <g
                      key={`${pl.placeName}-${idx}`}
                      tabIndex={0}
                      role="button"
                      aria-label={`${pl.placeName}: precision ${pl.spatialPrecision}, uncertainty radius ${pl.uncertaintyRadiusMeters ?? 'territorial polygon'} meters`}
                      onClick={() => {
                        setSelectedPlaceIdx(idx)
                        setSelectedTreatyId(null)
                        setSelectedStateAbbr(null)
                        if (witnessArk && onInspectArk) {
                          onInspectArk(witnessArk)
                        }
                      }}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter' || e.key === ' ') {
                          e.preventDefault()
                          setSelectedPlaceIdx(idx)
                          setSelectedTreatyId(null)
                          setSelectedStateAbbr(null)
                          if (witnessArk && onInspectArk) {
                            onInspectArk(witnessArk)
                          }
                        }
                      }}
                      style={{ cursor: 'pointer' }}
                    >
                      {/* 9-tier uncertainty halo (never a false exact pin!) */}
                      <circle
                        cx={pl.px}
                        cy={pl.py}
                        r={pl.haloR}
                        fill="var(--signal-prussian)"
                        fillOpacity={isSel ? 0.24 : 0.12}
                        stroke="var(--signal-prussian)"
                        strokeWidth={isSel ? 2 : 1.2}
                        strokeDasharray="4 2"
                      />
                      <circle
                        cx={pl.px}
                        cy={pl.py}
                        r={isSel ? 4.2 : 3.2}
                        fill="var(--signal-oxblood)"
                      />
                      {lbl?.visible && (
                        <>
                          <rect
                            x={lbl.x - lbl.boxW / 2}
                            y={lbl.y - 11}
                            width={lbl.boxW}
                            height={15}
                            rx={2}
                            fill="var(--bg-elevated)"
                            fillOpacity="0.9"
                            stroke={isSel ? 'var(--signal-oxblood)' : 'var(--rule-subtle)'}
                            strokeWidth="0.7"
                          />
                          <text
                            x={lbl.x}
                            y={lbl.y}
                            textAnchor="middle"
                            fontSize="9.6"
                            fill="var(--ink)"
                          >
                            {lbl.text}
                          </text>
                        </>
                      )}
                    </g>
                  )
                })}
              </g>
            </>
          )}

          {/* Legend Strip at Bottom Right */}
          <g transform="translate(560, 512)">
            {mode === 'gazetteer' && (
              <>
                <circle
                  cx="10"
                  cy="12"
                  r="8"
                  fill="var(--signal-prussian)"
                  fillOpacity="0.16"
                  stroke="var(--signal-prussian)"
                  strokeDasharray="3 2"
                />
                <text x="24" y="16" fontSize="10.5" fill="var(--grey)">
                  9-Tier Spatial Uncertainty Halo
                </text>
                <rect
                  x="208"
                  y="5"
                  width="16"
                  height="14"
                  fill="var(--signal-violet)"
                  fillOpacity="0.18"
                  stroke="var(--signal-violet)"
                  strokeDasharray="4 2"
                />
                <text x="230" y="16" fontSize="10.5" fill="var(--grey)">
                  Treaty / Borderlands Polygon
                </text>
              </>
            )}

            {mode === 'lisa' && (
              <>
                {[
                  { label: 'High-High', color: 'var(--signal-oxblood)', x: 0 },
                  { label: 'Low-Low', color: 'var(--signal-prussian)', x: 84 },
                  { label: 'High-Low', color: 'var(--signal-amber)', x: 162 },
                  { label: 'Low-High', color: 'var(--signal-violet)', x: 244 },
                  { label: 'NS', color: 'var(--map-land-fill)', x: 326 },
                ].map((item) => (
                  <g key={item.label} transform={`translate(${item.x}, 0)`}>
                    <rect
                      x="0"
                      y="5"
                      width="12"
                      height="12"
                      fill={item.color}
                      fillOpacity={item.label === 'NS' ? 1 : 0.78}
                      stroke="var(--rule-strong)"
                      strokeWidth="0.7"
                    />
                    <text x="17" y="15" fontSize="10" fill="var(--grey)">
                      {item.label}
                    </text>
                  </g>
                ))}
              </>
            )}

            {mode === 'nibrs_coverage' && (
              <>
                {[
                  { label: '<35% Cov', color: 'var(--signal-oxblood)', x: 0 },
                  { label: '35–69%', color: 'var(--signal-amber)', x: 86 },
                  { label: '70–89%', color: 'var(--signal-prussian)', x: 164 },
                  { label: '≥90% Cov', color: 'var(--signal-sage)', x: 244 },
                ].map((item) => (
                  <g key={item.label} transform={`translate(${item.x}, 0)`}>
                    <rect
                      x="0"
                      y="5"
                      width="12"
                      height="12"
                      fill={item.color}
                      fillOpacity="0.78"
                      stroke="var(--rule-strong)"
                      strokeWidth="0.7"
                    />
                    <text x="17" y="15" fontSize="10" fill="var(--grey)">
                      {item.label}
                    </text>
                  </g>
                ))}
              </>
            )}
          </g>
        </svg>
      </div>

      {/* Contextual Selection Readout Bar */}
      <div className="chart-controls-bar">
        {activeTreaty ? (
          <div>
            <strong>{activeTreaty.label}</strong> ({activeTreaty.edtf}, {activeTreaty.statuteRef})
            — <span className="tone-grey">{activeTreaty.description}</span>
          </div>
        ) : selectedStateInfo?.feature ? (
          <div>
            <strong>
              {selectedStateInfo.feature.name} ({selectedStateInfo.feature.abbr}, FIPS{' '}
              {selectedStateInfo.feature.fips})
            </strong>
            {selectedStateInfo.lisa && (
              <>
                {' '}
                — LISA: <span className="mono">{lisaClusterLabel(selectedStateInfo.lisa.cluster)}</span>,
                Local I = <span className="mono">{formatNumber(selectedStateInfo.lisa.local_i, 3)}</span>,
                BH-FDR p = <span className="mono">{formatNumber(selectedStateInfo.lisa.p_value_fdr_bh, 3)}</span>
              </>
            )}
            {selectedStateInfo.cov && (
              <>
                {' '}
                — 2021 NIBRS Coverage:{' '}
                <span className="mono">
                  {Math.round((selectedStateInfo.cov.nibrs_2021_coverage_share ?? 0) * 100)}%
                </span>{' '}
                → 2024:{' '}
                <span className="mono">
                  {Math.round((selectedStateInfo.cov.nibrs_2024_coverage_share ?? 0) * 100)}%
                </span>
              </>
            )}
            {selectedStateInfo.feature.abbr === 'CT' && (
              <span className="epistemic-tag status-stale" style={{ marginLeft: '0.5rem' }}>
                CT-2022 Planning Region FIPS Crosswalk Required
              </span>
            )}
          </div>
        ) : activePlace ? (
          <div>
            <strong>{activePlace.placeName}</strong> —{' '}
            <span className="mono">
              {spatialPrecisionRankAndLabel(activePlace.spatialPrecision).tier} (
              {spatialPrecisionRankAndLabel(activePlace.spatialPrecision).label})
            </span>
            {activePlace.uncertaintyRadiusMeters !== null && (
              <>
                {' '}
                ±{activePlace.uncertaintyRadiusMeters.toLocaleString('en-US')} m
              </>
            )}
          </div>
        ) : (
          <span className="tone-grey">
            Select any state, Indigenous treaty polygon, or uncertainty halo to inspect spatial diagnostics or open its primary witness folio.
          </span>
        )}
      </div>

      {/* Compact Gazetteer Precision Table when in gazetteer mode */}
      {mode === 'gazetteer' && gazetteerPlaces.length > 0 && (
        <div style={{ overflowX: 'auto', marginTop: '0.75rem' }}>
          <table>
            <thead>
              <tr>
                <th>Historical Toponym</th>
                <th>9-Tier Precision</th>
                <th>Uncertainty Radius</th>
                <th>EDTF</th>
                <th>Witness</th>
              </tr>
            </thead>
            <tbody>
              {gazetteerPlaces.map((pl, idx) => {
                const spInfo = spatialPrecisionRankAndLabel(pl.spatialPrecision)
                const witnessArk = pl.assertionArk ?? pl.placeArk
                return (
                  <tr key={`${pl.placeName}-${idx}`}>
                    <td>{pl.placeName}</td>
                    <td>
                      <span className="epistemic-tag status-prussian">
                        {spInfo.tier} {spInfo.label}
                      </span>
                    </td>
                    <td className="mono">
                      {typeof pl.uncertaintyRadiusMeters === 'number'
                        ? `±${pl.uncertaintyRadiusMeters.toLocaleString('en-US')} m`
                        : 'Territorial Polygon'}
                    </td>
                    <td className="mono">{pl.validEdtf ?? '—'}</td>
                    <td>
                      {witnessArk && onInspectArk ? (
                        <button
                          type="button"
                          className="citation-badge"
                          data-testid="citation-badge"
                          onClick={() => onInspectArk(witnessArk)}
                        >
                          {shortenArk(witnessArk)}
                        </button>
                      ) : (
                        <span className="mono" style={{ color: 'var(--grey)', fontSize: '0.75rem' }}>
                          —
                        </span>
                      )}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}

      <figcaption className="chart-footnote">
        Zero-CDN Albers Equal-Area Conic projection (USGS standard parallels 29.5°N, 45.5°N).
        Spatial autocorrelation diagnostics execute strictly at state/county aggregate ecological
        scope to prevent sub-municipal stigmatization (Lum &amp; Isaac 2016).
      </figcaption>
    </figure>
  )
}
