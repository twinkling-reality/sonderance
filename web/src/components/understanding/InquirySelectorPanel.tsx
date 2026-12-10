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
    <>
      {/* 8-Facet Progressive Multi-Community & Quantitative Case Selector */}
      <div
        className="facet-rail"
        role="group"
        aria-label="Community and quantitative inquiry facets"
        data-testid="inquiry-facet-rail"
      >
        {INQUIRY_FACETS.map((facet) => (
          <button
            key={facet}
            type="button"
            className="facet-pill"
            aria-pressed={activeFacet === facet}
            onClick={() => onSelectFacet(facet)}
          >
            {facet}
          </button>
        ))}
      </div>

      <div
        className="case-question-list"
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
              onClick={() => onSelectInquiry(inq)}
            >
              <span className="case-question-text">{inq.question}</span>
              <span className="case-question-meta">{inq.shortMeta}</span>
            </button>
          )
        })}
      </div>

      <div className="case-selector-footer">
        <div
          style={{
            display: 'flex',
            flexWrap: 'wrap',
            gap: '0.5rem',
            alignItems: 'center',
          }}
        >
          {activeFacet === 'All' && (
            <button
              type="button"
              className="btn btn-compact"
              data-testid="toggle-all-inquiries-btn"
              onClick={onToggleShowAll}
            >
              {showAllInquiries
                ? 'Show concise featured set (8)'
                : `Browse all ${CASE_INQUIRIES.length} multi-community inquiries`}
            </button>
          )}
          <span
            className="mono"
            style={{ fontSize: '0.73rem', color: 'var(--grey)' }}
          >
            {entityCount > 0
              ? `${entityCount} verified corpus entities loaded`
              : `${CASE_INQUIRIES.length} curated inquiries`}
          </span>
        </div>

        <button
          type="button"
          className="btn btn-compact"
          data-testid="toggle-custom-inquiry-btn"
          aria-expanded={showCustomForm}
          onClick={onToggleCustomForm}
        >
          {showCustomForm ? 'Hide custom inquiry' : 'Custom inquiry & scope'}
        </button>
      </div>
    </>
  )
}
