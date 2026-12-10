import { useCallback, useEffect, useId, useMemo, useState } from 'react'
import { SPATIAL_LINEAGE_ARCS } from '../../data/inquiryGeoIndex'
import { US_ALBERS_STATES } from '../../data/usAlbersStates'
import { WORLD_CONTINENTS } from '../../data/worldAtlasGeometry'
import {
  buildMorphedArcPath,
  ringsToMorphedSvgPath,
  type GlobeViewParams,
} from '../atlas/atlasProjections'
import {
  ArchivalGuideCanvas,
  type SonderanceTheme,
} from '../guide/ArchivalGuideCanvas'
import type { GuideFeeling, GuideFormMode } from '../guide/guideStates'

type InfoSheetTab = 'principles' | 'methods' | 'sources'

interface OrientationBeat {
  id: string
  label: string
  leadInk: string
  leadGrey: string
  guideMode: GuideFormMode
  guideFeeling: GuideFeeling
  globeLon: number
  globeLat: number
  scopeNote: string
}

const ORIENTATION_BEATS: ReadonlyArray<OrientationBeat> = [
  {
    id: 'beat-witnesses',
    label: 'Original records',
    leadInk: 'History is rarely as simple as one headline.',
    leadGrey:
      'Let me walk you through the original letters, court files, and witness accounts, side by side.',
    guideMode: 'human',
    guideFeeling: 'calm',
    globeLon: -98,
    globeLat: 36,
    scopeNote: '122 verified historical records spanning 1870 to 2026',
  },
  {
    id: 'beat-uncertainty',
    label: 'Honest ranges',
    leadInk: 'When official records have gaps, I will not guess.',
    leadGrey:
      'Instead of drawing a false trend line, I show the full honest range the evidence actually supports.',
    guideMode: 'sphere',
    guideFeeling: 'thinking',
    globeLon: -84,
    globeLat: 37,
    scopeNote: '11 public data panels with explicit missing-data brackets',
  },
  {
    id: 'beat-dignity',
    label: 'Care and legal boundaries',
    leadInk: 'Some chapters involve real people and deep harm.',
    leadGrey:
      'Court allegations stay separate from lived testimony, and graphic quotes stay hidden until you ask.',
    guideMode: 'human',
    guideFeeling: 'solemn',
    globeLon: -74,
    globeLat: 40,
    scopeNote: '17 active-case legal firewalls and opt-in trauma safeguards',
  },
]

const INFO_SHEET_COPY: Record<
  InfoSheetTab,
  {
    title: string
    leadInk: string
    leadGrey: string
    specs: ReadonlyArray<{ label: string; value: string; detail: string }>
    notes: ReadonlyArray<{ title: string; body: string }>
  }
