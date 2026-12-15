import { useEffect, useId, useRef, useState } from 'react'
import { sonderanceApi } from '../../api/client'
import type { CorpusSearchHit, StewardshipHeaders } from '../../api/types'
import { CASE_INQUIRIES, type CaseInquiryItem } from '../../data/caseInquiries'
import { shortenArk } from '../../utils/formatting'

interface AskVeilOverlayProps {
  open: boolean
  stewardship: StewardshipHeaders
  onClose: () => void
  onSelectInquiry: (inquiry: CaseInquiryItem) => void
  onRunCustomQuery: (queryText: string) => void
  onInspectArk: (arkId: string) => void
}

const FEATURED_SUGGESTIONS: ReadonlyArray<CaseInquiryItem> = [
  CASE_INQUIRIES.find((c) => c.id === 'inq-jacky-liang-2026') ?? CASE_INQUIRIES[0],
  CASE_INQUIRIES.find((c) => c.id === 'inq-dual-modality-gap') ?? CASE_INQUIRIES[1],
  CASE_INQUIRIES.find((c) => c.id === 'inq-rock-springs-chrono') ?? CASE_INQUIRIES[2],
]

export function AskVeilOverlay({
  open,
  stewardship,
  onClose,
  onSelectInquiry,
  onRunCustomQuery,
  onInspectArk,
}: AskVeilOverlayProps) {
  const inputRef = useRef<HTMLInputElement | null>(null)
  const inputId = useId()
  const [query, setQuery] = useState('')
  const [searchResult, setSearchResult] = useState<{
    query: string
    hits: CorpusSearchHit[]
  }>({ query: '', hits: [] })
  const [pickedIdx, setPickedIdx] = useState(-1)

  const handleClose = () => {
    setPickedIdx(-1)
    onClose()
  }

  useEffect(() => {
    if (!open) return
    const id = window.setTimeout(() => inputRef.current?.focus(), 20)
    return () => window.clearTimeout(id)
  }, [open])

  // Debounced live corpus search inside the Ask veil
  useEffect(() => {
    if (!open) return
    const trimmedQuery = query.trim()
    if (trimmedQuery.length < 2) return

    let cancelled = false
    const timer = window.setTimeout(() => {
      void sonderanceApi
        .searchCorpus(trimmedQuery, 6, stewardship)
        .then((res) => {
          if (!cancelled) {
            setSearchResult({ query: trimmedQuery, hits: res.hits ?? [] })
          }
        })
        .catch(() => {
          if (!cancelled) {
            setSearchResult({ query: trimmedQuery, hits: [] })
          }
        })
    }, 180)
    return () => {
      cancelled = true
      window.clearTimeout(timer)
    }
  }, [open, query, stewardship])

  if (!open) return null

  const trimmed = query.trim()
  const hits = trimmed.length >= 2 && searchResult.query === trimmed ? searchResult.hits : []
  const searching = trimmed.length >= 2 && searchResult.query !== trimmed
  const matchingCurated =
    trimmed.length >= 2
      ? CASE_INQUIRIES.filter(
          (inq) =>
            inq.question.toLowerCase().includes(trimmed.toLowerCase()) ||
            inq.shortMeta.toLowerCase().includes(trimmed.toLowerCase()) ||
            inq.queryText.toLowerCase().includes(trimmed.toLowerCase()),
        ).slice(0, 3)
      : FEATURED_SUGGESTIONS

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    if (pickedIdx >= 0 && pickedIdx < matchingCurated.length) {
      onSelectInquiry(matchingCurated[pickedIdx])
      setQuery('')
      handleClose()
      return
    }
    if (!trimmed) return
    onRunCustomQuery(trimmed)
    setQuery('')
    handleClose()
  }

  const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Escape') {
      e.preventDefault()
      handleClose()
      return
    }
    if (matchingCurated.length === 0) return
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      setPickedIdx((i) => (i + 1) % matchingCurated.length)
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      setPickedIdx((i) => (i <= 0 ? matchingCurated.length - 1 : i - 1))
    }
  }

  return (
    <div
      className="ask-veil-overlay"
      role="dialog"
      aria-modal="true"
      aria-label="Ask Sonderance or search the verified corpus"
      data-testid="ask-veil-overlay"
      onClick={(e) => {
        if (e.target === e.currentTarget) handleClose()
      }}
    >
      <div className="ask-veil-surface">
        <div className="ask-veil-top-row">
          <label htmlFor={inputId} className="ask-veil-label mono">
            Ask a historical or quantitative question · Live corpus search
          </label>
          <button
            type="button"
            className="chrome-key-btn"
            onClick={handleClose}
          >
            <kbd className="keycap">Esc</kbd>
            <span>Close</span>
          </button>
        </div>

        <form className="ask-veil-form" onSubmit={handleSubmit}>
          <span className="ask-slash-glyph mono" aria-hidden="true">
            /
          </span>
          <input
            ref={inputRef}
            id={inputId}
            type="text"
            className="ask-veil-input"
            data-testid="ask-veil-input"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value)
              setPickedIdx(-1)
            }}
            onKeyDown={handleKeyDown}
            placeholder="Search Rosenwald, NIBRS 2021, Jacky Liang, Rock Springs, or ask a question…"
            autoComplete="off"
          />
          <button
            type="submit"
            className="chrome-key-btn ask-submit-btn"
            disabled={!trimmed && pickedIdx < 0}
          >
            <kbd className="keycap keycap-accent">↵</kbd>
            <span>Compile</span>
          </button>
        </form>

        <div className="ask-veil-columns">
          <div>
            <div className="ask-veil-subhead">
              {trimmed.length >= 2
                ? 'Matching curated dossiers'
                : 'Suggested questions to explore'}
            </div>
            <ul className="ask-suggestion-list">
              {matchingCurated.map((inq, idx) => (
                <li key={inq.id}>
                  <button
                    type="button"
                    className={`ask-suggestion-btn ${idx === pickedIdx ? 'is-picked' : ''}`}
                    onClick={() => {
                      onSelectInquiry(inq)
                      setQuery('')
                      handleClose()
                    }}
                  >
                    <span className="ask-suggestion-q">{inq.question}</span>
                    <span className="mono ask-suggestion-meta">
                      {inq.shortMeta}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          </div>

          <div>
            <div className="ask-veil-subhead">
              {searching
                ? 'Searching verified primary records…'
                : hits.length > 0
                  ? `Primary corpus hits (${hits.length})`
                  : 'Direct primary-source index'}
            </div>
            {hits.length > 0 ? (
              <ul className="ask-hits-list">
                {hits.map((hit) => (
                  <li key={`${hit.doc_kind}-${hit.object_id}`} className="ask-hit-item">
                    <div className="ask-hit-title">{hit.title_or_predicate}</div>
                    <p className="ask-hit-snippet">{hit.snippet}</p>
                    {hit.ark_id && (
                      <button
                        type="button"
                        className="citation-badge witness-span"
                        onClick={() => {
                          onInspectArk(hit.ark_id!)
                          handleClose()
                        }}
                      >
                        Inspect Folio ({shortenArk(hit.ark_id)})
                      </button>
                    )}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="ask-empty-hint">
                Type two or more characters to search across 122 entities, 129
                assertions, and 11 Parquet panels — zero AI hallucinations,
                every result chained to persistent ARK custody.
              </p>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
