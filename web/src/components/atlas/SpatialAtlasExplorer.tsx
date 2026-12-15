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
import type {
  GazetteerPlacePoint,
  LisaStateUnit,
  SpatialMoranSummary,
  StateCoverageDatum,
} from '../charts/AlbersSpatialMapChart'
import {
  ArchivalGuideCanvas,
  type SonderanceTheme,
} from '../guide/ArchivalGuideCanvas'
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

const DEFAULT_ROT_LON = -95.5
const DEFAULT_ROT_LAT = 37.5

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
      return 'var(--signal-carmine)'
    case 'LOW_LOW':
      return 'var(--accent)'
    case 'HIGH_LOW':
      return 'var(--signal-ochre)'
    case 'LOW_HIGH':
      return 'var(--signal-pine)'
    default:
      return 'var(--globe-land-focus)'
  }
}

function coverageFill(cov: number | undefined): string {
  if (cov === undefined || !Number.isFinite(cov)) return 'var(--globe-land-focus)'
  if (cov < 0.35) return 'var(--signal-carmine)'
  if (cov < 0.7) return 'var(--signal-ochre)'
  if (cov < 0.9) return 'var(--accent)'
  return 'var(--signal-pine)'
}

function stratificationFill(count: number): string {
  if (count >= 10) return 'var(--accent)'
  if (count >= 5) return 'var(--signal-ochre)'
  if (count >= 2) return 'var(--signal-pine)'
  return 'var(--globe-land-focus)'
}