> = {
  principles: {
    title: 'How Sonderance reads the record',
    leadInk: 'Built so any reader can trace every claim back to the original page.',
    leadGrey:
      'No black-box summaries, no invented midpoints, and no sensationalized crime dashboards. Certainty is drawn honestly, and when records cannot support a prediction, we explain why and abstain.',
    specs: [
      { label: 'Synthesis path', value: 'Zero AI guesswork', detail: 'Deterministic record compiler' },
      { label: 'Missing data', value: 'Range brackets only', detail: 'No invented trend lines' },
      { label: 'Active cases', value: 'Four-lane separation', detail: 'Presumption of innocence & minor redaction' },
      { label: 'Graphic testimony', value: 'Hidden by default', detail: 'Revealed only when you opt in' },
    ],
    notes: [
      {
        title: 'Conflicting witnesses are shown together, never averaged.',
        body: 'When an 1885 telegraph dispatch reported 15 deaths and the Chinese Legation named 28, Sonderance collapses syndicated wire reprints into one origin chain and lets you read both accounts side by side.',
      },
      {
        title: 'Approximate places stay approximate.',
        body: 'Historical events and Indigenous treaty lands appear as honest geographic areas and soft uncertainty rings rather than misleading street pins.',
      },
      {
        title: 'Dignity protects living people.',
        body: 'Active legal cases strictly separate documented harm, official charges, community statements, and legal findings — with all minor names redacted.',
      },
    ],
  },
  methods: {
    title: 'How we measure uncertainty',
    leadInk: 'Numbers change when reporting rules change.',
    leadGrey:
      'In 2021, a federal reporting transition dropped voluntary police participation to 64.8% of the U.S. population. Household victimization surveys regularly count thirty times more bias incidents than police logs.',
    specs: [
      { label: 'Partial bounds', value: 'Manski intervals', detail: 'Zero central line inside brackets' },
      { label: 'Policy checks', value: 'HonestDiD sensitivity', detail: 'Tests whether trends could drift' },
      { label: 'Structural breaks', value: 'PELT change detection', detail: 'Flags coverage drops before trends' },
      { label: 'Under-counted tolls', value: 'Multi-list overlap', detail: 'Estimates people missed by every list' },
    ],
    notes: [
      {
        title: 'Why forecasts sometimes refuse to draw a line.',
        body: 'If police reporting rates are shifting in ways the data cannot pin down, any point forecast is fiction. Sonderance runs a five-stage eligibility check and shows bounds instead.',
      },
      {
        title: 'Equal-area maps prevent geographic distortion.',
        body: 'Switch between the 3D globe and the flat USGS Albers Equal-Area projection at any time with M so state and treaty sizes compare honestly.',
      },
    ],
  },
  sources: {
    title: 'Primary archives and long-term preservation',
    leadInk: 'Designed to remain readable for thirty years without external servers.',
    leadGrey:
      'Every letter, legislative petition, newspaper page, and public statistical panel is content-addressed and bundled cleanly offline with zero third-party CDNs or tracking.',
    specs: [
      { label: 'Permanent links', value: 'ARK identifiers', detail: 'Inspect any citation in one click' },
      { label: 'Page scans', value: 'Exact crop regions', detail: 'Verbatim text tied to scan coordinates' },
      { label: 'Offline edition', value: 'Zero CDN assets', detail: 'Works directly from local files' },
      { label: 'Audit trail', value: 'Signed ledger', detail: 'Tamper-evident publication snapshots' },
    ],
    notes: [
      {
        title: 'Direct access to primary documents.',
        body: 'Click any source link inside a story to slide open the original quote, scan region, provenance chain, and copyable citation.',
      },
      {
        title: 'Community stewardship and review.',
        body: 'Independent reviewers verify new submissions under quorum rules, and no author can approve their own contribution.',
      },
    ],
  },
}

function SonderanceEmblem({ className }: { className?: string }) {
  return (
    <svg className={className} viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <circle cx="12" cy="12" r="8.2" stroke="currentColor" strokeWidth="1.25" />
      <ellipse cx="12" cy="12" rx="3.8" ry="8.2" stroke="currentColor" strokeWidth="1.1" />
      <line x1="3.8" y1="12" x2="20.2" y2="12" stroke="currentColor" strokeWidth="1.1" />
    </svg>
  )
}

function ThemeGlyph({ theme }: { theme: SonderanceTheme }) {
  if (theme === 'dark') {
    return (
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden="true">
        <circle cx="12" cy="12" r="4.2" stroke="currentColor" strokeWidth="1.5" />
        <path
          d="M12 2.5V5M12 19v2.5M4.22 4.22l1.77 1.77M18.01 18.01l1.77 1.77M2.5 12H5M19 12h2.5M4.22 19.78l1.77-1.77M18.01 5.99l1.77-1.77"
          stroke="currentColor"
          strokeWidth="1.5"
          strokeLinecap="round"
        />
      </svg>
    )
  }
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <path
        d="M20.2 14.6A8.2 8.2 0 0 1 9.4 3.8a8.2 8.2 0 1 0 10.8 10.8Z"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  )
}

interface OrientationStageProps {
  theme: SonderanceTheme
  editionTag: string
  counts?: {
    sources: number
    entities: number
    assertions: number
    datasets: number
  } | null
  onEnterAtlas: () => void
  onEnterReading: () => void
  onSelectWorkbench: (section: 'dynamics' | 'explorer' | 'community') => void
  onToggleTheme: () => void
}

