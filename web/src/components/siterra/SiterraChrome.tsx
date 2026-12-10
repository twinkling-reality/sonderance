import type { ReactNode } from 'react'
import type { SonderanceTheme } from '../canvas/SentinelCanvas'
import './SiterraChrome.css'

/** Clean, abstract, uniform 6-fold radial geometric mark (Siterra heritage). */
export function SonderanceMark({ className }: { className?: string }) {
  return (
    <svg
      className={className}
      viewBox="0 0 24 24"
      fill="none"
      aria-hidden="true"
    >
      <g
        stroke="currentColor"
        strokeWidth="1.35"
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        <rect x="10.3" y="1.5" width="3.4" height="6.4" rx="1.7" />
        <rect
          x="10.3"
          y="1.5"
          width="3.4"
          height="6.4"
          rx="1.7"
          transform="rotate(60 12 12)"
        />
        <rect
          x="10.3"
          y="1.5"
          width="3.4"
          height="6.4"
          rx="1.7"
          transform="rotate(120 12 12)"
        />
        <rect
          x="10.3"
          y="1.5"
          width="3.4"
          height="6.4"
          rx="1.7"
          transform="rotate(180 12 12)"
        />
        <rect
          x="10.3"
          y="1.5"
          width="3.4"
          height="6.4"
          rx="1.7"
          transform="rotate(240 12 12)"
        />
        <rect
          x="10.3"
          y="1.5"
          width="3.4"
          height="6.4"
          rx="1.7"
          transform="rotate(300 12 12)"
        />
      </g>
    </svg>
  )
}

/** Clean sun / moon theme icon matching Siterra's top-right borderless toggle. */
export function ThemeIcon({ theme }: { theme: SonderanceTheme }) {
  if (theme === 'dark') {
    return (
      <svg width="15" height="15" viewBox="0 0 24 24" fill="none" aria-hidden="true">
        <circle cx="12" cy="12" r="4.2" stroke="currentColor" strokeWidth="1.55" />
        <path
          d="M12 2.5V5M12 19v2.5M4.22 4.22l1.77 1.77M18.01 18.01l1.77 1.77M2.5 12H5M19 12h2.5M4.22 19.78l1.77-1.77M18.01 5.99l1.77-1.77"
          stroke="currentColor"
          strokeWidth="1.55"
          strokeLinecap="round"
        />
      </svg>
    )
  }
  return (
    <svg width="15" height="15" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <path
        d="M20.2 14.6A8.2 8.2 0 0 1 9.4 3.8a8.2 8.2 0 1 0 10.8 10.8Z"
        stroke="currentColor"
        strokeWidth="1.55"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  )
}

/** Standalone crisp squircle keycap ("Esc", "/", "S", "↵"), never wrapped inside an outer pill border. */
export function KeyChip({
  children,
  tone = 'dark',
}: {
  children: ReactNode
  tone?: 'dark' | 'blue' | 'red'
}) {
  return (
    <kbd className={`siterra-keycap siterra-keycap-${tone}`} aria-hidden="true">
      {children}
    </kbd>
  )
}

export interface BreadcrumbItem {
  label: string
  onSelect?: () => void
}

export function SiterraBreadcrumb({ crumbs }: { crumbs: BreadcrumbItem[] }) {
  return (
    <nav className="siterra-crumbs" aria-label="Breadcrumb navigation">
      <ol className="siterra-trail">
        {crumbs.map((c, idx) => (
          <li key={`${idx}-${c.label}`} className="siterra-crumb">
            {idx > 0 && (
              <span className="siterra-crumb-sep" aria-hidden="true">
                /
              </span>
            )}
            {c.onSelect ? (
              <button
                type="button"
                className="siterra-crumb-btn"
                onClick={c.onSelect}
              >
                {c.label}
              </button>
            ) : (
              <span className="siterra-crumb-here" aria-current="page">
                {c.label}
              </span>
            )}
          </li>
        ))}
      </ol>
    </nav>
  )
}

export interface KeyLegendEntry {
  chip: string
  shortcut: string
  label: string
  onPress: () => void
  pressed?: boolean
  tone?: 'dark' | 'blue' | 'red'
  testId?: string
}

export function SiterraKeyLegend({ entries }: { entries: KeyLegendEntry[] }) {
  return (
    <div className="siterra-key-legend-wrap">
      <ul
        className="siterra-key-legend"
        aria-label="Keyboard shortcuts"
        data-key-legend
      >
        {entries.map((entry) => (
          <li key={entry.chip + entry.label}>
            <button
              type="button"
              className="siterra-key-entry"
              aria-keyshortcuts={entry.shortcut}
              aria-pressed={entry.pressed}
              data-testid={entry.testId}
              onClick={entry.onPress}
            >
              <KeyChip tone={entry.tone}>{entry.chip}</KeyChip>
              <span>{entry.label}</span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  )
}
