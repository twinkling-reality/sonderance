import {
  ArchivalGuideCanvas,
  type SonderanceTheme,
} from './ArchivalGuideCanvas'
import {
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

/**
 * Open-air conversational companion presence: sculpted avatar directly leading
 * the reader with a single clear sentence — zero boxes, zero cheesy pills.
 */
export function GuideCompanionDock({
  mode,
  theme,
  feeling,
  note,
  size = 86,
  compact = false,
  testId = 'sentinel-canvas',
}: GuideCompanionDockProps) {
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
          height={Math.round(size * 1.14)}
          testId={testId}
        />
      </div>
      <p className="guide-plain-note">{note}</p>
    </div>
  )
}
