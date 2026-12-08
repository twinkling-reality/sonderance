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
    'Sonderance — Evidence-Chained Historical & Quantitative Synthesis',
  dynamics:
    'Sonderance — Honest Quantitative & Partial-Identification Uncertainty Grammar',
  explorer:
    'Sonderance — Quad-Temporal Chronicle, Gazetteer & Provenance Subgraph',
  community:
    'Sonderance — Dignity, Legal-Scope Firewalls & Collective Intelligence',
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
    <div className="sonderance-shell">
      <header className="masthead">
        {/* Running Archival Folio Utility Bar */}
        <div className="masthead-utility-bar">
          <div className="masthead-edition-meta">
            <span className="mono" style={{ fontWeight: 600 }}>
              Edition {editionSummary?.edition_tag ?? health?.edition_tag ?? '2026.12'}
            </span>
            <span>·</span>
            <span>
              Zero-LLM Read Path (
              <code style={{ fontSize: '0.74rem' }}>
                {health?.llm_provider ?? editionSummary?.llm_provider ?? 'none'}
              </code>
              )
            </span>
            {editionSummary && (
              <>
                <span>·</span>
                <span className="mono" style={{ fontSize: '0.74rem' }}>
                  {editionSummary.counts.sources} Sources ·{' '}
                  {editionSummary.counts.published_assertions} Assertions ·{' '}
                  {editionSummary.counts.statistical_datasets} Parquet Panels
                </span>
              </>
            )}
          </div>

          <div className="masthead-controls">
            {/* Rolling-Agency R2/R3 Trauma Content Gate Toggle */}
            <button
              type="button"
              id="trauma-gate-toggle-btn"
              data-testid="trauma-gate-toggle"
              className="trauma-toggle-btn"
              aria-pressed={stewardship.acknowledgeTraumaGate}
              onClick={handleToggleTraumaGate}
              title="Control rolling agency over R2/R3 distressing archival testimony and primary witnesses"
            >
              <span>
                R2/R3 Trauma Gate:{' '}
                {stewardship.acknowledgeTraumaGate
                  ? 'Opted In (Acknowledged)'
                  : 'Gated (Opt-In Required)'}
              </span>
            </button>

            <button
              type="button"
              id="toggle-stewardship-drawer-btn"
              className="btn btn-compact"
              aria-expanded={showStewardshipConfig}
              onClick={() => setShowStewardshipConfig((v) => !v)}
            >
              Stewardship &amp; ARK Lookup
            </button>

            {bootstrapping && (
              <span className="mono" style={{ fontSize: '0.73rem' }}>
                Syncing Archival Corpus…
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
                    Apply Stewardship Headers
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

        {/* Wordmark & Top-Level Scholarly Navigation */}
        <div className="masthead-main">
          <div className="brand-lockup">
            <span className="brand-wordmark">Sonderance</span>
            <span className="brand-subtitle">
              Public Historical Intelligence, Partial-Identification Econometrics &amp;
              Polycentric Memory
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
              <span className="nav-numeral">I.</span>
              Understanding Reader
            </button>

            <button
              type="button"
              id="nav-section-dynamics"
              data-testid="nav-dynamics"
              className="nav-tab"
              aria-current={activeSection === 'dynamics' ? 'page' : undefined}
              onClick={() => setActiveSection('dynamics')}
            >
              <span className="nav-numeral">II.</span>
              Quantitative Grammar
            </button>

            <button
              type="button"
              id="nav-section-explorer"
              data-testid="nav-explorer"
              className="nav-tab"
              aria-current={activeSection === 'explorer' ? 'page' : undefined}
              onClick={() => setActiveSection('explorer')}
            >
              <span className="nav-numeral">III.</span>
              Chronicle &amp; Subgraph
            </button>

            <button
              type="button"
              id="nav-section-community"
              data-testid="nav-community"
              className="nav-tab"
              aria-current={activeSection === 'community' ? 'page' : undefined}
              onClick={() => setActiveSection('community')}
            >
              <span className="nav-numeral">IV.</span>
              Stewardship &amp; Quorum
            </button>
          </nav>
        </div>
      </header>

      {/* Split-Screen Reading Room: Monograph Main + Persistent Summonable Primary-Source Evidence Drawer */}
      <div
        className={`reading-room ${activeEvidenceArk ? 'drawer-open' : ''}`}
      >
        <main id="main-monograph-content" className="monograph-main">
          {activeSection === 'understanding' && (
            <UnderstandingReader
              stewardship={stewardship}
              editionReadyVersion={editionReadyVersion}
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
            <strong>Project SONDERANCE</strong> · 30-Year Public Research Infrastructure
            (Apache-2.0 Software · POSI v2.0 Aligned)
          </div>
          <div className="mono" style={{ fontSize: '0.74rem' }}>
            LoC Formats: SQLite · Zstd Parquet · ISO 8601-2 EDTF · W3C Annotation · IIIF 3.0 ·
            SKOS-XL · RFC 6962 Merkle
          </div>
        </div>
      </footer>
    </div>
  )
}

export default App
