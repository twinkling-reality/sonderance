import { useEffect, useState } from 'react'
import type {
  EditionSummaryResponse,
  HealthResponse,
  StewardshipHeaders,
} from '../../api/types'
import { KeyChip } from './SiterraChrome'
import './SourcesLimitsOverlay.css'

export type SourcesOverlayTab = 'sources' | 'limits'

export interface SourcesLimitsOverlayProps {
  tab: SourcesOverlayTab | null
  onTab: (tab: SourcesOverlayTab) => void
  onClose: () => void
  health: HealthResponse | null
  editionSummary: EditionSummaryResponse | null
  stewardship: StewardshipHeaders
  onToggleTraumaGate: () => void
  onUpdateStewardship: (next: StewardshipHeaders) => void
  onOpenArk: (arkId: string) => void
}

export function SourcesLimitsOverlay({
  tab,
  onTab,
  onClose,
  health,
  editionSummary,
  stewardship,
  onToggleTraumaGate,
  onUpdateStewardship,
  onOpenArk,
}: SourcesLimitsOverlayProps) {
  const [arkInput, setArkInput] = useState('')
  const [communities, setCommunities] = useState(
    stewardship.communities.join(', '),
  )
  const [roles, setRoles] = useState(stewardship.roles.join(', '))

  useEffect(() => {
    if (!tab) return
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement | null)?.tagName ?? ''
      if (tag === 'INPUT' || tag === 'TEXTAREA') {
        if (e.key === 'Escape') {
          e.preventDefault()
          onClose()
        }
        return
      }
      if (e.altKey || e.ctrlKey || e.metaKey) return
      const low = e.key.toLowerCase()
      if (e.key === 'Escape') {
        e.preventDefault()
        onClose()
      } else if (low === 's') {
        e.preventDefault()
        if (tab === 'sources') onClose()
        else onTab('sources')
      } else if (low === 'w') {
        e.preventDefault()
        if (tab === 'limits') onClose()
        else onTab('limits')
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [tab, onTab, onClose])

  if (!tab) return null

  const counts = editionSummary?.counts

  return (
    <div
      className="siterra-sources-veil"
      role="dialog"
      aria-modal="true"
      aria-label="Sources, Custody & Ring-0 Limits"
      data-testid="sources-limits-overlay"
      onClick={onClose}
    >
      <div
        className="siterra-sources-sheet"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="siterra-sources-top">
          <div className="siterra-sources-tabs" role="tablist">
            <button
              type="button"
              role="tab"
              aria-selected={tab === 'sources'}
              className="siterra-lens-link"
              data-tone="green"
              data-active={tab === 'sources' ? '' : undefined}
              onClick={() => onTab('sources')}
            >
              <span className="siterra-lens-dot" aria-hidden="true" />
              <span>Sources &amp; Custody</span>
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={tab === 'limits'}
              className="siterra-lens-link"
              data-tone="red"
              data-active={tab === 'limits' ? '' : undefined}
              onClick={() => onTab('limits')}
            >
              <span className="siterra-lens-dot" aria-hidden="true" />
              <span>Limits, R3 &amp; Trauma Gate</span>
            </button>
          </div>
          <button
            type="button"
            className="siterra-key-entry"
            onClick={onClose}
          >
            <KeyChip>Esc</KeyChip>
            <span>Close</span>
          </button>
        </div>

        <div className="siterra-sources-body">
          {tab === 'sources' ? (
            <>
              <aside className="siterra-sources-spec">
                <div className="siterra-doc-kicker">Edition &amp; Custody</div>
                <dl className="siterra-doc-spec-list">
                  <div className="siterra-doc-spec-row">
                    <dt className="siterra-doc-spec-label">Edition</dt>
                    <dd className="siterra-doc-spec-val">
                      <span className="siterra-doc-spec-primary">
                        {editionSummary?.edition_tag ?? '2026.12'}
                      </span>
                      <span className="siterra-doc-spec-sub">
                        {health ? `API v${health.version}` : 'Offline Snapshot'}
                      </span>
                    </dd>
                  </div>
                  <div className="siterra-doc-spec-row">
                    <dt className="siterra-doc-spec-label">Primary Sources</dt>
                    <dd className="siterra-doc-spec-val">
                      <span className="siterra-doc-spec-primary">
                        {counts?.sources ?? 137} archived
                      </span>
                      <span className="siterra-doc-spec-sub">
                        CAS SHA-256 verified
                      </span>
                    </dd>
                  </div>
                  <div className="siterra-doc-spec-row">
                    <dt className="siterra-doc-spec-label">Knowledge Graph</dt>
                    <dd className="siterra-doc-spec-val">
                      <span className="siterra-doc-spec-primary">
                        {counts?.entities ?? 122} entities ·{' '}
                        {counts?.published_assertions ?? 129} assertions
                      </span>
                      <span className="siterra-doc-spec-sub">
                        Append-only versioned
                      </span>
                    </dd>
                  </div>
                  <div className="siterra-doc-spec-row">
                    <dt className="siterra-doc-spec-label">Parquet Panels</dt>
                    <dd className="siterra-doc-spec-val">
                      <span className="siterra-doc-spec-primary">
                        {counts?.statistical_datasets ?? 11} datasets ·{' '}
                        {counts?.analytical_runs ?? 11} runs
                      </span>
                      <span className="siterra-doc-spec-sub">
                        Zero-exec() deterministic AST
                      </span>
                    </dd>
                  </div>
                  <div className="siterra-doc-spec-row">
                    <dt className="siterra-doc-spec-label">Witness Spans</dt>
                    <dd className="siterra-doc-spec-val">
                      <span className="siterra-doc-spec-primary">
                        {counts?.evidence_spans ?? 137} verbatim quotes
                      </span>
                      <span className="siterra-doc-spec-sub">
                        Salted RFC 6962 Merkle proofs
                      </span>
                    </dd>
                  </div>
                </dl>
              </aside>

              <section className="siterra-sources-narrative">
                <p className="siterra-doc-lead">
                  <span className="siterra-beat-ink">
                    Direct ARK provenance lookup.
                  </span>{' '}
                  <span className="siterra-beat-grey">
                    Every assertion, witness span, dataset frame, and analytical
                    run carries a persistent ARK resolvable into a verbatim
                    primary-source custody folio.
                  </span>
                </p>

                <form
                  className="siterra-sources-ark-form"
                  onSubmit={(e) => {
                    e.preventDefault()
                    if (arkInput.trim()) {
                      onOpenArk(arkInput.trim())
                      onClose()
                    }
                  }}
                >
                  <label htmlFor="siterra-ark-lookup" className="sr-only">
                    Resolve persistent ARK identifier
                  </label>
                  <input
                    id="siterra-ark-lookup"
                    type="text"
                    className="siterra-dbh-input"
                    value={arkInput}
                    onChange={(e) => setArkInput(e.target.value)}
                    placeholder="Paste ark:/99999/sond/... and press Enter"
                  />
                  <button type="submit" className="siterra-key-entry">
                    <KeyChip tone="blue">↵</KeyChip>
                    <span>Resolve ARK</span>
                  </button>
                </form>

                <div className="siterra-doc-points">
                  <div className="siterra-doc-point-row">
                    <span className="siterra-doc-point-num" data-tone="blue">
                      01
                    </span>
                    <div className="siterra-doc-point-content">
                      <h3 className="siterra-doc-point-title">
                        Bureau of Justice Statistics (NCVS) &amp; FBI CDE
                      </h3>
                      <p className="siterra-doc-point-body">
                        Dual-modality household vs. police reporting panels
                        (2017–2024), 50-state NIBRS agency participation, and
                        1870–2022 U.S. Census racial-taxonomy discontinuities.
                      </p>
                    </div>
                  </div>
                  <div className="siterra-doc-point-row">
                    <span className="siterra-doc-point-num" data-tone="yellow">
                      02
                    </span>
                    <div className="siterra-doc-point-content">
                      <h3 className="siterra-doc-point-title">
                        Public-Domain Congressional, Treaty &amp; Court Archives
                      </h3>
                      <p className="siterra-doc-point-body">
                        49th Congress Exec. Doc. No. 102 (Rock Springs 1885),
                        1868 Fort Bridger Treaty (15 Stat. 673), 1866
                        Reconstruction Treaties (14 Stat. 785/799), Gong Lum v.
                        Rice (275 U.S. 78), and EO 9066 / Civil Liberties Act.
                      </p>
                    </div>
                  </div>
                  <div className="siterra-doc-point-row">
                    <span className="siterra-doc-point-num" data-tone="green">
                      03
                    </span>
                    <div className="siterra-doc-point-content">
                      <h3 className="siterra-doc-point-title">
                        HRDAG Capture-Recapture &amp; Contemporary R3 Dockets
                      </h3>
                      <p className="siterra-doc-point-body">
                        Multi-list historical casualty registers (Tulsa 1921,
                        Elaine 1919, Rock Springs 1885) and contemporary
                        quadripartite legal dockets (incl. Jacky Liang 2026).
                      </p>
                    </div>
                  </div>
                </div>
              </section>
            </>
          ) : (
            <>
              <aside className="siterra-sources-spec">
                <div className="siterra-doc-kicker">Ring-0 Epistemic Guards</div>
                <dl className="siterra-doc-spec-list">
                  <div className="siterra-doc-spec-row">
                    <dt className="siterra-doc-spec-label">Partial-ID Rule</dt>
                    <dd className="siterra-doc-spec-val">
                      <span className="siterra-doc-spec-primary">
                        0 Central Lines
                      </span>
                      <span className="siterra-doc-spec-sub">
                        forbid_central_point_line: true
                      </span>
                    </dd>
                  </div>
                  <div className="siterra-doc-spec-row">
                    <dt className="siterra-doc-spec-label">R2/R3 Trauma Gate</dt>
                    <dd className="siterra-doc-spec-val">
                      <span className="siterra-doc-spec-primary">
                        {stewardship.acknowledgeTraumaGate
                          ? 'Opted In'
                          : 'Protected (Default)'}
                      </span>
                      <span className="siterra-doc-spec-sub">
                        Explicit opt-in required
                      </span>
                    </dd>
                  </div>
                  <div className="siterra-doc-spec-row">
                    <dt className="siterra-doc-spec-label">P06 Redaction</dt>
                    <dd className="siterra-doc-spec-val">
                      <span className="siterra-doc-spec-primary">
                        Enforced
                      </span>
                      <span className="siterra-doc-spec-sub">
                        Zero minor names · Presumption of innocence
                      </span>
                    </dd>
                  </div>
                  <div className="siterra-doc-spec-row">
                    <dt className="siterra-doc-spec-label">Prohibited Estimands</dt>
                    <dd className="siterra-doc-spec-val">
                      <span className="siterra-doc-spec-primary">
                        Compile-Time Block
                      </span>
                      <span className="siterra-doc-spec-sub">
                        No predictive policing or ecological fallacy
                      </span>
                    </dd>
                </div>
                </dl>
              </aside>

              <section className="siterra-sources-narrative">
                <p className="siterra-doc-lead">
                  <span className="siterra-beat-ink">
                    What this record does not claim—and who controls sensitive
                    witnesses.
                  </span>{' '}
                  <span className="siterra-beat-grey">
                    Verbatim depictions of racial violence and contemporary R3
                    homicide records remain shielded until you opt in.
                  </span>
                </p>

                <div className="siterra-limits-controls">
                  <div className="siterra-limits-row">
                    <div>
                      <div className="siterra-doc-point-title">
                        R2/R3 Archival Trauma Content Gate
                      </div>
                      <p className="siterra-doc-point-body">
                        Default is Protected. Opting in reveals verbatim witness
                        excerpts and IIIF scan crops inside the Evidence Folio.
                      </p>
                    </div>
                    <button
                      type="button"
                      className="siterra-key-entry"
                      aria-pressed={stewardship.acknowledgeTraumaGate}
                      onClick={onToggleTraumaGate}
                    >
                      <KeyChip
                        tone={stewardship.acknowledgeTraumaGate ? 'red' : 'dark'}
                      >
                        R2
                      </KeyChip>
                      <span>
                        {stewardship.acknowledgeTraumaGate
                          ? 'Opted In (Click to Protect)'
                          : 'Protected (Click to Opt In)'}
                      </span>
                    </button>
                  </div>

                  <form
                    className="siterra-steward-form"
                    onSubmit={(e) => {
                      e.preventDefault()
                      onUpdateStewardship({
                        ...stewardship,
                        communities: communities
                          .split(',')
                          .map((s) => s.trim())
                          .filter(Boolean),
                        roles: roles
                          .split(',')
                          .map((s) => s.trim())
                          .filter(Boolean),
                      })
                    }}
                  >
                    <div className="siterra-doc-kicker">
                      CARE / TK-Label Community Context (Optional)
                    </div>
                    <div className="siterra-steward-grid">
                      <label className="siterra-steward-field">
                        <span>Communities (comma-separated)</span>
                        <input
                          type="text"
                          value={communities}
                          onChange={(e) => setCommunities(e.target.value)}
                          placeholder="e.g. descendants_wyoming"
                        />
                      </label>
                      <label className="siterra-steward-field">
                        <span>Steward Roles</span>
                        <input
                          type="text"
                          value={roles}
                          onChange={(e) => setRoles(e.target.value)}
                          placeholder="e.g. archival_steward"
                        />
                      </label>
                    </div>
                    <button type="submit" className="siterra-key-entry">
                      <KeyChip tone="blue">↵</KeyChip>
                      <span>Apply Stewardship Context</span>
                    </button>
                  </form>
                </div>
              </section>
            </>
          )}
        </div>
      </div>
    </div>
  )
}
