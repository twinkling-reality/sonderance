import { useEffect, useState } from 'react'
import type {
  EditionSummaryResponse,
  HealthResponse,
  StewardshipHeaders,
} from '../../api/types'

export type CustodyLimitsTab = 'sources' | 'limits'

interface CustodyLimitsOverlayProps {
  openTab: CustodyLimitsTab | null
  stewardship: StewardshipHeaders
  health: HealthResponse | null
  editionSummary: EditionSummaryResponse | null
  onSwitchTab: (tab: CustodyLimitsTab) => void
  onClose: () => void
  onToggleTraumaGate: () => void
  onApplyCredentials: (communities: string[], roles: string[]) => void
  onInspectArk: (arkId: string) => void
}

export function CustodyLimitsOverlay({
  openTab,
  stewardship,
  health,
  editionSummary,
  onSwitchTab,
  onClose,
  onToggleTraumaGate,
  onApplyCredentials,
  onInspectArk,
}: CustodyLimitsOverlayProps) {
  const [communitiesInput, setCommunitiesInput] = useState(
    stewardship.communities.join(', '),
  )
  const [rolesInput, setRolesInput] = useState(stewardship.roles.join(', '))
  const [arkInput, setArkInput] = useState('')

  useEffect(() => {
    if (!openTab) return
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault()
        onClose()
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [openTab, onClose])

  if (!openTab) return null

  return (
    <div
      className="frosted-sheet-backdrop"
      role="dialog"
      aria-modal="true"
      aria-label="Sonderance Sources, Custody and Epistemic Limits"
      data-testid="custody-limits-overlay"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose()
      }}
    >
      <div className="frosted-sheet-panel custody-overlay-panel">
        <div className="frosted-sheet-head">
          <div className="custody-tab-group" role="tablist">
            <button
              type="button"
              role="tab"
              aria-selected={openTab === 'sources'}
              className={`custody-tab-btn ${openTab === 'sources' ? 'is-active' : ''}`}
              onClick={() => onSwitchTab('sources')}
            >
              <kbd className="keycap keycap-sm">S</kbd>
              <span>Sources, Custody &amp; ARK</span>
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={openTab === 'limits'}
              className={`custody-tab-btn ${openTab === 'limits' ? 'is-active' : ''}`}
              onClick={() => onSwitchTab('limits')}
            >
              <kbd className="keycap keycap-sm">W</kbd>
              <span>Epistemic Limits &amp; R2/R3 Gate</span>
            </button>
          </div>

          <button
            type="button"
            className="chrome-key-btn"
            onClick={onClose}
          >
            <kbd className="keycap">Esc</kbd>
            <span>Close</span>
          </button>
        </div>

        {openTab === 'sources' ? (
          <div className="custody-tab-body">
            <p className="speaking-voice frosted-sheet-lead">
              <span className="tone-ink">
                Every record resolves cryptographically to a persistent ARK and
                SHA-256 content digest.
              </span>{' '}
              <span className="tone-grey">
                Zero-LLM read path ({health?.llm_provider ?? editionSummary?.llm_provider ?? 'none'})
                backed by immutable SQLite and Zstd Parquet slices.
              </span>
            </p>

            {/* Direct ARK Provenance Lookup */}
            <form
              className="custody-form-row"
              onSubmit={(e) => {
                e.preventDefault()
                if (arkInput.trim()) {
                  onInspectArk(arkInput.trim())
                  onClose()
                }
              }}
            >
              <label className="field-label" htmlFor="overlay-ark-lookup-input">
                <span>Direct ARK provenance lookup</span>
                <input
                  id="overlay-ark-lookup-input"
                  type="text"
                  value={arkInput}
                  onChange={(e) => setArkInput(e.target.value)}
                  placeholder="ark:/99999/s4..."
                />
              </label>
              <button
                type="submit"
                className="btn btn-oxblood btn-compact"
              >
                Open Evidence Folio
              </button>
            </form>

            {/* Stewardship Context Headers */}
            <form
              className="custody-form-grid"
              onSubmit={(e) => {
                e.preventDefault()
                onApplyCredentials(
                  communitiesInput
                    .split(',')
                    .map((s) => s.trim())
                    .filter(Boolean),
                  rolesInput
                    .split(',')
                    .map((s) => s.trim().toUpperCase())
                    .filter(Boolean),
                )
              }}
            >
              <label className="field-label" htmlFor="overlay-communities-input">
                <span>
                  Stewardship Communities (<code>X-Steward-Communities</code>)
                </span>
                <input
                  id="overlay-communities-input"
                  type="text"
                  value={communitiesInput}
                  onChange={(e) => setCommunitiesInput(e.target.value)}
                  placeholder="e.g. chinese-american-delta-history"
                />
              </label>
              <label className="field-label" htmlFor="overlay-roles-input">
                <span>
                  Caller Roles (<code>X-Steward-Roles</code>)
                </span>
                <input
                  id="overlay-roles-input"
                  type="text"
                  value={rolesInput}
                  onChange={(e) => setRolesInput(e.target.value)}
                  placeholder="e.g. SCHOLAR_REVIEWER"
                />
              </label>
              <div>
                <button type="submit" className="btn btn-primary btn-compact">
                  Apply Context Headers
                </button>
              </div>
            </form>

            {editionSummary && (
              <div className="frosted-spec-strip">
                <div className="frosted-spec-cell">
                  <span className="frosted-spec-label">Edition</span>
                  <span className="frosted-spec-val">{editionSummary.edition_tag}</span>
                  <span className="frosted-spec-detail">Active archival release</span>
                </div>
                <div className="frosted-spec-cell">
                  <span className="frosted-spec-label">Sources</span>
                  <span className="frosted-spec-val">{editionSummary.counts.sources}</span>
                  <span className="frosted-spec-detail">CAS SHA-256 artifacts</span>
                </div>
                <div className="frosted-spec-cell">
                  <span className="frosted-spec-label">Entities</span>
                  <span className="frosted-spec-val">{editionSummary.counts.entities}</span>
                  <span className="frosted-spec-detail">Multi-community graph</span>
                </div>
                <div className="frosted-spec-cell">
                  <span className="frosted-spec-label">Parquet Panels</span>
                  <span className="frosted-spec-val">
                    {editionSummary.counts.statistical_datasets}
                  </span>
                  <span className="frosted-spec-detail">Immutable statistical frames</span>
                </div>
              </div>
            )}
          </div>
        ) : (
          <div className="custody-tab-body">
            <p className="speaking-voice frosted-sheet-lead">
              <span className="tone-ink">
                Ring-0 guardrails prevent false certainty, ecological fallacies,
                and unconsented exposure to distressing witness material.
              </span>{' '}
              <span className="tone-grey">
                These protections are enforced across both live API compilation
                and 30-year offline Pet-Rock archives.
              </span>
            </p>

            {/* Rolling-Agency R2/R3 Trauma Gate Control */}
            <div className="custody-gate-box">
              <div>
                <h3 style={{ margin: '0 0 0.25rem' }}>
                  R2/R3 Archival Trauma Content Gate
                </h3>
                <p style={{ margin: 0, fontSize: '0.86rem', color: 'var(--grey)' }}>
                  Defaults to <strong>Protected</strong>. Verbatim distressing
                  witness testimony in R2 historical massacres and R3
                  contemporary legal dossiers remains sealed until you opt in.
                </p>
              </div>
              <button
                type="button"
                className="trauma-toggle-btn"
                aria-pressed={stewardship.acknowledgeTraumaGate}
                onClick={onToggleTraumaGate}
              >
                R2/R3 Gate:{' '}
                {stewardship.acknowledgeTraumaGate ? 'Opted In' : 'Protected'}
              </button>
            </div>

            <div className="frosted-notes-list">
              <div className="frosted-note-row">
                <span className="mono frosted-note-num">01</span>
                <div>
                  <div className="frosted-note-title">
                    No central point line in partial identification
                  </div>
                  <p className="frosted-note-body">
                    Both Manski reporting-sensitivity brackets and
                    Rambachan–Roth HonestDiD breakdown fans prohibit central
                    midpoint lines because every value inside an identification
                    set is observationally equivalent.
                  </p>
                </div>
              </div>
              <div className="frosted-note-row">
                <span className="mono frosted-note-num">02</span>
                <div>
                  <div className="frosted-note-title">
                    P06 minor &amp; living-person redaction + presumption of innocence
                  </div>
                  <p className="frosted-note-body">
                    All 17 R3 dossiers strictly separate documented harm,
                    pending charges, community context, and adjudicated legal
                    findings while redacting juvenile and private living
                    identities.
                  </p>
                </div>
              </div>
              <div className="frosted-note-row">
                <span className="mono frosted-note-num">03</span>
                <div>
                  <div className="frosted-note-title">
                    Ecological anti-stigma &amp; prohibited estimands
                  </div>
                  <p className="frosted-note-body">
                    Predictive policing, individual risk scoring, and
                    sub-municipal LISA neighborhood targeting are blocked at
                    compile time.
                  </p>
                </div>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
