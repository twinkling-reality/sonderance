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
import { AskVeilOverlay } from './components/chrome/AskVeilOverlay'
import {
  CustodyLimitsOverlay,
  type CustodyLimitsTab,
} from './components/chrome/CustodyLimitsOverlay'
import {
  ContextualKeyLegend,
  SlashBreadcrumb,
} from './components/chrome/SonderanceChrome'
import { EvidenceDrawer } from './components/evidence/EvidenceDrawer'
import { OrientationStage } from './components/journey/OrientationStage'
import { UnderstandingReader } from './components/understanding/UnderstandingReader'
import { useUnderstandingCatalog } from './components/understanding/useUnderstandingCatalog'
import { CASE_INQUIRIES, type CaseInquiryItem } from './data/caseInquiries'
import type { DisclosureDepth } from './generated/contracts'
import {
  readUrlState,
  syncUrlHistory,
  type MonographSection,
} from './utils/urlSync'

export type { MonographSection }

const LazySpatialAtlasExplorer = lazy(() =>
  import('./components/atlas/SpatialAtlasExplorer').then((m) => ({
    default: m.SpatialAtlasExplorer,
  })),
)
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
  atlas: 'Sonderance — Interactive Globe & Equal-Area Spatial Archive Atlas',
  understanding:
    'Sonderance — Evidence-Chained Historical and Quantitative Synthesis',
  dynamics:
    'Sonderance — Honest Quantitative and Partial-Identification Uncertainty Grammar',
  explorer:
    'Sonderance — Quad-Temporal Chronicle, Stratification Observatory & Provenance',
  community:
    'Sonderance — Dignity, Legal-Scope Firewalls, and Polycentric Stewardship',
}