export function SpatialAtlasExplorer({
  theme,
  activeInquiryId,
  gazetteerPlaces = [],
  moranSummary,
  stateCoverageRows = [],
  corpusCounts,
  defaultProjection = 'globe',
  defaultLens = 'archive',
  compact = false,
  onOpenInquiry,
  onInspectArk,
}: SpatialAtlasExplorerProps) {
  const uid = useId().replace(/:/g, '')
  const [projection, setProjection] =
    useState<AtlasProjectionMode>(defaultProjection)
  const [morphT, setMorphT] = useState<number>(
    defaultProjection === 'flat' ? 1 : 0,
  )
  const [lens, setLens] = useState<AtlasSpatialLens>(defaultLens)
  const [inspectorTab, setInspectorTab] = useState<'focus' | 'stories'>('focus')
  const [activeFacet, setActiveFacet] = useState<InquiryFacet>('All')
  const [rot, setRot] = useState<{ lon: number; lat: number }>({
    lon: DEFAULT_ROT_LON,
    lat: DEFAULT_ROT_LAT,
  })
  const [zoom, setZoom] = useState<number>(1.0)
  const [dragging, setDragging] = useState<boolean>(false)
  const dragStartRef = useRef<{
    x: number
    y: number
    lon: number
    lat: number
    moved: boolean
  } | null>(null)
  const animRafRef = useRef<number>(0)

  const initialInquiry = useMemo(
    () =>
      CASE_INQUIRIES.find((c) => c.id === activeInquiryId) ??
      CASE_INQUIRIES[0],
    [activeInquiryId],
  )

  const [selection, setSelection] = useState<AtlasFocalSelection>(() => ({
    kind: 'inquiry',
    inquiry: initialInquiry,
    anchor: getInquiryGeoAnchor(initialInquiry.id),
  }))
  const [hoveredId, setHoveredId] = useState<string | null>(null)

  // Smooth Globe <-> Flat Equal-Area morph animation
  useEffect(() => {
    const target = projection === 'flat' ? 1 : 0
    const prefersReduced =
      typeof window !== 'undefined' &&
      typeof window.matchMedia === 'function' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches

    let rafId = 0
    const step = () => {
      if (prefersReduced) {
        setMorphT(target)
        return
      }
      setMorphT((prev) => {
        const diff = target - prev
        if (Math.abs(diff) < 0.008) return target
        rafId = window.requestAnimationFrame(step)
        return prev + diff * 0.16
      })
    }
    rafId = window.requestAnimationFrame(step)
    return () => {
      if (rafId) window.cancelAnimationFrame(rafId)
    }
  }, [projection])

  const flyToCoordinates = useCallback((targetLon: number, targetLat: number) => {
    const clampedLat = Math.max(-55, Math.min(68, targetLat))
    if (animRafRef.current) window.cancelAnimationFrame(animRafRef.current)
    const prefersReduced =
      typeof window !== 'undefined' &&
      typeof window.matchMedia === 'function' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches

    if (prefersReduced) {
      setRot({ lon: normalizeLon(targetLon), lat: clampedLat })
      return
    }

    const tick = () => {
      setRot((prev) => {
        let dLon = targetLon - prev.lon
        while (dLon > 180) dLon -= 360
        while (dLon < -180) dLon += 360
        const dLat = clampedLat - prev.lat
        if (Math.abs(dLon) < 0.14 && Math.abs(dLat) < 0.14) {
          return { lon: normalizeLon(targetLon), lat: clampedLat }
        }
        animRafRef.current = window.requestAnimationFrame(tick)
        return {
          lon: normalizeLon(prev.lon + dLon * 0.14),
          lat: prev.lat + dLat * 0.14,
        }
      })
    }
    animRafRef.current = window.requestAnimationFrame(tick)
  }, [])

  useEffect(() => {
    return () => {
      if (animRafRef.current) window.cancelAnimationFrame(animRafRef.current)
    }
  }, [])

  // Keyboard ergonomics: [M] Globe <-> Flat, [Enter] open focused story
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey) return
      const tag = (e.target as HTMLElement | null)?.tagName ?? ''
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return
      if (e.key === 'm' || e.key === 'M') {
        e.preventDefault()
        setProjection((p) => (p === 'globe' ? 'flat' : 'globe'))
      } else if (
        e.key === 'Enter' &&
        tag !== 'BUTTON' &&
        tag !== 'A' &&
        selection.kind === 'inquiry' &&
        selection.inquiry
      ) {
        e.preventDefault()
        onOpenInquiry(selection.inquiry)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onOpenInquiry, selection])

  // Index LISA & NIBRS state telemetry
  const lisaByAbbr = useMemo(() => {
    const map = new Map<string, LisaStateUnit>()
    for (const unit of moranSummary?.lisa_units ?? []) {
      map.set(unit.unit_id.toUpperCase(), unit)
    }
    return map
  }, [moranSummary])

  const coverageByAbbr = useMemo(() => {
    const map = new Map<string, StateCoverageDatum>()
    for (const row of stateCoverageRows) {
      map.set(row.state_abbr.toUpperCase(), row)
    }
    return map
  }, [stateCoverageRows])

  // Centered spacious coordinate frame shifted slightly left so right inspector sits cleanly over ocean
  const globeParams = useMemo<GlobeViewParams>(
    () => ({
      rotLon: rot.lon,
      rotLat: rot.lat,
      cx: 480,
      cy: 312,
      radius: 268 * zoom,
    }),
    [rot.lat, rot.lon, zoom],
  )

  // Real Natural Earth 110m continents
  const continentPaths = useMemo(
    () =>
      WORLD_CONTINENTS.map((c) => ({
        id: c.id,
        name: c.name,
        d: ringsToMorphedSvgPath(c.rings, morphT, globeParams),
      })),
    [globeParams, morphT],
  )

  const statePaths = useMemo(
    () =>
      US_ALBERS_STATES.map((st) => ({
        st,
        d: ringsToMorphedSvgPath(st.rings, morphT, globeParams),
      })),
    [globeParams, morphT],
  )

  const treatyPaths = useMemo(
    () =>
      HISTORICAL_TREATY_POLYGONS.map((t) => ({
        treaty: t,
        d: ringsToMorphedSvgPath(t.rings, morphT, globeParams),
      })),
    [globeParams, morphT],
  )

  const graticulePaths = useMemo(() => {
    if (morphT > 0.72) return []
    const out: string[] = []
    for (let lon = -180; lon < 180; lon += 20) {
      const pts: string[] = []
      for (let lat = -70; lat <= 78; lat += 6) {
        const p = projectOrthographic(lat, lon, globeParams)
        if (p.cosC >= 0.02) {
          pts.push(`${pts.length === 0 ? 'M' : 'L'}${p.x.toFixed(1)},${p.y.toFixed(1)}`)
        }
      }
      if (pts.length > 2) out.push(pts.join(' '))
    }
    for (let lat = -60; lat <= 75; lat += 15) {
      const pts: string[] = []
      for (let lon = -180; lon <= 180; lon += 6) {
        const p = projectOrthographic(lat, lon, globeParams)
        if (p.cosC >= 0.02) {
          pts.push(`${pts.length === 0 ? 'M' : 'L'}${p.x.toFixed(1)},${p.y.toFixed(1)}`)
        }
      }
      if (pts.length > 2) out.push(pts.join(' '))
    }
    return out
  }, [globeParams, morphT])

  const lineageArcs = useMemo(
    () =>
      SPATIAL_LINEAGE_ARCS.map((arc) => ({
        arc,
        ...buildMorphedArcPath(arc.from, arc.to, morphT, globeParams, 28),
      })),
    [globeParams, morphT],
  )

  const filteredInquiries = useMemo(() => {
    if (activeFacet === 'All') return CASE_INQUIRIES
    return CASE_INQUIRIES.filter((c) => c.facets.includes(activeFacet))
  }, [activeFacet])

  const projectedInquiryNodes = useMemo(() => {
    const visibleSet = new Set(filteredInquiries.map((c) => c.id))
    return Object.values(INQUIRY_GEO_ANCHORS)
      .filter((a) => visibleSet.has(a.inquiryId))
      .map((anchor) => {
        const inquiry = CASE_INQUIRIES.find((c) => c.id === anchor.inquiryId)
        if (!inquiry) return null
        const pt = projectMorphed(anchor.lat, anchor.lon, morphT, globeParams)
        return { anchor, inquiry, pt }
      })
      .filter((x): x is NonNullable<typeof x> => x !== null)
  }, [filteredInquiries, globeParams, morphT])

  const projectedPlaces = useMemo(
    () =>
      gazetteerPlaces
        .filter(
          (p): p is GazetteerPlacePoint & { latitude: number; longitude: number } =>
            p.latitude !== null &&
            p.longitude !== null &&
            Number.isFinite(p.latitude) &&
            Number.isFinite(p.longitude),
        )
        .slice(0, 14)
        .map((place) => ({
          place,
          pt: projectMorphed(place.latitude, place.longitude, morphT, globeParams),
        })),
    [gazetteerPlaces, globeParams, morphT],
  )

  const handleSelectInquiry = useCallback(
    (inq: CaseInquiryItem) => {
      const anchor = getInquiryGeoAnchor(inq.id)
      setSelection({ kind: 'inquiry', inquiry: inq, anchor })
      setInspectorTab('focus')
      if (projection === 'globe') {
        flyToCoordinates(anchor.lon, anchor.lat)
      }
    },
    [flyToCoordinates, projection],
  )

  const handleSelectState = useCallback(
    (abbr: string, name: string, fips: string) => {
      const inquiries = getInquiriesForState(abbr)
      setSelection({
        kind: 'state',
        stateAbbr: abbr,
        stateName: name,
        stateFips: fips,
        lisa: lisaByAbbr.get(abbr.toUpperCase()) ?? null,
        coverage: coverageByAbbr.get(abbr.toUpperCase()) ?? null,
        stateInquiries: inquiries,
      })
      setInspectorTab('focus')
    },
    [coverageByAbbr, lisaByAbbr],
  )

  const handleSelectTreaty = useCallback(
    (treaty: (typeof HISTORICAL_TREATY_POLYGONS)[number]) => {
      setSelection({ kind: 'treaty', treaty })
      setInspectorTab('focus')
    },
    [],
  )

  const connectedInquiries = useMemo(() => {
    if (selection.kind === 'inquiry' && selection.inquiry) {
      const activeId = selection.inquiry.id
      const ids = new Set<string>()
      for (const arc of SPATIAL_LINEAGE_ARCS) {
        if (arc.fromInquiryId === activeId) ids.add(arc.toInquiryId)
        if (arc.toInquiryId === activeId) ids.add(arc.fromInquiryId)
      }
      return Array.from(ids)
        .map((id) => CASE_INQUIRIES.find((c) => c.id === id))
        .filter((c): c is CaseInquiryItem => Boolean(c))
    }
    if (selection.kind === 'treaty' && selection.treaty) {
      return CASE_INQUIRIES.filter(
        (c) =>
          c.facets.includes('Indigenous') ||
          c.id === 'inq-fort-bridger-treaty' ||
          c.id === 'inq-rock-springs-chrono',
      )
    }
    return []
  }, [selection])

  // Living Guide Avatar mood & concise conversational note for the Atlas
  const guideState = useMemo<{
    mode: GuideFormMode
    feeling: GuideFeeling
    note: string
  }>(() => {
    if (lens === 'nibrs_coverage') {
      return {
        mode: 'sphere',
        feeling: 'cautious',
        note: 'Red and amber states had major police reporting drops in 2021 — click any state to compare 2021 against 2024.',
      }
    }
    if (lens === 'lisa') {
      return {
        mode: 'sphere',
        feeling: 'thinking',
        note: 'Showing regional clusters that hold up after statistical false-discovery checks. Press M to compare areas flat.',
      }
    }
    if (lens === 'stratification') {
      return {
        mode: 'sphere',
        feeling: 'listening',
        note: 'Viewing where our 90 stratified cases span regions and communities without exaggerating any single place.',
      }
    }
    if (selection.kind === 'treaty' && selection.treaty) {
      return {
        mode: 'human',
        feeling: 'solemn',
        note: `Viewing ${selection.treaty.label} — drawn as a historic territory rather than a point pin.`,
      }
    }
    if (selection.kind === 'inquiry' && selection.inquiry) {
      const isSolemn =
        selection.inquiry.visualKind === 'r3_firewall' ||
        selection.inquiry.visualKind === 'mse_capture_recapture'
      return {
        mode: selection.inquiry.sentinelMode,
        feeling: isSolemn ? 'solemn' : 'listening',
        note:
          projection === 'globe'
            ? 'Drag the globe to explore, or press Enter to open this story and its primary witnesses.'
            : 'Equal-area projection active so every state and treaty compares at true scale.',
      }
    }
    return {
      mode: 'human',
      feeling: 'calm',
      note: 'Drag the globe or pick any highlighted region — dashed rings mark approximate historical locations.',
    }
  }, [lens, projection, selection])

  // Pointer drag rotation for 3D Globe
  const handlePointerDown = (e: React.PointerEvent<SVGSVGElement>) => {
    if (projection !== 'globe') return
    if ((e.target as HTMLElement).closest('[data-atlas-interactive="true"]')) {
      return
    }
    dragStartRef.current = {
      x: e.clientX,
      y: e.clientY,
      lon: rot.lon,
      lat: rot.lat,
      moved: false,
    }
    setDragging(true)
    e.currentTarget.setPointerCapture?.(e.pointerId)
  }

  const handlePointerMove = (e: React.PointerEvent<SVGSVGElement>) => {
    const start = dragStartRef.current
    if (!start) return
    const dx = e.clientX - start.x
    const dy = e.clientY - start.y
    if (Math.abs(dx) > 2 || Math.abs(dy) > 2) start.moved = true
    const scale = 0.28 / zoom
    setRot({
      lon: normalizeLon(start.lon - dx * scale),
      lat: Math.max(-58, Math.min(72, start.lat + dy * scale)),
    })
  }

  const handlePointerUp = (e: React.PointerEvent<SVGSVGElement>) => {
    dragStartRef.current = null
    setDragging(false)
    if (e.currentTarget.hasPointerCapture?.(e.pointerId)) {
      e.currentTarget.releasePointerCapture(e.pointerId)
    }
  }

  const counts = corpusCounts ?? {
    entities: 122,
    assertions: 129,
    datasets: 11,
    r3Cases: 17,
    stratifiedCases: 90,
  }

  const sphereOpacity = Math.max(0, 1 - morphT * 1.45)

  return (
    <section
      className={`spatial-atlas-stage ${compact ? 'is-compact' : ''}`}
      data-testid="spatial-atlas-explorer"
      data-atlas-projection={projection}
      data-atlas-lens={lens}
      aria-label="Interactive 3D Globe and Equal-Area Spatial Archive Atlas"
    >
      {/* 100% FULL-BLEED INTERACTIVE 3D GLOBE <-> FLAT ALBERS EQUAL-AREA CANVAS */}
      <div className={`atlas-fullbleed-canvas ${dragging ? 'is-dragging' : ''}`}>
        <svg
          className="atlas-svg"
          viewBox="0 0 960 600"
          preserveAspectRatio="xMidYMid meet"
          role="group"
          aria-label={
            projection === 'globe'
              ? 'Interactive 3D Orthographic Globe with Natural Earth coastlines, US states, treaty territories, and linked archival stories'
              : 'Flat USGS Albers Equal-Area map of 50 US states, DC, treaty territories, and linked archival stories'
          }
          onPointerDown={handlePointerDown}
          onPointerMove={handlePointerMove}
          onPointerUp={handlePointerUp}
          onPointerCancel={handlePointerUp}
        >
          <defs>
            <clipPath id={`atlas-sphere-clip-${uid}`}>
              <circle
                cx={globeParams.cx}
                cy={globeParams.cy}
                r={globeParams.radius}
              />
            </clipPath>
            <radialGradient id={`atlas-ocean-${uid}`} cx="38%" cy="32%" r="68%">
              <stop offset="0%" stopColor="var(--globe-ocean-lit)" />
              <stop offset="70%" stopColor="var(--globe-ocean)" />
              <stop offset="100%" stopColor="var(--globe-ocean-edge)" />
            </radialGradient>
            <radialGradient id={`atlas-atmo-${uid}`} cx="50%" cy="50%" r="50%">
              <stop offset="80%" stopColor="var(--globe-atmo)" stopOpacity="0" />
              <stop offset="94%" stopColor="var(--globe-atmo)" stopOpacity="0.28" />
              <stop offset="100%" stopColor="var(--globe-atmo)" stopOpacity="0" />
            </radialGradient>
            <pattern
              id={`treaty-hatch-${uid}`}
              width="7"
              height="7"
              patternUnits="userSpaceOnUse"
              patternTransform="rotate(35)"
            >
              <line
                x1="0"
                y1="0"
                x2="0"
                y2="7"
                stroke="var(--signal-ochre)"
                strokeWidth="1.2"
                strokeOpacity="0.45"
              />
            </pattern>
          </defs>

          {/* 3D Atmospheric Rim Glow & Ocean Sphere (dissolves cleanly in Flat Albers mode) */}
          {sphereOpacity > 0.01 && (
            <g style={{ opacity: sphereOpacity }}>
              <circle
                cx={globeParams.cx}
                cy={globeParams.cy}
                r={globeParams.radius + 26}
                fill={`url(#atlas-atmo-${uid})`}
              />
              <circle
                cx={globeParams.cx}
                cy={globeParams.cy}
                r={globeParams.radius}
                fill={`url(#atlas-ocean-${uid})`}
                stroke="var(--globe-rim)"
                strokeWidth="1.2"
              />
            </g>
          )}

          {/* World Continents + Graticule clipped cleanly to the 3D sphere; frames Flat Albers cleanly inside the open safe-zone away from all HUD controls */}
          <g
            transform={
              morphT > 0.005
                ? `translate(${(-16 * morphT).toFixed(1)}, ${(108 * morphT).toFixed(1)}) scale(${(1 - 0.25 * morphT).toFixed(4)})`
                : undefined
            }
          >
            <g
              clipPath={
                morphT < 0.35 ? `url(#atlas-sphere-clip-${uid})` : undefined
              }
            >
              {graticulePaths.length > 0 && (
                <g
                  fill="none"
                  stroke="var(--globe-graticule)"
                  strokeWidth="0.6"
                  style={{ opacity: Math.max(0, 1 - morphT * 1.6) }}
                >
                  {graticulePaths.map((d, i) => (
                    <path key={i} d={d} />
                  ))}
                </g>
              )}

              {/* Authentic Natural Earth 110m landmasses */}
              {sphereOpacity > 0.01 && (
                <g style={{ opacity: sphereOpacity }}>
                  {continentPaths.map((c) =>
                    c.d ? (
                      <path
                        key={c.id}
                        d={c.d}
                        fill="var(--globe-land)"
                        stroke="var(--globe-coast)"
                        strokeWidth="0.8"
                        strokeLinejoin="round"
                      />
                    ) : null,
                  )}
                </g>
              )}

              {/* 50 US States + D.C. Equal-Area Interactive Layer */}
              <g data-testid="atlas-states-layer">
                {statePaths.map(({ st, d }) => {
                  if (!d) return null
                  const lisa = lisaByAbbr.get(st.abbr)
                  const cov = coverageByAbbr.get(st.abbr)
                  const stratCount = STRATIFICATION_STATE_COUNTS[st.abbr] ?? 0
                  let fill = 'var(--globe-land-focus)'
                  if (lens === 'nibrs_coverage') {
                    fill = coverageFill(cov?.nibrs_2021_coverage_share)
                  } else if (lens === 'lisa') {
                    fill = lisaFill(lisa?.cluster ?? 'NOT_SIGNIFICANT')
                  } else if (lens === 'stratification') {
                    fill = stratificationFill(stratCount)
                  }
                  const isSelected =
                    selection.kind === 'state' && selection.stateAbbr === st.abbr
                  return (
                    <path
                      key={st.abbr}
                      d={d}
                      data-state-abbr={st.abbr}
                      data-atlas-interactive="true"
                      className={`atlas-state-poly ${isSelected ? 'is-selected' : ''}`}
                      fill={fill}
                      fillOpacity={lens === 'archive' ? 0.92 : 0.78}
                      stroke={isSelected ? 'var(--accent)' : 'var(--globe-state-line)'}
                      strokeWidth={isSelected ? 1.6 : 0.65}
                      strokeLinejoin="round"
                      tabIndex={0}
                      role="button"
                      aria-label={`Inspect ${st.name}`}
                      onClick={() => handleSelectState(st.abbr, st.name, st.fips)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter' || e.key === ' ') {
                          e.preventDefault()
                          handleSelectState(st.abbr, st.name, st.fips)
                        }
                      }}
                    >
                      <title>{st.name}</title>
                    </path>
                  )
                })}
              </g>

              {/* 3 Diachronic Indigenous Treaty Territories (Hatched Polygons, Never Exact Pins) */}
              <g data-testid="atlas-treaties-layer">
                {treatyPaths.map(({ treaty, d }) => {
                  if (!d) return null
                  const isSelected =
                    selection.kind === 'treaty' &&
                    selection.treaty?.id === treaty.id
                  return (
                    <path
                      key={treaty.id}
                      d={d}
                      data-treaty-id={treaty.id}
                      data-atlas-interactive="true"
                      className={`atlas-treaty-poly ${isSelected ? 'is-selected' : ''}`}
                      fill={`url(#treaty-hatch-${uid})`}
                      stroke="var(--signal-ochre)"
                      strokeWidth={isSelected ? 2 : 1.1}
                      strokeDasharray="4 2.5"
                      tabIndex={0}
                      role="button"
                      aria-label={`Inspect ${treaty.label}`}
                      onClick={() => handleSelectTreaty(treaty)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter' || e.key === ' ') {
                          e.preventDefault()
                          handleSelectTreaty(treaty)
                        }
                      }}
                    >
                      <title>{treaty.label}</title>
                    </path>
                  )
                })}
              </g>
            </g>

            {/* Hair-Thin Curved Geodesic Lineage Threads (unclipped so elevated arcs soar gracefully) */}
            <g data-testid="atlas-lineage-arcs" fill="none">
              {lineageArcs.map(({ arc, d, visible }) => {
                if (!visible || !d) return null
                const isHighlighted =
                  selection.kind === 'inquiry' &&
                  (selection.inquiry?.id === arc.fromInquiryId ||
                    selection.inquiry?.id === arc.toInquiryId)
                return (
                  <path
                    key={arc.id}
                    d={d}
                    className={`atlas-lineage-arc ${isHighlighted ? 'is-highlighted' : ''}`}
                    stroke={
                      isHighlighted ? 'var(--accent)' : 'var(--globe-arc)'
                    }
                    strokeWidth={isHighlighted ? 1.75 : 1.0}
                    strokeOpacity={isHighlighted ? 0.92 : 0.44}
                    strokeLinecap="round"
                  />
                )
              })}
            </g>

            {/* Secondary Gazetteer Uncertainty Halos */}
            {projectedPlaces.length > 0 && (
              <g data-testid="atlas-gazetteer-halos">
                {projectedPlaces.map(({ place, pt }, pIdx) => {
                  if (!pt.visible) return null
                  return (
                    <circle
                      key={`${place.placeName}-${pIdx}`}
                      cx={pt.x}
                      cy={pt.y}
                      r={6.5}
                      fill="none"
                      stroke="var(--ink-muted)"
                      strokeWidth="0.9"
                      strokeDasharray="2 2"
                      strokeOpacity="0.65"
                      data-atlas-interactive="true"
                      className="atlas-place-halo"
                      onClick={() => {
                        setSelection({ kind: 'place', place })
                        setInspectorTab('focus')
                      }}
                    >
                      <title>{place.placeName}</title>
                    </circle>
                  )
                })}
              </g>
            )}

            {/* Story Uncertainty Halos & Luminous Origin Nodes (Never False Exact Pushpins) */}
            <g data-testid="atlas-inquiry-halos">
              {projectedInquiryNodes.map(({ anchor, inquiry, pt }) => {
                if (!pt.visible) return null
                const isSelected =
                  selection.kind === 'inquiry' &&
                  selection.inquiry?.id === inquiry.id
                const isHovered = hoveredId === inquiry.id
                const isR3 = inquiry.visualKind === 'r3_firewall'
                const nodeColor = isR3
                  ? 'var(--signal-carmine)'
                  : inquiry.sentinelMode === 'sphere'
                    ? 'var(--signal-ochre)'
                    : 'var(--accent)'
                const haloR = Math.min(
                  18,
                  Math.max(8, Math.log10(Math.max(1000, anchor.uncertaintyRadiusMeters)) * 2.9),
                )

                return (
                  <g
                    key={inquiry.id}
                    data-atlas-inquiry={inquiry.id}
                    data-atlas-interactive="true"
                    className={`atlas-inquiry-node ${isSelected ? 'is-selected' : ''}`}
                    tabIndex={0}
                    role="button"
                    aria-label={`${anchor.regionLabel}: ${inquiry.question}`}
                    onMouseEnter={() => setHoveredId(inquiry.id)}
                    onMouseLeave={() => setHoveredId((prev) => (prev === inquiry.id ? null : prev))}
                    onClick={() => handleSelectInquiry(inquiry)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' || e.key === ' ') {
                        e.preventDefault()
                        handleSelectInquiry(inquiry)
                      }
                    }}
                  >
                    <circle
                      cx={pt.x}
                      cy={pt.y}
                      r={isSelected || isHovered ? haloR + 3 : haloR}
                      fill={nodeColor}
                      fillOpacity={isSelected ? 0.14 : 0.05}
                      stroke={nodeColor}
                      strokeWidth={isSelected ? 1.45 : 0.9}
                      strokeDasharray="3.5 2.5"
                      strokeOpacity={isSelected || isHovered ? 0.92 : 0.52}
                    />
                    <circle
                      cx={pt.x}
                      cy={pt.y}
                      r={isSelected ? 4.2 : 2.8}
                      fill={nodeColor}
                      stroke="var(--bg-canvas)"
                      strokeWidth="1.2"
                    />
                    {(isSelected || isHovered) && (
                      <text
                        x={pt.x}
                        y={pt.y - haloR - 9}
                        textAnchor="middle"
                        className="atlas-node-label"
                      >
                        {anchor.regionLabel}
                      </text>
                    )}
                  </g>
                )
              })}
            </g>
          </g>
        </svg>
      </div>

      {/* TOP-LEFT OPEN-AIR COMPANION HUD (ZERO box/card behind avatar!) */}
      <div className="atlas-hud-topleft">
        <div className="atlas-companion-strip">
          <ArchivalGuideCanvas
            mode={guideState.mode}
            feeling={guideState.feeling}
            theme={theme}
            width={72}
            height={84}
            testId="sentinel-canvas"
          />
          <div className="atlas-companion-speech">
            <h1 className="atlas-stage-heading">Explore the archive</h1>
            <p className="atlas-companion-line">{guideState.note}</p>
          </div>
        </div>

        {/* Clean borderless Projection + Lens controls */}
        <div className="atlas-controls-cluster">
          <div
            className="atlas-seg-group"
            role="group"
            aria-label="Map projection"
          >
            <button
              type="button"
              data-testid="atlas-projection-globe"
              className={`atlas-seg-btn ${projection === 'globe' ? 'is-active' : ''}`}
              aria-pressed={projection === 'globe'}
              onClick={() => setProjection('globe')}
            >
              3D Globe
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

          <div
            className="atlas-lens-row"
            role="group"
            aria-label="Map data lens"
          >
            {(
              [
                ['archive', 'Stories'],
                ['nibrs_coverage', '2021 Drop'],
                ['lisa', 'Clusters'],
                ['stratification', '90 Cases'],
              ] as const
            ).map(([lensKey, label]) => (
              <button
                key={lensKey}
                type="button"
                data-testid={`atlas-lens-${lensKey}`}
                className={`atlas-lens-btn ${lens === lensKey ? 'is-active' : ''}`}
                aria-pressed={lens === lensKey}
                onClick={() => setLens(lensKey)}
              >
                {label}
              </button>
            ))}
          </div>

          {lens === 'nibrs_coverage' && (
            <div className="atlas-lens-key" aria-label="2021 reporting coverage scale">
              <span><i style={{ background: 'var(--signal-carmine)' }} />&lt;35%</span>
              <span><i style={{ background: 'var(--signal-ochre)' }} />35–70%</span>
              <span><i style={{ background: 'var(--accent)' }} />70–90%</span>
              <span><i style={{ background: 'var(--signal-pine)' }} />&gt;90%</span>
            </div>
          )}
          {lens === 'lisa' && (
            <div className="atlas-lens-key" aria-label="Spatial cluster key">
              <span><i style={{ background: 'var(--signal-carmine)' }} />High-High</span>
              <span><i style={{ background: 'var(--accent)' }} />Low-Low</span>
              <span><i style={{ background: 'var(--signal-ochre)' }} />High-Low</span>
              <span><i style={{ background: 'var(--signal-pine)' }} />Low-High</span>
            </div>
          )}
          {lens === 'stratification' && (
            <div className="atlas-lens-key" aria-label="Stratified case density">
              <span><i style={{ background: 'var(--accent)' }} />10+ cases</span>
              <span><i style={{ background: 'var(--signal-ochre)' }} />5–9</span>
              <span><i style={{ background: 'var(--signal-pine)' }} />2–4</span>
            </div>
          )}
        </div>
      </div>

      {/* BOTTOM-LEFT BORDERLESS THIN-NUMERAL TELEMETRY (directly inspired by @uixninja) */}
      <dl className="atlas-telemetry-bare" aria-label="Archive scope">
        <div>
          <dd className="mono">{counts.entities}</dd>
          <dt>Verified records</dt>
        </div>
        <div>
          <dd className="mono">{counts.stratifiedCases}</dd>
          <dt>Stratified cases</dt>
        </div>
        <div>
          <dd className="mono">{counts.r3Cases}</dd>
          <dt>Legal firewalls</dt>
        </div>
        <div>
          <dd className="mono">{counts.datasets}</dd>
          <dt>Data panels</dt>
        </div>
      </dl>

      {/* BOTTOM-CENTER MINIMAL CAMERA CONTROLS */}
      <div className="atlas-camera-bar" role="group" aria-label="Map controls">
        <button
          type="button"
          className="atlas-cam-btn"
          aria-label="Zoom out"
          onClick={() => setZoom((z) => Math.max(0.75, +(z - 0.16).toFixed(2)))}
        >
          −
        </button>
        <button
          type="button"
          className="atlas-cam-btn"
          aria-label="Reset map center"
          onClick={() => {
            setZoom(1)
            flyToCoordinates(DEFAULT_ROT_LON, DEFAULT_ROT_LAT)
          }}
        >
          Reset
        </button>
        <button
          type="button"
          className="atlas-cam-btn"
          aria-label="Zoom in"
          onClick={() => setZoom((z) => Math.min(1.65, +(z + 0.16).toFixed(2)))}
        >
          +
        </button>
        <span className="atlas-cam-sep" aria-hidden="true" />
        <button
          type="button"
          className="atlas-cam-btn"
          aria-keyshortcuts="M"
          onClick={() =>
            setProjection((p) => (p === 'globe' ? 'flat' : 'globe'))
          }
        >
          <kbd className="keycap keycap-sm">M</kbd>
          <span>{projection === 'globe' ? 'Flatten' : 'Globe'}</span>
        </button>
      </div>

      {/* RIGHT FLOATING INSPECTOR (ONE clean flat plane — ZERO nested cards, ZERO vertical colored bars) */}
      <aside className="atlas-inspector-island" aria-label="Atlas inspector">
        <div className="atlas-inspector-tabs" role="tablist">
          <button
            type="button"
            role="tab"
            aria-selected={inspectorTab === 'focus'}
            className={`atlas-inspector-tab ${inspectorTab === 'focus' ? 'is-active' : ''}`}
            onClick={() => setInspectorTab('focus')}
          >
            Selected
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={inspectorTab === 'stories'}
            className={`atlas-inspector-tab ${inspectorTab === 'stories' ? 'is-active' : ''}`}
            onClick={() => setInspectorTab('stories')}
          >
            Stories ({filteredInquiries.length})
          </button>
        </div>

        <div className="atlas-inspector-scroll">
          {inspectorTab === 'focus' ? (
            <AtlasFocalCard
              selection={selection}
              connectedInquiries={connectedInquiries}
              onOpenInquiry={onOpenInquiry}
              onSelectInquiryPreview={handleSelectInquiry}
              onInspectArk={onInspectArk}
            />
          ) : (
            <div className="atlas-stories-index">
              <div className="atlas-facet-strip" role="group" aria-label="Filter stories">
                {INQUIRY_FACETS.map((facet) => (
                  <button
                    key={facet}
                    type="button"
                    className={`atlas-facet-link ${activeFacet === facet ? 'is-active' : ''}`}
                    aria-pressed={activeFacet === facet}
                    onClick={() => setActiveFacet(facet)}
                  >
                    {facet}
                  </button>
                ))}
              </div>
              <div className="atlas-stories-list">
                {filteredInquiries.map((inq) => {
                  const isCurrent =
                    selection.kind === 'inquiry' &&
                    selection.inquiry?.id === inq.id
                  return (
                    <button
                      key={inq.id}
                      type="button"
                      className={`atlas-story-item ${isCurrent ? 'is-active' : ''}`}
                      onClick={() => handleSelectInquiry(inq)}
                    >
                      <span className="atlas-story-q">{inq.question}</span>
                      <span className="atlas-story-meta mono">{inq.shortMeta}</span>
                    </button>
                  )
                })}
              </div>
            </div>
          )}
        </div>
      </aside>
    </section>
  )
}
