interface ChartReadingCueProps {
  lead: string
  detail: string
  tone?: 'prussian' | 'oxblood' | 'amber' | 'sage' | 'violet'
}

/**
 * Clean editorial caption placed quietly above statistical and archival visual
 * instruments — zero vertical colored bars, zero boxed backgrounds, pure legible voice.
 */
export function ChartReadingCue({ lead, detail }: ChartReadingCueProps) {
  return (
    <p className="chart-reading-cue">
      <span className="tone-ink">{lead}</span>{' '}
      <span className="tone-grey">{detail}</span>
    </p>
  )
}
