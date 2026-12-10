import type { AbstentionDiagnosticBlock } from '../../generated/contracts'
import { epistemicBadgeLabel, shortenArk } from '../../utils/formatting'

interface EpistemicAbstentionCardProps {
  block: AbstentionDiagnosticBlock
  synthesisArkId?: string | null
  citationArks?: string[]
  onInspectArk: (arkId: string) => void
  onJumpToFallbackBounds?: (fallbackBlockId: string) => void
}

/**
 * Open-air hairline refusal notice — zero thick red vertical accent bars, zero
 * nested boxes-in-boxes, plain legible explanation of why forecasting is refused.
 */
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
      className="abstention-editorial-block"
      data-testid="epistemic-abstention-card"
      aria-labelledby={`abstention-title-${block.block_id}`}
    >
      <div className="abstention-meta-row">
        <span className="abstention-gate-label">
          5-Stage ForecastEligibilityGate Refusal ({block.failed_gate})
        </span>
        <span className="abstention-status-note">
          {epistemicBadgeLabel(block.formal_obstruction_summary.epistemic_status)}
        </span>
      </div>

      <h3 id={`abstention-title-${block.block_id}`} className="abstention-title">
        Why we abstain from forecasting: {block.requested_target_description}
      </h3>

      <p className="abstention-prose">
        {block.formal_obstruction_summary.template_text}
      </p>

      <div className="abstention-requirements">
        <h4 className="abstention-subhead">
          What data would be required to unlock a point forecast
        </h4>
        <ul className="abstention-checklist">
          {block.unlock_requirements.map((req, idx) => (
            <li key={idx}>{req}</li>
          ))}
        </ul>
      </div>

      <div className="abstention-footer-row">
        {block.fallback_bounds_block_id ? (
          <a
            href={`#block-${block.fallback_bounds_block_id}`}
            className="btn-editorial-accent"
            onClick={(e) => {
              if (onJumpToFallbackBounds && block.fallback_bounds_block_id) {
                e.preventDefault()
                onJumpToFallbackBounds(block.fallback_bounds_block_id)
              }
            }}
          >
            Jump to Fallback Manski Bounds
          </a>
        ) : (
          <span />
        )}

        {effectiveCitations.length > 0 && (
          <div className="abstention-citations">
            {effectiveCitations.map((ark) => (
              <button
                key={ark}
                type="button"
                className="source-ref-link"
                data-testid="citation-badge"
                onClick={() => onInspectArk(ark)}
              >
                Plan record ({shortenArk(ark)})
              </button>
            ))}
          </div>
        )}
      </div>
    </article>
  )
}
