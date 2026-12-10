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

type InfoSheetTab = 'principles' | 'methodology' | 'architecture' | 'custody'

interface OrientationBeat {
  id: string
  num: string
  leadInk: string
  leadGrey: string
  guideMode: GuideFormMode
  guideFeeling: GuideFeeling
  globeLon: number
  globeLat: number
  caption: string
}

const ORIENTATION_BEATS: ReadonlyArray<OrientationBeat> = [
  {
    id: 'beat-witnesses',
    num: '01',
    leadInk: 'Every historical claim chained to verbatim primary witnesses.',
    leadGrey:
      'Inspect exact archival quotes, IIIF scan crops, and deduplicated wire dispatches — never ungrounded AI summaries or averaged casualty counts.',
    guideMode: 'human',
    guideFeeling: 'calm',
    globeLon: -102,
    globeLat: 39,
    caption: '122 verified entities · 129 versioned assertions · W3C & IIIF 3.0 custody',
  },
  {
    id: 'beat-uncertainty',
    num: '02',
    leadInk: 'Honest uncertainty bounds instead of false forecasts.',
    leadGrey:
      'When household surveys reveal ~30× more bias victimizations than police logs and 2021 NIBRS coverage drops to 64.8%, Sonderance shows Manski brackets or abstains.',
    guideMode: 'sphere',
    guideFeeling: 'thinking',
    globeLon: -88,
    globeLat: 38,
    caption: '11 Parquet panels · central-line-free Manski & HonestDiD · 5-Gate abstention',
  },
  {
    id: 'beat-dignity',
    num: '03',
    leadInk: 'Strict legal firewalls and dignity for living communities.',
    leadGrey:
      'Active contemporary cases separate documented harm, court charges under presumption of innocence, and statutory findings — with minors redacted and trauma testimony opt-in.',
    guideMode: 'human',
    guideFeeling: 'solemn',
    globeLon: -77,
    globeLat: 40,
    caption: '17 R3 firewalls · P06 redaction · 90 stratified cases · 30-year offline Pet-Rock archive',
  },
]

const INFO_SHEET_COPY: Record<
  InfoSheetTab,
  {
    title: string
    leadInk: string
    leadGrey: string
    specs: ReadonlyArray<{ label: string; value: string; detail: string }>
    notes: ReadonlyArray<{ num: string; title: string; body: string }>
  }
