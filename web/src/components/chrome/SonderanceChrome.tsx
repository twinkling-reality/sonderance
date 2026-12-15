import type { SonderanceTheme } from '../guide/ArchivalGuideCanvas'

export interface BreadcrumbCrumb {
  label: string
  onSelect?: () => void
}

export function SlashBreadcrumb({ crumbs }: { crumbs: BreadcrumbCrumb[] }) {
  return (
    <nav className="slash-breadcrumb" aria-label="Current location">
      <ol className="slash-breadcrumb-list">
        {crumbs.map((c, idx) => (
          <li key={`${idx}-${c.label}`} className="slash-breadcrumb-item">
            {idx > 0 && (
              <span className="slash-breadcrumb-sep" aria-hidden="true">
                /
              </span>
            )}
            {c.onSelect ? (
              <button
                type="button"
                className="slash-breadcrumb-btn"
                onClick={c.onSelect}
              >
                {c.label}
              </button>
            ) : (
              <span className="slash-breadcrumb-here" aria-current="page">
                {c.label}
              </span>
            )}
          </li>
        ))}
      </ol>
    </nav>
  )
}

interface ContextualKeyLegendProps {
  theme: SonderanceTheme
  inAtlas: boolean
  onOpenAsk: () => void
  onToggleAtlas: () => void
  onOpenSources: () => void
  onOpenLimits: () => void
  onToggleTheme: () => void
}

/**
 * Quiet bottom-right contextual keycap legend (Siterra-inspired ergonomics,
 * standalone squircle keycaps with zero heavy pill borders).
 */
export function ContextualKeyLegend({
  theme,
  inAtlas,
  onOpenAsk,
  onToggleAtlas,
  onOpenSources,
  onOpenLimits,
  onToggleTheme,
}: ContextualKeyLegendProps) {
  return (
    <div
      className="contextual-key-legend"
      role="region"
      aria-label="Keyboard shortcuts"
      data-testid="contextual-key-legend"
    >
      <button
        type="button"
        className="chrome-key-btn"
        aria-keyshortcuts="/"
        onClick={onOpenAsk}
      >
        <kbd className="keycap">/</kbd>
        <span>Ask</span>
      </button>

      <button
        type="button"
        className="chrome-key-btn"
        aria-keyshortcuts="G"
        aria-pressed={inAtlas}
        onClick={onToggleAtlas}
      >
        <kbd className="keycap">G</kbd>
        <span>{inAtlas ? 'Reader' : 'Atlas'}</span>
      </button>

      <button
        type="button"
        className="chrome-key-btn"
        aria-keyshortcuts="S"
        onClick={onOpenSources}
      >
        <kbd className="keycap">S</kbd>
        <span>Sources</span>
      </button>

      <button
        type="button"
        className="chrome-key-btn"
        aria-keyshortcuts="W"
        onClick={onOpenLimits}
      >
        <kbd className="keycap">W</kbd>
        <span>Limits</span>
      </button>

      <button
        type="button"
        className="chrome-key-btn"
        aria-keyshortcuts="T"
        onClick={onToggleTheme}
      >
        <kbd className="keycap">T</kbd>
        <span>{theme === 'light' ? 'Obsidian' : 'Paper'}</span>
      </button>
    </div>
  )
}
