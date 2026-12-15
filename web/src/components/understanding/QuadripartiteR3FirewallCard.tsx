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

/**
 * Magazine-grade 4-lane hairline legal ledger — zero nested card boxes, zero
 * colored vertical left bars, full Ring-0 quadripartite separation & P06 redaction.
 */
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
      className="r3-editorial-ledger"
      data-testid="quadripartite-r3-firewall"
      aria-label={`Legal-vs-lived-harm separation for ${r3Case.event_label}`}
    >
      <div className="r3-ledger-head">
        <div>
          <h3 className="r3-ledger-title">{r3Case.event_label}</h3>
          <p className="r3-ledger-sub">
            Four-lane legal separation keeping documented harm, active court charges,
            community statements, and statutory bias findings strictly distinct.
          </p>
        </div>

        <div className="r3-ledger-safeguards">
          <span className="r3-safeguard-item is-protected" data-testid="p06-redaction-badge">
            P06 Minors &amp; Living Persons Redacted:{' '}
            <strong>{r3Case.private_living_persons_redacted ? 'True' : 'False'}</strong>
          </span>
          <span className="r3-safeguard-item">
            Bias Motive in Law:{' '}
            <strong>
              {r3Case.bias_motive_established_in_law ? 'Sustained' : 'Not Established'}
            </strong>
          </span>
        </div>
      </div>

      <div className="r3-four-lane-grid">
        {/* Lane 1: Documented Event */}
        <article className="r3-lane" data-testid="r3-slot-documented-event">
          <h4 className="r3-lane-title">1. Documented Event</h4>
          <p className="r3-lane-body">{r3Case.documented_event_summary}</p>
        </article>

        {/* Lane 2: Jurisdictional Tracks & Charges */}
        <article className="r3-lane" data-testid="r3-slot-official-charges">
          <h4 className="r3-lane-title">2. Jurisdictional Tracks &amp; Charges</h4>
          {r3Case.official_charges.length === 0 ? (
            <p className="r3-lane-muted">
              No charging instruments recorded on public docket.
            </p>
          ) : (
            <div className="r3-lane-stack">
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
                  <div key={idx} className="r3-entry">
                    <div className="r3-entry-heading">{trackLabel}</div>
                    {stage && (
                      <div className="r3-entry-meta mono">
                        {renderBreakableToken(stage)}
                        {Boolean(ch.is_minor_respondent || ch.p06_minor_redacted) &&
                          ' · P06 Minor Redacted'}
                      </div>
                    )}
                    {framework && (
                      <div className="r3-entry-meta mono">{framework}</div>
                    )}
                    {offenses.length > 0 && (
                      <ul className="r3-offense-list">
                        {offenses.map((off, oIdx) => (
                          <li key={oIdx}>{off}</li>
                        ))}
                      </ul>
                    )}
                    {noteText && (
                      <p className="r3-entry-note">
                        {renderBreakableToken(noteText)}
                      </p>
                    )}
                  </div>
                )
              })}
            </div>
          )}
          <p className="r3-lane-footnote">
            Presumption of innocence applies across all pending charges and juvenile petitions.
          </p>
        </article>

        {/* Lane 3: Community & Solidarity Context */}
        <article className="r3-lane" data-testid="r3-slot-alleged-motives">
          <h4 className="r3-lane-title">3. Community &amp; Solidarity Context</h4>
          {r3Case.alleged_motives.length === 0 ? (
            <p className="r3-lane-muted">
              No attributed motive or solidarity records filed.
            </p>
          ) : (
            <div className="r3-lane-stack">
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
                  <div key={idx} className="r3-entry">
                    <div className="r3-entry-heading">{heading}</div>
                    {body && <p className="r3-entry-body">{body}</p>}
                    <div className="r3-entry-source">Attributed to: {actor}</div>
                  </div>
                )
              })}
            </div>
          )}
        </article>

        {/* Lane 4: Statutory Bias-Enhancement Status */}
        <article className="r3-lane" data-testid="r3-slot-adjudicated-findings">
          <h4 className="r3-lane-title">4. Statutory Bias-Enhancement Status</h4>
          <div className="r3-lane-stack">
            {r3Case.adjudicated_findings.map((fnd, idx) => (
              <div key={idx} className="r3-entry">
                <div className="r3-entry-heading mono">
                  {renderBreakableToken(String(fnd.outcome ?? fnd.disposition ?? 'PENDING'))}
                </div>
                {Boolean(fnd.forum ?? fnd.proceeding) && (
                  <div className="r3-entry-meta">
                    {String(fnd.forum ?? fnd.proceeding)}
                  </div>
                )}
                {Boolean(fnd.divergence_note ?? fnd.procedural_note) && (
                  <p className="r3-entry-note">
                    {renderBreakableToken(
                      String(fnd.divergence_note ?? fnd.procedural_note),
                    )}
                  </p>
                )}
              </div>
            ))}
          </div>
          {!r3Case.bias_motive_established_in_law && (
            <p className="r3-lane-footnote">
              Absence of a statutory hate-crime enhancement does not negate lived
              community harm or documented language-access barriers.
            </p>
          )}
        </article>
      </div>

      <div className="r3-ledger-footer">
        <span className="mono r3-verified-date">
          Verified {r3Case.disposition_last_verified_at}
        </span>
        {uniqueArks.length > 0 && onInspectArk && (
          <div className="r3-folio-links">
            <span className="r3-folio-label">Primary folios:</span>
            {uniqueArks.map((ark, i) => (
              <button
                key={ark}
                type="button"
                className="source-ref-link witness-span"
                data-testid="citation-badge"
                onClick={() => onInspectArk(ark)}
                title={`Inspect witness folio ${ark}`}
              >
                Witness {i + 1} ({shortenArk(ark)})
              </button>
            ))}
          </div>
        )}
      </div>
    </section>
  )
}
