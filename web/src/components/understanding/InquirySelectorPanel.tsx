import {
  CASE_INQUIRIES,
  INQUIRY_FACETS,
  type CaseInquiryItem,
  type InquiryFacet,
} from '../../data/caseInquiries'
import type { SentinelMode } from '../canvas/SentinelCanvas'

interface InquirySelectorPanelProps {
  activeFacet: InquiryFacet
  onSelectFacet: (facet: InquiryFacet) => void
  visibleInquiries: readonly CaseInquiryItem[]
  activeInquiryId: string
  showAllInquiries: boolean
  onToggleShowAll: () => void
  showCustomForm: boolean
  onToggleCustomForm: () => void
  entityCount: number
  onHoverSentinelMode: (mode: SentinelMode | null) => void
  onSelectInquiry: (inquiry: CaseInquiryItem) => void
}

/**
 * Quiet, borderless left codex rail — zero boxes, zero pills, zero colored
 * vertical bars. Hovering any story smoothly morphs the Guide Companion with
 * zero DOM remounts while keeping the active story immediately above the fold.
 */
export function InquirySelectorPanel({
  activeFacet,
  onSelectFacet,
  visibleInquiries,
  activeInquiryId,
  showAllInquiries,
  onToggleShowAll,
  showCustomForm,
  onToggleCustomForm,
  entityCount,
  onHoverSentinelMode,
  onSelectInquiry,
}: InquirySelectorPanelProps) {
  return (
    <aside className="codex-rail" aria-label="Story index">
      <div className="codex-rail-head">
        <span className="codex-rail-title">Stories</span>
        <span className="codex-rail-count mono">
          {entityCount > 0 ? `${entityCount} records` : `${CASE_INQUIRIES.length} stories`}
        </span>
      </div>

      {/* Clean borderless 8-facet filter links (zero pill soup) */}
      <div
        className="codex-facet-list"
        role="group"
        aria-label="Community and quantitative inquiry facets"
        data-testid="inquiry-facet-rail"
      >
        {INQUIRY_FACETS.map((facet) => (
          <button
            key={facet}
            type="button"
            className={`codex-facet-btn ${activeFacet === facet ? 'is-active' : ''}`}
            aria-pressed={activeFacet === facet}
            onClick={() => onSelectFacet(facet)}
          >
            {facet}
          </button>
        ))}
      </div>

      {/* Hairline-separated story list (zero colored left stripes, zero card boxes) */}
      <div
        className="codex-story-list"
        role="group"
        aria-label="Plain-language research inquiries"
        onMouseLeave={() => onHoverSentinelMode(null)}
      >
        {visibleInquiries.map((inq) => {
          const isActive = activeInquiryId === inq.id
          return (
            <button
              key={inq.id}
              type="button"
              id={inq.domId}
              data-testid={inq.testId}
              className={`case-question-row ${isActive ? 'active' : ''}`}
              aria-pressed={isActive}
              onMouseEnter={() => onHoverSentinelMode(inq.sentinelMode)}
              onFocus={() => onHoverSentinelMode(inq.sentinelMode)}
              onBlur={() => onHoverSentinelMode(null)}
              onClick={() => {
                onHoverSentinelMode(null)
                onSelectInquiry(inq)
              }}
            >
              <span className="case-question-line">
                {isActive && <span className="case-active-marker" aria-hidden="true" />}
                <span className="case-question-text">{inq.question}</span>
              </span>
              <span className="case-question-meta mono">{inq.shortMeta}</span>
            </button>
          )
        })}
      </div>

      <div className="codex-rail-footer">
        {activeFacet === 'All' && (
          <button
            type="button"
            className="codex-text-action"
            data-testid="toggle-all-inquiries-btn"
            onClick={onToggleShowAll}
          >
            {showAllInquiries
              ? 'Show concise selection (8)'
              : `Browse all ${CASE_INQUIRIES.length} stories`}
          </button>
        )}

        <button
          type="button"
          className="codex-text-action"
          data-testid="toggle-custom-inquiry-btn"
          aria-expanded={showCustomForm}
          onClick={onToggleCustomForm}
        >
          {showCustomForm ? 'Close custom question' : 'Ask a custom question'}
        </button>
      </div>
    </aside>
  )
}
