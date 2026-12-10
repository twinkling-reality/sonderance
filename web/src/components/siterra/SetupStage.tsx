import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type CSSProperties,
} from 'react'
import {
  CASE_INQUIRIES,
  INQUIRY_FACETS,
  type CaseInquiryItem,
  type InquiryFacet,
} from '../../data/caseInquiries'
import {
  HISTORICAL_TREATY_POLYGONS,
  ringsToSvgPath,
  US_ALBERS_STATES,
} from '../../data/usAlbersStates'
import {
  SentinelCanvas,
  type SonderanceTheme,
} from '../canvas/SentinelCanvas'
import { KeyChip, SonderanceMark, ThemeIcon } from './SiterraChrome'
import './SetupStage.css'

const ALBERS_VIEWBOX = '0 0 960 600'
const US_ALBERS_STATE_PATHS = US_ALBERS_STATES.map((st) => ({
  abbr: st.abbr,
  d: ringsToSvgPath(st.rings),
}))
const HISTORICAL_TREATY_PATHS = HISTORICAL_TREATY_POLYGONS.map((tr) => ({
  id: tr.id,
  d: ringsToSvgPath(tr.rings),
}))

interface ArchiveCluster {
  id: string
  facet: InquiryFacet
  title: string
  meta: string
  detail: string
  highlightStates: string[]
  inquiries: CaseInquiryItem[]
}

const ARCHIVE_CLUSTERS: readonly ArchiveCluster[] = [
  {
    id: 'cluster-contemporary-r3',
    facet: 'Cross-Community',
    title: 'Brooklyn 2026 & Contemporary R3 Firewalls',
    meta: '2026 · NY Penal Law § 10.00 / § 485.05 · P06 Protected',
    detail:
      'Jie Cai “Jacky” Liang (2026), Vincent Chin (1982), and quadripartite legal-vs-lived separation.',
    highlightStates: ['NY', 'MI', 'OH', 'GA'],
    inquiries: CASE_INQUIRIES.filter(
      (c) =>
        c.visualKind === 'r3_firewall' ||
        c.id.includes('liang') ||
        c.id.includes('chin'),
    ),
  },
  {
    id: 'cluster-reporting-gap',
    facet: 'Quantitative',
    title: 'BJS NCVS vs. FBI Reporting Gap & Forecast Abstention',
    meta: '1870–2024 · ~35x Gap · 64.8% NIBRS Shock',
    detail:
      'Dual-modality capture gap, 8 Census racial-taxonomy breaks, and Gate 1 Manski bounds.',
    highlightStates: ['FL', 'NJ', 'NY', 'PA', 'IL', 'CA', 'MD'],
    inquiries: CASE_INQUIRIES.filter(
      (c) =>
        c.visualKind === 'dual_modality_gap' ||
        c.modality === 'forecast_or_abstention' ||
        c.visualKind === 'honest_did_causal',
    ),
  },
  {
    id: 'cluster-spatial-lisa',
    facet: 'Quantitative',
    title: '50-State + D.C. Albers Spatial Clusters & Treaties',
    meta: 'Moran’s I = 0.185 · BH-FDR LISA · Indigenous Treaties',
    detail:
      'Mid-Atlantic LISA clustering, 2021 NIBRS state drops, and 1848–1868 treaty boundaries.',
    highlightStates: ['NJ', 'MD', 'PA', 'DE', 'WV', 'WY', 'OK'],
    inquiries: CASE_INQUIRIES.filter(
      (c) =>
        c.visualKind === 'albers_spatial_lisa' ||
        c.modality === 'spatial' ||
        c.facets.includes('Indigenous'),
    ),
  },
  {
    id: 'cluster-massacre-archives',
    facet: 'Asian American',
    title: 'Rock Springs (1885), Tulsa (1921) & HRDAG MSE Bounds',
    meta: '1885–1921 · Provenance DAG · K=3 Capture-Recapture',
    detail:
      'Wire-reprint deduplication to independent witnesses and multi-list dark-figure intervals.',
    highlightStates: ['WY', 'OK', 'AR', 'CA'],
    inquiries: CASE_INQUIRIES.filter(
      (c) =>
        c.id.includes('rock-springs') ||
        c.visualKind === 'mse_capture_recapture' ||
        c.id.includes('eo9066'),
    ),
  },
  {
    id: 'cluster-cross-community',
    facet: 'Cross-Community',
    title: 'Multi-Community Legal Lineages & Coalitions',
    meta: '1866–2026 · 34 Curated Inquiries · 122 Verified Entities',
    detail:
      'Gong Lum v. Rice, Executive Order 9066, Civil Liberties Act, and cross-community solidarity.',
    highlightStates: ['MS', 'CA', 'UT', 'TX', 'DC'],
    inquiries: CASE_INQUIRIES.filter(
      (c) =>
        c.facets.includes('Cross-Community') ||
        c.facets.includes('Black') ||
        c.facets.includes('Latino'),
    ).slice(0, 6),
  },
]

