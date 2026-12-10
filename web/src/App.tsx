import { Suspense, lazy, useCallback, useEffect, useMemo, useState } from 'react'
import './App.css'
import {
  DEFAULT_STEWARDSHIP_HEADERS,
  ensureFoundationalEditionSeeded,
  sonderanceApi,
} from './api/client'
import type {
  EditionSummaryResponse,
  HealthResponse,
  StewardshipHeaders,
} from './api/types'
import type { SonderanceTheme } from './components/canvas/SentinelCanvas'
import { EvidenceDrawer } from './components/evidence/EvidenceDrawer'
import { AskOverlay } from './components/siterra/AskOverlay'
import { OpeningStage } from './components/siterra/OpeningStage'
import { SetupStage } from './components/siterra/SetupStage'
import {
  SiterraBreadcrumb,
  SiterraKeyLegend,
  SonderanceMark,
  ThemeIcon,
} from './components/siterra/SiterraChrome'
import {
  SourcesLimitsOverlay,
  type SourcesOverlayTab,
} from './components/siterra/SourcesLimitsOverlay'
import { UnderstandingReader } from './components/understanding/UnderstandingReader'
import { CASE_INQUIRIES, type CaseInquiryItem } from './data/caseInquiries'
import type { DisclosureDepth } from './generated/contracts'
import {
  readUrlState,
  syncUrlHistory,
  type MonographSection,
} from './utils/urlSync'

export type { MonographSection }
export type AppPhase = 'opening' | 'setup' | 'workspace'

const LazyDynamicsWorkbench = lazy(() =>
  import('./components/dynamics/DynamicsWorkbench').then((m) => ({
    default: m.DynamicsWorkbench,
  })),
)
const LazyChronicleExplorer = lazy(() =>
  import('./components/explorer/ChronicleExplorer').then((m) => ({
    default: m.ChronicleExplorer,
  })),
)
const LazyCommunityWorkbench = lazy(() =>
  import('./components/community/CommunityWorkbench').then((m) => ({
    default: m.CommunityWorkbench,
  })),
)

const SECTION_TITLES: Record<MonographSection, string> = {
  understanding:
    'Sonderance — Evidence-Chained Historical and Quantitative Synthesis',
  dynamics:
    'Sonderance — Honest Quantitative and Partial-Identification Uncertainty Grammar',
  explorer:
    'Sonderance — Quad-Temporal Chronicle, Gazetteer, and Provenance Subgraph',
  community:
    'Sonderance — Dignity, Legal-Scope Firewalls, and Collective Intelligence',
}

const SECTION_LABELS: Record<MonographSection, string> = {
  understanding: 'Inquiry',
  dynamics: 'Quantitative',
  explorer: 'Chronicle',
  community: 'Stewardship',
}

const SECTION_TONES: Record<MonographSection, 'blue' | 'red' | 'yellow' | 'green'> = {
  understanding: 'blue',
  dynamics: 'green',
  explorer: 'yellow',
  community: 'red',
}

function readInitialTheme(urlTheme?: SonderanceTheme): SonderanceTheme {
  if (urlTheme === 'dark' || urlTheme === 'light') return urlTheme
  if (typeof document !== 'undefined') {
    const attr = document.documentElement.getAttribute('data-theme')
    if (attr === 'dark' || attr === 'light') return attr
  }
  try {
    const saved = window.localStorage.getItem('sonderance-theme')
    if (saved === 'dark' || saved === 'light') return saved
  } catch {
    // Fallback cleanly in restricted storage contexts
  }
  return 'light'
}

function isTypingTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false
  const tag = target.tagName
  return (
    tag === 'INPUT' ||
    tag === 'TEXTAREA' ||
    tag === 'SELECT' ||
    target.isContentEditable
  )
}

interface AppProps {
  initialSection?: MonographSection
  initialPhase?: AppPhase
  disableAutoBootstrap?: boolean
}

