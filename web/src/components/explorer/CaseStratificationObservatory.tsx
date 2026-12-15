import { useCallback, useEffect, useMemo, useState } from 'react'
import { ApiHttpError, sonderanceApi } from '../../api/client'
import type {
  CaptureChannel,
  CaseProfileItem,
  CorpusStratificationResponse,
} from '../../api/types'
import {
  formatNumber,
  riskTierClass,
  riskTierShortLabel,
  shortenArk,
} from '../../utils/formatting'

const CAPTURE_CHANNEL_OPTIONS: ReadonlyArray<{
  value: CaptureChannel
  label: string
  shortLabel: string
}> = [
  {
    value: 'JUDICIAL_OR_COURT_RECORD',
    label: 'Judicial / Court Record',
    shortLabel: 'Judicial',
  },
  {
    value: 'POLICE_OR_ADMINISTRATIVE_LEDGER',
    label: 'Police / Administrative Ledger',
    shortLabel: 'Police Ledger',
  },
  {
    value: 'CONTEMPORANEOUS_PERIODICAL_PRESS',
    label: 'Contemporaneous Periodical Press',
    shortLabel: 'Press',
  },
  {
    value: 'GOVERNMENT_COMMISSION_OR_STATUTE',
    label: 'Government Commission / Statute',
    shortLabel: 'Commission',
  },
  {
    value: 'CIVIL_RIGHTS_ORG_OR_COMMUNITY_INTAKE',
    label: 'Civil Rights Org / Community Intake',
    shortLabel: 'Community Intake',
  },
  {
    value: 'RETROSPECTIVE_ORAL_HISTORY_OR_MONOGRAPH',
    label: 'Retrospective Oral History / Monograph',
    shortLabel: 'Oral History',
  },
]

const DEFAULT_MSE_CHANNELS: CaptureChannel[] = [
  'JUDICIAL_OR_COURT_RECORD',
  'CONTEMPORANEOUS_PERIODICAL_PRESS',
  'GOVERNMENT_COMMISSION_OR_STATUTE',
]

const PAGE_SIZE = 10

function formatEnumLabel(raw: string): string {
  return raw
    .replace(/^S([0-3])_/, 'S$1 ')
    .toLowerCase()
    .replace(/_/g, ' ')
    .replace(/\b\w/g, (ch) => ch.toUpperCase())
}

function observabilityToneClass(status: string): string {
  if (status === 'OBSERVED_VERIFIED') return 'epistemic-tag status-corroborated'
  if (status === 'OBSERVED_PARTIAL_OR_UNCERTAIN') return 'epistemic-tag status-prussian'
  if (status === 'REDACTED_BY_LAW_OR_ETHICS') return 'epistemic-tag status-r3'
  if (status === 'UNOBSERVED_MISSING') return 'epistemic-tag status-contested'
  return 'epistemic-tag'
}

interface HorizontalDistributionSvgProps {
  title: string
  counts: Record<string, number>
  total: number
  accentFill: string
  testId: string
}

function HorizontalDistributionSvg({
  title,
  counts,
  total,
  accentFill,
  testId,
}: HorizontalDistributionSvgProps) {
  const entries = useMemo(
    () =>
      Object.entries(counts)
        .filter(([, n]) => n > 0)
        .sort((a, b) => b[1] - a[1]),
    [counts],
  )
  const maxVal = Math.max(1, ...entries.map(([, n]) => n))
  const width = 560
  const leftPad = 216
  const barMaxW = 246
  const rowH = 28
  const padTop = 14
  const padBottom = 20
  const height = Math.max(88, padTop + entries.length * rowH + padBottom)

  return (
    <div className="chart-svg-wrap" style={{ marginBottom: 0 }}>
      <svg
        key={`${testId}-${entries.length}`}
        className="chart-svg"
        viewBox={`0 0 ${width} ${height}`}
        style={{ aspectRatio: `${width} / ${height}` }}
        role="img"
        aria-label={title}
        data-testid={testId}
      >
        <title>{title}</title>
        {entries.map(([key, count], idx) => {
          const y = padTop + idx * rowH
          const barW = Math.max(3, (count / maxVal) * barMaxW)
          const pct = total > 0 ? Math.round((count / total) * 100) : 0
          const fullLabel = formatEnumLabel(key)
          const label =
            fullLabel.length > 31 ? `${fullLabel.slice(0, 29)}…` : fullLabel
          return (
            <g key={key}>
              <text
                x={leftPad - 10}
                y={y + 14}
                textAnchor="end"
                fontSize="11"
                fill="var(--ink)"
              >
                <title>{fullLabel}</title>
                {label}
              </text>
              <rect
                x={leftPad}
                y={y + 3}
                width={barW}
                height={14}
                rx={2}
                fill={accentFill}
                fillOpacity={0.84}
              />
              <text
                x={leftPad + barW + 8}
                y={y + 14}
                fontSize="10.5"
                className="mono"
                fill="var(--grey)"
              >
                {count} ({pct}%)
              </text>
            </g>
          )
        })}
      </svg>
    </div>
  )
}

