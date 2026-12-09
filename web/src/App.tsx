import { useCallback, useEffect, useState } from 'react'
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
import { CommunityWorkbench } from './components/community/CommunityWorkbench'
import { DynamicsWorkbench } from './components/dynamics/DynamicsWorkbench'
import { EvidenceDrawer } from './components/evidence/EvidenceDrawer'
import { ChronicleExplorer } from './components/explorer/ChronicleExplorer'
import { UnderstandingReader } from './components/understanding/UnderstandingReader'

export type MonographSection =
  | 'understanding'
  | 'dynamics'
  | 'explorer'
  | 'community'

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

function readInitialTheme(): SonderanceTheme {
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
  disableAutoBootstrap?: boolean
}

export function App({
  initialSection = 'understanding',
  disableAutoBootstrap = false,
}: AppProps) {
  const [activeSection, setActiveSection] =
    useState<MonographSection>(initialSection)
  const [theme, setTheme] = useState<SonderanceTheme>(readInitialTheme)
  const [stewardship, setStewardship] = useState<StewardshipHeaders>(
    DEFAULT_STEWARDSHIP_HEADERS,
  )
  const [showStewardshipConfig, setShowStewardshipConfig] =
    useState<boolean>(false)
  const [communitiesInput, setCommunitiesInput] = useState<string>('')
  const [rolesInput, setRolesInput] = useState<string>('')
  const [directArkInput, setDirectArkInput] = useState<string>('')

  const [activeEvidenceArk, setActiveEvidenceArk] = useState<string | null>(
    null,
  )
  const [health, setHealth] = useState<HealthResponse | null>(null)
  const [editionSummary, setEditionSummary] =
    useState<EditionSummaryResponse | null>(null)
  const [editionReadyVersion, setEditionReadyVersion] = useState<number>(0)
  const [bootstrapping, setBootstrapping] = useState<boolean>(false)

  useEffect(() => {
    document.title = SECTION_TITLES[activeSection]
  }, [activeSection])

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme)
    try {
      window.localStorage.setItem('sonderance-theme', theme)
    } catch {
      // Ignore storage failures
    }
  }, [theme])

  const handleToggleTheme = useCallback(() => {
    setTheme((prev) => (prev === 'light' ? 'dark' : 'light'))
  }, [])

  // Keyboard shortcut [T] toggles Daylight Porcelain (#F3F1EC) <-> Deep Obsidian (#0A0E12)
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey) return
      if (e.key !== 't' && e.key !== 'T') return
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
      e.preventDefault()
      handleToggleTheme()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [handleToggleTheme])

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

  const handleToggleTraumaGate = () => {
    setStewardship((prev) => ({
      ...prev,
      acknowledgeTraumaGate: !prev.acknowledgeTraumaGate,
    }))
  }

  const handleSetTraumaGate = useCallback((acknowledged: boolean) => {
    setStewardship((prev) => ({
      ...prev,
      acknowledgeTraumaGate: acknowledged,
    }))
  }, [])

  const handleInspectArk = useCallback((arkId: string) => {
    if (!arkId) return
    setActiveEvidenceArk(arkId)
  }, [])

  const handleApplyStewardshipCredentials = (e: React.FormEvent) => {
    e.preventDefault()
    setStewardship((prev) => ({
      ...prev,
      communities: communitiesInput
        .split(',')
        .map((c) => c.trim())
        .filter(Boolean),
      roles: rolesInput
        .split(',')
        .map((r) => r.trim().toUpperCase())
        .filter(Boolean),
    }))
  }

  return (
    <div className="sonderance-shell" data-theme-active={theme}>
      <header className="masthead">
        <div className="masthead-rail">
          <div className="brand-lockup">
            <span className="brand-wordmark">Sonderance</span>
            <span className="brand-edition">
              {editionSummary?.edition_tag ?? health?.edition_tag ?? '2026.12'}
            </span>
          </div>

          <nav aria-label="Primary sections" className="primary-nav">
            <button
              type="button"
              id="nav-section-understanding"
              data-testid="nav-understanding"
              className="nav-tab"
              aria-current={activeSection === 'understanding' ? 'page' : undefined}
              onClick={() => setActiveSection('understanding')}
            >
              Inquiry
            </button>

            <button
              type="button"
              id="nav-section-dynamics"
              data-testid="nav-dynamics"
              className="nav-tab"
              aria-current={activeSection === 'dynamics' ? 'page' : undefined}
              onClick={() => setActiveSection('dynamics')}
            >
              Quantitative
            </button>

            <button
              type="button"
              id="nav-section-explorer"
              data-testid="nav-explorer"
              className="nav-tab"
              aria-current={activeSection === 'explorer' ? 'page' : undefined}
              onClick={() => setActiveSection('explorer')}
            >
              Chronicle
            </button>

            <button
              type="button"
              id="nav-section-community"
              data-testid="nav-community"
              className="nav-tab"
              aria-current={activeSection === 'community' ? 'page' : undefined}
              onClick={() => setActiveSection('community')}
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
              className="btn btn-compact"
              aria-expanded={showStewardshipConfig}
              onClick={() => setShowStewardshipConfig((v) => !v)}
            >
              ARK Lookup
            </button>

            <button
              type="button"
              id="theme-toggle-btn"
              data-testid="theme-toggle"
              className="theme-toggle-btn"
              aria-pressed={theme === 'dark'}
              aria-label={`Switch color theme (currently ${theme === 'light' ? 'Daylight Porcelain' : 'Deep Obsidian'}, shortcut T)`}
              onClick={handleToggleTheme}
            >
              [T] {theme === 'light' ? 'Porcelain' : 'Obsidian'}
            </button>

            {bootstrapping && (
              <span className="mono" style={{ fontSize: '0.72rem', color: 'var(--grey)' }}>
                Syncing…
              </span>
            )}
          </div>
        </div>

        {/* Expandable Stewardship Context & Direct ARK Resolver Strip */}
        {showStewardshipConfig && (
          <div className="stewardship-strip">
            <div className="stewardship-strip-inner">
              <form
                onSubmit={handleApplyStewardshipCredentials}
                style={{ display: 'contents' }}
              >
                <label className="field-label" htmlFor="steward-communities-input">
                  <span>Stewardship Communities (`X-Steward-Communities`)</span>
                  <input
                    id="steward-communities-input"
                    type="text"
                    value={communitiesInput}
                    onChange={(e) => setCommunitiesInput(e.target.value)}
                    placeholder="e.g. chinese-american-delta-history"
                  />
                </label>

                <label className="field-label" htmlFor="steward-roles-input">
                  <span>Caller Roles (`X-Steward-Roles`)</span>
                  <input
                    id="steward-roles-input"
                    type="text"
                    value={rolesInput}
                    onChange={(e) => setRolesInput(e.target.value)}
                    placeholder="e.g. SCHOLAR_REVIEWER"
                  />
                </label>

                <div>
                  <button
                    type="submit"
                    id="apply-stewardship-context-btn"
                    className="btn btn-primary btn-compact"
                  >
                    Apply Headers
                  </button>
                </div>
              </form>

              <form
                onSubmit={(e) => {
                  e.preventDefault()
                  if (directArkInput.trim()) {
                    handleInspectArk(directArkInput.trim())
                  }
                }}
                style={{ display: 'flex', gap: '0.4rem', alignItems: 'end' }}
              >
                <label
                  className="field-label"
                  htmlFor="direct-ark-lookup-input"
                  style={{ flex: 1 }}
                >
                  <span>Resolve Persistent ARK in Evidence Folio</span>
                  <input
                    id="direct-ark-lookup-input"
                    type="text"
                    value={directArkInput}
                    onChange={(e) => setDirectArkInput(e.target.value)}
                    placeholder="ark:/99999/s4..."
                  />
                </label>
                <button
                  type="submit"
                  id="resolve-ark-folio-btn"
                  className="btn btn-oxblood btn-compact"
                >
                  Open Folio
                </button>
              </form>
            </div>
          </div>
        )}
      </header>

      <div
        className={`reading-room ${activeEvidenceArk ? 'drawer-open' : ''}`}
      >
        <main id="main-monograph-content" className="monograph-main">
          {activeSection === 'understanding' && (
            <UnderstandingReader
              stewardship={stewardship}
              editionReadyVersion={editionReadyVersion}
              theme={theme}
              onInspectArk={handleInspectArk}
            />
          )}

          {activeSection === 'dynamics' && (
            <DynamicsWorkbench
              onInspectArk={handleInspectArk}
              onBootstrapEdition={runEditionBootstrap}
            />
          )}

          {activeSection === 'explorer' && (
            <ChronicleExplorer
              stewardship={stewardship}
              editionReadyVersion={editionReadyVersion}
              onInspectArk={handleInspectArk}
            />
          )}

          {activeSection === 'community' && (
            <CommunityWorkbench
              stewardship={stewardship}
              editionReadyVersion={editionReadyVersion}
              onInspectArk={handleInspectArk}
            />
          )}
        </main>

        <EvidenceDrawer
          activeArk={activeEvidenceArk}
          stewardship={stewardship}
          onClose={() => setActiveEvidenceArk(null)}
          onSelectArk={handleInspectArk}
          onAcknowledgeTraumaGate={handleSetTraumaGate}
        />
      </div>

      <footer className="monograph-colophon">
        <div className="colophon-inner">
          <div>
            Project Sonderance — 30-Year Public Historical &amp; Quantitative
            Research Infrastructure (Zero-LLM Read Path:{' '}
            <code>{health?.llm_provider ?? editionSummary?.llm_provider ?? 'none'}</code>)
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
