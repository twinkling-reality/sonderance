import { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react'
import {
  CASE_INQUIRIES,
  INQUIRY_FACETS,
  type CaseInquiryItem,
  type InquiryFacet,
} from '../../data/caseInquiries'
import {
  INQUIRY_GEO_ANCHORS,
  SPATIAL_LINEAGE_ARCS,
  getInquiriesForState,
  getInquiryGeoAnchor,
} from '../../data/inquiryGeoIndex'
import {
  HISTORICAL_TREATY_POLYGONS,
  US_ALBERS_STATES,
} from '../../data/usAlbersStates'
import { WORLD_CONTINENTS } from '../../data/worldAtlasGeometry'
import { formatNumber } from '../../utils/formatting'
import type {
  GazetteerPlacePoint,
  LisaStateUnit,
  SpatialMoranSummary,
  StateCoverageDatum,
} from '../charts/AlbersSpatialMapChart'
import type { SonderanceTheme } from '../guide/ArchivalGuideCanvas'
import { GuideCompanionDock } from '../guide/GuideCompanionDock'
import type { GuideFeeling, GuideFormMode } from '../guide/guideStates'
import { AtlasFocalCard, type AtlasFocalSelection } from './AtlasFocalCard'
import {
  buildMorphedArcPath,
  normalizeLon,
  projectMorphed,
  projectOrthographic,
  ringsToMorphedSvgPath,
  type GlobeViewParams,
} from './atlasProjections'

export type AtlasProjectionMode = 'globe' | 'flat'
export type AtlasSpatialLens =
  | 'archive'
  | 'nibrs_coverage'
  | 'lisa'
  | 'stratification'

export interface AtlasCorpusCounts {
  entities: number
  assertions: number
  datasets: number
  r3Cases: number
  stratifiedCases: number
}

interface SpatialAtlasExplorerProps {
  theme: SonderanceTheme
  activeInquiryId?: string
  gazetteerPlaces?: GazetteerPlacePoint[]
  moranSummary?: SpatialMoranSummary | null
  stateCoverageRows?: StateCoverageDatum[]
  corpusCounts?: AtlasCorpusCounts
  defaultProjection?: AtlasProjectionMode
  defaultLens?: AtlasSpatialLens
  compact?: boolean
  onOpenInquiry: (inquiry: CaseInquiryItem) => void
  onInspectArk?: (arkId: string) => void
  onExitToReading?: () => void
}

const DEFAULT_ROT_LON = -96.5
const DEFAULT_ROT_LAT = 37.5

// Deterministic 90-case regional density weights across states for the Stratification lens
const STRATIFICATION_STATE_COUNTS: Record<string, number> = {
  NY: 14,
  CA: 13,
  WY: 6,
  WA: 6,
  OK: 5,
  TX: 6,
  MI: 4,
  MS: 4,
  AR: 4,
  IL: 4,
  GA: 4,
  AL: 4,
  MO: 3,
  UT: 3,
  PA: 3,
  DC: 4,
  VA: 3,
  KS: 2,
  NM: 3,
  SC: 2,
  CT: 2,
  FL: 2,
}

function lisaFill(cluster: string): string {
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

function coverageFill(cov: number | undefined): string {
  if (cov === undefined || !Number.isFinite(cov)) return 'var(--map-land-fill)'
  if (cov < 0.35) return 'var(--signal-oxblood)'
  if (cov < 0.7) return 'var(--signal-amber)'
  if (cov < 0.9) return 'var(--signal-prussian)'
  return 'var(--signal-sage)'
}

function stratificationFill(count: number | undefined): string {
  if (!count) return 'var(--map-land-fill)'
  if (count >= 10) return 'var(--signal-prussian)'
  if (count >= 5) return 'var(--signal-sage)'
  if (count >= 3) return 'var(--signal-amber)'
  return 'var(--signal-violet)'
}

export function SpatialAtlasExplorer({
  theme,
  activeInquiryId,
  gazetteerPlaces = [],
  moranSummary = null,
  stateCoverageRows = [],
  corpusCounts,
  defaultProjection = 'globe',
  defaultLens = 'archive',
  compact = false,
  onOpenInquiry,
  onInspectArk,
  onExitToReading,
}: SpatialAtlasExplorerProps) {
  const uid = useId().replace(/:/g, '_')

  const [projection, setProjection] =
    useState<AtlasProjectionMode>(defaultProjection)
  const [morphT, setMorphT] = useState<number>(
    defaultProjection === 'flat' ? 1 : 0,
  )
  const [lens, setLens] = useState<AtlasSpatialLens>(defaultLens)
  const [activeFacet, setActiveFacet] = useState<InquiryFacet>('All')
  const [rotLon, setRotLon] = useState<number>(DEFAULT_ROT_LON)
  const [rotLat, setRotLat] = useState<number>(DEFAULT_ROT_LAT)
  const [zoom, setZoom] = useState<number>(1.0)
  const [isDragging, setIsDragging] = useState<boolean>(false)

  const initialInq = useMemo(
    () =>
      CASE_INQUIRIES.find((c) => c.id === activeInquiryId) ?? CASE_INQUIRIES[0],
    [activeInquiryId],
  )
  const [selectedInquiryId, setSelectedInquiryId] = useState<string>(
    initialInq.id,
  )
  const [focalSelection, setFocalSelection] =
    useState<AtlasFocalSelection | null>(() => ({
      kind: 'inquiry',
      inquiry: initialInq,
      anchor: getInquiryGeoAnchor(initialInq.id),
    }))
  const [hoveredInquiry, setHoveredInquiry] = useState<CaseInquiryItem | null>(
    null,
  )

  const dragRef = useRef<{
    active: boolean
    startX: number
    startY: number
    startLon: number
    startLat: number
  }>({
    active: false,
    startX: 0,
    startY: 0,
    startLon: DEFAULT_ROT_LON,
    startLat: DEFAULT_ROT_LAT,
  })

  const morphTRef = useRef<number>(morphT)
  useEffect(() => {
    morphTRef.current = morphT
  }, [morphT])

  // Smooth morph animation between Orthographic 3D Globe (0) and Flat Albers Equal-Area (1)
  useEffect(() => {
    const target = projection === 'flat' ? 1 : 0
    const prefersReduced =
      typeof window !== 'undefined' &&
      typeof window.matchMedia === 'function' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches

    const startT = morphTRef.current
    const delta = target - startT

    if (prefersReduced || Math.abs(delta) < 0.002) {
      const immediateId = window.requestAnimationFrame(() => {
        setMorphT(target)
      })
      return () => window.cancelAnimationFrame(immediateId)
    }

    let rafId = 0
    const duration = 620
    const t0 = performance.now()

    const step = (now: number) => {
      const u = Math.min(1, (now - t0) / duration)
      // Smooth cubic ease-out
      const eased = 1 - Math.pow(1 - u, 3)
      setMorphT(startT + delta * eased)
      if (u < 1) {
        rafId = window.requestAnimationFrame(step)
      } else {
        setMorphT(target)
      }
    }
    rafId = window.requestAnimationFrame(step)
    return () => window.cancelAnimationFrame(rafId)
  }, [projection])

  // Keyboard shortcut [M] toggles Globe 3D <-> Flat Albers Equal-Area inside Atlas
  useEffect(() => {
    if (compact) return
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey) return
      const target = e.target as HTMLElement | null
      if (
        target &&
        (target.tagName === 'INPUT' ||
          target.tagName === 'TEXTAREA' ||
          target.tagName === 'SELECT' ||
          target.isContentEditable)
      ) {
        return
      }
      if (e.key === 'm' || e.key === 'M') {
        e.preventDefault()
        setProjection((p) => (p === 'globe' ? 'flat' : 'globe'))
      } else if (e.key === 'r' || e.key === 'R') {
        e.preventDefault()
        setRotLon(DEFAULT_ROT_LON)
        setRotLat(DEFAULT_ROT_LAT)
        setZoom(1.0)
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [compact])

  const slewToCoords = useCallback((lon: number, lat: number) => {
    setRotLon(normalizeLon(lon))
    setRotLat(Math.max(-55, Math.min(65, lat)))
  }, [])

  const globeParams = useMemo<GlobeViewParams>(
    () => ({
      rotLon,
      rotLat,
      cx: 480,
      cy: 294,
      radius: 274 * zoom,
    }),
    [rotLon, rotLat, zoom],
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

  // Filtered inquiries for the facet rail
  const facetInquiries = useMemo(() => {
    if (activeFacet === 'All') {
      return CASE_INQUIRIES.filter((c) => c.featuredInAll)
    }
    return CASE_INQUIRIES.filter((c) => c.facets.includes(activeFacet))
  }, [activeFacet])

  // Graticule lines for 3D Globe atmosphere (fade out smoothly when flat)
  const graticulePaths = useMemo(() => {
    if (morphT > 0.92) return []
    const lines: string[] = []
    for (let lon = -180; lon < 180; lon += 30) {
      const cmds: string[] = []
      for (let lat = -75; lat <= 75; lat += 10) {
        const pt = projectOrthographic(lat, lon, globeParams)
        if (pt.visible) {
          cmds.push(`${cmds.length === 0 ? 'M' : 'L'}${pt.x.toFixed(1)},${pt.y.toFixed(1)}`)
        }
      }
      if (cmds.length > 2) lines.push(cmds.join(' '))
    }
    for (let lat = -60; lat <= 60; lat += 30) {
      const cmds: string[] = []
      for (let lon = -180; lon <= 180; lon += 10) {
        const pt = projectOrthographic(lat, lon, globeParams)
        if (pt.visible) {
          cmds.push(`${cmds.length === 0 ? 'M' : 'L'}${pt.x.toFixed(1)},${pt.y.toFixed(1)}`)
        }
      }
      if (cmds.length > 2) lines.push(cmds.join(' '))
    }
    return lines
  }, [globeParams, morphT])

  const worldPaths = useMemo(() => {
    if (morphT > 0.94) return []
    return WORLD_CONTINENTS.map((cont) => ({
      id: cont.id,
      d: ringsToMorphedSvgPath(cont.rings, morphT, globeParams),
    })).filter((c) => c.d.length > 0)
  }, [globeParams, morphT])

  const statePaths = useMemo(
    () =>
      US_ALBERS_STATES.map((st) => {
        const d = ringsToMorphedSvgPath(st.rings, morphT, globeParams)
        const center = projectMorphed(
          st.centroid[1],
          st.centroid[0],
          morphT,
          globeParams,
        )
        return { ...st, d, center }
      }),
    [globeParams, morphT],
  )

  const treatyPaths = useMemo(
    () =>
      HISTORICAL_TREATY_POLYGONS.map((tp) => ({
        ...tp,
        d: ringsToMorphedSvgPath(tp.rings, morphT, globeParams),
        center: projectMorphed(tp.centroid[1], tp.centroid[0], morphT, globeParams),
      })),
    [globeParams, morphT],
  )

  const activeFocusInquiryId =
    hoveredInquiry?.id ??
    (focalSelection?.kind === 'inquiry'
      ? focalSelection.inquiry?.id
      : selectedInquiryId) ??
    selectedInquiryId

  const renderedArcs = useMemo(
    () =>
      SPATIAL_LINEAGE_ARCS.map((arc) => {
        const geom = buildMorphedArcPath(arc.from, arc.to, morphT, globeParams)
        const isHighlighted =
          arc.fromInquiryId === activeFocusInquiryId ||
          arc.toInquiryId === activeFocusInquiryId
        return { ...arc, ...geom, isHighlighted }
      }).filter((a) => a.visible && a.d.length > 0),
    [activeFocusInquiryId, globeParams, morphT],
  )

  // Curated archival halos plotted cleanly with 9-tier uncertainty radii (zero false pins)
  const inquiryHalos = useMemo(() => {
    return CASE_INQUIRIES.filter(
      (inq) =>
        activeFacet === 'All'
          ? Boolean(inq.featuredInAll) ||
            inq.id === selectedInquiryId ||
            inq.id === hoveredInquiry?.id
          : inq.facets.includes(activeFacet) || inq.id === selectedInquiryId,
    )
      .map((inq) => {
        const anchor = INQUIRY_GEO_ANCHORS[inq.id]
        if (!anchor) return null
        const pt = projectMorphed(anchor.lat, anchor.lon, morphT, globeParams)
        if (!pt.visible) return null
        const haloR = Math.min(
          30,
          Math.max(10, Math.log10(Math.max(anchor.uncertaintyRadiusMeters, 1000)) * 5.2),
        )
        return { inq, anchor, pt, haloR }
      })
      .filter((x): x is NonNullable<typeof x> => x !== null)
  }, [activeFacet, globeParams, hoveredInquiry?.id, morphT, selectedInquiryId])

  const projectedGazetteer = useMemo(() => {
    if (lens !== 'archive' || gazetteerPlaces.length === 0) return []
    return gazetteerPlaces
      .filter(
        (p) =>
          typeof p.latitude === 'number' && typeof p.longitude === 'number',
      )
      .slice(0, 14)
      .map((p) => {
        const pt = projectMorphed(p.latitude!, p.longitude!, morphT, globeParams)
        const r = Math.min(
          26,
          Math.max(
            9,
            Math.log10(Math.max(p.uncertaintyRadiusMeters ?? 12000, 1000)) * 4.8,
          ),
        )
        return { place: p, pt, r }
      })
      .filter((item) => item.pt.visible)
  }, [gazetteerPlaces, globeParams, lens, morphT])

  const handleSelectInquiryNode = useCallback(
    (inq: CaseInquiryItem) => {
      const anchor = getInquiryGeoAnchor(inq.id)
      setSelectedInquiryId(inq.id)
      setFocalSelection({ kind: 'inquiry', inquiry: inq, anchor })
      if (projection === 'globe') {
        slewToCoords(anchor.lon, anchor.lat)
      }
    },
    [projection, slewToCoords],
  )

  const handleSelectState = useCallback(
    (st: (typeof statePaths)[number]) => {
      const stateInquiries = getInquiriesForState(st.abbr)
      setFocalSelection({
        kind: 'state',
        stateAbbr: st.abbr,
        stateName: st.name,
        stateFips: st.fips,
        lisa: lisaByAbbr.get(st.abbr) ?? null,
        coverage: covByAbbr.get(st.abbr) ?? null,
        stateInquiries,
      })
    },
    [covByAbbr, lisaByAbbr],
  )

  const handlePointerDown = (e: React.PointerEvent<SVGSVGElement>) => {
    if (projection !== 'globe') return
    if ((e.target as HTMLElement)?.closest('[role="button"]')) return
    dragRef.current = {
      active: true,
      startX: e.clientX,
      startY: e.clientY,
      startLon: rotLon,
      startLat: rotLat,
    }
    setIsDragging(true)
    e.currentTarget.setPointerCapture(e.pointerId)
  }

  const handlePointerMove = (e: React.PointerEvent<SVGSVGElement>) => {
    if (!dragRef.current.active || projection !== 'globe') return
    const dx = e.clientX - dragRef.current.startX
    const dy = e.clientY - dragRef.current.startY
    const sensitivity = 0.28 / zoom
    setRotLon(normalizeLon(dragRef.current.startLon - dx * sensitivity))
    setRotLat(
      Math.max(-65, Math.min(70, dragRef.current.startLat + dy * sensitivity)),
    )
  }

  const handlePointerUp = (e: React.PointerEvent<SVGSVGElement>) => {
    if (!dragRef.current.active) return
    dragRef.current.active = false
    setIsDragging(false)
    if (e.currentTarget.hasPointerCapture(e.pointerId)) {
      e.currentTarget.releasePointerCapture(e.pointerId)
    }
  }

  const connectedForFocal = useMemo(() => {
    if (!focalSelection) return []
    if (focalSelection.kind === 'inquiry' && focalSelection.anchor) {
      return focalSelection.anchor.connectedInquiryIds
        .map((id) => CASE_INQUIRIES.find((c) => c.id === id))
        .filter((c): c is CaseInquiryItem => Boolean(c))
    }
    if (focalSelection.kind === 'treaty' && focalSelection.treaty) {
      const id = focalSelection.treaty.id
      if (id.includes('bridger')) {
        return CASE_INQUIRIES.filter((c) =>
          ['inq-fort-bridger-spatial', 'inq-rock-springs-chrono'].includes(c.id),
        )
      }
      if (id.includes('guadalupe')) {
        return CASE_INQUIRIES.filter((c) =>
          ['inq-guadalupe-hidalgo-1848', 'inq-bracero-1942', 'inq-mendez-1947'].includes(
            c.id,
          ),
        )
      }
      return CASE_INQUIRIES.filter((c) =>
        ['inq-freedmen-1866', 'inq-tulsa-1921-mse'].includes(c.id),
      )
    }
    return []
  }, [focalSelection])

  // Derive Guide Companion posture & plain-language guidance from active atlas state
  const atlasGuideState = useMemo<{
    mode: GuideFormMode
    feeling: GuideFeeling
    note: string
  }>(() => {
    const active = hoveredInquiry ?? focalSelection?.inquiry ?? initialInq
    if (lens === 'nibrs_coverage') {
      return {
        mode: 'sphere',
        feeling: 'cautious',
        note: 'In 2021, FBI reporting switched to NIBRS and national coverage dropped to 64.8% (CA 14%, FL 18%, NY 28%) — flatten to Equal-Area [M] to compare state coverage.',
      }
    }
    if (lens === 'lisa') {
      return {
        mode: 'sphere',
        feeling: 'listening',
        note: 'State Moran’s I / BH-FDR clusters reflect aggregate reporting correlation across borders — sub-municipal targeting is strictly blocked by Ring-0 policy.',
      }
    }
    if (active.visualKind === 'r3_firewall') {
      return {
        mode: 'human',
        feeling: 'solemn',
        note: `Focused on ${getInquiryGeoAnchor(active.id).regionLabel} — R3 legal firewall separates documented harm, active court tracks, and statutory determinations.`,
      }
    }
    if (active.sentinelMode === 'sphere') {
      return {
        mode: 'sphere',
        feeling: 'thinking',
        note: `Drag the globe or switch to Flat Equal-Area [M] to inspect uncertainty bounds and reporting assumptions for ${getInquiryGeoAnchor(active.id).regionLabel}.`,
      }
    }
    return {
      mode: 'human',
      feeling: hoveredInquiry ? 'listening' : 'calm',
      note: 'Drag to orbit the globe, click any luminous uncertainty halo or state, or press [M] to flatten into distortion-free USGS Albers Equal-Area.',
    }
  }, [focalSelection?.inquiry, hoveredInquiry, initialInq, lens])

  const sphereOpacity = Math.max(0, 1 - morphT * 1.15)
  const insetOpacity = Math.max(0, (morphT - 0.55) / 0.45)

  return (
    <section
      className={`spatial-atlas-shell ${compact ? 'is-compact' : ''}`}
      data-testid="spatial-atlas-explorer"
      data-atlas-projection={projection}
      data-atlas-lens={lens}
      aria-label="Sonderance Interactive Globe and Flat Equal-Area Spatial Explorer"
    >
      {/* Top HUD Bar: Projection Morph Toggle + Spatial Lens Switcher */}
      <div className="atlas-top-hud">
        <div className="atlas-title-block">
          <div className="atlas-title-row">
            {compact ? (
              <h2 className="atlas-heading">Spatial Archive &amp; Jurisdiction Atlas</h2>
            ) : (
              <h1 className="atlas-heading">Spatial Archive &amp; Jurisdiction Atlas</h1>
            )}
            <span className="atlas-projection-pill mono">
              {projection === 'globe'
                ? `Orthographic 3D · ${Math.abs(rotLat).toFixed(1)}°${rotLat >= 0 ? 'N' : 'S'}, ${Math.abs(rotLon).toFixed(1)}°${rotLon >= 0 ? 'E' : 'W'}`
                : 'USGS Albers Equal-Area Conic · 50 States + D.C.'}
            </span>
          </div>
          <p className="atlas-subtitle">
            <span className="tone-ink">
              Explore where verified histories, treaties, and reporting shocks meet.
            </span>{' '}
            <span className="tone-grey">
              Historical places render as honest 9-tier uncertainty halos — never false exact pins.
            </span>
          </p>
        </div>

        <div className="atlas-controls-cluster">
          {/* Globe <-> Flat Equal-Area Switcher */}
          <div
            className="atlas-segmented"
            role="group"
            aria-label="Map projection mode"
          >
            <button
              type="button"
              data-testid="atlas-projection-globe"
              className={`atlas-seg-btn ${projection === 'globe' ? 'is-active' : ''}`}
              aria-pressed={projection === 'globe'}
              onClick={() => setProjection('globe')}
            >
              Globe 3D
            </button>
            <button
              type="button"
              data-testid="atlas-projection-flat"
              className={`atlas-seg-btn ${projection === 'flat' ? 'is-active' : ''}`}
              aria-pressed={projection === 'flat'}
              onClick={() => setProjection('flat')}
            >
              Flat Equal-Area
            </button>
          </div>

          {/* Spatial Data Lenses */}
          <div
            className="atlas-segmented"
            role="group"
            aria-label="Spatial data layer"
          >
            {(
              [
                { id: 'archive', label: 'Archive & Treaties' },
                { id: 'nibrs_coverage', label: '2021 NIBRS Shock' },
                { id: 'lisa', label: 'Moran’s I / LISA' },
                { id: 'stratification', label: '90-Case Spread' },
              ] as const
            ).map((item) => (
              <button
                key={item.id}
                type="button"
                data-testid={`atlas-lens-${item.id}`}
                className={`atlas-seg-btn ${lens === item.id ? 'is-active' : ''}`}
                aria-pressed={lens === item.id}
                onClick={() => setLens(item.id)}
              >
                {item.label}
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* Main Atlas Stage Grid: Interactive Globe/Flat Viewport + Focal Inspector */}
      <div className="atlas-main-stage">
        {/* Left Quiet Facet & Inquiry Rail (Stage 2 Guided Spatial Selection) */}
        {!compact && (
          <aside
            className="atlas-inquiry-rail"
            aria-label="Filter archive inquiries by community or method"
          >
            <div className="atlas-rail-guide">
              <GuideCompanionDock
                mode={atlasGuideState.mode}
                theme={theme}
                feeling={atlasGuideState.feeling}
                note={atlasGuideState.note}
                size={88}
                compact
              />
            </div>

            <div className="atlas-rail-facets" role="group" aria-label="Atlas inquiry facets">
              {INQUIRY_FACETS.map((f) => (
                <button
                  key={f}
                  type="button"
                  className={`atlas-facet-chip ${activeFacet === f ? 'is-active' : ''}`}
                  aria-pressed={activeFacet === f}
                  onClick={() => setActiveFacet(f)}
                >
                  {f}
                </button>
              ))}
            </div>

            <ul className="atlas-rail-list" style={{ listStyle: 'none', margin: 0, padding: 0 }}>
              {facetInquiries.map((inq) => {
                const anchor = getInquiryGeoAnchor(inq.id)
                const isSelected = selectedInquiryId === inq.id
                return (
                  <li key={inq.id} style={{ margin: 0, padding: 0 }}>
                    <button
                      type="button"
                      className={`atlas-rail-item ${isSelected ? 'is-selected' : ''}`}
                      aria-current={isSelected ? 'true' : undefined}
                      onMouseEnter={() => {
                        setHoveredInquiry(inq)
                        if (projection === 'globe') {
                          slewToCoords(anchor.lon, anchor.lat)
                        }
                      }}
                      onMouseLeave={() => setHoveredInquiry(null)}
                      onFocus={() => setHoveredInquiry(inq)}
                      onBlur={() => setHoveredInquiry(null)}
                      onClick={() => handleSelectInquiryNode(inq)}
                    >
                      <span className="atlas-rail-q">{inq.question}</span>
                      <span className="atlas-rail-meta mono">
                        {anchor.regionLabel} · {anchor.eraLabel}
                      </span>
                    </button>
                  </li>
                )
              })}
            </ul>
          </aside>
        )}

        {/* Center Interactive Globe <-> Flat SVG Viewport */}
        <div className="atlas-viewport-wrap">
          <svg
            className={`atlas-svg ${projection === 'globe' ? (isDragging ? 'is-dragging' : 'is-draggable') : ''}`}
            viewBox="0 0 960 600"
            role="group"
            data-testid="spatial-atlas-svg"
            aria-label={
              projection === 'globe'
                ? 'Interactive 3D Orthographic Globe showing historical uncertainty halos, Indigenous treaties, cross-community lineage arcs, and all 50 US states plus D.C.'
                : 'Flat USGS Albers Equal-Area Conic map showing all 50 US states plus D.C., Indigenous treaties, uncertainty halos, LISA clusters, and 2021 NIBRS coverage.'
            }
            onPointerDown={handlePointerDown}
            onPointerMove={handlePointerMove}
            onPointerUp={handlePointerUp}
            onPointerCancel={handlePointerUp}
          >
            <title>Sonderance Interactive Globe and Albers Equal-Area Atlas</title>
            <defs>
              {/* Ocean sphere depth shading */}
              <radialGradient
                id={`globe_ocean_${uid}`}
                cx="42%"
                cy="38%"
                r="64%"
              >
                <stop offset="0%" stopColor="var(--atlas-ocean-inner)" />
                <stop offset="100%" stopColor="var(--atlas-ocean-outer)" />
              </radialGradient>

              {/* Atmospheric Fresnel rim glow (uixninja-inspired warm upper horizon + cool limb) */}
              <radialGradient
                id={`globe_fresnel_${uid}`}
                cx="50%"
                cy="42%"
                r="52%"
              >
                <stop offset="76%" stopColor="transparent" stopOpacity="0" />
                <stop
                  offset="94%"
                  stopColor="var(--atlas-rim-warm)"
                  stopOpacity={theme === 'dark' ? 0.42 : 0.24}
                />
                <stop
                  offset="100%"
                  stopColor="var(--atlas-rim-cool)"
                  stopOpacity={theme === 'dark' ? 0.56 : 0.34}
                />
              </radialGradient>

              {/* Outer atmospheric halo */}
              <radialGradient
                id={`globe_halo_${uid}`}
                cx="50%"
                cy="48%"
                r="50%"
              >
                <stop
                  offset="82%"
                  stopColor="var(--atlas-rim-warm)"
                  stopOpacity={theme === 'dark' ? 0.22 : 0.12}
                />
                <stop offset="100%" stopColor="transparent" stopOpacity="0" />
              </radialGradient>

              <clipPath id={`globe_clip_${uid}`}>
                <circle
                  cx={globeParams.cx}
                  cy={globeParams.cy}
                  r={globeParams.radius + 1}
                />
              </clipPath>
            </defs>

            {/* 3D Globe Atmosphere & Ocean Disc (smoothly fades out when flattened to Albers) */}
            {sphereOpacity > 0.01 && (
              <g opacity={sphereOpacity}>
                <circle
                  cx={globeParams.cx}
                  cy={globeParams.cy}
                  r={globeParams.radius * 1.14}
                  fill={`url(#globe_halo_${uid})`}
                />
                <circle
                  cx={globeParams.cx}
                  cy={globeParams.cy}
                  r={globeParams.radius}
                  fill={`url(#globe_ocean_${uid})`}
                  stroke="var(--atlas-rim-warm)"
                  strokeWidth={theme === 'dark' ? 1.5 : 1.1}
                />

                {/* Spherical Graticule */}
                <g clipPath={`url(#globe_clip_${uid})`} aria-hidden="true">
                  {graticulePaths.map((d, idx) => (
                    <path
                      key={idx}
                      d={d}
                      fill="none"
                      stroke="var(--atlas-graticule)"
                      strokeWidth="0.75"
                    />
                  ))}
                </g>

                {/* World Continental Context Layer */}
                <g clipPath={`url(#globe_clip_${uid})`} aria-hidden="true">
                  {worldPaths.map((cont) => (
                    <path
                      key={cont.id}
                      d={cont.d}
                      fill="var(--atlas-world-land)"
                      stroke="var(--atlas-world-stroke)"
                      strokeWidth="0.7"
                    />
                  ))}
                </g>
              </g>
            )}

            {/* Flat Albers Inset Frames (Alaska & Hawaii — smoothly fade in as flat projection settles) */}
            {insetOpacity > 0.02 && (
              <g opacity={insetOpacity} aria-hidden="true">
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
              </g>
            )}

            {/* 50 States + D.C. Interactive Choropleth & Jurisdiction Layer */}
            <g data-testid="atlas-states-layer">
              {statePaths.map((st) => {
                if (!st.d) return null
                const lisa = lisaByAbbr.get(st.abbr)
                const cov = covByAbbr.get(st.abbr)
                const stratCount = STRATIFICATION_STATE_COUNTS[st.abbr]
                const isSelected =
                  focalSelection?.kind === 'state' &&
                  focalSelection.stateAbbr === st.abbr

                let fill = 'var(--map-land-fill)'
                let fillOpacity = 0.92

                if (lens === 'lisa' && lisa) {
                  fill = lisaFill(lisa.cluster)
                  fillOpacity = lisa.cluster === 'NOT_SIGNIFICANT' ? 0.85 : 0.74
                } else if (lens === 'nibrs_coverage' && cov) {
                  fill = coverageFill(cov.nibrs_2021_coverage_share)
                  fillOpacity = 0.78
                } else if (lens === 'stratification' && stratCount) {
                  fill = stratificationFill(stratCount)
                  fillOpacity = 0.68
                }

                return (
                  <g
                    key={st.abbr}
                    data-state-abbr={st.abbr}
                    tabIndex={0}
                    role="button"
                    aria-label={`${st.name} (${st.abbr})${
                      lens === 'nibrs_coverage' && cov?.nibrs_2021_coverage_share !== undefined
                        ? `: 2021 NIBRS coverage ${Math.round(cov.nibrs_2021_coverage_share * 100)}%`
                        : lens === 'lisa' && lisa
                          ? `: LISA ${lisa.cluster}`
                          : ''
                    }`}
                    onClick={() => handleSelectState(st)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' || e.key === ' ') {
                        e.preventDefault()
                        handleSelectState(st)
                      }
                    }}
                    style={{ cursor: 'pointer' }}
                  >
                    <path
                      d={st.d}
                      fill={fill}
                      fillOpacity={fillOpacity}
                      stroke={isSelected ? 'var(--ink)' : 'var(--map-land-stroke)'}
                      strokeWidth={isSelected ? 1.9 : 0.85}
                    />
                    {st.abbr === 'CT' && lens !== 'archive' && st.center.visible && (
                      <circle
                        cx={st.center.x}
                        cy={st.center.y}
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

            {/* 3 Diachronic Indigenous Treaty Polygons (1848, 1866, 1868) */}
            {lens === 'archive' && (
              <g data-testid="atlas-treaties-layer">
                {treatyPaths.map((tp) => {
                  if (!tp.d) return null
                  const isSel =
                    focalSelection?.kind === 'treaty' &&
                    focalSelection.treaty?.id === tp.id
                  return (
                    <g
                      key={tp.id}
                      data-treaty-id={tp.id}
                      tabIndex={0}
                      role="button"
                      aria-label={`${tp.label} (${tp.edtf})`}
                      onClick={() =>
                        setFocalSelection({ kind: 'treaty', treaty: tp })
                      }
                      onKeyDown={(e) => {
                        if (e.key === 'Enter' || e.key === ' ') {
                          e.preventDefault()
                          setFocalSelection({ kind: 'treaty', treaty: tp })
                        }
                      }}
                      style={{ cursor: 'pointer' }}
                    >
                      <path
                        d={tp.d}
                        fill="var(--signal-violet)"
                        fillOpacity={isSel ? 0.28 : 0.13}
                        stroke="var(--signal-violet)"
                        strokeWidth={isSel ? 1.9 : 1.15}
                        strokeDasharray="5 3"
                      />
                    </g>
                  )
                })}
              </g>
            )}

            {/* Luminous Curved Cross-Community & Legal Lineage Arcs (uixninja-inspired) */}
            <g data-testid="atlas-lineage-arcs" aria-hidden="true">
              {renderedArcs.map((arc) => (
                <path
                  key={arc.id}
                  d={arc.d}
                  fill="none"
                  stroke={
                    arc.isHighlighted
                      ? 'var(--atlas-arc-active)'
                      : 'var(--atlas-arc)'
                  }
                  strokeWidth={arc.isHighlighted ? 2.1 : 1.05}
                  strokeOpacity={arc.isHighlighted ? 0.95 : 0.42}
                  strokeLinecap="round"
                />
              ))}
            </g>

            {/* Gazetteer Uncertainty Halos (subtle background witness rings) */}
            {lens === 'archive' && projectedGazetteer.length > 0 && (
              <g data-testid="atlas-gazetteer-layer">
                {projectedGazetteer.map(({ place, pt, r }, idx) => (
                  <g
                    key={`${place.placeName}-${idx}`}
                    tabIndex={0}
                    role="button"
                    aria-label={`Gazetteer uncertainty halo: ${place.placeName}`}
                    onClick={() =>
                      setFocalSelection({ kind: 'place', place })
                    }
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' || e.key === ' ') {
                        e.preventDefault()
                        setFocalSelection({ kind: 'place', place })
                      }
                    }}
                    style={{ cursor: 'pointer' }}
                  >
                    <circle
                      cx={pt.x}
                      cy={pt.y}
                      r={r}
                      fill="var(--signal-prussian)"
                      fillOpacity="0.08"
                      stroke="var(--signal-prussian)"
                      strokeOpacity="0.48"
                      strokeWidth="1"
                      strokeDasharray="3 2"
                    />
                  </g>
                ))}
              </g>
            )}

            {/* Curated Archival Inquiry 9-Tier Uncertainty Halos */}
            <g data-testid="atlas-inquiry-halos">
              {inquiryHalos.map(({ inq, anchor, pt, haloR }) => {
                const isSelected = activeFocusInquiryId === inq.id
                const isR3 = inq.visualKind === 'r3_firewall'
                const accent = isR3
                  ? 'var(--signal-oxblood)'
                  : inq.sentinelMode === 'sphere'
                    ? 'var(--signal-prussian)'
                    : 'var(--signal-terracotta)'
                return (
                  <g
                    key={inq.id}
                    data-atlas-inquiry={inq.id}
                    tabIndex={0}
                    role="button"
                    aria-label={`${anchor.regionLabel} (${anchor.eraLabel}): ${inq.question}`}
                    onMouseEnter={() => setHoveredInquiry(inq)}
                    onMouseLeave={() => setHoveredInquiry(null)}
                    onClick={() => handleSelectInquiryNode(inq)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' || e.key === ' ') {
                        e.preventDefault()
                        handleSelectInquiryNode(inq)
                      }
                    }}
                    style={{ cursor: 'pointer' }}
                  >
                    <circle
                      cx={pt.x}
                      cy={pt.y}
                      r={isSelected ? haloR * 1.15 : haloR * 0.82}
                      fill={accent}
                      fillOpacity={isSelected ? 0.24 : 0.12}
                      stroke={accent}
                      strokeWidth={isSelected ? 1.8 : 1.1}
                      strokeDasharray="4 2"
                    />
                    <circle
                      cx={pt.x}
                      cy={pt.y}
                      r={isSelected ? 4.8 : 3.2}
                      fill={accent}
                      stroke="var(--bg-elevated)"
                      strokeWidth="1.2"
                    />
                    {isSelected && (
                      <g>
                        <rect
                          x={Math.min(770, Math.max(20, pt.x - 74))}
                          y={Math.max(16, pt.y - haloR - 26)}
                          width={148}
                          height={20}
                          rx={3}
                          fill="var(--glass-bg-strong)"
                          stroke={accent}
                          strokeWidth="0.9"
                        />
                        <text
                          x={Math.min(844, Math.max(94, pt.x))}
                          y={Math.max(30, pt.y - haloR - 12)}
                          textAnchor="middle"
                          fontSize="10"
                          fill="var(--ink)"
                        >
                          {anchor.regionLabel.slice(0, 24)}
                        </text>
                      </g>
                    )}
                  </g>
                )
              })}
            </g>

            {/* Atmospheric Fresnel Rim Overlay (gives 3D sphere its crisp illuminated edge) */}
            {sphereOpacity > 0.01 && (
              <circle
                cx={globeParams.cx}
                cy={globeParams.cy}
                r={globeParams.radius}
                fill={`url(#globe_fresnel_${uid})`}
                opacity={sphereOpacity}
                pointerEvents="none"
              />
            )}
          </svg>

          {/* Bottom-Left Borderless Thin-Numeral Telemetry (uixninja-inspired) */}
          <div className="atlas-telemetry-hud" aria-label="Archive spatial summary">
            <div className="atlas-telemetry-metric">
              <span className="atlas-telemetry-num">
                {corpusCounts?.entities ?? 122}
              </span>
              <span className="atlas-telemetry-lbl">Entities</span>
            </div>
            <div className="atlas-telemetry-metric">
              <span className="atlas-telemetry-num">
                {corpusCounts?.stratifiedCases ?? 90}
              </span>
              <span className="atlas-telemetry-lbl">Stratified Cases</span>
            </div>
            <div className="atlas-telemetry-metric">
              <span className="atlas-telemetry-num">
                {corpusCounts?.r3Cases ?? 17}
              </span>
              <span className="atlas-telemetry-lbl">R3 Firewalls</span>
            </div>
            <div className="atlas-telemetry-metric">
              <span className="atlas-telemetry-num">
                {corpusCounts?.datasets ?? 11}
              </span>
              <span className="atlas-telemetry-lbl">Parquet Panels</span>
            </div>
            {lens === 'lisa' && moranSummary && (
              <div className="atlas-telemetry-metric">
                <span className="atlas-telemetry-num">
                  {formatNumber(moranSummary.morans_i, 3)}
                </span>
                <span className="atlas-telemetry-lbl">Global Moran’s I</span>
              </div>
            )}
          </div>

          {/* Bottom-Center Floating Camera Pill (uixninja-inspired) */}
          <div
            className="atlas-camera-pill"
            role="group"
            aria-label="Globe camera and projection controls"
          >
            <button
              type="button"
              className="atlas-cam-btn"
              aria-label="Zoom out"
              disabled={projection === 'flat'}
              onClick={() => setZoom((z) => Math.max(0.72, Number((z - 0.16).toFixed(2))))}
            >
              −
            </button>
            <button
              type="button"
              className="atlas-cam-btn"
              aria-label="Reset view to United States"
              onClick={() => {
                setRotLon(DEFAULT_ROT_LON)
                setRotLat(DEFAULT_ROT_LAT)
                setZoom(1.0)
              }}
            >
              ◎
            </button>
            <button
              type="button"
              className="atlas-cam-btn"
              aria-label="Zoom in"
              disabled={projection === 'flat'}
              onClick={() => setZoom((z) => Math.min(1.65, Number((z + 0.16).toFixed(2))))}
            >
              +
            </button>
            <span className="atlas-cam-sep" aria-hidden="true" />
            <button
              type="button"
              className="atlas-cam-btn atlas-cam-morph"
              aria-label="Toggle Globe 3D and Flat Equal-Area projection (shortcut M)"
              onClick={() =>
                setProjection((p) => (p === 'globe' ? 'flat' : 'globe'))
              }
            >
              <kbd className="keycap keycap-sm">M</kbd>
              <span>{projection === 'globe' ? 'Flatten' : 'Globe'}</span>
            </button>
            {onExitToReading && (
              <>
                <span className="atlas-cam-sep" aria-hidden="true" />
                <button
                  type="button"
                  className="atlas-cam-btn atlas-cam-morph"
                  onClick={onExitToReading}
                >
                  <span>Reading Stage →</span>
                </button>
              </>
            )}
          </div>
        </div>

        {/* Right Frosted Focal Inspector Card */}
        <div className="atlas-focal-wrap">
          <AtlasFocalCard
            selection={focalSelection}
            connectedInquiries={connectedForFocal}
            onOpenInquiry={onOpenInquiry}
            onSelectInquiryPreview={handleSelectInquiryNode}
            onInspectArk={onInspectArk}
          />
        </div>
      </div>
    </section>
  )
}
