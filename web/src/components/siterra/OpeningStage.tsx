import { useCallback, useEffect, useState } from 'react'
import type { EditionSummaryResponse } from '../../api/types'
import {
  SentinelCanvas,
  type SentinelMode,
  type SonderanceTheme,
} from '../canvas/SentinelCanvas'
import { SonderanceMark, ThemeIcon } from './SiterraChrome'
import './OpeningStage.css'

type DocTab = 'thesis' | 'methodology' | 'architecture' | 'sources'

interface BeatCitation {
  id: string
  label: string
  title: string
  venue: string
  finding: string
}

interface StoryBeat {
  id: string
  tone: 'blue' | 'red' | 'yellow' | 'green'
  sentinelMode: SentinelMode
  ink: string
  grey: string
  citations: readonly BeatCitation[]
}

const AUTO_ADVANCE_MS = 7400

const STORY_BEATS: readonly StoryBeat[] = [
  {
    id: 'opening.beat.1',
    tone: 'blue',
    sentinelMode: 'sphere',
    ink: 'Police crime reports capture roughly one thirty-fifth of the bias victimization measured by national household surveys.',
    grey: 'When federal reporting cut over to NIBRS in 2021, agency participation fell to 64.8%—turning a reporting breakdown into an illusory drop in recorded harm.',
    citations: [
      {
        id: 'NCVS',
        label: 'BJS NCVS vs. FBI CDE, 2017–2024',
        title: 'Dual-Modality Victimization & Administrative Reporting Gap',
        venue: 'Bureau of Justice Statistics & FBI Crime Data Explorer',
        finding:
          'Probability-sampled household victimization estimates exceed police-recorded bias counts by a mean ~35x ratio, with 56.2% mean non-reporting to police.',
      },
      {
        id: 'NIBRS',
        label: '2021 NIBRS Transition Audit',
        title: '50-State + D.C. Agency Participation Shock',
        venue: 'Sonderance Spatial Moran & LISA Panel (Parquet CAS)',
        finding:
          'Major states including FL (18%), NJ (24%), NY (28%), and PA (32%) dropped abruptly during the 2021 cutover before rebounding to 87–97% by 2024.',
      },
    ],
  },
  {
    id: 'opening.beat.2',
    tone: 'red',
    sentinelMode: 'sphere',
    ink: 'A single forecast line or exact map pin can look authoritative while concealing catastrophic uncertainty.',
    grey: 'Sonderance refuses to draw central trend lines inside partial-identification bounds, and abstains from forecasting whenever reporting propensity is unidentified.',
    citations: [
      {
        id: 'MANSKI',
        label: 'Manski, 1990 · Partial Identification',
        title: 'Nonparametric Bounds on Treatment & Reporting Effects',
        venue: 'American Economic Review & Sonderance Gate 1 Policy',
        finding:
          'With N = 10,609 observed reports and minimum completeness γ ≥ 0.25, true incidence lies in [10,609, 42,437] with zero central interpolation permitted.',
      },
      {
        id: 'HONESTDID',
        label: 'Rambachan & Roth, 2023 · RES',
        title: 'A More Credible Approach to Parallel Trends',
        venue: 'Review of Economic Studies · Breakdown M* = 2.00',
        finding:
          'Staggered Callaway-Sant’Anna policy DiD bounds remain strictly positive through relative-magnitude deviation M̄ = 2.0 [6.07, 17.09] without central lines.',
      },
    ],
  },
  {
    id: 'opening.beat.3',
    tone: 'yellow',
    sentinelMode: 'human',
    ink: 'When legal charging status and lived community harm get collapsed together, both law and memory fail.',
    grey: 'Active contemporary cases enforce a quadripartite R3 firewall separating established fact, unnamed minors under P06, community impact, and cross-community solidarity.',
    citations: [
      {
        id: 'R3-2026',
        label: 'Jie Cai “Jacky” Liang Dossier, 2026',
        title: 'NY Penal Law § 10.00 / § 485.05 Jurisdictional & Statutory Separation',
        venue: 'Kings County Filings · NYC OCME · Tri-Caucus & Liang Family Record',
        finding:
          'Establishes homicide ruling and 3-way juvenile/youth jurisdictional split with zero § 485.05 hate-crime enhancement filed while preserving P06 minor redaction.',
      },
      {
        id: 'CHIN-1982',
        label: 'United States v. Ebens, 800 F.2d 1422',
        title: 'Statutory Divergence Between Homicide, Testimony, and Federal Retrial',
        venue: 'Sixth Circuit & Pan-Asian Civil-Rights Coalition Archive',
        finding:
          'Documents how narrow statutory nexus thresholds diverge from witness testimony and community mobilization without erasing the historical record.',
      },
    ],
  },
  {
    id: 'opening.beat.4',
    tone: 'green',
    sentinelMode: 'human',
    ink: 'Open any historical archive, contemporary dossier, or empirical panel and trace every figure to its primary witness.',
    grey: 'Every claim binds to verbatim archival excerpts, deterministic Parquet runs, and salted RFC 6962 Merkle commitments built to remain verifiable offline for thirty years.',
    citations: [
      {
        id: 'ARCHIVE',
        label: 'Rock Springs 1885 · Tulsa 1921 · Gong Lum 1927',
        title: 'Multi-Community Provenance DAG & HRDAG Capture-Recapture',
        venue: '49th Congress Exec. Doc. 102 · Oklahoma Commission · 275 U.S. 78',
        finding:
          'Collapses syndicated wire reprints to independent primary chains and bounds unrecorded casualties via multi-list MSE intervals [234.1, 287.2].',
      },
    ],
  },
]