> = {
  principles: {
    title: 'Epistemic & Ethical Principles',
    leadInk: 'Built so everyday readers can verify every claim back to its source.',
    leadGrey:
      'Sonderance rejects black-box summaries, central-line guesswork, and sensationalized crime dashboards. Certainty is shown honestly — and when data cannot support a forecast, the platform explains why and abstains.',
    specs: [
      { label: 'Read Path', value: 'Zero-LLM', detail: 'Deterministic template & data compiler' },
      { label: 'Partial ID', value: 'No Central Line', detail: 'Manski & HonestDiD strict brackets' },
      { label: 'Living Persons', value: 'R3 + P06 Firewall', detail: 'Presumption of innocence & minor redaction' },
      { label: 'Trauma Agency', value: 'Opt-In Default Off', detail: 'R2/R3 distressing quotes gated' },
    ],
    notes: [
      {
        num: '01',
        title: 'Plural witnesses preserved without averaging.',
        body: 'When a 1885 telegraph wire reported 15 deaths and the Chinese Legation named 28, Sonderance collapses syndicated wire reprints to one root chain and displays both accounts side by side.',
      },
      {
        num: '02',
        title: 'Geographic honesty without false pins.',
        body: 'Historical sites and Indigenous treaty territories render as 9-tier uncertainty halos and diachronic polygons — never misleading street-level pushpins.',
      },
      {
        num: '03',
        title: 'Anti-headline-bias stratification.',
        body: 'Across 90 stratified cases, Shannon evenness and non-lethal harm balance prevent landmark headlines from crowding out routine or quiet archival harm.',
      },
    ],
  },
  methodology: {
    title: 'Econometric & Archival Methodology',
    leadInk: 'Reproducible math over content-addressed Parquet panels.',
    leadGrey:
      'Every interval, structural break, and spatial cluster is computed from immutable Apache Parquet slices with explicit reporting-coverage guards and Census taxonomy discontinuities.',
    specs: [
      { label: 'Reporting Gap', value: 'BJS NCVS vs. FBI', detail: '~30× household survey to police ratio' },
      { label: 'Causal DiD', value: 'Callaway–Sant’Anna', detail: 'Paired with Rambachan–Roth HonestDiD M̄*' },
      { label: 'Dark Figure', value: 'HRDAG K=3 MSE', detail: 'Multi-list capture-recapture bounds' },
      { label: 'Spatial Scope', value: '50 States + 62 NY Counties', detail: 'BH-FDR LISA + CT-2022 FIPS crosswalk' },
    ],
    notes: [
      {
        num: '01',
        title: '5-Stage Forecast Eligibility Gate.',
        body: 'Police-reported bias series fail Gate 1 whenever reporting propensity is unanchored; Sonderance refuses point predictions and emits Manski identification bounds.',
      },
      {
        num: '02',
        title: '4-Gate PELT Structural Break Attribution.',
        body: 'Separates administrative reporting drops (such as the 2021 FBI SRS-to-NIBRS drop to 64.8% coverage) from corroborated societal shifts.',
      },
    ],
  },
  architecture: {
    title: 'Offline-First System Architecture',
    leadInk: 'Engineered for 30-year preservation without cloud lock-in.',
    leadGrey:
      'Zero external CDNs, zero third-party map tiles, and zero external web fonts. Every edition can be exported as a self-contained static Pet-Rock archival bundle verifiable offline via SubtleCrypto.',
    specs: [
      { label: 'Storage', value: 'SQLite + Zstd Parquet', detail: 'Content-addressed SHA-256 slices' },
      { label: 'Citations', value: 'ARK + W3C + IIIF 3.0', detail: 'BibTeX, CSL-JSON & JSON-LD receipts' },
      { label: 'Integrity', value: 'RFC 6962 Merkle', detail: 'Salted inclusion proofs + Ed25519 audit' },
      { label: 'Network', value: '0 External CDNs', detail: 'Runs completely offline on file://' },
    ],
    notes: [
      {
        num: '01',
        title: 'Universal Lineage DAG Freshness.',
        body: 'If any upstream assertion or Parquet panel is revised after compilation, affected pages display a transparent STALE_DEPENDENCY banner with triggering ARKs.',
      },
    ],
  },
  custody: {
    title: 'Primary Sources & Polycentric Stewardship',
    leadInk: 'Community-governed archival custody with quorum review.',
    leadGrey:
      'Contributions require independent review (self-review is blocked at the kernel), conflict-of-interest declarations, and respect Traditional Knowledge (TK) and Biocultural (BC) stewardship notices.',
    specs: [
      { label: 'Catalog', value: '11 Bundled Manifests', detail: 'National, NYC 5-Borough, NYS 62-County & Municipal' },
      { label: 'Firewall', value: '17 R3 Cases', detail: 'Including Jacky Liang (2026) & Vincent Chin (1982)' },
      { label: 'Governance', value: 'Ed25519 + ORCID RBAC', detail: 'Append-only cryptographic audit chain' },
      { label: 'OCR Safety', value: 'ALTO-IIIF CaMeL', detail: 'Prompt-injection quarantine on scans' },
    ],
    notes: [
      {
        num: '01',
        title: 'One-click cryptographic citation receipts.',
        body: 'Every claim chip, map halo, and chart run opens the split-screen Evidence Folio with SHA-256 content digests, IIIF xywh crops, and exportable citations.',
      },
    ],
  },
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
  editionTag,
  counts,
  onEnterAtlas,
  onEnterReading,
  onSelectWorkbench,
  onToggleTheme,
}: OrientationStageProps) {
  const uid = useId().replace(/:/g, '_')
  const [beatIdx, setBeatIdx] = useState<number>(0)
  const [paused, setPaused] = useState<boolean>(false)
  const [openSheet, setOpenSheet] = useState<InfoSheetTab | null>(null)

  const activeBeat = ORIENTATION_BEATS[beatIdx] ?? ORIENTATION_BEATS[0]

  // Calm auto-advance across the 3 editorial beats (pauses on sheet open or user selection)
  useEffect(() => {
    if (paused || openSheet) return
    const prefersReduced =
      typeof window !== 'undefined' &&
      typeof window.matchMedia === 'function' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches
    if (prefersReduced) return

    const timer = window.setInterval(() => {
      setBeatIdx((prev) => (prev + 1) % ORIENTATION_BEATS.length)
    }, 6800)
    return () => window.clearInterval(timer)
  }, [paused, openSheet])

  // Keyboard navigation on Stage 1: Enter -> Atlas, ArrowLeft/Right -> Beats, Esc -> close sheet
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey) return
      const target = e.target as HTMLElement | null
      if (
        target &&
        (target.tagName === 'INPUT' ||
          target.tagName === 'TEXTAREA' ||
          target.isContentEditable)
      ) {
        return
      }
      if (e.key === 'Escape' && openSheet) {
        e.preventDefault()
        setOpenSheet(null)
        return
      }
      if (openSheet) return
      if (e.key === 'Enter' && target?.tagName !== 'BUTTON') {
        e.preventDefault()
        onEnterAtlas()
      } else if (e.key === 'ArrowRight') {
        e.preventDefault()
        setPaused(true)
        setBeatIdx((i) => (i + 1) % ORIENTATION_BEATS.length)
      } else if (e.key === 'ArrowLeft') {
        e.preventDefault()
        setPaused(true)
        setBeatIdx(
          (i) => (i - 1 + ORIENTATION_BEATS.length) % ORIENTATION_BEATS.length,
        )
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [onEnterAtlas, openSheet])

  const selectBeat = useCallback((idx: number) => {
    setPaused(true)
    setBeatIdx(idx)
  }, [])

  // Luminous rising globe limb on the lower-right horizon (inspired by Siterra + @uixninja)
  const horizonGlobe = useMemo<GlobeViewParams>(
    () => ({
      rotLon: activeBeat.globeLon,
      rotLat: activeBeat.globeLat,
      cx: 620,
      cy: 560,
      radius: 470,
    }),
    [activeBeat.globeLat, activeBeat.globeLon],
  )

  const horizonWorld = useMemo(
    () =>
      WORLD_CONTINENTS.map((c) => ({
        id: c.id,
        d: ringsToMorphedSvgPath(c.rings, 0, horizonGlobe),
      })).filter((c) => c.d.length > 0),
    [horizonGlobe],
  )

  const horizonStates = useMemo(
    () =>
      US_ALBERS_STATES.map((st) => ({
        abbr: st.abbr,
        d: ringsToMorphedSvgPath(st.rings, 0, horizonGlobe),
      })).filter((s) => s.d.length > 0),
    [horizonGlobe],
  )

  const horizonArcs = useMemo(
    () =>
      SPATIAL_LINEAGE_ARCS.slice(0, 8)
        .map((arc) => ({
          id: arc.id,
          ...buildMorphedArcPath(arc.from, arc.to, 0, horizonGlobe, 18),
        }))
        .filter((a) => a.visible && a.d.length > 0),
    [horizonGlobe],
  )

  const sheetData = openSheet ? INFO_SHEET_COPY[openSheet] : null

  return (
    <div
      className="orientation-stage"
      data-testid="orientation-stage"
      data-theme-active={theme}
    >
      {/* Rising Luminous Globe Horizon Backdrop */}
      <div className="orientation-horizon-backdrop" aria-hidden="true">
        <svg
          className="orientation-horizon-svg"
          viewBox="0 0 1200 680"
          preserveAspectRatio="xMidYMax slice"
        >
          <defs>
            <radialGradient id={`hor_ocean_${uid}`} cx="44%" cy="30%" r="68%">
              <stop offset="0%" stopColor="var(--atlas-ocean-inner)" />
              <stop offset="100%" stopColor="var(--atlas-ocean-outer)" />
            </radialGradient>
            <radialGradient id={`hor_rim_${uid}`} cx="50%" cy="44%" r="52%">
              <stop offset="76%" stopColor="transparent" stopOpacity="0" />
              <stop
                offset="94%"
                stopColor="var(--atlas-rim-warm)"
                stopOpacity={theme === 'dark' ? 0.54 : 0.28}
              />
              <stop
                offset="100%"
                stopColor="var(--atlas-rim-cool)"
                stopOpacity={theme === 'dark' ? 0.62 : 0.36}
              />
            </radialGradient>
            <radialGradient id={`hor_aura_${uid}`} cx="50%" cy="50%" r="50%">
              <stop
                offset="80%"
                stopColor="var(--atlas-rim-warm)"
                stopOpacity={theme === 'dark' ? 0.24 : 0.14}
              />
              <stop offset="100%" stopColor="transparent" stopOpacity="0" />
            </radialGradient>
            <clipPath id={`hor_clip_${uid}`}>
              <circle
                cx={horizonGlobe.cx}
                cy={horizonGlobe.cy}
                r={horizonGlobe.radius}
              />
            </clipPath>
          </defs>

          <circle
            cx={horizonGlobe.cx}
            cy={horizonGlobe.cy}
            r={horizonGlobe.radius * 1.12}
            fill={`url(#hor_aura_${uid})`}
          />
          <circle
            cx={horizonGlobe.cx}
            cy={horizonGlobe.cy}
            r={horizonGlobe.radius}
            fill={`url(#hor_ocean_${uid})`}
            stroke="var(--atlas-rim-warm)"
            strokeWidth={theme === 'dark' ? 1.5 : 1.0}
          />
          <g clipPath={`url(#hor_clip_${uid})`}>
            {horizonWorld.map((w) => (
              <path
                key={w.id}
                d={w.d}
                fill="var(--atlas-world-land)"
                stroke="var(--atlas-world-stroke)"
                strokeWidth="0.7"
              />
            ))}
            {horizonStates.map((st) => (
              <path
                key={st.abbr}
                d={st.d}
                fill="var(--map-land-fill)"
                fillOpacity="0.82"
                stroke="var(--map-land-stroke)"
                strokeWidth="0.7"
              />
            ))}
            {horizonArcs.map((arc) => (
              <path
                key={arc.id}
                d={arc.d}
                fill="none"
                stroke="var(--atlas-arc)"
                strokeWidth="1.35"
                strokeOpacity="0.72"
              />
            ))}
          </g>
          <circle
            cx={horizonGlobe.cx}
            cy={horizonGlobe.cy}
            r={horizonGlobe.radius}
            fill={`url(#hor_rim_${uid})`}
          />
        </svg>
      </div>

      {/* Floating 3-Column Serene Top Bar */}
      <header className="orientation-topbar">
        <div className="orientation-brand">
          <span className="brand-wordmark">Sonderance</span>
          <span className="brand-edition mono">{editionTag}</span>
        </div>

        <nav
          className="orientation-doc-nav"
          aria-label="About Project Sonderance"
        >
          {(
            [
              { id: 'principles', label: 'Principles' },
              { id: 'methodology', label: 'Methodology' },
              { id: 'architecture', label: 'Architecture' },
              { id: 'custody', label: 'Sources & Custody' },
            ] as const
          ).map((tab) => (
            <button
              key={tab.id}
              type="button"
              className={`orientation-doc-btn ${openSheet === tab.id ? 'is-active' : ''}`}
              aria-expanded={openSheet === tab.id}
              onClick={() =>
                setOpenSheet((prev) => (prev === tab.id ? null : tab.id))
              }
            >
              {tab.label}
            </button>
          ))}
        </nav>

        <div className="orientation-top-actions">
          <button
            type="button"
            className="orientation-skip-btn"
            data-testid="orientation-skip-to-reading"
            onClick={onEnterReading}
          >
            Direct to Reader
          </button>
          <button
            type="button"
            id="theme-toggle-btn"
            data-testid="theme-toggle"
            className="chrome-key-btn"
            aria-pressed={theme === 'dark'}
            aria-label={`Switch color theme (currently ${theme === 'light' ? 'Daylight Paper' : 'Obsidian'}, shortcut T)`}
            onClick={onToggleTheme}
          >
            <kbd className="keycap">T</kbd>
            <span>{theme === 'light' ? 'Paper' : 'Obsidian'}</span>
          </button>
        </div>
      </header>

      {/* Main Orientation Centerpiece: Living Archival Guide + Speaking Editorial Beats */}
      <main id="main-monograph-content" className="orientation-main">
        <div className="orientation-hero-grid">
          <div className="orientation-copy-column">
            {/* 3-Beat Quiet Progress Rail */}
            <div
              className="orientation-beats-rail"
              role="tablist"
              aria-label="Introduction highlights"
            >
              {ORIENTATION_BEATS.map((b, idx) => (
                <button
                  key={b.id}
                  type="button"
                  role="tab"
                  aria-selected={idx === beatIdx}
                  className={`orientation-beat-dot ${idx === beatIdx ? 'is-active' : ''}`}
                  onClick={() => selectBeat(idx)}
                >
                  <span className="mono">{b.num}</span>
                  <span className="orientation-beat-bar" aria-hidden="true" />
                </button>
              ))}
            </div>

            <h1 className="orientation-headline speaking-voice">
              <span className="tone-ink">{activeBeat.leadInk}</span>{' '}
              <span className="tone-grey">{activeBeat.leadGrey}</span>
            </h1>

            <p className="orientation-caption mono">{activeBeat.caption}</p>

            {/* Primary & Secondary Spatial Journey CTAs */}
            <div className="orientation-cta-row">
              <button
                type="button"
                className="orientation-primary-cta"
                data-testid="opening-start-btn"
                onClick={onEnterAtlas}
              >
                <kbd className="keycap keycap-accent">↵</kbd>
                <span>Explore Spatial Atlas &amp; Archive</span>
              </button>

              <button
                type="button"
                className="orientation-secondary-cta"
                data-testid="opening-reader-btn"
                onClick={onEnterReading}
              >
                <span>Read Verified Dossiers</span>
              </button>
            </div>

            {/* Quiet Direct Workbench Links for Returning Researchers */}
            <div className="orientation-direct-links">
              <span className="tone-grey">Or jump straight to:</span>
              <button
                type="button"
                className="orientation-text-link"
                onClick={() => onSelectWorkbench('dynamics')}
              >
                Quantitative Bounds
              </button>
              <button
                type="button"
                className="orientation-text-link"
                onClick={() => onSelectWorkbench('explorer')}
              >
                90-Case Stratification
              </button>
              <button
                type="button"
                className="orientation-text-link"
                onClick={() => onSelectWorkbench('community')}
              >
                17 R3 Firewalls &amp; Stewardship
              </button>
            </div>
          </div>

          {/* Living Archival Guide Companion reacting smoothly to each beat */}
          <div className="orientation-guide-column">
            <ArchivalGuideCanvas
              mode={activeBeat.guideMode}
              theme={theme}
              feeling={activeBeat.guideFeeling}
              width={236}
              height={236}
              testId="sentinel-canvas"
            />
            <span className="orientation-guide-caption mono">
              {activeBeat.guideMode === 'sphere'
                ? 'Archival Guide · Computing Bounds'
                : activeBeat.guideFeeling === 'solemn'
                  ? 'Archival Guide · Witnessing (R2/R3 Protected)'
                  : 'Archival Guide · Following Your Reading'}
            </span>
          </div>
        </div>
      </main>

      {/* Quiet Bottom Telemetry & Keyboard Hint Footer */}
      <footer className="orientation-footer">
        <div className="mono orientation-counts">
          {counts
            ? `${counts.entities} entities · ${counts.assertions} assertions · ${counts.datasets} Parquet panels · Zero-LLM read path`
            : '122 verified entities · 90 stratified cases · 17 R3 firewalls · 100% offline capable'}
        </div>
        <div className="orientation-key-hints">
          <span className="chrome-key-static">
            <kbd className="keycap keycap-sm">←</kbd>
            <kbd className="keycap keycap-sm">→</kbd>
            <span>Beats</span>
          </span>
          <span className="chrome-key-static">
            <kbd className="keycap keycap-sm">↵</kbd>
            <span>Enter Atlas</span>
          </span>
        </div>
      </footer>

      {/* Frosted Editorial Documentation Sheet */}
      {sheetData && (
        <div
          className="frosted-sheet-backdrop"
          role="dialog"
          aria-modal="true"
          aria-label={sheetData.title}
          data-testid="orientation-info-sheet"
          onClick={(e) => {
            if (e.target === e.currentTarget) setOpenSheet(null)
          }}
        >
          <div className="frosted-sheet-panel">
            <div className="frosted-sheet-head">
              <div>
                <div className="atlas-focal-kicker">Project Sonderance</div>
                <h2 className="frosted-sheet-title">{sheetData.title}</h2>
              </div>
              <button
                type="button"
                className="chrome-key-btn"
                onClick={() => setOpenSheet(null)}
              >
                <kbd className="keycap">Esc</kbd>
                <span>Close</span>
              </button>
            </div>

            <p className="speaking-voice frosted-sheet-lead">
              <span className="tone-ink">{sheetData.leadInk}</span>{' '}
              <span className="tone-grey">{sheetData.leadGrey}</span>
            </p>

            <div className="frosted-spec-strip">
              {sheetData.specs.map((spec) => (
                <div key={spec.label} className="frosted-spec-cell">
                  <span className="frosted-spec-label">{spec.label}</span>
                  <span className="frosted-spec-val">{spec.value}</span>
                  <span className="frosted-spec-detail">{spec.detail}</span>
                </div>
              ))}
            </div>

            <div className="frosted-notes-list">
              {sheetData.notes.map((n) => (
                <div key={n.num} className="frosted-note-row">
                  <span className="mono frosted-note-num">{n.num}</span>
                  <div>
                    <div className="frosted-note-title">{n.title}</div>
                    <p className="frosted-note-body">{n.body}</p>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
