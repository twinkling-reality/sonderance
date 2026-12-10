import { useMemo, useState } from 'react'
import type { R3CaseItem } from '../../api/types'
import { LegalScopeBanner } from './LegalScopeBanner'

interface R3FirewallBrowserProps {
  cases: R3CaseItem[]
  onInspectArk: (arkId: string) => void
}

const PAGE_SIZE = 6

const JURISDICTION_PATTERNS: ReadonlyArray<[RegExp, string]> = [
  [/\b(brooklyn|kings county|manhattan|queens|bronx|staten island|buffalo|new york|n\.y\.|nypd|dcjs)\b/i, 'New York'],
  [/\b(los angeles|monterey park|san francisco|oakland|san jose|alameda|california|calif\.)\b/i, 'California'],
  [/\b(atlanta|cherokee county|fulton county|georgia)\b/i, 'Georgia'],
  [/\b(el paso|dallas|houston|austin|texas)\b/i, 'Texas'],
  [/\b(detroit|highland park|wayne county|michigan)\b/i, 'Michigan'],
  [/\b(chicago|cook county|illinois)\b/i, 'Illinois'],
  [/\b(pittsburgh|pennsylvania)\b/i, 'Pennsylvania'],
  [/\b(seattle|tacoma|king county|washington)\b/i, 'Washington'],
  [/\b(boston|massachusetts)\b/i, 'Massachusetts'],
  [/\b(montgomery county|baltimore|maryland)\b/i, 'Maryland'],
  [/\b(charleston|south carolina)\b/i, 'South Carolina'],
  [/\b(charlottesville|virginia)\b/i, 'Virginia'],
  [/\b(oak creek|wisconsin)\b/i, 'Wisconsin'],
  [/\b(colorado springs|boulder|colorado)\b/i, 'Colorado'],
  [/\b(portland|oregon)\b/i, 'Oregon'],
  [/\b(minneapolis|minnesota)\b/i, 'Minnesota'],
  [/\b(orlando|jacksonville|florida)\b/i, 'Florida'],
  [/\b(kansas|olathe)\b/i, 'Kansas'],
  [/\b(indiana|indianapolis)\b/i, 'Indiana'],
  [/\b(ohio|cincinnati)\b/i, 'Ohio'],
  [/\b(u\.s\.c\.|federal|department of justice|doj|shepard-byrd)\b/i, 'Federal Jurisdiction'],
]

function inferCaseJurisdiction(c: R3CaseItem): string {
  const blob = [
    c.event_label,
    c.documented_event_summary,
    JSON.stringify(c.official_charges),
    JSON.stringify(c.adjudicated_findings),
  ].join(' ')
  for (const [re, label] of JURISDICTION_PATTERNS) {
    if (re.test(blob)) return label
  }
  return 'Other / Multi-Jurisdiction'
}

