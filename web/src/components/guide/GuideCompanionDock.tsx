import {
  ArchivalGuideCanvas,
  type SonderanceTheme,
} from './ArchivalGuideCanvas'
import {
  GUIDE_PALETTES,
  type GuideFeeling,
  type GuideFormMode,
} from './guideStates'

interface GuideCompanionDockProps {
  mode: GuideFormMode
  theme: SonderanceTheme
  feeling: GuideFeeling
  note: string
  size?: number
  compact?: boolean
  testId?: string
}

export function GuideCompanionDock({
  mode,
  theme,
  feeling,
  note,
  size = 152,
  compact = false,
  testId = 'sentinel-canvas',
}: GuideCompanionDockProps) {
  const palette = GUIDE_PALETTES[theme][feeling]

  return (
    <div
      className={`guide-companion-dock ${compact ? 'is-compact' : ''}`}
      data-testid="guide-companion-dock"
      data-guide-feeling={feeling}
    >
      <div className="guide-canvas-frame">
        <ArchivalGuideCanvas
          mode={mode}
          theme={theme}
          feeling={feeling}
          width={size}
          height={size}
          testId={testId}
        />
      </div>
      <div className="guide-companion-copy">
        <span className="guide-state-label mono">{palette.label}</span>
        <p className="guide-plain-note">{note}</p>
      </div>
    </div>
  )
}
