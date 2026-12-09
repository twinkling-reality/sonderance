import type { AbstentionDiagnosticBlock } from '../../generated/contracts'
import { epistemicBadgeClass, epistemicBadgeLabel, shortenArk } from '../../utils/formatting'

interface EpistemicAbstentionCardProps {
  block: AbstentionDiagnosticBlock
  synthesisArkId?: string | null
  citationArks?: string[]
  onInspectArk: (arkId: string) => void
  onJumpToFallbackBounds?: (fallbackBlockId: string) => void
}

export function EpistemicAbstentionCard({
  block,
  synthesisArkId,
  citationArks = [],
  onInspectArk,
  onJumpToFallbackBounds,
}: EpistemicAbstentionCardProps) {
  const effectiveCitations =
    citationArks.length > 0
      ? citationArks
      : synthesisArkId
        ? [synthesisArkId]
        : []

  return (
    <article
      className="abstention-dossier"
      data-testid="epistemic-abstention-card"
      aria-labelledby={`abstention-title-${block.block_id}`}
    >
      <div
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          justifyContent: 'space-between',
          alignItems: 'center',
          gap: '0.5rem',
          marginBottom: '0.6rem',
        }}
      >
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.4rem', alignItems: 'center' }}>
          <span className="epistemic-tag status-abstention">
            5-Stage ForecastEligibilityGate Refusal ({block.failed_gate})
          </span>
          <span className={epistemicBadgeClass(block.formal_obstruction_summary.epistemic_status)}>
            {epistemicBadgeLabel(block.formal_obstruction_summary.epistemic_status)}
          </span>
        </div>

        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.3rem' }}>
          {effectiveCitations.map((ark) => (
            <button
              key={ark}
              type="button"
              className="citation-badge"
              data-testid="citation-badge"
              onClick={() => onInspectArk(ark)}
            >
              {shortenArk(ark)}
            </button>
          ))}
        </div>
      </div>

      <h3 id={`abstention-title-${block.block_id}`} style={{ marginBottom: '0.4rem', fontWeight: 400 }}>
        Methodological Abstention Dossier: {block.requested_target_description}
      </h3>

      <p
        style={{
          fontFamily: 'var(--font-serif)',
          fontSize: '1.02rem',
          color: 'var(--ink-primary)',
          marginBottom: '0.85rem',
        }}
      >
        {block.formal_obstruction_summary.template_text}
      </p>

      <div className="folio-panel-subtle" style={{ marginBottom: '0.85rem', padding: '0.85rem 1rem' }}>
        <h4>Empirical Conditions Required to Unlock Parametric Projection</h4>
        <ul className="abstention-checklist" style={{ marginBottom: 0 }}>
          {block.unlock_requirements.map((req, idx) => (
            <li key={idx}>{req}</li>
          ))}
        </ul>
      </div>

      {block.fallback_bounds_block_id && (
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '0.5rem' }}>
          <span style={{ fontFamily: 'var(--font-sans)', fontSize: '0.82rem', color: 'var(--ink-secondary)' }}>
            Fallback identification active: Nonparametric Manski bounds (central point trend line prohibited).
          </span>
          <a
            href={`#block-${block.fallback_bounds_block_id}`}
            className="btn btn-oxblood btn-compact"
            onClick={(e) => {
              if (onJumpToFallbackBounds && block.fallback_bounds_block_id) {
                e.preventDefault()
                onJumpToFallbackBounds(block.fallback_bounds_block_id)
              }
            }}
          >
            Jump to Fallback Manski Bounds ↓
          </a>
        </div>
      )}
    </article>
  )
}