export function R3FirewallBrowser({
  cases,
  onInspectArk,
}: R3FirewallBrowserProps) {
  const [biasFilter, setBiasFilter] = useState<
    'all' | 'established' | 'unadjudicated'
  >('all')
  const [jurisdictionFilter, setJurisdictionFilter] = useState<string>('ALL')
  const [keyword, setKeyword] = useState<string>('')
  const [page, setPage] = useState<number>(0)
  const [selectedId, setSelectedId] = useState<string>('')

  const enriched = useMemo(
    () =>
      cases.map((c) => ({
        item: c,
        jurisdiction: inferCaseJurisdiction(c),
        searchBlob: [
          c.event_label,
          c.documented_event_summary,
          JSON.stringify(c.official_charges),
          JSON.stringify(c.alleged_motives),
          JSON.stringify(c.adjudicated_findings),
        ]
          .join(' ')
          .toLowerCase(),
      })),
    [cases],
  )

  const jurisdictionOptions = useMemo(
    () =>
      Array.from(new Set(enriched.map((e) => e.jurisdiction))).sort((a, b) =>
        a.localeCompare(b),
      ),
    [enriched],
  )

  const filtered = useMemo(() => {
    const q = keyword.trim().toLowerCase()
    return enriched.filter(({ item, jurisdiction, searchBlob }) => {
      if (
        biasFilter === 'established' &&
        !item.bias_motive_established_in_law
      ) {
        return false
      }
      if (
        biasFilter === 'unadjudicated' &&
        item.bias_motive_established_in_law
      ) {
        return false
      }
      if (
        jurisdictionFilter !== 'ALL' &&
        jurisdiction !== jurisdictionFilter
      ) {
        return false
      }
      if (q && !searchBlob.includes(q)) return false
      return true
    })
  }, [enriched, biasFilter, jurisdictionFilter, keyword])

  const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE))
  const safePage = Math.min(page, totalPages - 1)
  const pageEntries = filtered.slice(
    safePage * PAGE_SIZE,
    safePage * PAGE_SIZE + PAGE_SIZE,
  )

  const activeCase = useMemo(() => {
    const match = filtered.find((e) => e.item.id === selectedId)
    if (match) return match.item
    return filtered[0]?.item ?? null
  }, [filtered, selectedId])

  if (cases.length === 0) {
    return (
      <div className="folio-panel-subtle">
        No R3 contemporary case envelopes are currently loaded.
      </div>
    )
  }

  return (
    <div data-testid="r3-firewall-browser">
      {/* Calm Filter & Count Strip */}
      <div
        className="folio-panel-subtle"
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(190px, 1fr))',
          gap: '0.6rem',
          alignItems: 'end',
          marginBottom: '0.85rem',
        }}
      >
        <label className="field-label" htmlFor="r3-bias-status-filter">
          <span>Bias-Motive Legal Status</span>
          <select
            id="r3-bias-status-filter"
            data-testid="r3-bias-status-filter"
            value={biasFilter}
            onChange={(e) => {
              setBiasFilter(
                e.target.value as 'all' | 'established' | 'unadjudicated',
              )
              setPage(0)
            }}
          >
            <option value="all">All statuses ({cases.length} cases)</option>
            <option value="established">Bias Motive Established in Law</option>
            <option value="unadjudicated">
              Unadjudicated / Split / Non-Bias
            </option>
          </select>
        </label>

        <label className="field-label" htmlFor="r3-jurisdiction-filter">
          <span>Jurisdiction</span>
          <select
            id="r3-jurisdiction-filter"
            data-testid="r3-jurisdiction-filter"
            value={jurisdictionFilter}
            onChange={(e) => {
              setJurisdictionFilter(e.target.value)
              setPage(0)
            }}
          >
            <option value="ALL">All jurisdictions ({jurisdictionOptions.length})</option>
            {jurisdictionOptions.map((jur) => (
              <option key={jur} value={jur}>
                {jur}
              </option>
            ))}
          </select>
        </label>

        <label className="field-label" htmlFor="r3-keyword-filter">
          <span>Keyword or Statute</span>
          <input
            id="r3-keyword-filter"
            data-testid="r3-keyword-filter"
            type="search"
            placeholder="e.g. Liang, Shepard-Byrd, 485.05…"
            value={keyword}
            onChange={(e) => {
              setKeyword(e.target.value)
              setPage(0)
            }}
          />
        </label>

        <div
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            gap: '0.4rem',
          }}
        >
          <span
            className="mono"
            data-testid="r3-matching-count"
            style={{ fontSize: '0.75rem', color: 'var(--grey)' }}
          >
            {filtered.length} of {cases.length} cases
          </span>
          {(biasFilter !== 'all' ||
            jurisdictionFilter !== 'ALL' ||
            keyword.trim() !== '') && (
            <button
              type="button"
              className="btn btn-compact"
              onClick={() => {
                setBiasFilter('all')
                setJurisdictionFilter('ALL')
                setKeyword('')
                setPage(0)
              }}
            >
              Reset
            </button>
          )}
        </div>
      </div>

      {/* Compact Paginated Case Index */}
      {filtered.length === 0 ? (
        <div className="folio-panel-subtle">
          No R3 contemporary case firewalls match the selected filters.
        </div>
      ) : (
        <>
          <div
            className="case-question-list"
            role="listbox"
            aria-label="R3 Contemporary Case Envelopes"
            style={{ marginBottom: '0.8rem' }}
          >
            {pageEntries.map(({ item, jurisdiction }) => {
              const isSelected = activeCase?.id === item.id
              return (
                <button
                  key={item.id}
                  type="button"
                  role="option"
                  aria-selected={isSelected}
                  data-testid="r3-case-row"
                  className={
                    isSelected
                      ? 'case-question-row active'
                      : 'case-question-row'
                  }
                  onClick={() => setSelectedId(item.id)}
                >
                  <span className="case-question-text">{item.event_label}</span>
                  <span
                    style={{
                      display: 'inline-flex',
                      flexWrap: 'wrap',
                      gap: '0.35rem',
                      alignItems: 'center',
                      justifyContent: 'flex-end',
                    }}
                  >
                    <span className="epistemic-tag">{jurisdiction}</span>
                    <span
                      className={
                        item.bias_motive_established_in_law
                          ? 'epistemic-tag status-corroborated'
                          : 'epistemic-tag status-r3'
                      }
                    >
                      {item.bias_motive_established_in_law
                        ? 'Bias Established'
                        : 'Unadjudicated / Non-Bias'}
                    </span>
                    {item.private_living_persons_redacted && (
                      <span className="epistemic-tag">P06 Redacted</span>
                    )}
                  </span>
                </button>
              )
            })}
          </div>

          {totalPages > 1 && (
            <div
              style={{
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                gap: '0.5rem',
                marginBottom: '0.9rem',
              }}
            >
              <span
                className="mono"
                style={{ fontSize: '0.75rem', color: 'var(--grey)' }}
              >
                Page {safePage + 1} of {totalPages} (showing{' '}
                {safePage * PAGE_SIZE + 1}–
                {Math.min((safePage + 1) * PAGE_SIZE, filtered.length)} of{' '}
                {filtered.length})
              </span>
              <div style={{ display: 'flex', gap: '0.4rem' }}>
                <button
                  type="button"
                  className="btn btn-compact"
                  data-testid="r3-prev-page-btn"
                  disabled={safePage === 0}
                  onClick={() => setPage((p) => Math.max(0, p - 1))}
                >
                  Previous
                </button>
                <button
                  type="button"
                  className="btn btn-compact"
                  data-testid="r3-next-page-btn"
                  disabled={safePage + 1 >= totalPages}
                  onClick={() =>
                    setPage((p) => Math.min(totalPages - 1, p + 1))
                  }
                >
                  Next
                </button>
              </div>
            </div>
          )}

          {/* Active Full Quadripartite R3 Firewall Viewer */}
          {activeCase && (
            <LegalScopeBanner
              r3Case={activeCase}
              onInspectArk={onInspectArk}
            />
          )}
        </>
      )}
    </div>
  )
}