const DOC_TABS: ReadonlyArray<{
  id: DocTab
  label: string
  tone: 'blue' | 'red' | 'yellow' | 'green'
}> = [
  { id: 'thesis', label: 'Thesis', tone: 'blue' },
  { id: 'methodology', label: 'Methodology', tone: 'red' },
  { id: 'architecture', label: 'Architecture', tone: 'yellow' },
  { id: 'sources', label: 'Sources', tone: 'green' },
]

export interface OpeningStageProps {
  theme: SonderanceTheme
  editionSummary: EditionSummaryResponse | null
  onToggleTheme: () => void
  onStart: () => void
  onJumpToWorkspace: () => void
}

export function OpeningStage({
  theme,
  editionSummary,
  onToggleTheme,
  onStart,
  onJumpToWorkspace,
}: OpeningStageProps) {
  const [beatIndex, setBeatIndex] = useState(0)
  const [hoveredCitation, setHoveredCitation] = useState<BeatCitation | null>(null)
  const [activeDocTab, setActiveDocTab] = useState<DocTab | null>(null)
  const totalBeats = STORY_BEATS.length
  const isPaused = hoveredCitation !== null || activeDocTab !== null

  const goPrev = useCallback(() => {
    setBeatIndex((i) => (i - 1 + totalBeats) % totalBeats)
    setHoveredCitation(null)
  }, [totalBeats])

  const goNext = useCallback(() => {
    setBeatIndex((i) => (i + 1) % totalBeats)
    setHoveredCitation(null)
  }, [totalBeats])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.altKey || e.ctrlKey || e.metaKey) return
      if (activeDocTab !== null) {
        if (e.key === 'Escape') {
          e.preventDefault()
          setActiveDocTab(null)
        }
        return
      }
      const tag = (e.target as HTMLElement | null)?.tagName
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return
      if (e.key === 'Enter') {
        if (tag === 'BUTTON' || tag === 'A') return
        e.preventDefault()
        onStart()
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
  }, [activeDocTab, goNext, goPrev, onStart])

  const beat = STORY_BEATS[beatIndex] ?? STORY_BEATS[0]
  const counts = editionSummary?.counts

  const specRows: Record<
    DocTab,
    {
      kicker: string
      leadInk: string
      leadGrey: string
      specs: Array<{ label: string; value: string; sub?: string }>
      points: Array<{
        num: string
        tone: 'blue' | 'red' | 'yellow' | 'green'
        lead: string
        body: string
        cite?: string
      }>
    }
  > = {
    thesis: {
      kicker: 'Product Thesis',
      leadInk: 'Public historical intelligence built to survive scrutiny.',
      leadGrey:
        'Sonderance pairs verbatim primary-source custody with partial-identification econometrics so communities, journalists, and courts can inspect what is proven, what is bounded, and what remains unknown.',
      specs: [
        {
          label: 'Verified Entities',
          value: String(counts?.entities ?? 122),
          sub: 'Multi-community historical & legal',
        },
        {
          label: 'Primary Sources',
          value: String(counts?.sources ?? 137),
          sub: 'CAS SHA-256 archived excerpts',
        },
        {
          label: 'Empirical Panels',
          value: `${counts?.statistical_datasets ?? 11} Parquet Frames`,
          sub: `${counts?.analytical_runs ?? 11} deterministic runs`,
        },
        {
          label: 'Published Claims',
          value: `${counts?.published_assertions ?? 129} Versioned`,
          sub: 'R3 legal firewall · P06 redaction',
        },
        {
          label: 'Forecast Gate',
          value: '5-Gate Abstention',
          sub: 'Refuses unanchored police series',
        },
        {
          label: 'Offline Permanence',
          value: '30-Year Pet-Rock HTML',
          sub: '0 external CDNs · RFC 6962 Merkle',
        },
      ],
      points: [
        {
          num: '01',
          tone: 'blue',
          lead: 'Deterministic econometric math, never model-invented numbers.',
          body: 'Every bound, Moran’s I statistic, HonestDiD fan, and MSE capture-recapture interval executes directly over content-addressed Apache Parquet frames and binds into prose via verified tokens.',
          cite: 'Zero-exec() Declarative AST · CAS Parquet',
        },
        {
          num: '02',
          tone: 'red',
          lead: 'Uncertainty is drawn honestly—never smoothed into a false midpoint.',
          body: 'Manski and HonestDiD views strictly forbid central trend lines, historical places carry 9-tier uncertainty halos rather than false exact pins, and unanchored police counts trigger Gate 1 abstention.',
          cite: 'Ring-0 forbid_central_point_line: true',
        },
        {
          num: '03',
          tone: 'yellow',
          lead: 'Legal charging records and lived community testimony remain firewalled.',
          body: 'Quadripartite R3 dossiers separate verified public fact, official charging instruments under presumption of innocence, attributed community testimony, and adjudicated judicial findings.',
          cite: 'Invariant P06 & P07 Fair-Report Privilege',
        },
      ],
    },
    methodology: {
      kicker: 'How It Works',
      leadInk: 'Separates reporting artifacts from latent harm and traces every witness.',
      leadGrey:
        'Administrative crime series conflate true incidence with victim reporting and police agency participation. Sonderance measures the reporting regime first, deduplicates syndicated wire reprints, and bounds what stays unseen.',
      specs: [
        { label: 'Partial-ID Bounds', value: 'Manski + HonestDiD', sub: '0 central point lines' },
        { label: 'Spatial Analysis', value: '50-State + D.C. Albers', sub: 'Moran’s I = 0.185 · BH-FDR' },
        { label: 'Dark Figure', value: 'HRDAG K=3 MSE', sub: 'Log-linear capture-recapture' },
        { label: 'Crosswalks', value: 'CT-2022 Mass-Conserving', sub: '8 counties → 9 regions (Δ = 0)' },
        { label: 'Deduplication', value: 'Provenance Lineage DAG', sub: 'Collapses wire reprints to root' },
        { label: 'Trauma Ethics', value: 'Opt-In R2/R3 Gate', sub: 'Protected by default' },
      ],
      points: [
        {
          num: '01',
          tone: 'blue',
          lead: 'Checks reporting completeness before touching a trend line.',
          body: 'Compares probability-sampled BJS NCVS household victimization against FBI UCR/NIBRS administrative reports alongside all eight 1870–2022 Census racial-taxonomy discontinuities.',
        },
        {
          num: '02',
          tone: 'red',
          lead: 'Tests sensitivity to parallel-trends and reporting violations.',
          body: 'Runs Callaway-Sant’Anna staggered DiD paired with Rambachan & Roth HonestDiD relative-magnitude fans (Breakdown M* = 2.00) and nonparametric Manski γ brackets.',
        },
        {
          num: '03',
          tone: 'green',
          lead: 'Locks every synthesis to an invalidatable Lineage DAG.',
          body: 'Whenever an upstream primary assertion or Parquet frame is revised, dependent synthesis plans flag staleness automatically rather than silently serving outdated prose.',
        },
      ],
    },
    architecture: {
      kicker: 'Three-Ring Architecture',
      leadInk: 'Deterministic Ring-0 truth kernel under a calm progressive interface.',
      leadGrey:
        'No ungrounded LLM prose can invent a metric, bypass a trauma gate, or alter a legal firewall. Three strict architectural rings isolate cryptographic custody, compilation, and community stewardship.',
      specs: [
        { label: 'Ring 0 Kernel', value: 'SQLite / Postgres 16 + CAS', sub: 'Append-only versioned assertions' },
        { label: 'Ring 1 Compiler', value: 'Understanding Plan DAG', sub: 'AnchoredTextRun token parity' },
        { label: 'Ring 2 Quorum', value: 'ORCID PKCE + Ed25519', sub: '2-steward R2/R3 adjudication' },
        { label: 'Ingestion', value: '11 Offline YAML Manifests', sub: 'Idempotent deterministic seed' },
        { label: 'Integrity', value: 'Salted RFC 6962 Merkle', sub: 'Verifiable in-browser SubtleCrypto' },
        { label: 'Frontend', value: 'Zero-CDN React + WebGL1', sub: 'WCAG 2.1 AA · Light & Obsidian' },
      ],
      points: [
        {
          num: '01',
          tone: 'blue',
          lead: 'Ring 0 — Cryptographic Custody & Compile-Time Epistemic Guards',
          body: 'Enforces persistent ARK identifiers, SHA-256 content-addressed storage, W3C verbatim text-quote selectors, ProhibitedEstimandError, and EcologicalFallacyError at compile time.',
        },
        {
          num: '02',
          tone: 'yellow',
          lead: 'Ring 1 — Dataset-First & Witness-Anchored Understanding Compiler',
          body: 'Compiles L0–L3 monotonic disclosure plans grounded directly in analytical runs, Parquet panels, and primary archival spans—never hallucinating unanchored citations.',
        },
        {
          num: '03',
          tone: 'green',
          lead: 'Ring 2 — Polycentric Stewardship & 30-Year Archival Editions',
          body: 'Enforces two-reviewer quorum with SELF_REVIEW_FORBIDDEN, Ed25519 hash-chained audit logs, and zero-server file:// HTML exports with full visual parity.',
        },
      ],
    },
    sources: {
      kicker: 'Primary Corpus & Data',
      leadInk: 'Every figure and historical claim links back to verifiable public records.',
      leadGrey:
        'Bundled from public-domain congressional records, Supreme Court opinions, Indigenous treaty statutes, federal statistical microdata, and contemporary public court dockets.',
      specs: [
        { label: 'Federal Surveys', value: 'BJS NCVS (2017–2024)', sub: 'Audited household victimization' },
        { label: 'Police Series', value: 'FBI UCR / NIBRS · NYPD', sub: 'Gate 1 abstained · Manski bounded' },
        { label: 'Historical Statutes', value: '15 Stat. 673 · 14 Stat. 799', sub: 'Fort Bridger, Creek/Cherokee, 9 Stat. 922' },
        { label: 'Appellate & Exec.', value: '275 U.S. 78 · EO 9066', sub: 'Gong Lum, Korematsu, Ebens' },
        { label: 'Massacre Archives', value: 'Rock Springs · Tulsa · Elaine', sub: 'Multi-list MSE registers' },
        { label: 'Contemporary R3', value: '17 Public Dossiers', sub: 'Incl. Jie Cai “Jacky” Liang (2026)' },
      ],
      points: [
        {
          num: '01',
          tone: 'blue',
          lead: 'Bureau of Justice Statistics (NCVS) & FBI Crime Data Explorer',
          body: 'Cross-modal empirical panels quantifying the ~35x household-vs-police capture gap, 56.2% mean non-reporting, and 2021 NIBRS transition shock across 50 states and D.C.',
        },
        {
          num: '02',
          tone: 'yellow',
          lead: 'U.S. Congressional Serial Set, Treaty Statutes & Court Reporters',
          body: 'House Exec. Doc. No. 102 (49th Cong., Rock Springs), 1868 Fort Bridger Treaty (15 Stat. 673), 1866 Reconstruction Treaties, Gong Lum v. Rice (275 U.S. 78), and Civil Liberties Act of 1988.',
        },
        {
          num: '03',
          tone: 'green',
          lead: 'Oklahoma Commission (2001), HRDAG MSE & Contemporary Public Dockets',
          body: 'Independent casualty registers enabling K=3 capture-recapture dark-figure bounds alongside strictly firewalled R3 contemporary records under P06 protection.',
        },
      ],
    },
  }

  const doc = activeDocTab ? specRows[activeDocTab] : null

  return (
    <div className="siterra-opening" data-opening>
      {/* Atmospheric feathered WebGL1 8x8 Bayer Sentinel horizon */}
      <div className="siterra-opening-horizon" aria-hidden="true">
        <SentinelCanvas
          mode={beat.sentinelMode}
          theme={theme}
          width={360}
          height={360}
        />
      </div>

      {/* Floating 3-Column Editorial Top Bar */}
      <header className="siterra-opening-topbar">
        <div className="siterra-opening-brand">
          <SonderanceMark className="siterra-opening-mark" />
          <span className="siterra-opening-wordmark">Sonderance</span>
        </div>

        <nav
          className="siterra-lens-nav siterra-opening-nav"
          aria-label="Documentation and methodology"
        >
          {DOC_TABS.map((tab) => (
            <button
              key={tab.id}
              type="button"
              className="siterra-lens-link"
              data-tone={tab.tone}
              data-active={activeDocTab === tab.id ? '' : undefined}
              onClick={() =>
                setActiveDocTab((cur) => (cur === tab.id ? null : tab.id))
              }
            >
              <span className="siterra-lens-dot" aria-hidden="true" />
              <span>{tab.label}</span>
            </button>
          ))}
        </nav>

        <div className="siterra-opening-right">
          <button
            type="button"
            className="siterra-opening-direct-link"
            onClick={onJumpToWorkspace}
          >
            Workspace
          </button>
          <button
            type="button"
            className="siterra-theme-icon-btn"
            data-testid="theme-toggle"
            aria-pressed={theme === 'dark'}
            onClick={onToggleTheme}
            aria-label={
              theme === 'dark'
                ? 'Switch to Daylight Paper light theme'
                : 'Switch to Obsidian dark theme'
            }
            title={
              theme === 'dark'
                ? 'Switch to Daylight Paper [T]'
                : 'Switch to Obsidian [T]'
            }
          >
            <ThemeIcon theme={theme} />
          </button>
        </div>
      </header>

      {/* Permanently Anchored Center Editorial Stage (Zero Vertical Shift) */}
      <main className="siterra-opening-stage" id="main-monograph-content">
        <h1 className="sr-only">
          Sonderance — Public Historical Intelligence and Societal Dynamics
        </h1>
        <div
          className="siterra-opening-center"
          data-citation-open={hoveredCitation ? '' : undefined}
          onMouseLeave={() => setHoveredCitation(null)}
        >
          {/* 1. 4-Color Progress Carousel Bar */}
          <div
            className="siterra-carousel-bar"
            role="group"
            aria-label="Story beats"
          >
            <button
              type="button"
              className="siterra-carousel-arrow"
              onClick={goPrev}
              aria-label="Previous story beat"
              title="Previous (←)"
            >
              <svg width="13" height="13" viewBox="0 0 16 16" fill="none" aria-hidden="true">
                <path
                  d="M10 3.5L5.5 8L10 12.5"
                  stroke="currentColor"
                  strokeWidth="1.35"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                />
              </svg>
            </button>

            <ol className="siterra-carousel-marks">
              {STORY_BEATS.map((b, i) => {
                const state =
                  i < beatIndex ? 'done' : i === beatIndex ? 'current' : 'upcoming'
                return (
                  <li key={b.id} className="siterra-carousel-item">
                    <button
                      type="button"
                      className="siterra-mark-btn"
                      data-state={state}
                      data-tone={b.tone}
                      data-paused={isPaused ? '' : undefined}
                      onClick={() => {
                        setBeatIndex(i)
                        setHoveredCitation(null)
                      }}
                      aria-label={`Beat ${i + 1} of ${totalBeats}`}
                      aria-current={i === beatIndex ? 'step' : undefined}
                    >
                      <span className="siterra-mark-track">
                        <span
                          key={i === beatIndex ? `active-${beatIndex}` : `idle-${i}`}
                          className="siterra-mark-fill"
                          data-tone={b.tone}
                          style={
                            i === beatIndex
                              ? { animationDuration: `${AUTO_ADVANCE_MS}ms` }
                              : undefined
                          }
                          onAnimationEnd={i === beatIndex ? goNext : undefined}
                        />
                      </span>
                    </button>
                  </li>
                )
              })}
            </ol>

            <button
              type="button"
              className="siterra-carousel-arrow"
              onClick={goNext}
              aria-label="Next story beat"
              title="Next (→)"
            >
              <svg width="13" height="13" viewBox="0 0 16 16" fill="none" aria-hidden="true">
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

          {/* 2. Fixed-Height Thin Two-Tone Speaking Statement */}
          <div className="siterra-beat-stage">
            <article key={beat.id} className="siterra-beat" aria-live="polite">
              <p className="siterra-beat-sentence">
                <span className="siterra-beat-ink">{beat.ink}</span>{' '}
                <span className="siterra-beat-grey">{beat.grey}</span>
              </p>
            </article>
          </div>

          {/* 3. Quiet Borderless Monospace Citation Row + Hover Footnote Preview */}
          <div className="siterra-citation-row">
            {beat.citations.map((cit, idx) => (
              <span key={cit.id} className="siterra-citation-item">
                {idx > 0 && (
                  <span className="siterra-citation-sep" aria-hidden="true">
                    /
                  </span>
                )}
                <button
                  type="button"
                  className="siterra-citation-link"
                  onMouseEnter={() => setHoveredCitation(cit)}
                  onMouseLeave={() =>
                    setHoveredCitation((c) => (c?.id === cit.id ? null : c))
                  }
                  onFocus={() => setHoveredCitation(cit)}
                  onBlur={() =>
                    setHoveredCitation((c) => (c?.id === cit.id ? null : c))
                  }
                  onClick={() => setActiveDocTab('sources')}
                >
                  {cit.label}
                </button>
              </span>
            ))}

            {hoveredCitation && (
              <div className="siterra-citation-preview" role="tooltip">
                <div className="siterra-citation-preview-head">
                  <span
                    className="siterra-citation-badge"
                    data-tone={beat.tone}
                  >
                    {hoveredCitation.id}
                  </span>
                  <span className="siterra-citation-venue">
                    {hoveredCitation.venue}
                  </span>
                </div>
                <p className="siterra-citation-title">{hoveredCitation.title}</p>
                <p className="siterra-citation-finding">
                  {hoveredCitation.finding}
                </p>
              </div>
            )}
          </div>

          {/* 4. Filled Signal-Blue Squircle [↵] PRESS ENTER TO START */}
          <div className="siterra-start-wrap">
            <button
              type="button"
              className="siterra-start-prompt"
              data-testid="opening-start-btn"
              aria-keyshortcuts="Enter"
              onClick={onStart}
            >
              <kbd className="siterra-start-glyph" aria-hidden="true">
                ↵
              </kbd>
              <span>Press Enter to start</span>
            </button>
          </div>
        </div>
      </main>

      {/* Unified Frosted-Blur Editorial Documentation Overlay */}
      {activeDocTab !== null && doc && (
        <div
          className="siterra-doc-overlay"
          role="dialog"
          aria-modal="true"
          aria-label="Sonderance Documentation"
          onClick={() => setActiveDocTab(null)}
        >
          <div
            className="siterra-doc-sheet"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="siterra-doc-top">
              <div className="siterra-doc-tabs" role="tablist">
                {DOC_TABS.map((t) => (
                  <button
                    key={t.id}
                    type="button"
                    role="tab"
                    aria-selected={activeDocTab === t.id}
                    className="siterra-lens-link"
                    data-tone={t.tone}
                    data-active={activeDocTab === t.id ? '' : undefined}
                    onClick={() => setActiveDocTab(t.id)}
                  >
                    <span className="siterra-lens-dot" aria-hidden="true" />
                    <span>{t.label}</span>
                  </button>
                ))}
              </div>
              <button
                type="button"
                className="siterra-doc-close"
                onClick={() => setActiveDocTab(null)}
              >
                <kbd className="siterra-keycap">Esc</kbd>
                <span>Close</span>
              </button>
            </div>

            <div className="siterra-doc-body">
              <aside className="siterra-doc-spec-col">
                <div className="siterra-doc-kicker">{doc.kicker}</div>
                <dl className="siterra-doc-spec-list">
                  {doc.specs.map((row) => (
                    <div key={row.label} className="siterra-doc-spec-row">
                      <dt className="siterra-doc-spec-label">{row.label}</dt>
                      <dd className="siterra-doc-spec-val">
                        <span className="siterra-doc-spec-primary">
                          {row.value}
                        </span>
                        {row.sub && (
                          <span className="siterra-doc-spec-sub">{row.sub}</span>
                        )}
                      </dd>
                    </div>
                  ))}
                </dl>
              </aside>

              <section className="siterra-doc-narrative-col">
                <p className="siterra-doc-lead">
                  <span className="siterra-beat-ink">{doc.leadInk}</span>{' '}
                  <span className="siterra-beat-grey">{doc.leadGrey}</span>
                </p>
                <div className="siterra-doc-points">
                  {doc.points.map((pt) => (
                    <div key={pt.num} className="siterra-doc-point-row">
                      <span
                        className="siterra-doc-point-num"
                        data-tone={pt.tone}
                      >
                        {pt.num}
                      </span>
                      <div className="siterra-doc-point-content">
                        <h3 className="siterra-doc-point-title">{pt.lead}</h3>
                        <p className="siterra-doc-point-body">{pt.body}</p>
                        {pt.cite && (
                          <span className="siterra-doc-point-cite">
                            {pt.cite}
                          </span>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              </section>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