export function OrientationStage({
  theme,
  counts,
  onEnterAtlas,
  onEnterReading,
  onToggleTheme,
}: OrientationStageProps) {
  const [beatIdx, setBeatIdx] = useState<number>(0)
  const [infoTab, setInfoTab] = useState<InfoSheetTab | null>(null)
  const [rot, setRot] = useState<{ lon: number; lat: number }>({
    lon: ORIENTATION_BEATS[0].globeLon,
    lat: ORIENTATION_BEATS[0].globeLat,
  })
  const uid = useId().replace(/:/g, '')

  const beat = ORIENTATION_BEATS[beatIdx] ?? ORIENTATION_BEATS[0]

  // Gentle smooth camera rotation toward each story beat's region
  useEffect(() => {
    const targetLon = beat.globeLon
    const targetLat = beat.globeLat
    const prefersReduced =
      typeof window !== 'undefined' &&
      typeof window.matchMedia === 'function' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches

    let rafId = 0
    const step = () => {
      if (prefersReduced) {
        setRot({ lon: targetLon, lat: targetLat })
        return
      }
      setRot((prev) => {
        const dLon = targetLon - prev.lon
        const dLat = targetLat - prev.lat
        if (Math.abs(dLon) < 0.08 && Math.abs(dLat) < 0.08) {
          return { lon: targetLon, lat: targetLat }
        }
        rafId = window.requestAnimationFrame(step)
        return {
          lon: prev.lon + dLon * 0.085,
          lat: prev.lat + dLat * 0.085,
        }
      })
    }
    rafId = window.requestAnimationFrame(step)
    return () => {
      if (rafId) window.cancelAnimationFrame(rafId)
    }
  }, [beat.globeLon, beat.globeLat])

  const goNext = useCallback(() => {
    setBeatIdx((i) => (i + 1) % ORIENTATION_BEATS.length)
  }, [])

  const goPrev = useCallback(() => {
    setBeatIdx((i) => (i - 1 + ORIENTATION_BEATS.length) % ORIENTATION_BEATS.length)
  }, [])

  // Keyboard ergonomics: Enter -> Enter Atlas, Left/Right -> step beats, Esc -> close sheet
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey) return
      const tag = (e.target as HTMLElement | null)?.tagName ?? ''
      if (tag === 'INPUT' || tag === 'TEXTAREA') return

      if (infoTab !== null) {
        if (e.key === 'Escape') {
          e.preventDefault()
          setInfoTab(null)
        }
        return
      }
      if (tag === 'BUTTON' || tag === 'A') return
      if (e.key === 'Enter') {
        e.preventDefault()
        onEnterAtlas()
      } else if (e.key === 'ArrowRight') {
        e.preventDefault()
        goNext()
      } else if (e.key === 'ArrowLeft') {
        e.preventDefault()
        goPrev()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [goNext, goPrev, infoTab, onEnterAtlas])

  // Rising vast Earth horizon positioned cleanly below the open-air companion stage & action row
  const horizonGlobe = useMemo<GlobeViewParams>(
    () => ({
      rotLon: rot.lon,
      rotLat: rot.lat,
      cx: 720,
      cy: 1265,
      radius: 740,
    }),
    [rot.lon, rot.lat],
  )

  const continentPaths = useMemo(
    () =>
      WORLD_CONTINENTS.map((c) => ({
        id: c.id,
        d: ringsToMorphedSvgPath(c.rings, 0, horizonGlobe),
      })),
    [horizonGlobe],
  )

  const stateOutlinePaths = useMemo(
    () =>
      US_ALBERS_STATES.map((st) => ({
        abbr: st.abbr,
        d: ringsToMorphedSvgPath(st.rings, 0, horizonGlobe),
      })),
    [horizonGlobe],
  )

  const graticulePaths = useMemo(() => {
    const out: string[] = []
    for (let lon = -180; lon < 180; lon += 20) {
      const ring: Array<readonly [number, number]> = []
      for (let lat = -60; lat <= 80; lat += 6) ring.push([lon, lat])
      const pts: string[] = []
      for (const [lo, la] of ring) {
        const phi = (la * Math.PI) / 180
        const lam = (lo * Math.PI) / 180
        const phi0 = (horizonGlobe.rotLat * Math.PI) / 180
        const lam0 = (horizonGlobe.rotLon * Math.PI) / 180
        const cosC =
          Math.sin(phi0) * Math.sin(phi) +
          Math.cos(phi0) * Math.cos(phi) * Math.cos(lam - lam0)
        if (cosC < 0.02) continue
        const x = horizonGlobe.cx + horizonGlobe.radius * Math.cos(phi) * Math.sin(lam - lam0)
        const y =
          horizonGlobe.cy -
          horizonGlobe.radius *
            (Math.cos(phi0) * Math.sin(phi) -
              Math.sin(phi0) * Math.cos(phi) * Math.cos(lam - lam0))
        pts.push(`${pts.length === 0 ? 'M' : 'L'}${x.toFixed(1)},${y.toFixed(1)}`)
      }
      if (pts.length > 2) out.push(pts.join(' '))
    }
    for (let lat = -40; lat <= 70; lat += 15) {
      const pts: string[] = []
      for (let lon = -180; lon <= 180; lon += 5) {
        const phi = (lat * Math.PI) / 180
        const lam = (lon * Math.PI) / 180
        const phi0 = (horizonGlobe.rotLat * Math.PI) / 180
        const lam0 = (horizonGlobe.rotLon * Math.PI) / 180
        const cosC =
          Math.sin(phi0) * Math.sin(phi) +
          Math.cos(phi0) * Math.cos(phi) * Math.cos(lam - lam0)
        if (cosC < 0.02) continue
        const x = horizonGlobe.cx + horizonGlobe.radius * Math.cos(phi) * Math.sin(lam - lam0)
        const y =
          horizonGlobe.cy -
          horizonGlobe.radius *
            (Math.cos(phi0) * Math.sin(phi) -
              Math.sin(phi0) * Math.cos(phi) * Math.cos(lam - lam0))
        pts.push(`${pts.length === 0 ? 'M' : 'L'}${x.toFixed(1)},${y.toFixed(1)}`)
      }
      if (pts.length > 2) out.push(pts.join(' '))
    }
    return out
  }, [horizonGlobe])

  const ambientArcs = useMemo(
    () =>
      SPATIAL_LINEAGE_ARCS.slice(0, 4).map((arc) => ({
        id: arc.id,
        ...buildMorphedArcPath(arc.from, arc.to, 0, horizonGlobe, 26),
      })),
    [horizonGlobe],
  )

  const dynamicScopeNote =
    beatIdx === 0 && counts
      ? `${counts.entities} verified historical records and ${counts.assertions} cited statements`
      : beat.scopeNote

  const activeDoc = infoTab ? INFO_SHEET_COPY[infoTab] : null

  return (
    <div className="orientation-stage" data-testid="orientation-stage">
      {/* Vast Real Natural Earth 110m Rising Earth Horizon along the bottom edge */}
      <div className="orientation-globe-backdrop" aria-hidden="true">
        <svg
          className="orientation-globe-svg"
          viewBox="0 0 1440 900"
          preserveAspectRatio="xMidYMax slice"
        >
          <defs>
            <clipPath id={`horizon-clip-${uid}`}>
              <circle
                cx={horizonGlobe.cx}
                cy={horizonGlobe.cy}
                r={horizonGlobe.radius}
              />
            </clipPath>
            <radialGradient id={`horizon-ocean-${uid}`} cx="42%" cy="22%" r="72%">
              <stop offset="0%" stopColor="var(--globe-ocean-lit)" />
              <stop offset="68%" stopColor="var(--globe-ocean)" />
              <stop offset="100%" stopColor="var(--globe-ocean-edge)" />
            </radialGradient>
            <radialGradient id={`horizon-atmo-${uid}`} cx="50%" cy="50%" r="50%">
              <stop offset="86%" stopColor="var(--globe-atmo)" stopOpacity="0" />
              <stop offset="96%" stopColor="var(--globe-atmo)" stopOpacity="0.24" />
              <stop offset="100%" stopColor="var(--globe-atmo)" stopOpacity="0" />
            </radialGradient>
            <linearGradient id={`horizon-fade-${uid}`} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="var(--bg-canvas)" stopOpacity="0" />
              <stop offset="65%" stopColor="var(--bg-canvas)" stopOpacity="0" />
              <stop offset="100%" stopColor="var(--bg-canvas)" stopOpacity="0.72" />
            </linearGradient>
          </defs>

          {/* Soft atmospheric rim glow behind the Earth's curvature */}
          <circle
            cx={horizonGlobe.cx}
            cy={horizonGlobe.cy}
            r={horizonGlobe.radius + 32}
            fill={`url(#horizon-atmo-${uid})`}
          />

          {/* Earth sphere */}
          <circle
            cx={horizonGlobe.cx}
            cy={horizonGlobe.cy}
            r={horizonGlobe.radius}
            fill={`url(#horizon-ocean-${uid})`}
            stroke="var(--globe-rim)"
            strokeWidth="1.2"
          />

          <g clipPath={`url(#horizon-clip-${uid})`}>
            {/* Subtle cartographic graticule */}
            <g
              fill="none"
              stroke="var(--globe-graticule)"
              strokeWidth="0.65"
            >
              {graticulePaths.map((d, i) => (
                <path key={i} d={d} />
              ))}
            </g>

            {/* Authentic Natural Earth 110m landmasses */}
            <g>
              {continentPaths.map((c) =>
                c.d ? (
                  <path
                    key={c.id}
                    d={c.d}
                    fill="var(--globe-land)"
                    stroke="var(--globe-coast)"
                    strokeWidth="0.85"
                    strokeLinejoin="round"
                  />
                ) : null,
              )}
            </g>

            {/* Fine state boundaries */}
            <g>
              {stateOutlinePaths.map((st) =>
                st.d ? (
                  <path
                    key={st.abbr}
                    d={st.d}
                    fill="var(--globe-land-focus)"
                    stroke="var(--globe-state-line)"
                    strokeWidth="0.55"
                    strokeLinejoin="round"
                  />
                ) : null,
              )}
            </g>

            {/* Hair-thin luminous curved geodesic threads (no jagged straight sticks) */}
            <g fill="none">
              {ambientArcs.map((arc) =>
                arc.visible ? (
                  <path
                    key={arc.id}
                    d={arc.d}
                    stroke="var(--globe-arc)"
                    strokeWidth="1.15"
                    strokeLinecap="round"
                    strokeOpacity="0.62"
                  />
                ) : null,
              )}
            </g>
          </g>

          {/* Subtle bottom mist so the globe melts calmly into the frame edge */}
          <rect
            x="0"
            y="620"
            width="1440"
            height="280"
            fill={`url(#horizon-fade-${uid})`}
          />
        </svg>
      </div>

      {/* Bare 3-column floating header (zero box, zero bottom border) */}
      <header className="orientation-topbar">
        <div className="orientation-brand">
          <SonderanceEmblem className="orientation-brand-mark" />
          <span className="orientation-wordmark">Sonderance</span>
        </div>

        <nav className="orientation-doc-nav" aria-label="About Sonderance">
          {(
            [
              ['principles', 'Principles'],
              ['methods', 'Methods'],
              ['sources', 'Sources'],
            ] as const
          ).map(([key, label]) => (
            <button
              key={key}
              type="button"
              className="orientation-doc-link"
              aria-expanded={infoTab === key}
              data-active={infoTab === key ? 'true' : undefined}
              onClick={() => setInfoTab((prev) => (prev === key ? null : key))}
            >
              {label}
            </button>
          ))}
        </nav>

        <div className="orientation-top-actions">
          <button
            type="button"
            className="icon-ghost-btn"
            data-testid="orientation-theme-toggle"
            aria-pressed={theme === 'dark'}
            aria-label={
              theme === 'dark'
                ? 'Switch to Archival Paper light theme (T)'
                : 'Switch to Deep Obsidian dark theme (T)'
            }
            title={theme === 'dark' ? 'Switch to light (T)' : 'Switch to dark (T)'}
            onClick={onToggleTheme}
          >
            <ThemeGlyph theme={theme} />
          </button>
        </div>
      </header>

      {/* Open-air companion-led centerpiece (ZERO card box, ZERO shadow, anchored vertically) */}
      <main className="orientation-center">
        <div className="orientation-avatar-anchor">
          <ArchivalGuideCanvas
            mode={beat.guideMode}
            feeling={beat.guideFeeling}
            theme={theme}
            width={132}
            height={152}
            testId="sentinel-canvas"
          />
        </div>

        {/* Clean 3-beat hairline progress rail (zero 01/02/03 slop) */}
        <div className="orientation-beat-bar">
          <button
            type="button"
            className="orientation-step-arrow"
            onClick={goPrev}
            aria-label="Previous note"
          >
            <svg width="14" height="14" viewBox="0 0 16 16" fill="none" aria-hidden="true">
              <path
                d="M10 3.5L5.5 8L10 12.5"
                stroke="currentColor"
                strokeWidth="1.35"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            </svg>
          </button>

          <div
            className="orientation-beat-tracks"
            role="tablist"
            aria-label="Introduction notes"
          >
            {ORIENTATION_BEATS.map((b, idx) => (
              <button
                key={b.id}
                type="button"
                role="tab"
                aria-selected={idx === beatIdx}
                aria-label={b.label}
                className={`orientation-track-btn ${idx === beatIdx ? 'is-active' : ''}`}
                onClick={() => setBeatIdx(idx)}
              >
                <span className="orientation-track-line" aria-hidden="true" />
              </button>
            ))}
          </div>

          <button
            type="button"
            className="orientation-step-arrow"
            onClick={goNext}
            aria-label="Next note"
          >
            <svg width="14" height="14" viewBox="0 0 16 16" fill="none" aria-hidden="true">
              <path
                d="M6 3.5L10.5 8L6 12.5"
                stroke="currentColor"
                strokeWidth="1.35"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            </svg>
          </button>
        </div>

        {/* Fixed-height spoken editorial stage so controls below never jump */}
        <div className="orientation-statement-stage" aria-live="polite">
          <h1 className="orientation-headline" key={beat.id}>
            <span className="tone-ink">{beat.leadInk}</span>{' '}
            <span className="tone-grey">{beat.leadGrey}</span>
          </h1>
        </div>

        <button
          type="button"
          className="orientation-scope-note"
          onClick={() => setInfoTab('sources')}
        >
          {dynamicScopeNote}
        </button>

        {/* Single crisp game-like entry prompt + quiet secondary text link */}
        <div className="orientation-actions">
          <button
            type="button"
            className="enter-prompt-btn"
            data-testid="opening-start-btn"
            aria-keyshortcuts="Enter"
            onClick={onEnterAtlas}
          >
            <kbd className="keycap keycap-accent" aria-hidden="true">
              ↵
            </kbd>
            <span>Enter the Atlas</span>
          </button>

          <button
            type="button"
            className="orientation-quiet-link"
            data-testid="opening-read-dossiers-btn"
            onClick={onEnterReading}
          >
            or browse stories directly
          </button>
        </div>
      </main>

      {/* Unified Frosted Editorial Documentation Sheet (opens over full viewport) */}
      {infoTab && activeDoc && (
        <div
          className="frosted-overlay"
          role="dialog"
          aria-modal="true"
          aria-label={activeDoc.title}
          data-testid="orientation-info-sheet"
          onClick={() => setInfoTab(null)}
        >
          <div className="frosted-sheet" onClick={(e) => e.stopPropagation()}>
            <div className="frosted-sheet-top">
              <div className="frosted-sheet-tabs" role="tablist">
                {(
                  [
                    ['principles', 'Principles'],
                    ['methods', 'Methods'],
                    ['sources', 'Sources'],
                  ] as const
                ).map(([key, label]) => (
                  <button
                    key={key}
                    type="button"
                    role="tab"
                    aria-selected={infoTab === key}
                    className={`frosted-tab ${infoTab === key ? 'is-active' : ''}`}
                    onClick={() => setInfoTab(key)}
                  >
                    {label}
                  </button>
                ))}
              </div>
              <button
                type="button"
                className="chrome-key-btn"
                onClick={() => setInfoTab(null)}
              >
                <kbd className="keycap">Esc</kbd>
                <span>Close</span>
              </button>
            </div>

            <div className="frosted-sheet-grid">
              <div className="frosted-spec-col">
                <h2 className="frosted-col-heading">{activeDoc.title}</h2>
                <dl className="hairline-spec-list">
                  {activeDoc.specs.map((row) => (
                    <div key={row.label} className="hairline-spec-row">
                      <dt>{row.label}</dt>
                      <dd>
                        <strong>{row.value}</strong>
                        <span>{row.detail}</span>
                      </dd>
                    </div>
                  ))}
                </dl>
              </div>

              <div className="frosted-narrative-col">
                <p className="frosted-lead-statement">
                  <span className="tone-ink">{activeDoc.leadInk}</span>{' '}
                  <span className="tone-grey">{activeDoc.leadGrey}</span>
                </p>
                <div className="frosted-notes-list">
                  {activeDoc.notes.map((n) => (
                    <div key={n.title} className="frosted-note-row">
                      <h3>{n.title}</h3>
                      <p>{n.body}</p>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
