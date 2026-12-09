import type { ReactNode } from 'react'
import type { R3CaseItem } from '../../api/types'
import { shortenArk } from '../../utils/formatting'

interface QuadripartiteR3FirewallCardProps {
  r3Case: R3CaseItem
  witnessArks?: string[]
  onInspectArk?: (arkId: string) => void
}

function renderBreakableToken(text: string): ReactNode {
  const tokens = text.split(/(_|=)/g)
  return tokens.map((part, i) =>
    part === '_' || part === '=' ? (
      <span key={i}>
        {part}
        <wbr />
      </span>
    ) : (
      <span key={i}>{part}</span>
    ),
  )
}

export function QuadripartiteR3FirewallCard({
  r3Case,
  witnessArks = [],
  onInspectArk,
}: QuadripartiteR3FirewallCardProps) {
  const uniqueArks = Array.from(
    new Set([
      ...(r3Case.event_ark_id ? [r3Case.event_ark_id] : []),
      ...witnessArks,
    ]),
  ).slice(0, 6)

  return (
    <section
      className="r3-firewall-card"
      data-testid="quadripartite-r3-firewall"
      aria-label={`Quadripartite R3 legal-vs-lived-harm firewall for ${r3Case.event_label}`}
    >
      <div className="folio-header-row">
        <div>
          <h3 style={{ margin: 0, fontWeight: 400 }}>{r3Case.event_label}</h3>
          <div className="chart-subtitle">
            Quadripartite R3 Legal-vs-Lived-Event Firewall separating documented harm, charging
            tracks under presumption of innocence, community context, and statutory adjudication
          </div>
        </div>

        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.35rem', alignItems: 'center' }}>
          <span
            className="epistemic-tag status-r3"
            data-testid="p06-redaction-badge"
          >
            P06 Minors &amp; Living Persons Redacted:{' '}
            {r3Case.private_living_persons_redacted ? 'True' : 'False'}
          </span>
          <span
            className={
              r3Case.bias_motive_established_in_law
                ? 'epistemic-tag status-corroborated'
                : 'epistemic-tag status-contested'
            }
          >
            Bias Motive in Law:{' '}
            {r3Case.bias_motive_established_in_law ? 'Sustained' : 'Not Established'}
          </span>
        </div>
      </div>

      <div className="r3-four-col-grid">
        {/* Column 1: Documented Event */}
        <article className="r3-column" data-testid="r3-slot-documented-event">
          <span className="r3-column-index">Slot 01</span>
          <h4 className="r3-column-title">Documented Event</h4>
          <p style={{ fontSize: '0.86rem', lineHeight: 1.56, margin: 0 }}>
            {r3Case.documented_event_summary}
          </p>
        </article>

        {/* Column 2: Jurisdictional Tracks & Charges */}
        <article className="r3-column" data-testid="r3-slot-official-charges">
          <span className="r3-column-index">Slot 02</span>
          <h4 className="r3-column-title">Jurisdictional Tracks &amp; Charges</h4>
          {r3Case.official_charges.length === 0 ? (
            <p style={{ fontSize: '0.84rem', color: 'var(--grey)', margin: 0 }}>
              No charging instruments recorded on public docket.
            </p>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.5rem' }}>
              {r3Case.official_charges.map((ch, idx) => {
                const trackLabel = String(
                  ch.docket_category ?? ch.track ?? ch.statute ?? 'Procedural Track',
                )
                const stage = ch.filing_stage ? String(ch.filing_stage) : null
                const framework = ch.statutory_framework
                  ? String(ch.statutory_framework)
                  : null
                const offenses = Array.isArray(ch.charged_offenses)
                  ? (ch.charged_offenses as string[])
                  : []
                const noteText = String(
                  ch.note ?? ch.procedural_note ?? ch.redaction_note ?? '',
                )
                return (
                  <div key={idx} className="r3-track-item">
                    <div style={{ color: 'var(--ink)', fontWeight: 500 }}>{trackLabel}</div>
                    {stage && (
                      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.25rem', marginTop: '0.25rem' }}>
                        <span
                          className="epistemic-tag status-prussian"
                          style={{ overflowWrap: 'normal', wordBreak: 'normal' }}
                        >
                          {renderBreakableToken(stage)}
                        </span>
                        {Boolean(ch.is_minor_respondent || ch.p06_minor_redacted) && (
                          <span className="epistemic-tag status-r3">
                            P06 Minor Redacted
                          </span>
                        )}
                      </div>
                    )}
                    {framework && (
                      <div
                        className="mono"
                        style={{ fontSize: '0.73rem', color: 'var(--grey)', marginTop: '0.25rem' }}
                      >
                        {framework}
                      </div>
                    )}
                    {offenses.length > 0 && (
                      <ul
                        style={{
                          margin: '0.25rem 0 0',
                          paddingLeft: '1rem',
                          fontSize: '0.79rem',
                          color: 'var(--ink)',
                        }}
                      >
                        {offenses.map((off, oIdx) => (
                          <li key={oIdx}>{off}</li>
                        ))}
                      </ul>
                    )}
                    {noteText && (
                      <div style={{ fontSize: '0.77rem', color: 'var(--grey)', marginTop: '0.25rem' }}>
                        {renderBreakableToken(noteText)}
                      </div>
                    )}
                  </div>
                )
              })}
            </div>
          )}
          <div style={{ fontSize: '0.74rem', color: 'var(--grey)', marginTop: 'auto' }}>
            Presumption of innocence applies across all pending charges and juvenile petitions.
          </div>
        </article>

        {/* Column 3: Community & Solidarity Context */}
        <article className="r3-column" data-testid="r3-slot-alleged-motives">
          <span className="r3-column-index">Slot 03</span>
          <h4 className="r3-column-title">Community &amp; Solidarity Context</h4>
          {r3Case.alleged_motives.length === 0 ? (
            <p style={{ fontSize: '0.84rem', color: 'var(--grey)', margin: 0 }}>
              No attributed motive or solidarity records filed.
            </p>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.55rem' }}>
              {r3Case.alleged_motives.map((mot, idx) => {
                const heading = String(
                  mot.alleged_bias_category ?? mot.alleged_motive ?? 'Attributed Context',
                )
                const body = String(
                  mot.summary ?? mot.description ?? mot.evidentiary_basis ?? '',
                )
                const actor = String(
                  mot.asserted_by ?? mot.source ?? mot.attributed_to ?? 'Public Record',
                )
                return (
                  <div key={idx} className="r3-track-item">
                    <div style={{ color: 'var(--ink)', fontWeight: 500 }}>{heading}</div>
                    {body && (
                      <div style={{ fontSize: '0.81rem', color: 'var(--ink)', marginTop: '0.2rem' }}>
                        {body}
                      </div>
                    )}
                    <div
                      className="mono"
                      style={{
                        fontSize: '0.72rem',
                        color: 'var(--signal-prussian)',
                        marginTop: '0.25rem',
                      }}
                    >
                      Attributed to: {actor}
                    </div>
                  </div>
                )
              })}
            </div>
          )}
        </article>

        {/* Column 4: Statutory Bias-Enhancement Status */}
        <article className="r3-column" data-testid="r3-slot-adjudicated-findings">
          <span className="r3-column-index">Slot 04</span>
          <h4 className="r3-column-title">Statutory Bias-Enhancement Status</h4>
          <div style={{ display: 'flex', flexDirection: 'column', gap: '0.5rem' }}>
            {r3Case.adjudicated_findings.map((fnd, idx) => (
              <div key={idx} className="r3-track-item">
                <div
                  className="mono"
                  style={{
                    fontSize: '0.74rem',
                    lineHeight: 1.4,
                    color: 'var(--ink)',
                    overflowWrap: 'normal',
                    wordBreak: 'normal',
                  }}
                >
                  {renderBreakableToken(String(fnd.outcome ?? fnd.disposition ?? 'PENDING'))}
                </div>
                {Boolean(fnd.forum ?? fnd.proceeding) && (
                  <div style={{ fontSize: '0.78rem', color: 'var(--grey)', marginTop: '0.15rem' }}>
                    {String(fnd.forum ?? fnd.proceeding)}
                  </div>
                )}
                {Boolean(fnd.divergence_note ?? fnd.procedural_note) && (
                  <div
                    className="legal-divergence-callout"
                    style={{
                      marginTop: '0.4rem',
                      overflowWrap: 'normal',
                      wordBreak: 'normal',
                    }}
                  >
                    {renderBreakableToken(
                      String(fnd.divergence_note ?? fnd.procedural_note),
                    )}
                  </div>
                )}
              </div>
            ))}
          </div>
          {!r3Case.bias_motive_established_in_law && (
            <div style={{ fontSize: '0.76rem', color: 'var(--grey)', marginTop: 'auto' }}>
              Epistemic separation rule: absence of a statutory hate-crime enhancement does not
              negate lived community harm or documented institutional language-access barriers.
            </div>
          )}
        </article>
      </div>

      {/* Clickable ARK witness strip */}
      <div className="chart-controls-bar">
        <span className="mono" style={{ fontSize: '0.74rem', color: 'var(--grey)' }}>
          Disposition verified: {r3Case.disposition_last_verified_at}
        </span>
        {uniqueArks.length > 0 && onInspectArk && (
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.35rem', alignItems: 'center' }}>
            <span style={{ fontSize: '0.76rem', color: 'var(--grey)' }}>Witness Folios:</span>
            {uniqueArks.map((ark) => (
              <button
                key={ark}
                type="button"
                className="citation-badge witness-span"
                data-testid="citation-badge"
                onClick={() => onInspectArk(ark)}
              >
                {shortenArk(ark)}
              </button>
            ))}
          </div>
        )}
      </div>
    </section>
  )
}