interface CaseStratificationObservatoryProps {
  editionReadyVersion?: number
  onInspectArk: (arkId: string) => void
  defaultExpanded?: boolean
}

export function CaseStratificationObservatory({
  editionReadyVersion = 0,
  onInspectArk,
  defaultExpanded = false,
}: CaseStratificationObservatoryProps) {
  const [selectedChannels, setSelectedChannels] =
    useState<CaptureChannel[]>(DEFAULT_MSE_CHANNELS)
  const [stratification, setStratification] =
    useState<CorpusStratificationResponse | null>(null)
  const [loadedStratKey, setLoadedStratKey] = useState<string>('')
  const [stratError, setStratError] = useState<string | null>(null)
  const [distributionView, setDistributionView] = useState<
    'missingness' | 'salience' | 'harms'
  >('missingness')

  // Case profile directory filters & pagination
  const [scaleFilter, setScaleFilter] = useState<string>('')
  const [harmFilter, setHarmFilter] = useState<string>('')
  const [legalFilter, setLegalFilter] = useState<string>('')
  const [missingnessFilter, setMissingnessFilter] = useState<string>('')
  const [r3Filter, setR3Filter] = useState<'all' | 'true' | 'false'>('all')
  const [pageOffset, setPageOffset] = useState<number>(0)

  const [profiles, setProfiles] = useState<CaseProfileItem[]>([])
  const [totalMatching, setTotalMatching] = useState<number>(0)
  const [loadedProfilesKey, setLoadedProfilesKey] = useState<string>('')
  const [expandedProfileId, setExpandedProfileId] = useState<string | null>(null)

  const stratQueryKey = `${editionReadyVersion}|${selectedChannels.join(',')}`
  const stratLoading = loadedStratKey !== stratQueryKey

  const profilesQueryKey = `${editionReadyVersion}|${scaleFilter}|${harmFilter}|${legalFilter}|${missingnessFilter}|${r3Filter}|${pageOffset}`
  const profilesLoading = loadedProfilesKey !== profilesQueryKey

  // Live fetch of corpus stratification & interactive 2-/3-channel HRDAG MSE projection
  useEffect(() => {
    let cancelled = false
    void sonderanceApi
      .getCaseStratification(selectedChannels)
      .then((res) => {
        if (cancelled) return
        if (
          res &&
          typeof res.total_cases === 'number' &&
          typeof res.scale_stratum_shannon_evenness === 'number' &&
          typeof res.scale_stratum_hhi === 'number' &&
          typeof res.media_salience_shannon_evenness === 'number' &&
          typeof res.mean_observed_dimension_ratio === 'number' &&
          typeof res.mean_uncertainty_entropy_bits === 'number'
        ) {
          setStratification(res)
          setStratError(null)
        } else {
          setStratification(null)
        }
        setLoadedStratKey(stratQueryKey)
      })
      .catch((err: unknown) => {
        if (cancelled) return
        setStratError(
          err instanceof ApiHttpError
            ? `${err.code}: ${err.message}`
            : 'Unable to load corpus stratification diagnostics.',
        )
        setLoadedStratKey(stratQueryKey)
      })
    return () => {
      cancelled = true
    }
  }, [selectedChannels, stratQueryKey])

  // Live fetch of filtered, paginated case classification profiles
  const loadProfiles = useCallback(async () => {
    try {
      const res = await sonderanceApi.listCaseProfiles({
        scale_stratum: scaleFilter || undefined,
        harm_mechanism: harmFilter || undefined,
        legal_track_posture: legalFilter || undefined,
        missingness_regime: missingnessFilter || undefined,
        has_r3_envelope:
          r3Filter === 'all' ? undefined : r3Filter === 'true',
        limit: PAGE_SIZE,
        offset: pageOffset,
      })
      if (res && Array.isArray(res.items)) {
        setProfiles(res.items)
        setTotalMatching(
          typeof res.total_matching === 'number'
            ? res.total_matching
            : res.items.length,
        )
      }
      setLoadedProfilesKey(profilesQueryKey)
    } catch {
      // Keep previous profiles visible on transient error
    }
  }, [
    scaleFilter,
    harmFilter,
    legalFilter,
    missingnessFilter,
    r3Filter,
    pageOffset,
    profilesQueryKey,
  ])

  useEffect(() => {
    let cancelled = false
    void sonderanceApi
      .listCaseProfiles({
        scale_stratum: scaleFilter || undefined,
        harm_mechanism: harmFilter || undefined,
        legal_track_posture: legalFilter || undefined,
        missingness_regime: missingnessFilter || undefined,
        has_r3_envelope:
          r3Filter === 'all' ? undefined : r3Filter === 'true',
        limit: PAGE_SIZE,
        offset: pageOffset,
      })
      .then((res) => {
        if (cancelled) return
        if (res && Array.isArray(res.items)) {
          setProfiles(res.items)
          setTotalMatching(
            typeof res.total_matching === 'number'
              ? res.total_matching
              : res.items.length,
          )
        }
        setLoadedProfilesKey(profilesQueryKey)
      })
      .catch(() => {
        if (!cancelled) setLoadedProfilesKey(profilesQueryKey)
      })
    return () => {
      cancelled = true
    }
  }, [
    scaleFilter,
    harmFilter,
    legalFilter,
    missingnessFilter,
    r3Filter,
    pageOffset,
    profilesQueryKey,
  ])

  const toggleChannel = (ch: CaptureChannel) => {
    setSelectedChannels((prev) => {
      if (prev.includes(ch)) {
        if (prev.length <= 2) return prev
        return prev.filter((item) => item !== ch)
      }
      if (prev.length >= 3) return prev
      return [...prev, ch]
    })
  }

  const resetFilters = () => {
    setScaleFilter('')
    setHarmFilter('')
    setLegalFilter('')
    setMissingnessFilter('')
    setR3Filter('all')
    setPageOffset(0)
  }

  const scaleOptions = useMemo(
    () => Object.keys(stratification?.scale_stratum_counts ?? {}),
    [stratification],
  )
  const harmOptions = useMemo(
    () => Object.keys(stratification?.harm_mechanism_counts ?? {}),
    [stratification],
  )
  const legalOptions = useMemo(
    () => Object.keys(stratification?.legal_track_posture_counts ?? {}),
    [stratification],
  )
  const missingnessOptions = useMemo(
    () => Object.keys(stratification?.missingness_regime_counts ?? {}),
    [stratification],
  )

  const mseProj = stratification?.mse_dark_figure_projection ?? null
  const nonLethalPct = stratification
    ? Math.round(stratification.non_lethal_case_share * 1000) / 10
    : 0
  const lethalPct = Math.round((100 - nonLethalPct) * 10) / 10
  const s3Pct = stratification
    ? Math.round(stratification.s3_landmark_share * 1000) / 10
    : 0
  const currentPage = Math.floor(pageOffset / PAGE_SIZE) + 1
  const totalPages = Math.max(1, Math.ceil(totalMatching / PAGE_SIZE))

  return (
    <section
      className="folio-panel"
      data-testid="stratification-observatory-panel"
      aria-labelledby="stratification-observatory-heading"
    >
      <div className="folio-header-row">
        <div>
          <h2
            id="stratification-observatory-heading"
            style={{ margin: 0, fontWeight: 400 }}
          >
            Case Stratification &amp; Anti-Headline-Bias Observatory
          </h2>
          <div className="chart-subtitle">
            Multi-factor corpus coverage across scale strata, lethal versus non-lethal harm
            mechanisms, archival missingness regimes, and interactive HRDAG capture-recapture
          </div>
        </div>
        {stratification && (
          <span
            className={
              stratification.headline_bias_warning
                ? 'epistemic-tag status-contested'
                : 'epistemic-tag status-corroborated'
            }
            data-testid="headline-bias-badge"
          >
            {stratification.headline_bias_warning
              ? `Headline-Bias Warning (S3 ${s3Pct}%)`
              : `Anti-Headline-Bias Guard Passed (S3 ${s3Pct}%)`}
          </span>
        )}
      </div>

      {stratError && (
        <div className="structured-alert" role="alert">
          {stratError}
        </div>
      )}

      {stratLoading && !stratification ? (
        <div className="folio-panel-subtle" role="status">
          Loading corpus stratification and capture-recapture diagnostics…
        </div>
      ) : stratification && stratification.total_cases === 0 ? (
        <div className="folio-panel-subtle">
          No stratified case classification profiles are indexed yet on this instance.
        </div>
      ) : stratification ? (
        <>
          {/* Calm Editorial Summary Table Strip (Zero BI Card Grid Clutter) */}
          <div
            className="folio-panel-subtle"
            style={{ overflowX: 'auto', marginBottom: '1rem' }}
          >
            <table aria-label="Corpus stratification audit summary">
              <thead>
                <tr>
                  <th>Stratified Profiles</th>
                  <th>Scale Evenness (J / HHI)</th>
                  <th>Salience Evenness (J / S3)</th>
                  <th>Non-Lethal / Lethal Balance</th>
                  <th>12-Slot Completeness &amp; Entropy</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <td className="mono" data-testid="stratification-total-cases">
                    {stratification.total_cases} active cases
                  </td>
                  <td className="mono">
                    J = {stratification.scale_stratum_shannon_evenness.toFixed(3)} (HHI{' '}
                    {stratification.scale_stratum_hhi.toFixed(3)})
                  </td>
                  <td className="mono">
                    J = {stratification.media_salience_shannon_evenness.toFixed(3)} ({s3Pct}% S3)
                  </td>
                  <td className="mono">
                    {nonLethalPct}% non-lethal / {lethalPct}% lethal
                  </td>
                  <td className="mono">
                    {(stratification.mean_observed_dimension_ratio * 100).toFixed(1)}% observed (
                    {stratification.mean_uncertainty_entropy_bits.toFixed(2)} bits)
                  </td>
                </tr>
              </tbody>
            </table>
          </div>

          {/* Distribution Charts: Scale Strata alongside Missingness / Salience / Harms */}
          <div className="two-col-grid" style={{ marginBottom: '1rem' }}>
            <div>
              <h3 style={{ margin: '0 0 0.45rem', fontWeight: 400 }}>
                Scale &amp; Scope Strata (6 Tiers)
              </h3>
              <HorizontalDistributionSvg
                title="Distribution of stratified cases across six scale strata"
                counts={stratification.scale_stratum_counts}
                total={stratification.total_cases}
                accentFill="var(--signal-prussian)"
                testId="stratification-scale-svg"
              />
            </div>

            <div>
              <div
                style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  flexWrap: 'wrap',
                  gap: '0.4rem',
                  marginBottom: '0.45rem',
                }}
              >
                <h3 style={{ margin: 0, fontWeight: 400 }}>
                  {distributionView === 'missingness'
                    ? 'Missingness & Redaction Regimes'
                    : distributionView === 'salience'
                      ? 'Media Salience Tiers'
                      : 'Harm & Institutional Mechanisms'}
                </h3>
                <div role="group" aria-label="Secondary distribution facet" style={{ display: 'flex', gap: '0.25rem' }}>
                  <button
                    type="button"
                    className={
                      distributionView === 'missingness'
                        ? 'btn btn-primary btn-compact'
                        : 'btn btn-compact'
                    }
                    onClick={() => setDistributionView('missingness')}
                  >
                    Missingness
                  </button>
                  <button
                    type="button"
                    className={
                      distributionView === 'salience'
                        ? 'btn btn-primary btn-compact'
                        : 'btn btn-compact'
                    }
                    onClick={() => setDistributionView('salience')}
                  >
                    Salience
                  </button>
                  <button
                    type="button"
                    className={
                      distributionView === 'harms'
                        ? 'btn btn-primary btn-compact'
                        : 'btn btn-compact'
                    }
                    onClick={() => setDistributionView('harms')}
                  >
                    Harms
                  </button>
                </div>
              </div>
              <HorizontalDistributionSvg
                title={`Distribution of stratified cases by ${distributionView}`}
                counts={
                  distributionView === 'missingness'
                    ? stratification.missingness_regime_counts
                    : distributionView === 'salience'
                      ? stratification.media_salience_tier_counts
                      : stratification.harm_mechanism_counts
                }
                total={stratification.total_cases}
                accentFill="var(--signal-amber)"
                testId="stratification-secondary-svg"
              />
            </div>
          </div>

          {/* Interactive 2- or 3-Channel HRDAG MSE Dark-Figure Projection */}
          <div
            className="folio-panel-subtle"
            data-testid="stratification-mse-panel"
            style={{ marginBottom: '1rem' }}
          >
            <div
              style={{
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'baseline',
                flexWrap: 'wrap',
                gap: '0.5rem',
                marginBottom: '0.6rem',
              }}
            >
              <div>
                <h3 style={{ margin: 0, fontWeight: 400 }}>
                  Interactive 2- / 3-Channel HRDAG MSE Dark-Figure Projection
                </h3>
                <div className="chart-subtitle">
                  Select 2 or 3 independent evidentiary capture lists to re-estimate catalog
                  unobserved prevalence live via <code>/api/v1/cases/stratification</code>
                </div>
              </div>
              <span className="epistemic-tag status-prussian">
                {selectedChannels.length} of 2–3 lists active
              </span>
            </div>

            <fieldset
              style={{
                border: 'none',
                padding: 0,
                margin: '0 0 0.75rem',
                display: 'grid',
                gridTemplateColumns: 'repeat(auto-fit, minmax(230px, 1fr))',
                gap: '0.45rem 0.9rem',
              }}
            >
              <legend className="sr-only">
                Select 2 or 3 evidentiary capture channels for HRDAG MSE projection
              </legend>
              {CAPTURE_CHANNEL_OPTIONS.map((opt) => {
                const checked = selectedChannels.includes(opt.value)
                const disabled =
                  (checked && selectedChannels.length <= 2) ||
                  (!checked && selectedChannels.length >= 3)
                const channelCount =
                  stratification.capture_channel_counts[opt.value] ?? 0
                return (
                  <label
                    key={opt.value}
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      gap: '0.45rem',
                      fontSize: '0.82rem',
                      color: disabled && !checked ? 'var(--grey)' : 'var(--ink)',
                      cursor: disabled ? 'not-allowed' : 'pointer',
                    }}
                  >
                    <input
                      type="checkbox"
                      data-testid={`mse-channel-checkbox-${opt.value}`}
                      checked={checked}
                      disabled={disabled}
                      onChange={() => toggleChannel(opt.value)}
                    />
                    <span>
                      {opt.label}{' '}
                      <span className="mono" style={{ fontSize: '0.73rem', color: 'var(--grey)' }}>
                        ({channelCount})
                      </span>
                    </span>
                  </label>
                )
              })}
            </fieldset>

            {stratLoading ? (
              <div className="mono" style={{ fontSize: '0.8rem', color: 'var(--grey)' }}>
                Re-estimating HRDAG log-linear capture-recapture model…
              </div>
            ) : mseProj && mseProj.identifiable && mseProj.result ? (
              <div data-testid="stratification-mse-result">
                {(() => {
                  const res = mseProj.result
                  const maxScale = Math.max(
                    10,
                    res.ci_upper,
                    res.total_prevalence_estimate,
                    res.n_observed,
                  ) * 1.05
                  const svgW = 700
                  const svgH = 106
                  const padL = 136
                  const padR = 186
                  const plotW = svgW - padL - padR
                  const xPos = (v: number) =>
                    padL + (Math.max(0, v) / maxScale) * plotW
                  const xObs = xPos(res.n_observed)
                  const xLo = xPos(res.ci_lower)
                  const xHi = xPos(res.ci_upper)
                  const xEst = xPos(res.total_prevalence_estimate)
                  return (
                    <>
                      <div className="chart-svg-wrap" style={{ marginBottom: '0.55rem' }}>
                        <svg
                          className="chart-svg"
                          viewBox={`0 0 ${svgW} ${svgH}`}
                          style={{ aspectRatio: `${svgW} / ${svgH}` }}
                          role="img"
                          data-testid="stratification-mse-svg"
                          aria-label={`HRDAG MSE dark-figure projection: ${res.n_observed} observed cases, estimate ${formatNumber(res.total_prevalence_estimate, 1)}, 95% confidence interval ${formatNumber(res.ci_lower, 1)} to ${formatNumber(res.ci_upper, 1)}`}
                        >
                          <title>HRDAG MSE Observed Union vs. 95% Prevalence Interval</title>
                          <line
                            x1={padL}
                            y1={18}
                            x2={padL}
                            y2={86}
                            stroke="var(--rule-strong)"
                            strokeWidth="1.2"
                          />
                          <text
                            x={padL - 10}
                            y={36}
                            textAnchor="end"
                            fontSize="11"
                            fill="var(--ink)"
                          >
                            Observed Union
                          </text>
                          <rect
                            x={padL}
                            y={24}
                            width={Math.max(4, xObs - padL)}
                            height={18}
                            rx={2}
                            fill="var(--signal-prussian)"
                            fillOpacity={0.82}
                          />
                          <text
                            x={xObs + 10}
                            y={37}
                            textAnchor="start"
                            fontSize="10.5"
                            className="mono"
                            fill="var(--ink)"
                          >
                            {formatNumber(res.n_observed, 0)} cases
                          </text>

                          <text
                            x={padL - 10}
                            y={70}
                            textAnchor="end"
                            fontSize="11"
                            fill="var(--ink)"
                          >
                            MSE 95% Interval
                          </text>
                          <rect
                            x={xLo}
                            y={58}
                            width={Math.max(4, xHi - xLo)}
                            height={18}
                            rx={2}
                            fill="var(--wash-oxblood)"
                            stroke="var(--signal-oxblood)"
                            strokeWidth="1.5"
                          />
                          <rect
                            x={xEst - 1.5}
                            y={54}
                            width={3}
                            height={26}
                            fill="var(--signal-oxblood)"
                          />
                          <text
                            x={Math.max(xHi, xEst) + 10}
                            y={71}
                            textAnchor="start"
                            fontSize="10.5"
                            className="mono"
                            fill="var(--signal-oxblood)"
                          >
                            est. {formatNumber(res.total_prevalence_estimate, 1)} [
                            {formatNumber(res.ci_lower, 1)}, {formatNumber(res.ci_upper, 1)}]
                          </text>
                        </svg>
                      </div>
                      <div
                        className="mono"
                        style={{
                          fontSize: '0.76rem',
                          color: 'var(--ink-secondary)',
                          display: 'flex',
                          flexWrap: 'wrap',
                          gap: '0.5rem 1.25rem',
                        }}
                      >
                        <span>Observed union: {formatNumber(res.n_observed, 0)}</span>
                        <span>
                          Estimated total: {formatNumber(res.total_prevalence_estimate, 1)} (dark
                          figure {formatNumber(res.dark_figure_estimate, 1)})
                        </span>
                        <span>
                          95% CI: [{formatNumber(res.ci_lower, 1)}, {formatNumber(res.ci_upper, 1)}]
                        </span>
                        <span>
                          Capture completeness: {(res.completeness_estimate * 100).toFixed(1)}%
                        </span>
                        <span>
                          Model ({res.selection_criterion}): {res.selected_model}
                        </span>
                      </div>
                    </>
                  )
                })()}
              </div>
            ) : mseProj ? (
              <div
                className="structured-alert"
                role="status"
                data-testid="stratification-mse-abstention"
                style={{ marginBottom: 0 }}
              >
                <strong>Fienberg–Rinaldo Sparsity Abstention:</strong>{' '}
                {mseProj.reason ??
                  'Selected channel combination is too sparse for identifiable log-linear MSE.'}
              </div>
            ) : null}
          </div>

          {/* Progressive Disclosure: Filterable & Paginated Case Profile Directory */}
          <details
            open={defaultExpanded}
            data-testid="case-profiles-directory"
            style={{
              borderTop: '1px solid var(--rule)',
              paddingTop: '0.85rem',
            }}
          >
            <summary
              style={{
                cursor: 'pointer',
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                flexWrap: 'wrap',
                gap: '0.5rem',
                fontWeight: 400,
                fontSize: '1.02rem',
              }}
            >
              <span>
                Filterable Case Classification Profiles ({totalMatching} matching of{' '}
                {stratification.total_cases})
              </span>
              <span className="epistemic-tag">
                12-Slot Observability &amp; Clickable ARK Provenance
              </span>
            </summary>

            <div
              style={{
                display: 'grid',
                gridTemplateColumns: 'repeat(auto-fit, minmax(185px, 1fr))',
                gap: '0.6rem',
                margin: '0.85rem 0',
                alignItems: 'end',
              }}
            >
              <label className="field-label" htmlFor="obs-scale-filter">
                <span>Scale Stratum</span>
                <select
                  id="obs-scale-filter"
                  data-testid="obs-scale-filter"
                  value={scaleFilter}
                  onChange={(e) => {
                    setScaleFilter(e.target.value)
                    setPageOffset(0)
                  }}
                >
                  <option value="">All scale strata</option>
                  {scaleOptions.map((opt) => (
                    <option key={opt} value={opt}>
                      {formatEnumLabel(opt)}
                    </option>
                  ))}
                </select>
              </label>

              <label className="field-label" htmlFor="obs-harm-filter">
                <span>Harm Mechanism</span>
                <select
                  id="obs-harm-filter"
                  data-testid="obs-harm-filter"
                  value={harmFilter}
                  onChange={(e) => {
                    setHarmFilter(e.target.value)
                    setPageOffset(0)
                  }}
                >
                  <option value="">All harm mechanisms</option>
                  {harmOptions.map((opt) => (
                    <option key={opt} value={opt}>
                      {formatEnumLabel(opt)}
                    </option>
                  ))}
                </select>
              </label>

              <label className="field-label" htmlFor="obs-legal-filter">
                <span>Legal Track Posture</span>
                <select
                  id="obs-legal-filter"
                  data-testid="obs-legal-filter"
                  value={legalFilter}
                  onChange={(e) => {
                    setLegalFilter(e.target.value)
                    setPageOffset(0)
                  }}
                >
                  <option value="">All legal tracks</option>
                  {legalOptions.map((opt) => (
                    <option key={opt} value={opt}>
                      {formatEnumLabel(opt)}
                    </option>
                  ))}
                </select>
              </label>

              <label className="field-label" htmlFor="obs-missingness-filter">
                <span>Missingness Regime</span>
                <select
                  id="obs-missingness-filter"
                  data-testid="obs-missingness-filter"
                  value={missingnessFilter}
                  onChange={(e) => {
                    setMissingnessFilter(e.target.value)
                    setPageOffset(0)
                  }}
                >
                  <option value="">All missingness regimes</option>
                  {missingnessOptions.map((opt) => (
                    <option key={opt} value={opt}>
                      {formatEnumLabel(opt)}
                    </option>
                  ))}
                </select>
              </label>

              <label className="field-label" htmlFor="obs-r3-filter">
                <span>R3 Firewall Envelope</span>
                <select
                  id="obs-r3-filter"
                  data-testid="obs-r3-filter"
                  value={r3Filter}
                  onChange={(e) => {
                    setR3Filter(e.target.value as 'all' | 'true' | 'false')
                    setPageOffset(0)
                  }}
                >
                  <option value="all">All cases (Historical + R3)</option>
                  <option value="true">R3 Firewall Cases Only</option>
                  <option value="false">Non-R3 Historical Cases Only</option>
                </select>
              </label>

              <div style={{ display: 'flex', gap: '0.4rem' }}>
                <button
                  type="button"
                  className="btn btn-compact"
                  onClick={resetFilters}
                >
                  Reset Filters
                </button>
                <button
                  type="button"
                  className="btn btn-compact"
                  onClick={() => void loadProfiles()}
                >
                  Refresh
                </button>
              </div>
            </div>

            {profilesLoading ? (
              <div className="folio-panel-subtle" role="status">
                Filtering stratified case profiles…
              </div>
            ) : profiles.length === 0 ? (
              <div className="folio-panel-subtle">
                No case profiles match the current stratification filters.
              </div>
            ) : (
              <>
                <div style={{ display: 'flex', flexDirection: 'column', gap: '0.6rem' }}>
                  {profiles.map((prof) => {
                    const isOpen = expandedProfileId === prof.id
                    return (
                      <article
                        key={prof.id}
                        className="folio-panel-subtle"
                        data-testid="case-profile-row"
                        style={{ marginBottom: 0 }}
                      >
                        <div
                          style={{
                            display: 'flex',
                            justifyContent: 'space-between',
                            alignItems: 'flex-start',
                            flexWrap: 'wrap',
                            gap: '0.45rem',
                          }}
                        >
                          <div>
                            <div style={{ fontWeight: 500, fontSize: '0.95rem' }}>
                              {prof.event_label}
                            </div>
                            <div
                              style={{
                                display: 'flex',
                                flexWrap: 'wrap',
                                gap: '0.35rem',
                                marginTop: '0.3rem',
                              }}
                            >
                              <span className={riskTierClass(prof.risk_tier)}>
                                {riskTierShortLabel(prof.risk_tier)}
                              </span>
                              <span className="epistemic-tag status-prussian">
                                {formatEnumLabel(prof.scale_stratum)}
                              </span>
                              <span className="epistemic-tag">
                                {formatEnumLabel(prof.media_salience_tier)}
                              </span>
                              <span className="epistemic-tag">
                                {formatEnumLabel(prof.missingness_regime)}
                              </span>
                              {prof.has_r3_envelope && (
                                <span className="epistemic-tag status-r3">
                                  R3 Firewall (
                                  {prof.bias_motive_established_in_law
                                    ? 'Bias Established'
                                    : 'Unadjudicated / Non-Bias'}
                                  )
                                </span>
                              )}
                            </div>
                          </div>

                          <div
                            style={{
                              display: 'flex',
                              flexWrap: 'wrap',
                              gap: '0.35rem',
                              alignItems: 'center',
                            }}
                          >
                            <span
                              className="mono"
                              style={{ fontSize: '0.75rem', color: 'var(--grey)' }}
                            >
                              Obs {(prof.observed_dimension_ratio * 100).toFixed(0)}% (H=
                              {prof.record_uncertainty_entropy_bits.toFixed(1)}b)
                            </span>
                            <button
                              type="button"
                              className="citation-badge"
                              data-testid="case-profile-ark-btn"
                              onClick={() => onInspectArk(prof.ark_id)}
                            >
                              Profile {shortenArk(prof.ark_id)}
                            </button>
                            <button
                              type="button"
                              className="citation-badge witness-span"
                              data-testid="case-event-ark-btn"
                              onClick={() => onInspectArk(prof.event_ark_id)}
                            >
                              Event {shortenArk(prof.event_ark_id)}
                            </button>
                            <button
                              type="button"
                              className="btn btn-compact"
                              aria-expanded={isOpen}
                              onClick={() =>
                                setExpandedProfileId(isOpen ? null : prof.id)
                              }
                            >
                              {isOpen ? 'Hide 12 Slots' : '12-Slot Audit'}
                            </button>
                          </div>
                        </div>

                        {isOpen && (
                          <div
                            style={{
                              marginTop: '0.7rem',
                              paddingTop: '0.65rem',
                              borderTop: '1px solid var(--rule-subtle)',
                              fontSize: '0.84rem',
                            }}
                          >
                            <p
                              style={{
                                margin: '0 0 0.55rem',
                                color: 'var(--ink-secondary)',
                              }}
                            >
                              {prof.scope_and_completeness_note}
                            </p>
                            <div
                              className="mono"
                              style={{
                                fontSize: '0.74rem',
                                color: 'var(--grey)',
                                marginBottom: '0.55rem',
                              }}
                            >
                              Legal Track: {formatEnumLabel(prof.legal_track_posture)} | Setting:{' '}
                              {formatEnumLabel(prof.primary_setting_domain)} | Capture Signature:{' '}
                              <code>{prof.capture_signature}</code>
                              {prof.affected_persons_lower !== null ||
                              prof.affected_persons_upper !== null
                                ? ` | Affected Bounds: [${prof.affected_persons_lower ?? '?'}, ${prof.affected_persons_upper ?? '?'}]`
                                : ''}
                            </div>
                            <div
                              style={{
                                display: 'flex',
                                flexWrap: 'wrap',
                                gap: '0.32rem',
                              }}
                            >
                              {Object.entries(prof.field_observability).map(
                                ([slot, st]) => (
                                  <span
                                    key={slot}
                                    className={observabilityToneClass(st)}
                                  >
                                    {slot.replace(/_/g, ' ')}: {formatEnumLabel(st)}
                                  </span>
                                ),
                              )}
                            </div>
                          </div>
                        )}
                      </article>
                    )
                  })}
                </div>

                {/* Pagination Bar */}
                <div
                  style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    flexWrap: 'wrap',
                    gap: '0.5rem',
                    marginTop: '0.75rem',
                  }}
                >
                  <span
                    className="mono"
                    style={{ fontSize: '0.76rem', color: 'var(--grey)' }}
                  >
                    Showing {pageOffset + 1}–
                    {Math.min(pageOffset + profiles.length, totalMatching)} of{' '}
                    {totalMatching} profiles (Page {currentPage} of {totalPages})
                  </span>
                  <div style={{ display: 'flex', gap: '0.4rem' }}>
                    <button
                      type="button"
                      className="btn btn-compact"
                      disabled={pageOffset === 0}
                      onClick={() =>
                        setPageOffset((prev) => Math.max(0, prev - PAGE_SIZE))
                      }
                    >
                      Previous
                    </button>
                    <button
                      type="button"
                      className="btn btn-compact"
                      disabled={pageOffset + PAGE_SIZE >= totalMatching}
                      onClick={() => setPageOffset((prev) => prev + PAGE_SIZE)}
                    >
                      Next
                    </button>
                  </div>
                </div>
              </>
            )}
          </details>
        </>
      ) : null}
    </section>
  )
}
