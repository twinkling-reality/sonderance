import { useEffect, useMemo, useState } from 'react'
import { ApiHttpError, sonderanceApi } from '../../api/client'
import type {
  ForecastRegistrationResponse,
  SpatialCrosswalkItem,
} from '../../api/types'
import { formatNumber, shortenArk, shortenHash } from '../../utils/formatting'

interface CrosswalksAndScoringPanelsProps {
  forecasts: ForecastRegistrationResponse[]
  onInspectArk: (arkId: string) => void
  onForecastScored: () => Promise<void>
}

export function CrosswalksAndScoringPanels({
  forecasts,
  onInspectArk,
  onForecastScored,
}: CrosswalksAndScoringPanelsProps) {
  const [crosswalks, setCrosswalks] = useState<SpatialCrosswalkItem[]>([])
  const [selectedCrosswalkId, setSelectedCrosswalkId] = useState<string>('')
  const [sampleSourceCount, setSampleSourceCount] = useState<number>(100)

  const [selectedForecastId, setSelectedForecastId] = useState<string>('')
  const [realizedInputOverride, setRealizedInputOverride] = useState<
    string | null
  >(null)
  const [scoringBusy, setScoringBusy] = useState<boolean>(false)
  const [scoreNotice, setScoreNotice] = useState<{
    kind: 'success' | 'error'
    text: string
  } | null>(null)

  useEffect(() => {
    let cancelled = false
    void sonderanceApi
      .listCrosswalks()
      .then((res) => {
        if (cancelled) return
        setCrosswalks(res.items)
        if (res.items.length > 0) {
          setSelectedCrosswalkId((prev) => prev || res.items[0].id)
        }
      })
      .catch(() => {
        // Non-fatal in isolated mock tests
      })
    return () => {
      cancelled = true
    }
  }, [])

  const scorableForecasts = useMemo(
    () =>
      forecasts.filter(
        (fc) =>
          fc.forecast_intervals.length > 0 ||
          fc.manski_bounds_fallback.length > 0,
      ),
    [forecasts],
  )

  const activeForecast = useMemo(
    () =>
      scorableForecasts.find((f) => f.id === selectedForecastId) ??
      scorableForecasts.find((f) => f.eligibility_gate_passed) ??
      scorableForecasts[0] ??
      null,
    [scorableForecasts, selectedForecastId],
  )

  const defaultRealizedInput = useMemo(() => {
    if (!activeForecast) return ''
    if (activeForecast.forecast_intervals.length > 0) {
      return activeForecast.forecast_intervals
        .map((iv) => Number(iv.q50).toFixed(1))
        .join(', ')
    }
    if (activeForecast.manski_bounds_fallback.length > 0) {
      return activeForecast.manski_bounds_fallback
        .map((b) => ((b.bound_lower + b.bound_upper) / 2).toFixed(1))
        .join(', ')
    }
    return ''
  }, [activeForecast])

  const realizedInput = realizedInputOverride ?? defaultRealizedInput

  const activeCrosswalk = useMemo(
    () =>
      crosswalks.find((xw) => xw.id === selectedCrosswalkId) ??
      crosswalks[0] ??
      null,
    [crosswalks, selectedCrosswalkId],
  )

  // Live mass-conservation preview: allocating sampleSourceCount equally to each unique source unit
  const harmonizationPreview = useMemo(() => {
    if (!activeCrosswalk || activeCrosswalk.weights.length === 0) return null
    const sourceUnits = new Set<string>()
    const targetTotals = new Map<
      string,
      { label: string; allocated: number }
    >()
    for (const w of activeCrosswalk.weights) {
      sourceUnits.add(w.source_unit_code)
      const prev = targetTotals.get(w.target_unit_code) ?? {
        label: w.target_unit_label ?? w.target_unit_code,
        allocated: 0,
      }
      prev.allocated += sampleSourceCount * w.allocation_weight
      targetTotals.set(w.target_unit_code, prev)
    }
    const upstreamTotal = sourceUnits.size * sampleSourceCount
    const harmonizedRows = Array.from(targetTotals.entries()).map(
      ([code, info]) => ({
        code,
        label: info.label,
        allocated: info.allocated,
      }),
    )
    const downstreamTotal = harmonizedRows.reduce(
      (acc, r) => acc + r.allocated,
      0,
    )
    return {
      sourceUnitCount: sourceUnits.size,
      upstreamTotal,
      downstreamTotal,
      massDelta: Math.abs(downstreamTotal - upstreamTotal),
      rows: harmonizedRows,
    }
  }, [activeCrosswalk, sampleSourceCount])

  const handleScoreSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!activeForecast) return
    const values = realizedInput
      .split(',')
      .map((tok) => Number(tok.trim()))
      .filter((n) => Number.isFinite(n))
    if (values.length === 0) {
      setScoreNotice({
        kind: 'error',
        text: 'Provide comma-separated numeric realized outcomes matching the forecast horizon.',
      })
      return
    }
    setScoringBusy(true)
    setScoreNotice(null)
    try {
      const res = await sonderanceApi.scoreForecast(activeForecast.id, values)
      const ev = res.realized_evaluation ?? {}
      const status = String(ev.status ?? 'SCORED')
      const crps =
        typeof ev.mean_crps === 'number'
          ? ` mean CRPS = ${formatNumber(ev.mean_crps, 3)}`
          : typeof ev.bounds_inclusion_rate === 'number'
            ? ` bounds inclusion = ${(ev.bounds_inclusion_rate * 100).toFixed(1)}%`
            : ''
      setScoreNotice({
        kind: 'success',
        text: `Scored ${shortenArk(res.ark_id)}: ${status}.${crps}`,
      })
      await onForecastScored()
    } catch (err: unknown) {
      setScoreNotice({
        kind: 'error',
        text:
          err instanceof ApiHttpError
            ? `${err.code}: ${err.message}`
            : 'Forecast scoring failed.',
      })
    } finally {
      setScoringBusy(false)
    }
  }

  return (
    <div className="two-col-grid" style={{ marginTop: '1.5rem' }}>
      {/* Spatial Boundary Crosswalk Registry & Harmonization Preview */}
      <div className="folio-panel" data-testid="crosswalks-panel">
        <div className="folio-header-row">
          <div>
            <h3 style={{ margin: 0, fontWeight: 400 }}>
              Boundary Crosswalk Registry ({crosswalks.length})
            </h3>
            <div className="chart-subtitle">
              CT-2022 planning-region transition and historical county mass-conserving reallocation weights
            </div>
          </div>
          <span className="epistemic-tag">/api/v1/dynamics/crosswalks</span>
        </div>

        {crosswalks.length === 0 ? (
          <p style={{ fontSize: '0.86rem', color: 'var(--grey)', margin: 0 }}>
            No spatial crosswalks registered yet. Run full catalog seeding to load the CT-2022 and historical boundary crosswalks.
          </p>
        ) : (
          <>
            <label
              className="field-label"
              htmlFor="crosswalk-selector"
              style={{ marginBottom: '0.7rem' }}
            >
              <span>Inspect Registered Boundary Crosswalk</span>
              <select
                id="crosswalk-selector"
                value={activeCrosswalk?.id ?? ''}
                onChange={(e) => setSelectedCrosswalkId(e.target.value)}
              >
                {crosswalks.map((xw) => (
                  <option key={xw.id} value={xw.id}>
                    {xw.title} ({xw.weight_count} edges, {xw.valid_edtf})
                  </option>
                ))}
              </select>
            </label>

            {activeCrosswalk && (
              <div>
                <div
                  style={{
                    display: 'flex',
                    flexWrap: 'wrap',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    gap: '0.4rem',
                    marginBottom: '0.5rem',
                  }}
                >
                  <span className="epistemic-tag status-prussian">
                    {activeCrosswalk.source_geography_regime} →{' '}
                    {activeCrosswalk.target_geography_regime}
                  </span>
                  <button
                    type="button"
                    className="citation-badge"
                    data-testid="citation-badge"
                    onClick={() => onInspectArk(activeCrosswalk.ark_id)}
                  >
                    {shortenArk(activeCrosswalk.ark_id)}
                  </button>
                </div>

                <p
                  style={{
                    fontSize: '0.84rem',
                    color: 'var(--ink-secondary)',
                    marginTop: 0,
                    marginBottom: '0.65rem',
                  }}
                >
                  {activeCrosswalk.methodology_note}
                </p>

                {/* Interactive Mass-Conservation Harmonization Preview */}
                {harmonizationPreview && (
                  <div
                    className="folio-panel-subtle"
                    style={{ marginBottom: '0.7rem' }}
                    data-testid="crosswalk-harmonization-preview"
                  >
                    <div
                      style={{
                        display: 'flex',
                        flexWrap: 'wrap',
                        justifyContent: 'space-between',
                        alignItems: 'center',
                        gap: '0.5rem',
                        marginBottom: '0.45rem',
                      }}
                    >
                      <label
                        className="field-label"
                        htmlFor="crosswalk-sample-count-input"
                        style={{ flex: '0 1 200px' }}
                      >
                        <span>Uniform Count per Source Unit</span>
                        <input
                          id="crosswalk-sample-count-input"
                          type="number"
                          min={1}
                          max={100000}
                          value={sampleSourceCount}
                          onChange={(e) =>
                            setSampleSourceCount(
                              Math.max(1, Number(e.target.value) || 1),
                            )
                          }
                        />
                      </label>
                      <div className="mono" style={{ fontSize: '0.73rem', color: 'var(--grey)' }}>
                        Upstream ({harmonizationPreview.sourceUnitCount} units):{' '}
                        {harmonizationPreview.upstreamTotal.toFixed(1)} | Harmonized:{' '}
                        {harmonizationPreview.downstreamTotal.toFixed(1)} | Δ ={' '}
                        {harmonizationPreview.massDelta.toFixed(4)}
                      </div>
                    </div>

                    <div style={{ overflowX: 'auto', maxHeight: '160px' }}>
                      <table>
                        <thead>
                          <tr>
                            <th>Target Unit</th>
                            <th>Harmonized Mass</th>
                          </tr>
                        </thead>
                        <tbody>
                          {harmonizationPreview.rows.slice(0, 12).map((row) => (
                            <tr key={row.code}>
                              <td>
                                {row.label}{' '}
                                <span className="mono" style={{ fontSize: '0.72rem', color: 'var(--grey)' }}>
                                  ({row.code})
                                </span>
                              </td>
                              <td className="mono">{row.allocated.toFixed(2)}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                )}

                <div className="mono" style={{ fontSize: '0.72rem', color: 'var(--grey)' }}>
                  weighting: {activeCrosswalk.weighting_method}, sha256:{' '}
                  {shortenHash(activeCrosswalk.canonical_sha256, 12)}
                </div>
              </div>
            )}
          </>
        )}
      </div>

      {/* Pre-Registered Forecast Proper Scoring Rule Ledger */}
      <div className="folio-panel" data-testid="forecast-scoring-ledger">
        <div className="folio-header-row">
          <div>
            <h3 style={{ margin: 0, fontWeight: 400 }}>
              Forecast Proper Scoring Rule Ledger ({forecasts.length})
            </h3>
            <div className="chart-subtitle">
              Rolling-origin CRPS, Winkler interval scores, empirical coverage, and realized outcome scoring
            </div>
          </div>
          <span className="epistemic-tag">CRPS / Winkler</span>
        </div>

        {scoreNotice && (
          <div
            className={
              scoreNotice.kind === 'success'
                ? 'structured-alert is-success'
                : 'structured-alert'
            }
            role="alert"
            style={{ marginBottom: '0.75rem' }}
          >
            {scoreNotice.text}
          </div>
        )}

        {forecasts.length === 0 ? (
          <p style={{ fontSize: '0.86rem', color: 'var(--grey)', margin: 0 }}>
            No pre-registered forecasts available yet.
          </p>
        ) : (
          <>
            <div
              style={{
                display: 'flex',
                flexDirection: 'column',
                gap: '0.6rem',
                marginBottom: '0.85rem',
              }}
            >
              {forecasts.map((fc) => {
                const ev = fc.realized_evaluation ?? null
                const bm = fc.backtest_metrics
                const hasNumericBacktest =
                  bm !== null &&
                  typeof bm.candidate_crps === 'number' &&
                  Number.isFinite(bm.candidate_crps)
                const cov80Text =
                  bm &&
                  typeof bm.empirical_coverage_80 === 'number' &&
                  Number.isFinite(bm.empirical_coverage_80)
                    ? `${(bm.empirical_coverage_80 * 100).toFixed(0)}%`
                    : '—'
                const w95Text =
                  bm &&
                  typeof bm.winkler_95 === 'number' &&
                  Number.isFinite(bm.winkler_95)
                    ? formatNumber(bm.winkler_95, 2)
                    : '—'

                return (
                  <article
                    key={fc.id}
                    className="folio-panel-subtle"
                    style={{ marginBottom: 0, padding: '0.7rem 0.85rem' }}
                  >
                    <div
                      style={{
                        display: 'flex',
                        flexWrap: 'wrap',
                        justifyContent: 'space-between',
                        alignItems: 'flex-start',
                        gap: '0.4rem',
                        marginBottom: '0.35rem',
                      }}
                    >
                      <div style={{ fontWeight: 500, fontSize: '0.9rem', flex: '1 1 220px' }}>
                        {fc.target_quantity ?? 'Pre-registered series'}
                      </div>
                      <button
                        type="button"
                        className="citation-badge"
                        data-testid="citation-badge"
                        onClick={() => onInspectArk(fc.ark_id)}
                      >
                        {shortenArk(fc.ark_id)}
                      </button>
                    </div>

                    <div
                      style={{
                        display: 'flex',
                        flexWrap: 'wrap',
                        alignItems: 'center',
                        justifyContent: 'space-between',
                        gap: '0.4rem',
                      }}
                    >
                      <span
                        className={
                          fc.eligibility_gate_passed
                            ? 'epistemic-tag status-corroborated'
                            : 'epistemic-tag status-abstention'
                        }
                      >
                        {fc.eligibility_gate_passed
                          ? 'ELIGIBLE'
                          : fc.failed_gate_code ?? 'ABSTAINED'}
                      </span>

                      <div className="mono" style={{ fontSize: '0.73rem', color: 'var(--ink-secondary)' }}>
                        {hasNumericBacktest ? (
                          <span>
                            Backtest CRPS: {formatNumber(bm.candidate_crps, 2)}, W95:{' '}
                            {w95Text}, Cov80: {cov80Text}
                          </span>
                        ) : (
                          <span style={{ color: 'var(--grey)' }}>
                            Abstained (Manski partial bounds only)
                          </span>
                        )}
                      </div>
                    </div>

                    {ev && (
                      <div
                        className="mono"
                        style={{
                          fontSize: '0.74rem',
                          color: 'var(--signal-sage)',
                          marginTop: '0.35rem',
                        }}
                        data-testid="realized-score-readout"
                      >
                        Realized [{String(ev.status ?? 'SCORED')}]:{' '}
                        {typeof ev.mean_crps === 'number'
                          ? `CRPS=${formatNumber(ev.mean_crps, 3)}, W80=${formatNumber(Number(ev.mean_winkler_80 ?? 0), 2)}`
                          : typeof ev.bounds_inclusion_rate === 'number'
                            ? `Inclusion=${(ev.bounds_inclusion_rate * 100).toFixed(1)}%`
                            : 'Recorded'}
                      </div>
                    )}
                  </article>
                )
              })}
            </div>

            {activeForecast && (
              <form
                onSubmit={(e) => void handleScoreSubmit(e)}
                className="folio-panel-subtle"
                style={{ marginBottom: 0 }}
                data-testid="score-forecast-form"
              >
                <div className="form-grid" style={{ marginBottom: '0.55rem' }}>
                  <label className="field-label" htmlFor="score-forecast-select">
                    <span>Forecast to Score Against Realized Outcomes</span>
                    <select
                      id="score-forecast-select"
                      value={activeForecast.id}
                      onChange={(e) => {
                        setSelectedForecastId(e.target.value)
                        setRealizedInputOverride(null)
                      }}
                    >
                      {scorableForecasts.map((fc) => (
                        <option key={fc.id} value={fc.id}>
                          {fc.eligibility_gate_passed ? 'ELIGIBLE' : 'BOUNDS'} —{' '}
                          {fc.target_quantity ?? shortenArk(fc.ark_id)}
                        </option>
                      ))}
                    </select>
                  </label>

                  <label className="field-label" htmlFor="realized-values-input">
                    <span>Realized Horizon Values (comma-separated)</span>
                    <input
                      id="realized-values-input"
                      data-testid="realized-values-input"
                      type="text"
                      value={realizedInput}
                      onChange={(e) => setRealizedInputOverride(e.target.value)}
                      placeholder="e.g. 42.0, 44.5, 43.1, 45.2"
                      required
                    />
                  </label>
                </div>

                <button
                  type="submit"
                  id="submit-forecast-score-btn"
                  data-testid="submit-forecast-score-btn"
                  className="btn btn-primary btn-compact"
                  disabled={scoringBusy}
                >
                  {scoringBusy ? 'Scoring…' : 'Score Realized Outcomes'}
                </button>
              </form>
            )}
          </>
        )}
      </div>
    </div>
  )
}