const SECTION_LABELS: Record<MonographSection, string> = {
  atlas: 'Spatial Atlas',
  understanding: 'Inquiry',
  dynamics: 'Quantitative',
  explorer: 'Chronicle',
  community: 'Stewardship',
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

interface AppProps {
  initialSection?: MonographSection
  initialStage?: 'orientation' | 'workspace'
  disableAutoBootstrap?: boolean
}

export function App({
  initialSection,
  initialStage,
  disableAutoBootstrap = false,
}: AppProps) {
  const [initialUrl] = useState(() => readUrlState())
  const hasExplicitDeepLink = Boolean(
    initialUrl.section ||
      initialUrl.inquiryId ||
      initialUrl.ark ||
      initialSection,
  )

  const [inOrientation, setInOrientation] = useState<boolean>(() => {
    if (initialStage === 'orientation') return true
    if (initialStage === 'workspace') return false
    return !hasExplicitDeepLink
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
  const [theme, setTheme] = useState<SonderanceTheme>(() =>
    readInitialTheme(initialUrl.theme),
  )
  const [stewardship, setStewardship] = useState<StewardshipHeaders>(
    DEFAULT_STEWARDSHIP_HEADERS,
  )

  // Keyboard overlays: "/" Ask veil, "S"/"W" frosted Custody & Limits sheet
  const [askOpen, setAskOpen] = useState<boolean>(false)
  const [custodyTab, setCustodyTab] = useState<CustodyLimitsTab | null>(null)
  const [externalQueryTrigger, setExternalQueryTrigger] = useState<{
    id: number
    text: string
  } | null>(null)

  const [activeEvidenceArk, setActiveEvidenceArk] = useState<string | null>(
    () => initialUrl.ark ?? null,
  )
  const [health, setHealth] = useState<HealthResponse | null>(null)
  const [editionSummary, setEditionSummary] =
    useState<EditionSummaryResponse | null>(null)
  const [editionReadyVersion, setEditionReadyVersion] = useState<number>(0)
  const [bootstrapping, setBootstrapping] = useState<boolean>(false)

  // Hydrate spatial catalog only when in the Stage 2 Globe/Flat Atlas view
  const atlasCatalog = useUnderstandingCatalog({
    stewardship,
    editionReadyVersion,
    enabled: !inOrientation && activeSection === 'atlas',
  })
  const {
    spatialDataset: atlasSpatialDataset,
    ensureDatasetRowsLoaded: ensureAtlasRowsLoaded,
  } = atlasCatalog

  useEffect(() => {
    if (!inOrientation && activeSection === 'atlas' && atlasSpatialDataset) {
      void ensureAtlasRowsLoaded(atlasSpatialDataset.id)
    }
  }, [
    inOrientation,
    activeSection,
    atlasSpatialDataset,
    ensureAtlasRowsLoaded,
  ])

  useEffect(() => {
    document.title = inOrientation
      ? 'Sonderance — Public Historical Intelligence & Uncertainty Atlas'
      : SECTION_TITLES[activeSection]
  }, [activeSection, inOrientation])

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme)
    try {
      window.localStorage.setItem('sonderance-theme', theme)
    } catch {
      // Ignore storage failures
    }
  }, [theme])

  // Browser Back / Forward history synchronization without layout shift
  useEffect(() => {
    const onPopState = () => {
      const next = readUrlState()
      const hasParams = Boolean(next.section || next.inquiryId || next.ark)
      setInOrientation(!hasParams && !initialSection && initialStage !== 'workspace')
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
  }, [initialSection, initialStage])

  const handleSelectSection = useCallback(
    (nextSection: MonographSection) => {
      setInOrientation(false)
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

  const handleOpenInquiryFromExternal = useCallback(
    (inq: CaseInquiryItem) => {
      setInOrientation(false)
      setActiveSection('understanding')
      setActiveInquiryId(inq.id)
      setActiveDepth(inq.defaultDepth)
      syncUrlHistory(
        {
          section: 'understanding',
          inquiryId: inq.id,
          depth: inq.defaultDepth,
          ark: activeEvidenceArk,
          theme,
        },
        'push',
      )
    },
    [activeEvidenceArk, theme],
  )

  const handleRunCustomQuery = useCallback(
    (queryText: string) => {
      setInOrientation(false)
      setActiveSection('understanding')
      setExternalQueryTrigger({ id: Date.now(), text: queryText })
      syncUrlHistory(
        {
          section: 'understanding',
          inquiryId: 'custom',
          depth: activeDepth,
          ark: activeEvidenceArk,
          theme,
        },
        'push',
      )
    },
    [activeDepth, activeEvidenceArk, theme],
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
      if (!inOrientation) {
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
  }, [activeDepth, activeEvidenceArk, activeInquiryId, activeSection, inOrientation])

  // Global keyboard-first ergonomics: T theme, / Ask, G Atlas, S Sources, W Limits
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey) return
      const target = e.target as HTMLElement | null
      const tag = target?.tagName ?? ''
      if (
        tag === 'INPUT' ||
        tag === 'TEXTAREA' ||
        tag === 'SELECT' ||
        target?.isContentEditable
      ) {
        return
      }

      if (e.key === 't' || e.key === 'T') {
        e.preventDefault()
        handleToggleTheme()
        return
      }

      if (inOrientation) return

      if (e.key === '/') {
        e.preventDefault()
        setCustodyTab(null)
        setAskOpen((v) => !v)
      } else if (e.key === 'g' || e.key === 'G') {
        e.preventDefault()
        setAskOpen(false)
        setCustodyTab(null)
        handleSelectSection(activeSection === 'atlas' ? 'understanding' : 'atlas')
      } else if (e.key === 's' || e.key === 'S') {
        e.preventDefault()
        setAskOpen(false)
        setCustodyTab((prev) => (prev === 'sources' ? null : 'sources'))
      } else if (e.key === 'w' || e.key === 'W') {
        e.preventDefault()
        setAskOpen(false)
        setCustodyTab((prev) => (prev === 'limits' ? null : 'limits'))
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [activeSection, handleSelectSection, handleToggleTheme, inOrientation])

  const fetchBootstrapData = useCallback(async () => {
    const [h, summary] = await Promise.all([
      sonderanceApi.getHealth().catch(() => null),
      ensureFoundationalEditionSeeded(),
    ])
    return { h, summary }
  }, [])

  const runEditionBootstrap = useCallback(async () => {
    setBootstrapping(true)
    try {
      const { h, summary } = await fetchBootstrapData()
      if (h) setHealth(h)
      setEditionSummary(summary)
      setEditionReadyVersion((v) => v + 1)
    } catch {
      // Keep interactive reader operational even in isolated unit test mocks
    } finally {
      setBootstrapping(false)
    }
  }, [fetchBootstrapData])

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
        // Non-fatal in offline/mocked environments
      })
    return () => {
      cancelled = true
    }
  }, [disableAutoBootstrap, fetchBootstrapData])

  const handleToggleTraumaGate = useCallback(() => {
    setStewardship((prev) => ({
      ...prev,
      acknowledgeTraumaGate: !prev.acknowledgeTraumaGate,
    }))
  }, [])

  const handleSetTraumaGate = useCallback((acknowledged: boolean) => {
    setStewardship((prev) => ({
      ...prev,
      acknowledgeTraumaGate: acknowledged,
    }))
  }, [])

  const handleInspectArk = useCallback(
    (arkId: string) => {
      if (!arkId) return
      setActiveEvidenceArk(arkId)
      if (!inOrientation) {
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
      }
    },
    [activeDepth, activeInquiryId, activeSection, inOrientation, theme],
  )

  const handleCloseEvidenceDrawer = useCallback(() => {
    setActiveEvidenceArk(null)
    if (!inOrientation) {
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
    }
  }, [activeDepth, activeInquiryId, activeSection, inOrientation, theme])

  const handleApplyStewardshipCredentials = useCallback(
    (communities: string[], roles: string[]) => {
      setStewardship((prev) => ({
        ...prev,
        communities,
        roles,
      }))
    },
    [],
  )

  const activeInquiryObj = useMemo(
    () => CASE_INQUIRIES.find((c) => c.id === activeInquiryId) ?? null,
    [activeInquiryId],
  )

  const editionTag =
    editionSummary?.edition_tag ?? health?.edition_tag ?? '2026.12'

  // Stage 1: Calm Editorial Orientation over Rising Luminous Globe Horizon + Archival Guide
  if (inOrientation) {
    return (
      <OrientationStage
        theme={theme}
        editionTag={editionTag}
        counts={
          editionSummary
            ? {
                sources: editionSummary.counts.sources,
                entities: editionSummary.counts.entities,
                assertions: editionSummary.counts.published_assertions,
                datasets: editionSummary.counts.statistical_datasets,
              }
            : null
        }
        onEnterAtlas={() => handleSelectSection('atlas')}
        onEnterReading={() => handleSelectSection('understanding')}
        onSelectWorkbench={(sec) => handleSelectSection(sec)}
        onToggleTheme={handleToggleTheme}
      />
    )
  }

  const breadcrumbs = [
    {
      label: 'Sonderance',
      onSelect: () => {
        setInOrientation(true)
        try {
          window.history.pushState({}, '', window.location.pathname)
        } catch {
          // Ignore in opaque origins
        }
      },
    },
    {
      label: SECTION_LABELS[activeSection],
      onSelect:
        activeSection === 'understanding' && activeInquiryObj
          ? () => handleSelectSection('atlas')
          : undefined,
    },
    ...(activeSection === 'understanding' && activeInquiryObj
      ? [{ label: activeInquiryObj.shortMeta }]
      : []),
  ]

  return (
    <div
      className={`sonderance-shell ${activeSection === 'atlas' ? 'is-atlas-stage' : ''}`}
      data-theme-active={theme}
    >
      <header className="masthead">
        <div className="masthead-rail">
          <div className="brand-lockup">
            <SlashBreadcrumb crumbs={breadcrumbs} />
            <span className="brand-edition mono">{editionTag}</span>
          </div>

          <nav aria-label="Primary sections" className="primary-nav">
            <button
              type="button"
              id="nav-section-atlas"
              data-testid="nav-atlas"
              className="nav-tab"
              aria-current={activeSection === 'atlas' ? 'page' : undefined}
              onClick={() => handleSelectSection('atlas')}
            >
              Atlas
            </button>

            <button
              type="button"
              id="nav-section-understanding"
              data-testid="nav-understanding"
              className="nav-tab"
              aria-current={
                activeSection === 'understanding' ? 'page' : undefined
              }
              onClick={() => handleSelectSection('understanding')}
            >
              Inquiry
            </button>

            <button
              type="button"
              id="nav-section-dynamics"
              data-testid="nav-dynamics"
              className="nav-tab"
              aria-current={activeSection === 'dynamics' ? 'page' : undefined}
              onClick={() => handleSelectSection('dynamics')}
            >
              Quantitative
            </button>

            <button
              type="button"
              id="nav-section-explorer"
              data-testid="nav-explorer"
              className="nav-tab"
              aria-current={activeSection === 'explorer' ? 'page' : undefined}
              onClick={() => handleSelectSection('explorer')}
            >
              Chronicle
            </button>

            <button
              type="button"
              id="nav-section-community"
              data-testid="nav-community"
              className="nav-tab"
              aria-current={activeSection === 'community' ? 'page' : undefined}
              onClick={() => handleSelectSection('community')}
            >
              Stewardship
            </button>
          </nav>

          <div className="masthead-controls">
            <button
              type="button"
              id="trauma-gate-toggle-btn"
              data-testid="trauma-gate-toggle"
              className="trauma-toggle-btn"
              aria-pressed={stewardship.acknowledgeTraumaGate}
              onClick={handleToggleTraumaGate}
              title="Control rolling agency over R2/R3 distressing archival testimony and primary witnesses"
            >
              R2/R3 Gate:{' '}
              {stewardship.acknowledgeTraumaGate ? 'Opted In' : 'Protected'}
            </button>

            <button
              type="button"
              id="toggle-stewardship-drawer-btn"
              className="chrome-key-btn"
              aria-expanded={custodyTab === 'sources'}
              onClick={() =>
                setCustodyTab((prev) => (prev === 'sources' ? null : 'sources'))
              }
            >
              <kbd className="keycap keycap-sm">S</kbd>
              <span>ARK &amp; Custody</span>
            </button>

            <button
              type="button"
              id="theme-toggle-btn"
              data-testid="theme-toggle"
              className="chrome-key-btn"
              aria-pressed={theme === 'dark'}
              aria-label={`Switch color theme (currently ${theme === 'light' ? 'Daylight Paper' : 'Obsidian'}, shortcut T)`}
              onClick={handleToggleTheme}
            >
              <kbd className="keycap keycap-sm">T</kbd>
              <span>{theme === 'light' ? 'Paper' : 'Obsidian'}</span>
            </button>

            {bootstrapping && (
              <span
                className="mono"
                style={{ fontSize: '0.72rem', color: 'var(--grey)' }}
              >
                Syncing…
              </span>
            )}
          </div>
        </div>
      </header>

      <div
        className={`reading-room ${activeEvidenceArk ? 'drawer-open' : ''}`}
      >
        <main
          id="main-monograph-content"
          className={`monograph-main ${activeSection === 'atlas' ? 'is-atlas-wide' : ''}`}
        >
          {activeSection === 'atlas' && (
            <Suspense
              fallback={
                <div className="folio-panel" role="status">
                  Loading Interactive 3D Globe &amp; USGS Albers Equal-Area Atlas…
                </div>
              }
            >
              <LazySpatialAtlasExplorer
                theme={theme}
                activeInquiryId={activeInquiryId}
                gazetteerPlaces={atlasCatalog.allGazetteerPlaces}
                moranSummary={atlasCatalog.moranSummary}
                stateCoverageRows={atlasCatalog.stateCoverageRows}
                corpusCounts={{
                  entities:
                    editionSummary?.counts.entities ??
                    (atlasCatalog.entities.length || 122),
                  assertions:
                    editionSummary?.counts.published_assertions ??
                    (atlasCatalog.assertions.length || 129),
                  datasets:
                    editionSummary?.counts.statistical_datasets ??
                    (atlasCatalog.datasets.length || 11),
                  r3Cases: atlasCatalog.r3Cases.length || 17,
                  stratifiedCases: 90,
                }}
                onOpenInquiry={handleOpenInquiryFromExternal}
                onInspectArk={handleInspectArk}
                onExitToReading={() => handleSelectSection('understanding')}
              />
            </Suspense>
          )}

          {activeSection === 'understanding' && (
            <UnderstandingReader
              stewardship={stewardship}
              editionReadyVersion={editionReadyVersion}
              theme={theme}
              onInspectArk={handleInspectArk}
              onOpenAtlas={(inqId) => {
                if (inqId) setActiveInquiryId(inqId)
                handleSelectSection('atlas')
              }}
              initialInquiryId={activeInquiryId}
              initialDepth={activeDepth}
              externalQueryTrigger={externalQueryTrigger}
              onInquiryStateChange={handleInquiryStateChange}
            />
          )}

          {activeSection === 'dynamics' && (
            <Suspense
              fallback={
                <div className="folio-panel" role="status">
                  Loading Quantitative Grammar workbench…
                </div>
              }
            >
              <LazyDynamicsWorkbench
                onInspectArk={handleInspectArk}
                onBootstrapEdition={runEditionBootstrap}
              />
            </Suspense>
          )}

          {activeSection === 'explorer' && (
            <Suspense
              fallback={
                <div className="folio-panel" role="status">
                  Loading Quad-Temporal Chronicle &amp; Stratification Observatory…
                </div>
              }
            >
              <LazyChronicleExplorer
                stewardship={stewardship}
                editionReadyVersion={editionReadyVersion}
                onInspectArk={handleInspectArk}
              />
            </Suspense>
          )}

          {activeSection === 'community' && (
            <Suspense
              fallback={
                <div className="folio-panel" role="status">
                  Loading Stewardship &amp; Quorum Governance workbench…
                </div>
              }
            >
              <LazyCommunityWorkbench
                stewardship={stewardship}
                editionReadyVersion={editionReadyVersion}
                onInspectArk={handleInspectArk}
              />
            </Suspense>
          )}
        </main>

        <EvidenceDrawer
          activeArk={activeEvidenceArk}
          stewardship={stewardship}
          onClose={handleCloseEvidenceDrawer}
          onSelectArk={handleInspectArk}
          onAcknowledgeTraumaGate={handleSetTraumaGate}
        />
      </div>

      {/* Quiet Bottom-Right Contextual Squircle Key Legend */}
      <ContextualKeyLegend
        theme={theme}
        inAtlas={activeSection === 'atlas'}
        onOpenAsk={() => {
          setCustodyTab(null)
          setAskOpen(true)
        }}
        onToggleAtlas={() =>
          handleSelectSection(
            activeSection === 'atlas' ? 'understanding' : 'atlas',
          )
        }
        onOpenSources={() => {
          setAskOpen(false)
          setCustodyTab('sources')
        }}
        onOpenLimits={() => {
          setAskOpen(false)
          setCustodyTab('limits')
        }}
        onToggleTheme={handleToggleTheme}
      />

      {/* "/" Rising Bottom Colourless-Veil Ask & Live Corpus Search */}
      <AskVeilOverlay
        open={askOpen}
        stewardship={stewardship}
        onClose={() => setAskOpen(false)}
        onSelectInquiry={handleOpenInquiryFromExternal}
        onRunCustomQuery={handleRunCustomQuery}
        onInspectArk={handleInspectArk}
      />

      {/* "S" & "W" Frosted Sources, Custody, ARK Lookup & Limits / Trauma Gate Sheet */}
      <CustodyLimitsOverlay
        openTab={custodyTab}
        stewardship={stewardship}
        health={health}
        editionSummary={editionSummary}
        onSwitchTab={setCustodyTab}
        onClose={() => setCustodyTab(null)}
        onToggleTraumaGate={handleToggleTraumaGate}
        onApplyCredentials={handleApplyStewardshipCredentials}
        onInspectArk={handleInspectArk}
      />

      <footer className="monograph-colophon">
        <div className="colophon-inner">
          <div>
            Project Sonderance — 30-Year Public Historical &amp; Quantitative
            Research Infrastructure (Zero-LLM Read Path:{' '}
            <code>
              {health?.llm_provider ?? editionSummary?.llm_provider ?? 'none'}
            </code>
            )
          </div>
          <div className="mono" style={{ fontSize: '0.73rem' }}>
            {editionSummary
              ? `${editionSummary.counts.sources} sources, ${editionSummary.counts.entities} entities, ${editionSummary.counts.published_assertions} assertions, ${editionSummary.counts.statistical_datasets} Parquet panels`
              : 'SQLite, Zstd Parquet, ISO 8601-2 EDTF, W3C Annotation, IIIF 3.0, RFC 6962 Merkle'}
          </div>
        </div>
      </footer>
    </div>
  )
}

export default App
