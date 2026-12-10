interface ChartReadingCueProps {
  lead: string
  detail: string
  tone?: 'prussian' | 'oxblood' | 'amber' | 'sage' | 'violet'
}

/**
 * Distill / NYT-Graphics-inspired plain-language reading cue placed quietly above
 * complex statistical or archival visual instruments so non-specialists immediately
 * grasp what the marks mean — and what they intentionally refuse to claim.
 */
export function ChartReadingCue({
  lead,
  detail,
  tone = 'prussian',
}: ChartReadingCueProps) {
  return (
    <div className={`chart-reading-cue tone-${tone}`}>
      <span className="chart-cue-label mono">How to read</span>
      <p className="chart-cue-text">
        <span className="tone-ink">{lead}</span>{' '}
        <span className="tone-grey">{detail}</span>
      </p>
    </div>
  )
}