export function App({
  initialSection,
  initialPhase,
  disableAutoBootstrap = false,
}: AppProps) {
  const [initialUrl] = useState(() => readUrlState())

  const [phase, setPhase] = useState<AppPhase>(() => {
    if (initialPhase) return initialPhase
    if (
      initialSection ||
      initialUrl.section ||
      initialUrl.inquiryId ||
      initialUrl.depth ||
      initialUrl.ark
    ) {
      return 'workspace'
    }
    return 'opening'
  })

  const [activeSection, setActiveSection] = useState<MonographSection>(
    () => initialUrl.section ?? initialSection ?? 'understanding',
  )
  const [activeInquiryId, setActiveInquiryId] = useState<string | undefined>(
    () => initialUrl.inquiryId,
  )
  const [activeDepth, setActiveDepth] = useState<DisclosureDepth | undefined>(
    () => initialUrl.depth,
  )
  const [activeInquiryLabel, setActiveInquiryLabel] = useState<string>(
    'Rock Springs (1885)',
  )
  const [pendingAskQuery, setPendingAskQuery] = useState<string | null>(null)
  const [theme, setTheme] = useState<SonderanceTheme>(() =>
    readInitialTheme(initialUrl.theme),
  )
  const [stewardship, setStewardship] = useState<StewardshipHeaders>(
    DEFAULT_STEWARDSHIP_HEADERS,
  )
  const [askOpen, setAskOpen] = useState<boolean>(false)
  const [sourcesTab, setSourcesTab] = useState<SourcesOverlayTab | null>(null)
  const [activeEvidenceArk, setActiveEvidenceArk] = useState<string | null>(
    () => initialUrl.ark ?? null,
  )
  const [health, setHealth] = useState<HealthResponse | null>(null)
  const [editionSummary, setEditionSummary] =
    useState<EditionSummaryResponse | null>(null)
  const [editionReadyVersion, setEditionReadyVersion] = useState<number>(0)

  useEffect(() => {
    document.title =
      phase === 'opening'
        ? 'Sonderance — Public Historical Intelligence & Societal Dynamics'
        : SECTION_TITLES[activeSection]
  }, [activeSection, phase])

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme)
    try {
      window.localStorage.setItem('sonderance-theme', theme)
    } catch {
      // Ignore storage failures
    }
  }, [theme])

  // Browser Back / Forward history synchronization
  useEffect(() => {
    const onPopState = () => {
      const next = readUrlState()
      if (next.section || next.inquiryId || next.ark) {
        setPhase('workspace')
      }
      setActiveSection(next.section ?? initialSection ?? 'understanding')
      setActiveInquiryId(next.inquiryId)
      setActiveDepth(next.depth)
      setActiveEvidenceArk(next.ark ?? null)
      if (next.theme) {
        setTheme(next.theme)
      }
    }
    window.addEventListener('popstate', onPopState)
    return () => window.removeEventListener('popstate', onPopState)
  }, [initialSection])

  const handleSelectSection = useCallback(
    (nextSection: MonographSection) => {
      setPhase('workspace')
      setActiveSection(nextSection)
      syncUrlHistory(
        {
          section: nextSection,
          inquiryId: activeInquiryId,
          depth: activeDepth,
          ark: activeEvidenceArk,
          theme,
        },
        'push',
      )
    },
    [activeDepth, activeEvidenceArk, activeInquiryId, theme],
  )

  const handleInquiryStateChange = useCallback(
    (
      nextInquiryId: string,
      nextDepth: DisclosureDepth,
      mode: 'push' | 'replace' = 'push',
    ) => {
      setActiveInquiryId(nextInquiryId)
      setActiveDepth(nextDepth)
      syncUrlHistory(
        {
          section: activeSection,
          inquiryId: nextInquiryId,
          depth: nextDepth,
          ark: activeEvidenceArk,
          theme,
        },
        mode,
      )
    },
    [activeEvidenceArk, activeSection, theme],
  )

  const handleToggleTheme = useCallback(() => {
    setTheme((prev) => {
      const next: SonderanceTheme = prev === 'light' ? 'dark' : 'light'
      if (phase === 'workspace') {
        syncUrlHistory(
          {
            section: activeSection,
            inquiryId: activeInquiryId,
            depth: activeDepth,
            ark: activeEvidenceArk,
            theme: next,
          },
          'replace',
        )
      }
      return next
    })
  }, [activeDepth, activeEvidenceArk, activeInquiryId, activeSection, phase])

  const handleInspectArk = useCallback(
    (arkId: string) => {
      setActiveEvidenceArk(arkId)
      syncUrlHistory(
        {
          section: activeSection,
          inquiryId: activeInquiryId,
          depth: activeDepth,
          ark: arkId,
          theme,
        },
        'push',
      )
    },
    [activeDepth, activeInquiryId, activeSection, theme],
  )

  const handleCloseEvidenceDrawer = useCallback(() => {
    setActiveEvidenceArk(null)
    syncUrlHistory(
      {
        section: activeSection,
        inquiryId: activeInquiryId,
        depth: activeDepth,
        ark: null,
        theme,
      },
      'replace',
    )
  }, [activeDepth, activeInquiryId, activeSection, theme])

  const toggleTraumaGate = useCallback(() => {
    setStewardship((prev) => ({
      ...prev,
      acknowledgeTraumaGate: !prev.acknowledgeTraumaGate,
    }))
  }, [])

  // Global keyboard shortcuts matching Siterra (T theme, / Ask, S Sources, W Limits, Esc)
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey) return
      if (isTypingTarget(e.target)) return
      const key = e.key

      if (key === 't' || key === 'T') {
        e.preventDefault()
        handleToggleTheme()
        return
      }

      if (phase !== 'workspace') return
      if (activeEvidenceArk || askOpen || sourcesTab) return

      if (key === '/') {
        e.preventDefault()
        setAskOpen(true)
      } else if (key === 's' || key === 'S') {
        e.preventDefault()
        setSourcesTab('sources')
      } else if (key === 'w' || key === 'W') {
        e.preventDefault()
        setSourcesTab('limits')
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [activeEvidenceArk, askOpen, handleToggleTheme, phase, sourcesTab])

  // Bootstrap real FastAPI catalog cleanly in the background
  const fetchBootstrapData = useCallback(async () => {
    const [h, summary] = await Promise.all([
      sonderanceApi.getHealth().catch(() => null),
      ensureFoundationalEditionSeeded(),
    ])
    return { h, summary }
  }, [])

  useEffect(() => {
    if (disableAutoBootstrap) return
    let cancelled = false
    void fetchBootstrapData()
      .then(({ h, summary }) => {
        if (cancelled) return
        if (h) setHealth(h)
        setEditionSummary(summary)
        setEditionReadyVersion((v) => v + 1)
      })
      .catch(() => {
        // Non-fatal in isolated mock tests
      })
    return () => {
      cancelled = true
    }
  }, [disableAutoBootstrap, fetchBootstrapData])

  const handleLaunchFromSetup = useCallback(
    (inquiry: CaseInquiryItem, customQuery?: string) => {
      setActiveSection('understanding')
      setActiveInquiryId(inquiry.id)
      setActiveDepth(inquiry.defaultDepth)
      if (customQuery) {
        setPendingAskQuery(customQuery)
      }
      setPhase('workspace')
      syncUrlHistory(
        {
          section: 'understanding',
          inquiryId: inquiry.id,
          depth: inquiry.defaultDepth,
          ark: null,
          theme,
        },
        'push',
      )
    },
    [theme],
  )

  const handleOpenWorkspaceDirect = useCallback(() => {
    setPhase('workspace')
    syncUrlHistory(
      {
        section: activeSection,
        inquiryId: activeInquiryId,
        depth: activeDepth,
        ark: activeEvidenceArk,
        theme,
      },
      'push',
    )
  }, [activeDepth, activeEvidenceArk, activeInquiryId, activeSection, theme])

  const handleAskSubmit = useCallback(
    (question: string) => {
      setActiveSection('understanding')
      setPendingAskQuery(question)
      setPhase('workspace')
    },
    [],
  )

  const askSuggestions = useMemo(
    () =>
      CASE_INQUIRIES.filter((c) => c.featuredInAll)
        .slice(0, 2)
        .map((c) => ({ id: c.id, question: c.question })),
    [],
  )

  const sectionFallback = (
    <div className="siterra-lazy-fallback" role="status" aria-live="polite">
      Loading empirical workbench…
    </div>
  )

  // STAGE 1: Siterra Full-Bleed Opening
  if (phase === 'opening') {
    return (
      <OpeningStage
        theme={theme}
        editionSummary={editionSummary}
        onToggleTheme={handleToggleTheme}
        onStart={() => setPhase('setup')}
        onJumpToWorkspace={handleOpenWorkspaceDirect}
      />
    )
  }

  // STAGE 2: Siterra 2-Step Detroit Progressive Setup
  if (phase === 'setup') {
    return (
      <SetupStage
        theme={theme}
        onToggleTheme={handleToggleTheme}
        onBackToOpening={() => setPhase('opening')}
        onLaunchInquiry={handleLaunchFromSetup}
        onOpenWorkspaceDirect={handleOpenWorkspaceDirect}
      />
    )
  }

  // STAGE 3: Serene Siterra Investigation Workspace
  return (
    <div className="siterra-workspace-shell" data-phase="workspace">
      {/* Borderless Top Chrome: Left Slash Breadcrumb · Center Colored-Dot Lens Nav · Right Quiet Controls */}
      <header className="siterra-workspace-header">
        <div className="siterra-workspace-header-inner">
          <div className="siterra-workspace-left">
            <button
              type="button"
              className="siterra-brand-icon-btn"
              onClick={() => setPhase('opening')}
              aria-label="Return to Sonderance opening"
              title="Return to opening"
            >
              <SonderanceMark className="siterra-opening-mark" />
            </button>
            <SiterraBreadcrumb
              crumbs={[
                {
                  label: 'Sonderance',
                  onSelect: () => setPhase('setup'),
                },
                ...(activeSection === 'understanding'
                  ? [
                      {
                        label: activeInquiryLabel,
                      },
                    ]
                  : [{ label: SECTION_LABELS[activeSection] }]),
              ]}
            />
          </div>

          <nav
            className="siterra-lens-nav"
            aria-label="Primary Sonderance workbenches"
          >
            {(
              [
                'understanding',
                'dynamics',
                'explorer',
                'community',
              ] as MonographSection[]
            ).map((sec) => (
              <button
                key={sec}
                type="button"
                className="siterra-lens-link"
                data-testid={`nav-${sec}`}
                data-tone={SECTION_TONES[sec]}
                data-active={activeSection === sec ? '' : undefined}
                aria-current={activeSection === sec ? 'page' : undefined}
                onClick={() => handleSelectSection(sec)}
              >
                <span className="siterra-lens-dot" aria-hidden="true" />
                <span>{SECTION_LABELS[sec]}</span>
              </button>
            ))}
          </nav>

          <div className="siterra-workspace-right">
            <button
              type="button"
              className={`siterra-gate-link ${
                stewardship.acknowledgeTraumaGate ? 'is-opted-in' : ''
              }`}
              data-testid="trauma-gate-toggle"
              aria-pressed={stewardship.acknowledgeTraumaGate}
              onClick={toggleTraumaGate}
              title="Toggle opt-in R2/R3 primary trauma & cultural witness gate"
            >
              <span
                className={`siterra-status-dot ${
                  stewardship.acknowledgeTraumaGate ? 'is-stale' : 'is-fresh'
                }`}
                aria-hidden="true"
              />
              <span>
                {stewardship.acknowledgeTraumaGate
                  ? 'R2/R3: Opted In'
                  : 'R2/R3: Protected'}
              </span>
            </button>

            <button
              type="button"
              className="siterra-theme-icon-btn"
              data-testid="theme-toggle"
              aria-pressed={theme === 'dark'}
              onClick={handleToggleTheme}
              aria-label={
                theme === 'light'
                  ? 'Switch to Obsidian dark theme'
                  : 'Switch to Daylight Paper light theme'
              }
              title="Toggle Daylight Paper / Obsidian [T]"
            >
              <ThemeIcon theme={theme} />
            </button>
          </div>
        </div>
      </header>

      {/* Main Serene Reading & Visual Stage */}
      <main id="main-monograph-content" className="siterra-workspace-main">
        {activeSection === 'understanding' && (
          <UnderstandingReader
            stewardship={stewardship}
            editionReadyVersion={editionReadyVersion}
            theme={theme}
            onInspectArk={handleInspectArk}
            initialInquiryId={activeInquiryId}
            initialDepth={activeDepth}
            externalQuery={pendingAskQuery}
            onExternalQueryConsumed={() => setPendingAskQuery(null)}
            onActiveInquiryLabelChange={setActiveInquiryLabel}
            onInquiryStateChange={handleInquiryStateChange}
          />
        )}

        {activeSection === 'dynamics' && (
          <Suspense fallback={sectionFallback}>
            <LazyDynamicsWorkbench
              onInspectArk={handleInspectArk}
              onBootstrapEdition={async () => {
                const { h, summary } = await fetchBootstrapData()
                if (h) setHealth(h)
                setEditionSummary(summary)
                setEditionReadyVersion((v) => v + 1)
              }}
            />
          </Suspense>
        )}

        {activeSection === 'explorer' && (
          <Suspense fallback={sectionFallback}>
            <LazyChronicleExplorer
              stewardship={stewardship}
              editionReadyVersion={editionReadyVersion}
              onInspectArk={handleInspectArk}
            />
          </Suspense>
        )}

        {activeSection === 'community' && (
          <Suspense fallback={sectionFallback}>
            <LazyCommunityWorkbench
              stewardship={stewardship}
              editionReadyVersion={editionReadyVersion}
              onInspectArk={handleInspectArk}
            />
          </Suspense>
        )}
      </main>

      {/* Siterra Bottom-Right Bare Keycap Legend (hidden while overlays/drawer open) */}
      {!askOpen && !sourcesTab && !activeEvidenceArk && (
        <SiterraKeyLegend
          entries={[
            {
              chip: '/',
              shortcut: '/',
              label: 'Ask',
              onPress: () => setAskOpen(true),
            },
            {
              chip: 'S',
              shortcut: 'S',
              label: 'Sources',
              onPress: () => setSourcesTab('sources'),
            },
            {
              chip: 'W',
              shortcut: 'W',
              label: 'Limits',
              onPress: () => setSourcesTab('limits'),
            },
            {
              chip: 'T',
              shortcut: 'T',
              label: theme === 'dark' ? 'Paper' : 'Obsidian',
              onPress: handleToggleTheme,
            },
            {
              chip: 'Esc',
              shortcut: 'Escape',
              label: 'Cases',
              onPress: () => setPhase('setup'),
            },
          ]}
        />
      )}

      {/* Siterra Bottom Colourless-Veil "/" Ask Overlay */}
      <AskOverlay
        open={askOpen}
        onClose={() => setAskOpen(false)}
        onSubmitQuestion={handleAskSubmit}
        onSelectArk={handleInspectArk}
        suggestions={askSuggestions}
      />

      {/* Siterra Full-Screen Frosted Sources (S) & Limits (W) Overlay */}
      <SourcesLimitsOverlay
        tab={sourcesTab}
        onTab={setSourcesTab}
        onClose={() => setSourcesTab(null)}
        health={health}
        editionSummary={editionSummary}
        stewardship={stewardship}
        onToggleTraumaGate={toggleTraumaGate}
        onUpdateStewardship={setStewardship}
        onOpenArk={handleInspectArk}
      />

      {/* Split-Screen Primary-Source Evidence Folio Drawer */}
      <EvidenceDrawer
        activeArk={activeEvidenceArk}
        stewardship={stewardship}
        onAcknowledgeTraumaGate={(ack) =>
          setStewardship((prev) => ({ ...prev, acknowledgeTraumaGate: ack }))
        }
        onClose={handleCloseEvidenceDrawer}
        onSelectArk={handleInspectArk}
      />
    </div>
  )
}

export default App
