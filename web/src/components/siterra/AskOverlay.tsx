import {
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
  type KeyboardEvent as ReactKeyboardEvent,
} from 'react'
import { sonderanceApi } from '../../api/client'
import type { CorpusSearchHit } from '../../api/types'
import { KeyChip } from './SiterraChrome'
import './AskOverlay.css'

export interface AskSuggestion {
  id: string
  question: string
}

export interface AskOverlayProps {
  open: boolean
  onClose: () => void
  onSubmitQuestion: (question: string) => void
  onSelectArk?: (arkId: string) => void
  suggestions: readonly AskSuggestion[]
}

const ASK_MIN_PX = 22

export function AskOverlay({
  open,
  onClose,
  onSubmitQuestion,
  onSelectArk,
  suggestions,
}: AskOverlayProps) {
  const inputRef = useRef<HTMLInputElement | null>(null)
  const lineId = useId()
  const [text, setText] = useState('')
  const [pick, setPick] = useState(-1)
  const [hits, setHits] = useState<CorpusSearchHit[]>([])
  const [searching, setSearching] = useState(false)

  const offered = open && text.trim() === '' ? suggestions.slice(0, 2) : []
  const picked = pick < offered.length ? pick : -1

  const handleClose = () => {
    setText('')
    setHits([])
    setPick(-1)
    setSearching(false)
    onClose()
  }

  useEffect(() => {
    if (!open) return
    const onKey = (ev: KeyboardEvent) => {
      if (ev.key === 'Escape') {
        ev.preventDefault()
        setText('')
        setHits([])
        setPick(-1)
        setSearching(false)
        onClose()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, onClose])

  useEffect(() => {
    if (!open) return
    const timer = window.setTimeout(() => inputRef.current?.focus(), 30)
    return () => window.clearTimeout(timer)
  }, [open])

  // Auto-step large 46px thin display question down to 22px so long inquiries stay on one line
  useLayoutEffect(() => {
    const el = inputRef.current
    if (!el) return
    el.style.fontSize = ''
    if (!text || el.clientWidth < 1) return
    const full = parseFloat(getComputedStyle(el).fontSize) || 44
    const ctx = document.createElement('canvas').getContext('2d')
    if (!ctx) return
    const cs = getComputedStyle(el)
    ctx.font = `${cs.fontWeight} ${full}px ${cs.fontFamily}`
    const w = ctx.measureText(text).width * 1.04
    if (w <= el.clientWidth) return
    el.style.fontSize = `${Math.max(ASK_MIN_PX, Math.floor((full * el.clientWidth) / w))}px`
  }, [text, open])

  // Live corpus search inside the Ask overlay (debounced)
  useEffect(() => {
    const q = text.trim()
    if (!open || q.length < 2) return
    let cancelled = false
    const timer = window.setTimeout(() => {
      setSearching(true)
      void sonderanceApi
        .searchCorpus(q, 5)
        .then((res) => {
          if (!cancelled) setHits(res.hits ?? [])
        })
        .catch(() => {
          if (!cancelled) setHits([])
        })
        .finally(() => {
          if (!cancelled) setSearching(false)
        })
    }, 180)
    return () => {
      cancelled = true
      window.clearTimeout(timer)
    }
  }, [open, text])

  const visibleHits = text.trim().length >= 2 ? hits : []

  const submit = (q: string) => {
    const trimmed = q.trim()
    if (!trimmed) return
    onSubmitQuestion(trimmed)
    handleClose()
  }

  const onLineKey = (e: ReactKeyboardEvent<HTMLInputElement>) => {
    const n = offered.length
    if (n > 0 && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) {
      e.preventDefault()
      const step = e.key === 'ArrowDown' ? 1 : n
      setPick(((picked + 1 + step) % (n + 1)) - 1)
    } else if (e.key === 'Enter' && picked >= 0 && offered[picked]) {
      e.preventDefault()
      submit(offered[picked].question)
    }
  }

  if (!open) return null

  return (
    <div
      className="siterra-ask-overlay"
      role="dialog"
      aria-modal="true"
      aria-label="Ask Sonderance"
      data-testid="siterra-ask-overlay"
      onClick={handleClose}
    >
      <div className="siterra-ask-veil" aria-hidden="true" />
      <div
        className="siterra-ask-panel"
        onClick={(e) => e.stopPropagation()}
      >
        <form
          className="siterra-ask-form"
          autoComplete="off"
          onSubmit={(e) => {
            e.preventDefault()
            submit(text)
          }}
        >
          <label className="siterra-ask-label" htmlFor={lineId}>
            Ask the archive or search 122 verified records
          </label>
          <input
            ref={inputRef}
            id={lineId}
            type="text"
            className="siterra-ask-input"
            value={text}
            onChange={(e) => {
              setPick(-1)
              setText(e.target.value)
            }}
            onKeyDown={onLineKey}
            aria-label="Ask a question"
          />
        </form>

        {offered.length > 0 && (
          <div className="siterra-ask-suggested">
            <div className="siterra-ask-kicker">Suggested inquiries</div>
            <ul className="siterra-ask-suggestions">
              {offered.map((s, i) => (
                <li key={s.id}>
                  <button
                    type="button"
                    className="siterra-ask-suggestion-btn"
                    data-selected={i === picked ? '' : undefined}
                    onMouseEnter={() => setPick(i)}
                    onClick={() => submit(s.question)}
                  >
                    {s.question}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}

        {text.trim().length >= 2 && (
          <div className="siterra-ask-hits" aria-live="polite">
            {searching ? (
              <span className="siterra-ask-status">Searching corpus…</span>
            ) : visibleHits.length > 0 ? (
              <ul className="siterra-ask-hit-list">
                {visibleHits.map((h) => (
                  <li key={`${h.doc_kind}-${h.object_id}`}>
                    <button
                      type="button"
                      className="siterra-ask-hit-btn"
                      onClick={() => {
                        if (h.ark_id && onSelectArk) {
                          onSelectArk(h.ark_id)
                          handleClose()
                        } else {
                          submit(h.title_or_predicate)
                        }
                      }}
                    >
                      <span className="siterra-ask-hit-kind">{h.doc_kind}</span>
                      <span className="siterra-ask-hit-label">
                        {h.title_or_predicate}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            ) : (
              <span className="siterra-ask-status">
                Press Enter to compile a live inquiry for “{text.trim()}”.
              </span>
            )}
          </div>
        )}

        <div className="siterra-ask-keys">
          <button
            type="button"
            className="siterra-key-entry"
            onClick={() => submit(text)}
          >
            <KeyChip tone="blue">↵</KeyChip>
            <span>Submit</span>
          </button>
          <button
            type="button"
            className="siterra-key-entry"
            onClick={handleClose}
          >
            <KeyChip>Esc</KeyChip>
            <span>Close</span>
          </button>
        </div>
      </div>
    </div>
  )
}
