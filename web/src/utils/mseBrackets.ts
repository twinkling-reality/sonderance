export interface MseEpisodeBracket {
  label: string
  year?: number
  nObserved: number
  darkFigureEstimate: number
  totalEstimate: number
  ciLower: number
  ciUpper: number
  completenessEstimate: number
  selectedModel?: string
  listTotals?: { press: number; commission: number; registry: number }
}

/**
 * Chapman / Petersen closed-form lower-envelope + Chao (1987) log-transformed interval helper
 * for per-episode 3-list records derived directly from live backend capture-history rows.
 */
export function computeEpisodeBracketsFromRows(
  rows: Array<Record<string, unknown>>,
  pooledSummary?: {
    n_observed?: number
    dark_figure_estimate?: number
    total_prevalence_estimate?: number
    ci_lower?: number
    ci_upper?: number
    completeness_estimate?: number
    selected_model?: string
  } | null,
): MseEpisodeBracket[] {
  const byEpisode = new Map<
    string,
    { label: string; year: number; rows: Array<[number, number, number]> }
  >()

  for (const r of rows) {
    const slug = String(r.episode_slug ?? 'pooled')
    const label = String(r.episode_label ?? slug)
    const year = Number(r.year ?? 0)
    const l1 = Number(r.list_press ?? 0) > 0 ? 1 : 0
    const l2 = Number(r.list_commission ?? 0) > 0 ? 1 : 0
    const l3 = Number(r.list_municipal_registry ?? 0) > 0 ? 1 : 0
    if (l1 + l2 + l3 === 0) continue
    const bucket = byEpisode.get(slug) ?? { label, year, rows: [] }
    bucket.rows.push([l1, l2, l3])
    byEpisode.set(slug, bucket)
  }

  const out: MseEpisodeBracket[] = []
  for (const [, ep] of byEpisode.entries()) {
    const nObs = ep.rows.length
    let press = 0
    let comm = 0
    let reg = 0
    let inA = 0
    let inB = 0
    let overlapAB = 0

    for (const [l1, l2, l3] of ep.rows) {
      press += l1
      comm += l2
      reg += l3
      const a = l2
      const b = l1 || l3 ? 1 : 0
      inA += a
      inB += b
      if (a && b) overlapAB += 1
    }

    const chapmanN = ((inA + 1) * (inB + 1)) / (overlapAB + 1) - 1
    const totalEst = Math.max(nObs, chapmanN)
    const n0 = Math.max(0, totalEst - nObs)
    const n10 = Math.max(0, inA - overlapAB)
    const n01 = Math.max(0, inB - overlapAB)
    const varHat =
      ((inA + 1) * (inB + 1) * n10 * n01) /
      ((overlapAB + 1) * (overlapAB + 1) * (overlapAB + 2))
    const cFactor =
      n0 > 0 && varHat > 0
        ? Math.exp(1.96 * Math.sqrt(Math.log(1 + varHat / (n0 * n0))))
        : 1.15
    const ciLo = nObs + n0 / cFactor
    const ciHi = nObs + n0 * cFactor

    out.push({
      label: ep.label,
      year: ep.year,
      nObserved: nObs,
      darkFigureEstimate: n0,
      totalEstimate: totalEst,
      ciLower: ciLo,
      ciUpper: ciHi,
      completenessEstimate: nObs / Math.max(totalEst, 1),
      listTotals: { press, commission: comm, registry: reg },
    })
  }

  if (
    pooledSummary &&
    typeof pooledSummary.n_observed === 'number' &&
    typeof pooledSummary.ci_lower === 'number' &&
    typeof pooledSummary.ci_upper === 'number'
  ) {
    out.push({
      label: 'Pooled K=3 Log-Linear MSE (Backend)',
      nObserved: pooledSummary.n_observed,
      darkFigureEstimate: pooledSummary.dark_figure_estimate ?? 0,
      totalEstimate:
        pooledSummary.total_prevalence_estimate ?? pooledSummary.n_observed,
      ciLower: pooledSummary.ci_lower,
      ciUpper: pooledSummary.ci_upper,
      completenessEstimate: pooledSummary.completeness_estimate ?? 1,
      selectedModel: pooledSummary.selected_model,
    })
  }

  return out
}