export interface SetupStageProps {
  theme: SonderanceTheme
  onToggleTheme: () => void
  onBackToOpening: () => void
  onLaunchInquiry: (inquiry: CaseInquiryItem, customQuery?: string) => void
  onOpenWorkspaceDirect: () => void
}

export function SetupStage({
  theme,
  onToggleTheme,
  onBackToOpening,
  onLaunchInquiry,
  onOpenWorkspaceDirect,
}: SetupStageProps) {
  const [activeStep, setActiveStep] = useState<1 | 2>(1)
  const [facetFilter, setFacetFilter] = useState<InquiryFacet>('All')
  const [searchQuery, setSearchQuery] = useState('')
  const [selectedClusterId, setSelectedClusterId] = useState(
    ARCHIVE_CLUSTERS[0].id,
  )
  const [highlightedIdx, setHighlightedIdx] = useState<number>(0)
  const [questionIdx, setQuestionIdx] = useState<number>(0)
  const [customQuestion, setCustomQuestion] = useState('')
  const [launching, setLaunching] = useState<{
    question: string
    status: string
  } | null>(null)

  const searchRef = useRef<HTMLInputElement | null>(null)
  const customQRef = useRef<HTMLInputElement | null>(null)

  const filteredClusters = useMemo(() => {
    const q = searchQuery.trim().toLowerCase()
    return ARCHIVE_CLUSTERS.filter((cl) => {
      if (facetFilter !== 'All' && cl.facet !== facetFilter) {
        const hasFacet = cl.inquiries.some((i) => i.facets.includes(facetFilter))
        if (!hasFacet) return false
      }
      if (!q) return true
      return (
        cl.title.toLowerCase().includes(q) ||
        cl.detail.toLowerCase().includes(q) ||
        cl.meta.toLowerCase().includes(q) ||
        cl.inquiries.some((i) => i.question.toLowerCase().includes(q))
      )
    })
  }, [facetFilter, searchQuery])

  const activeCluster = useMemo(
    () =>
      filteredClusters.find((c) => c.id === selectedClusterId) ??
      filteredClusters[highlightedIdx] ??
      ARCHIVE_CLUSTERS[0],
    [filteredClusters, highlightedIdx, selectedClusterId],
  )

  const clusterQuestions = useMemo(() => {
    const list =
      activeCluster.inquiries.length > 0
        ? activeCluster.inquiries
        : CASE_INQUIRIES.slice(0, 4)
    return list.slice(0, 5)
  }, [activeCluster])

  const activeInquiry =
    clusterQuestions[questionIdx] ?? clusterQuestions[0] ?? CASE_INQUIRIES[0]

  const activeSentinelMode = activeInquiry?.sentinelMode ?? 'human'

  const triggerLaunch = useCallback(
    (inq?: CaseInquiryItem, custom?: string) => {
      if (launching) return
      const target = inq ?? activeInquiry
      const qText = (custom ?? customQuestion).trim()
      setLaunching({
        question: qText || target.question,
        status: 'Binding primary sources & Parquet frames…',
      })
      window.setTimeout(() => {
        onLaunchInquiry(target, qText || undefined)
      }, 420)
    },
    [activeInquiry, customQuestion, launching, onLaunchInquiry],
  )

  const handleSelectCluster = useCallback((cl: ArchiveCluster) => {
    setSelectedClusterId(cl.id)
    setQuestionIdx(0)
    setCustomQuestion('')
    setActiveStep(2)
  }, [])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (launching) return
      const tag = (e.target as HTMLElement | null)?.tagName ?? ''
      const isInput = tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT'
      if (e.altKey || e.ctrlKey || e.metaKey) return

      if (e.key === 'Escape') {
        e.preventDefault()
        if (isInput && searchQuery) {
          setSearchQuery('')
          return
        }
        if (activeStep === 2) {
          setActiveStep(1)
        } else {
          onBackToOpening()
        }
        return
      }
      if (isInput) return

      if (e.key === '/') {
        e.preventDefault()
        setActiveStep(1)
        window.setTimeout(() => searchRef.current?.focus(), 20)
      } else if (e.key === '?') {
        e.preventDefault()
        setActiveStep(2)
        window.setTimeout(() => customQRef.current?.focus(), 20)
      } else if (e.key === 'Backspace' && activeStep === 2) {
        e.preventDefault()
        setActiveStep(1)
      } else if (e.key === ' ') {
        e.preventDefault()
        onOpenWorkspaceDirect()
      } else if (e.key === 'Enter') {
        if (tag === 'BUTTON' || tag === 'A') return
        e.preventDefault()
        if (activeStep === 1) {
          handleSelectCluster(activeCluster)
        } else {
          triggerLaunch()
        }
      } else if (e.key >= '1' && e.key <= '5') {
        const idx = Number(e.key) - 1
        if (activeStep === 1 && filteredClusters[idx]) {
          e.preventDefault()
          handleSelectCluster(filteredClusters[idx])
        } else if (activeStep === 2 && clusterQuestions[idx]) {
          e.preventDefault()
          setCustomQuestion('')
          setQuestionIdx(idx)
        }
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [
    activeCluster,
    activeStep,
    clusterQuestions,
    filteredClusters,
    handleSelectCluster,
    launching,
    onBackToOpening,
    onOpenWorkspaceDirect,
    searchQuery,
    triggerLaunch,
  ])

  const highlightSet = useMemo(
    () => new Set(activeCluster.highlightStates),
    [activeCluster],
  )

  return (
    <div
      className="siterra-setup"
      data-setup
      data-opened={launching ? '' : undefined}
    >
      {/* Right-Side Live Spatial Stage: Pre-Projected Albers Map + Bayer Sentinel + Floating Monument Card */}
      <div className="siterra-setup-spatial" aria-hidden="true">
        <svg
          className="siterra-setup-albers"
          viewBox={ALBERS_VIEWBOX}
          preserveAspectRatio="xMidYMid meet"
        >
          {US_ALBERS_STATE_PATHS.map((st) => {
            const lit = highlightSet.has(st.abbr)
            return (
              <path
                key={st.abbr}
                d={st.d}
                className={
                  lit
                    ? 'siterra-setup-state siterra-setup-state-lit'
                    : 'siterra-setup-state'
                }
              />
            )
          })}
          {HISTORICAL_TREATY_PATHS.map((tr) => (
            <path
              key={tr.id}
              d={tr.d}
              className="siterra-setup-treaty"
            />
          ))}
        </svg>
        <div className="siterra-setup-sentinel-wrap">
          <SentinelCanvas
            mode={activeSentinelMode}
            theme={theme}
            width={184}
            height={184}
          />
        </div>
      </div>

      {/* Left Atmospheric Gradient Scrim (Zero Boxes, Zero Vertical Borders) */}
      <div className="siterra-setup-atmosphere" aria-hidden="true" />

      {/* Top Bar */}
      <header className="siterra-setup-topbar">
        <button
          type="button"
          className="siterra-setup-brand"
          onClick={onBackToOpening}
          aria-label="Return to Sonderance opening"
        >
          <SonderanceMark className="siterra-opening-mark" />
          <span className="siterra-opening-wordmark">Sonderance</span>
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
          title="Toggle theme [T]"
        >
          <ThemeIcon theme={theme} />
        </button>
      </header>

      {/* Detroit-Style 3D Perspective Progressive Setup Canvas */}
      <main
        className="siterra-dbh-canvas"
        id="main-monograph-content"
        data-launching={launching ? '' : undefined}
      >
        {/* STEP 1/2 */}
        <section
          className="siterra-dbh-step-one"
          data-completed={activeStep === 2 ? '' : undefined}
          aria-label="Step 1 of 2: Select archive or empirical panel"
        >
          <div
            className="siterra-dbh-header"
            onClick={() => {
              if (activeStep === 2 && !launching) setActiveStep(1)
            }}
          >
            <div className="siterra-dbh-fraction" aria-hidden="true">
              <span className="siterra-dbh-num">1</span>
              <span className="siterra-dbh-slash">/2</span>
            </div>
            <div className="siterra-dbh-head-content">
              <h1 className="siterra-dbh-question">
                Which historical archive or empirical panel are we investigating?
              </h1>
              {activeStep === 2 && (
                <button
                  type="button"
                  className="siterra-dbh-done-btn"
                  onClick={() => setActiveStep(1)}
                >
                  <span className="siterra-dbh-done-primary">
                    {activeCluster.title}
                  </span>
                  <span className="siterra-dbh-done-meta">
                    {activeCluster.meta}
                  </span>
                  <span className="siterra-dbh-done-change">
                    <KeyChip>⌫</KeyChip>
                    <span>CHANGE</span>
                  </span>
                </button>
              )}
            </div>
          </div>

          {activeStep === 1 && (
            <div className="siterra-dbh-body">
              <form
                className="siterra-dbh-underline"
                data-active={searchQuery.trim() ? '' : undefined}
                onSubmit={(e) => {
                  e.preventDefault()
                  if (filteredClusters[0]) {
                    handleSelectCluster(filteredClusters[0])
                  }
                }}
              >
                <KeyChip tone={searchQuery.trim() ? 'blue' : 'dark'}>/</KeyChip>
                <input
                  ref={searchRef}
                  type="text"
                  value={searchQuery}
                  onChange={(e) => {
                    setSearchQuery(e.target.value)
                    setHighlightedIdx(0)
                  }}
                  placeholder="Filter by case, community, statute, or econometric method…"
                  className="siterra-dbh-input"
                  aria-label="Filter archives and panels"
                />
                {searchQuery && (
                  <button
                    type="button"
                    className="siterra-dbh-inline-clear"
                    onClick={() => setSearchQuery('')}
                  >
                    <KeyChip>ESC</KeyChip>
                    <span>CLEAR</span>
                  </button>
                )}
                <span className="siterra-dbh-trace" aria-hidden="true" />
              </form>

              <div className="siterra-dbh-facets" role="group" aria-label="Facet filters">
                {INQUIRY_FACETS.slice(0, 6).map((f) => (
                  <button
                    key={f}
                    type="button"
                    className="siterra-dbh-facet-link"
                    data-active={facetFilter === f ? '' : undefined}
                    onClick={() => setFacetFilter(f)}
                  >
                    {f}
                  </button>
                ))}
              </div>

              <ul className="siterra-dbh-list" aria-label="Archives">
                {filteredClusters.map((cl, idx) => {
                  const isFocus = highlightedIdx === idx
                  return (
                    <li
                      key={cl.id}
                      className="siterra-dbh-item"
                      style={{ '--item-idx': idx } as CSSProperties}
                    >
                      <button
                        type="button"
                        aria-current={isFocus ? 'true' : undefined}
                        data-highlighted={isFocus ? '' : undefined}
                        className="siterra-dbh-option"
                        onMouseEnter={() => {
                          setHighlightedIdx(idx)
                          setSelectedClusterId(cl.id)
                        }}
                        onFocus={() => {
                          setHighlightedIdx(idx)
                          setSelectedClusterId(cl.id)
                        }}
                        onClick={() => handleSelectCluster(cl)}
                      >
                        <span className="siterra-dbh-option-row">
                          <span className="siterra-dbh-option-label">
                            {cl.title}
                          </span>
                          <span className="siterra-dbh-option-action">
                            <KeyChip tone={isFocus ? 'blue' : 'dark'}>
                              {String(idx + 1)}
                            </KeyChip>
                            <span className="siterra-dbh-action-word">SELECT</span>
                          </span>
                        </span>
                        <span className="siterra-dbh-detail-wrap">
                          <span className="siterra-dbh-detail-inner">
                            {cl.detail}
                          </span>
                        </span>
                      </button>
                    </li>
                  )
                })}
              </ul>
            </div>
          )}
        </section>

        {/* STEP 2/2 */}
        {activeStep === 2 && (
          <section
            className="siterra-dbh-step-two"
            data-completed={launching ? '' : undefined}
            aria-label="Step 2 of 2: Select specific inquiry"
          >
            <div className="siterra-dbh-header">
              <div
                className="siterra-dbh-fraction"
                data-tone="red"
                aria-hidden="true"
              >
                <span className="siterra-dbh-num">2</span>
                <span className="siterra-dbh-slash">/2</span>
              </div>
              <div className="siterra-dbh-head-content">
                <h2 className="siterra-dbh-question">
                  Focus on a specific inquiry, or ask your own question:
                </h2>
                {launching && (
                  <p className="siterra-dbh-done-primary">{launching.question}</p>
                )}
              </div>
            </div>

            {!launching && (
              <div className="siterra-dbh-body">
                <ul className="siterra-dbh-qlist" aria-label="Curated inquiries">
                  {clusterQuestions.map((inq, idx) => {
                    const isSel =
                      customQuestion.trim() === '' && idx === questionIdx
                    return (
                      <li key={inq.id}>
                        <button
                          type="button"
                          aria-pressed={isSel}
                          data-selected={isSel ? '' : undefined}
                          className="siterra-dbh-qoption"
                          onClick={() => {
                            if (isSel) {
                              triggerLaunch(inq)
                            } else {
                              setCustomQuestion('')
                              setQuestionIdx(idx)
                            }
                          }}
                          onDoubleClick={() => triggerLaunch(inq)}
                        >
                          <span className="siterra-dbh-qtext">
                            {inq.question}
                          </span>
                          <span className="siterra-dbh-option-action">
                            <KeyChip tone={isSel ? 'blue' : 'dark'}>
                              {isSel ? '↵' : String(idx + 1)}
                            </KeyChip>
                            <span className="siterra-dbh-action-word">
                              {isSel ? 'START' : 'SELECT'}
                            </span>
                          </span>
                        </button>
                      </li>
                    )
                  })}
                </ul>

                <div
                  className="siterra-dbh-underline"
                  data-active={customQuestion.trim() ? '' : undefined}
                >
                  <KeyChip tone={customQuestion.trim() ? 'blue' : 'dark'}>
                    ?
                  </KeyChip>
                  <input
                    ref={customQRef}
                    type="text"
                    value={customQuestion}
                    onChange={(e) => setCustomQuestion(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' && customQuestion.trim()) {
                        e.preventDefault()
                        triggerLaunch(activeInquiry, customQuestion)
                      }
                    }}
                    placeholder="Or type your own archival or econometric question…"
                    className="siterra-dbh-input"
                    aria-label="Type a custom investigation question"
                  />
                  <span className="siterra-dbh-trace" aria-hidden="true" />
                </div>
              </div>
            )}
          </section>
        )}

        {/* Sweeping Green Starting Reveal */}
        {launching && (
          <div className="siterra-dbh-launch" role="status" aria-live="polite">
            <span className="siterra-dbh-launch-word">Starting</span>
            <p className="siterra-dbh-launch-status">{launching.status}</p>
          </div>
        )}
      </main>

      {/* Floating Dark Spatial Monument Tag on the Right Stage */}
      <button
        type="button"
        className="siterra-monument-card"
        data-diving={launching ? '' : undefined}
        onClick={() => {
          if (activeStep === 1) handleSelectCluster(activeCluster)
          else triggerLaunch()
        }}
      >
        <span className="siterra-monument-top">
          <span className="siterra-monument-signal">
            <span
              className="siterra-monument-dot"
              data-tone={activeStep === 2 ? 'yellow' : 'blue'}
            />
            <span className="siterra-monument-kicker">
              {activeCluster.meta}
            </span>
          </span>
          <span className="siterra-monument-action">
            <kbd className="siterra-monument-key">↵</kbd>
            <span>
              {launching ? 'STARTING' : activeStep === 1 ? 'SELECT' : 'START'}
            </span>
          </span>
        </span>
        <span className="siterra-monument-place">{activeCluster.title}</span>
        {activeStep === 2 && (
          <span className="siterra-monument-question">
            {customQuestion.trim() || activeInquiry.question}
          </span>
        )}
      </button>

      {/* Bottom-Right Bare Keycap Action Bar */}
      <div className="siterra-setup-bottombar">
        <button
          type="button"
          className="siterra-bottom-action"
          disabled={Boolean(launching)}
          onClick={() => {
            if (activeStep === 2) setActiveStep(1)
            else onBackToOpening()
          }}
        >
          <KeyChip>ESC</KeyChip>
          <span>{activeStep === 2 ? 'CHANGE ARCHIVE' : 'BACK'}</span>
        </button>
        <button
          type="button"
          className="siterra-bottom-action"
          disabled={Boolean(launching)}
          onClick={onOpenWorkspaceDirect}
        >
          <KeyChip>SPACE</KeyChip>
          <span>OPEN FULL WORKSPACE</span>
        </button>
        <button
          type="button"
          className="siterra-bottom-action"
          data-testid="setup-primary-action-btn"
          disabled={Boolean(launching)}
          onClick={() => {
            if (activeStep === 1) handleSelectCluster(activeCluster)
            else triggerLaunch()
          }}
        >
          <KeyChip tone="blue">↵</KeyChip>
          <span>
            {activeStep === 1 ? 'CHOOSE FOCUS' : 'START INVESTIGATION'}
          </span>
        </button>
      </div>
    </div>
  )
}
