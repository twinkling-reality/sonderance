import type { LegalDetermination } from '../../generated/contracts'
import type { R3CaseItem } from '../../api/types'
import { riskTierClass, shortenArk } from '../../utils/formatting'

const DIVERGENT_LEGAL_OUTCOMES = new Set([
  'NO_BILL_RETURNED',
  'ACQUITTED',
  'NOT_STATUTORILY_AVAILABLE',
  'NOT_INVESTIGATED',
  'ENHANCEMENT_NOT_CHARGED_DISCRETION',
  'ENHANCEMENT_DROPPED_IN_PLEA',
  'DISMISSED_PROCEDURAL',
  'MISTRIAL_HUNG_JURY',
  'SETTLED_WITHOUT_ADMISSION',
  'CONVICTION_VACATED_OR_PARDONED',
])

interface LegalScopeBannerProps {
  legalDetermination?: LegalDetermination | null
  r3Case?: R3CaseItem | null
  onInspectArk?: (arkId: string) => void
}

export function LegalScopeBanner({
  legalDetermination,
  r3Case,
  onInspectArk,
}: LegalScopeBannerProps) {
  if (r3Case) {
    return (
      <section
        className="legal-scope-banner"
        data-testid="legal-scope-banner"
        aria-label={`Quadripartite legal scope dossier for ${r3Case.event_label}`}
      >
        <div className="folio-header-row" style={{ marginBottom: '0.6rem' }}>
          <div>
            <span className="section-kicker" style={{ marginBottom: '0.15rem' }}>
              Quadripartite Contemporary Case Firewall (R3 Epistemic Separation)
            </span>
            <h3 style={{ margin: 0 }}>{r3Case.event_label}</h3>
          </div>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.4rem', alignItems: 'center' }}>
            <span className={riskTierClass('R3_LIVING_PERSON_OR_ACTIVE_LEGAL')}>
              R3 · Contemporary Legal Firewall
            </span>
            <span
              className={
                r3Case.private_living_persons_redacted
                  ? 'epistemic-tag status-corroborated'
                  : 'epistemic-tag status-abstention'
              }
            >
              Living Private Persons Redacted:{' '}
              {r3Case.private_living_persons_redacted ? 'true' : 'false'}
            </span>
            {r3Case.event_ark_id && onInspectArk && (
              <button
                type="button"
                className="citation-badge"
                data-testid="citation-badge"
                onClick={() => onInspectArk(r3Case.event_ark_id!)}
              >
                {shortenArk(r3Case.event_ark_id)}
              </button>
            )}
          </div>
        </div>

        <div className="quadripartite-grid">
          <div className="quad-register">
            <h4>1. Documented Event Summary</h4>
            <p style={{ fontSize: '0.88rem', margin: 0 }}>
              {r3Case.documented_event_summary}
            </p>
          </div>

          <div className="quad-register">
            <h4>2. Official Charging Instruments</h4>
            {r3Case.official_charges.length === 0 ? (
              <p style={{ fontSize: '0.84rem', color: 'var(--ink-muted)', margin: 0 }}>
                No charging instruments filed on public docket.
              </p>
            ) : (
              <ul style={{ margin: 0, paddingLeft: '1.1rem', fontSize: '0.84rem' }}>
                {r3Case.official_charges.map((ch, idx) => (
                  <li key={idx} style={{ marginBottom: '0.3rem' }}>
                    <strong>
                      {String(
                        ch.docket_category ?? ch.charge ?? ch.statute ?? 'Procedural Charge',
                      )}
                    </strong>
                    {ch.filing_stage ? ` (${String(ch.filing_stage)})` : ''}
                    {ch.note ? ` — ${String(ch.note)}` : ''}
                  </li>
                ))}
              </ul>
            )}
            <div
              style={{
                marginTop: '0.45rem',
                fontSize: '0.74rem',
                color: 'var(--ink-muted)',
                fontFamily: 'var(--font-sans)',
              }}
            >
              Scope rule: Procedural filings only (presumption of innocence preserved).
            </div>
          </div>

          <div className="quad-register">
            <h4>3. Attributed Alleged Motives</h4>
            {r3Case.alleged_motives.length === 0 ? (
              <p style={{ fontSize: '0.84rem', color: 'var(--ink-muted)', margin: 0 }}>
                No attributed motive allegations recorded.
              </p>
            ) : (
              <ul style={{ margin: 0, paddingLeft: '1.1rem', fontSize: '0.84rem' }}>
                {r3Case.alleged_motives.map((mot, idx) => {
                  const motiveText = String(
                    mot.alleged_motive ??
                      mot.motive_description ??
                      mot.description ??
                      mot.claim ??
                      mot.summary ??
                      'Documented motive allegation',
                  )
                  const basisText = mot.evidentiary_basis
                    ? ` (${String(mot.evidentiary_basis)})`
                    : ''
                  return (
                    <li key={idx} style={{ marginBottom: '0.3rem' }}>
                      {motiveText}
                      {basisText}{' '}
                      <span className="mono" style={{ fontSize: '0.75rem', color: 'var(--accent-prussian)' }}>
                        [Attributed to:{' '}
                        {String(
                          mot.asserted_by ??
                            mot.source ??
                            mot.asserting_actor ??
                            mot.attributed_to ??
                            'Named Docket Filing',
                        )}
                        ]
                      </span>
                    </li>
                  )
                })}
              </ul>
            )}
          </div>

          <div className="quad-register">
            <h4>4. Adjudicated Legal Findings</h4>
            <div style={{ marginBottom: '0.45rem' }}>
              <span
                className={
                  r3Case.bias_motive_established_in_law
                    ? 'epistemic-tag status-corroborated'
                    : 'epistemic-tag status-contested'
                }
              >
                Bias Motive Established in Law:{' '}
                {r3Case.bias_motive_established_in_law ? 'Yes (Sustained)' : 'No (Unadjudicated / Base Plea)'}
              </span>
            </div>
            {r3Case.adjudicated_findings.length === 0 ? (
              <p style={{ fontSize: '0.84rem', color: 'var(--ink-muted)', margin: 0 }}>
                Pending final judicial disposition.
              </p>
            ) : (
              <ul style={{ margin: 0, paddingLeft: '1.1rem', fontSize: '0.84rem' }}>
                {r3Case.adjudicated_findings.map((fnd, idx) => (
                  <li key={idx} style={{ marginBottom: '0.3rem' }}>
                    <strong className="mono">
                      {String(fnd.outcome ?? fnd.disposition ?? 'RECORDED')}
                    </strong>
                    {fnd.proceeding ? ` · ${String(fnd.proceeding)}` : ''}
                    {fnd.divergence_note ? (
                      <div className="legal-divergence-callout" style={{ marginTop: '0.35rem' }}>
                        <strong>Legal vs. Historical Scope Divergence:</strong>{' '}
                        {String(fnd.divergence_note)}
                      </div>
                    ) : null}
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>

        <div
          style={{
            marginTop: '0.6rem',
            fontSize: '0.75rem',
            color: 'var(--ink-muted)',
            fontFamily: 'var(--font-mono)',
          }}
        >
          Disposition last verified: {r3Case.disposition_last_verified_at}
        </div>
      </section>
    )
  }

  if (!legalDetermination || !legalDetermination.applicable) {
    return null
  }

  const outcome = legalDetermination.outcome ?? 'NOT_APPLICABLE'
  const isDivergent =
    Boolean(legalDetermination.divergence_note) || DIVERGENT_LEGAL_OUTCOMES.has(outcome)

  return (
    <section
      className="legal-scope-banner"
      data-testid="legal-scope-banner"
      aria-label="Scoped legal determination and historical divergence notice"
    >
      <div
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          justifyContent: 'space-between',
          alignItems: 'center',
          gap: '0.5rem',
        }}
      >
        <div>
          <span className="section-kicker" style={{ marginBottom: '0.1rem' }}>
            Scoped Legal Determination (Never Conflated with Empirical Occurrence)
          </span>
          <strong style={{ fontFamily: 'var(--font-sans)', fontSize: '0.9rem' }}>
            {legalDetermination.proceeding_type ?? 'PROCEEDING'} ·{' '}
            <span className="mono">{outcome}</span>
          </strong>
        </div>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.35rem' }}>
          {legalDetermination.burden_of_proof &&
            legalDetermination.burden_of_proof !== 'NOT_APPLICABLE' && (
              <span className="epistemic-tag">
                Burden: {legalDetermination.burden_of_proof}
              </span>
            )}
          {legalDetermination.determination_date_edtf && (
            <span className="epistemic-tag">
              EDTF T2/T4: {legalDetermination.determination_date_edtf}
            </span>
          )}
        </div>
      </div>

      {legalDetermination.jurisdiction_label && (
        <div
          style={{
            marginTop: '0.35rem',
            fontFamily: 'var(--font-sans)',
            fontSize: '0.82rem',
            color: 'var(--ink-secondary)',
          }}
        >
          Jurisdiction: {legalDetermination.jurisdiction_label}
        </div>
      )}

      {isDivergent && (
        <div className="legal-divergence-callout">
          <strong>Procedural vs. Historical Reality Divergence:</strong>{' '}
          {legalDetermination.divergence_note ??
            `Procedural disposition (${outcome}) reflects evidentiary burden, statutory availability, or institutional non-prosecution and must never be collapsed into "event did not occur" or "not racially motivated."`}
        </div>
      )}
    </section>
  )
}
