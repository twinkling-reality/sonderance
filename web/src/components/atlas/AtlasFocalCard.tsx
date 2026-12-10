import type { CaseInquiryItem } from '../../data/caseInquiries'
import type { InquiryGeoAnchor } from '../../data/inquiryGeoIndex'
import type { TreatyPolygonFeature } from '../../data/usAlbersStates'
import {
  formatNumber,
  shortenArk,
  spatialPrecisionRankAndLabel,
} from '../../utils/formatting'
import type {
  GazetteerPlacePoint,
  LisaStateUnit,
  StateCoverageDatum,
} from '../charts/AlbersSpatialMapChart'

export interface AtlasFocalSelection {
  kind: 'inquiry' | 'state' | 'treaty' | 'place'
  inquiry?: CaseInquiryItem
  anchor?: InquiryGeoAnchor
  stateAbbr?: string
  stateName?: string
  stateFips?: string
  lisa?: LisaStateUnit | null
  coverage?: StateCoverageDatum | null
  stateInquiries?: CaseInquiryItem[]
  treaty?: TreatyPolygonFeature
  place?: GazetteerPlacePoint
}

interface AtlasFocalCardProps {
  selection: AtlasFocalSelection | null
  connectedInquiries: CaseInquiryItem[]
  onOpenInquiry: (inquiry: CaseInquiryItem) => void
  onSelectInquiryPreview: (inquiry: CaseInquiryItem) => void
  onInspectArk?: (arkId: string) => void
  onClose?: () => void
}

export function AtlasFocalCard({
  selection,
  connectedInquiries,
  onOpenInquiry,
  onSelectInquiryPreview,
  onInspectArk,
}: AtlasFocalCardProps) {
  if (!selection) return null

  if (selection.kind === 'treaty' && selection.treaty) {
    const t = selection.treaty
    return (
      <div
        className="atlas-focal-body"
        data-testid="atlas-focal-card"
        aria-label={`Inspecting treaty territory ${t.label}`}
      >
        <div className="atlas-focal-context">Treaty territory · {t.statuteRef}</div>
        <h2 className="atlas-focal-title">{t.label}</h2>

        <dl className="atlas-stat-strip">
          <div>
            <dt>Signed</dt>
            <dd className="mono">{t.edtf.slice(0, 4)}</dd>
          </div>
          <div>
            <dt>Geometry</dt>
            <dd>Territory area</dd>
          </div>
          <div>
            <dt>Stories</dt>
            <dd className="mono">{connectedInquiries.length}</dd>
          </div>
        </dl>

        <p className="atlas-focal-summary">{t.description}</p>

        {connectedInquiries.length > 0 && (
          <div className="atlas-focal-links">
            <div className="atlas-focal-subhead">Connected stories</div>
            {connectedInquiries.slice(0, 3).map((inq) => (
              <button
                key={inq.id}
                type="button"
                className="atlas-linked-row"
                onClick={() => onOpenInquiry(inq)}
              >
                <span className="atlas-linked-q">{inq.question}</span>
                <span className="atlas-linked-meta mono">{inq.shortMeta}</span>
              </button>
            ))}
          </div>
        )}
      </div>
    )
  }

  if (selection.kind === 'state' && selection.stateAbbr) {
    const cov21 = selection.coverage?.nibrs_2021_coverage_share
    const cov24 = selection.coverage?.nibrs_2024_coverage_share
    const rate =
      selection.lisa?.value ?? selection.coverage?.reported_rate_per_100k
    const inquiries = selection.stateInquiries ?? []

    return (
      <div
        className="atlas-focal-body"
        data-testid="atlas-focal-card"
        aria-label={`Inspecting ${selection.stateName ?? selection.stateAbbr}`}
      >
        <div className="atlas-focal-context">
          {selection.stateAbbr}
          {selection.stateFips ? ` · FIPS ${selection.stateFips}` : ''}
        </div>
        <h2 className="atlas-focal-title">
          {selection.stateName ?? selection.stateAbbr}
        </h2>

        <dl className="atlas-stat-strip">
          <div>
            <dt>2021 coverage</dt>
            <dd className="mono">
              {cov21 !== undefined ? `${(cov21 * 100).toFixed(0)}%` : '—'}
            </dd>
          </div>
          <div>
            <dt>2024 coverage</dt>
            <dd className="mono">
              {cov24 !== undefined ? `${(cov24 * 100).toFixed(0)}%` : '—'}
            </dd>
          </div>
          <div>
            <dt>Per 100k</dt>
            <dd className="mono">
              {rate !== undefined ? formatNumber(rate, 2) : '—'}
            </dd>
          </div>
        </dl>

        {selection.lisa && (
          <p className="atlas-focal-summary">
            Spatial cluster:{' '}
            <strong>{selection.lisa.cluster.replace(/_/g, ' ')}</strong>
            {selection.lisa.p_value_fdr_bh <= 0.05
              ? ' (holds after false-discovery adjustment)'
              : ' (not statistically distinct from neighbors)'}
            .
          </p>
        )}

        {selection.stateAbbr === 'CT' && (
          <p className="atlas-focal-note">
            Connecticut replaced its 8 counties with 9 planning regions in 2022;
            historical comparisons use a population-preserving bridge.
          </p>
        )}

        {inquiries.length > 0 ? (
          <div className="atlas-focal-links">
            <div className="atlas-focal-subhead">
              Stories anchored in {selection.stateName ?? selection.stateAbbr}
            </div>
            {inquiries.slice(0, 4).map((inq) => (
              <button
                key={inq.id}
                type="button"
                className="atlas-linked-row"
                onClick={() => onOpenInquiry(inq)}
              >
                <span className="atlas-linked-q">{inq.question}</span>
                <span className="atlas-linked-meta mono">{inq.shortMeta}</span>
              </button>
            ))}
          </div>
        ) : (
          <p className="atlas-focal-summary">
            State-level reporting data is included in the national coverage and
            cluster panels. Switch to Flat Equal-Area to inspect side by side.
          </p>
        )}
      </div>
    )
  }

  if (selection.kind === 'place' && selection.place) {
    const place = selection.place
    const tier = spatialPrecisionRankAndLabel(place.spatialPrecision)
    const ark = place.assertionArk ?? place.placeArk
    return (
      <div
        className="atlas-focal-body"
        data-testid="atlas-focal-card"
        aria-label={`Inspecting place ${place.placeName}`}
      >
        <div className="atlas-focal-context">
          Historical gazetteer · {tier.tier} ({tier.label})
        </div>
        <h2 className="atlas-focal-title">{place.placeName}</h2>

        <dl className="atlas-stat-strip">
          <div>
            <dt>Latitude</dt>
            <dd className="mono">
              {place.latitude !== null ? `${place.latitude.toFixed(2)}°` : '—'}
            </dd>
          </div>
          <div>
            <dt>Longitude</dt>
            <dd className="mono">
              {place.longitude !== null ? `${place.longitude.toFixed(2)}°` : '—'}
            </dd>
          </div>
          <div>
            <dt>Precision</dt>
            <dd>{tier.label}</dd>
          </div>
        </dl>

        <p className="atlas-focal-summary">
          Drawn with a dashed uncertainty halo rather than an exact pushpin so
          approximate historical locations stay visually honest.
        </p>

        {ark && onInspectArk && (
          <button
            type="button"
            className="atlas-primary-action"
            onClick={() => onInspectArk(ark)}
          >
            <span>Inspect primary record ({shortenArk(ark)})</span>
          </button>
        )}
      </div>
    )
  }

  // Default: Focused archival story
  const inq = selection.inquiry
  const anchor = selection.anchor
  if (!inq || !anchor) return null
  const precisionMeta = spatialPrecisionRankAndLabel(anchor.precisionTier)

  return (
    <div
      className="atlas-focal-body"
      data-testid="atlas-focal-card"
      aria-label={`Selected story: ${anchor.regionLabel}`}
    >
      <div className="atlas-focal-context">
        {anchor.regionLabel} · <span className="mono">{anchor.eraLabel}</span>
      </div>
      <h2 className="atlas-focal-title">{inq.question}</h2>

      <dl className="atlas-stat-strip">
        <div>
          <dt>Location</dt>
          <dd className="mono">
            {anchor.lat.toFixed(1)}°, {anchor.lon.toFixed(1)}°
          </dd>
        </div>
        <div>
          <dt>Spatial accuracy</dt>
          <dd>{precisionMeta.label}</dd>
        </div>
      </dl>

      <p className="atlas-focal-summary">{anchor.plainSummary}</p>

      <div className="atlas-focal-actions">
        <button
          type="button"
          className="atlas-primary-action"
          data-testid="atlas-open-dossier-btn"
          aria-keyshortcuts="Enter"
          onClick={() => onOpenInquiry(inq)}
        >
          <kbd className="keycap keycap-accent" aria-hidden="true">
            ↵
          </kbd>
          <span>Open story</span>
        </button>
      </div>

      {connectedInquiries.length > 0 && (
        <div className="atlas-focal-links">
          <div className="atlas-focal-subhead">Connected along this lineage</div>
          {connectedInquiries.slice(0, 3).map((rel) => (
            <button
              key={rel.id}
              type="button"
              className="atlas-linked-row"
              onClick={() => onSelectInquiryPreview(rel)}
            >
              <span className="atlas-linked-q">{rel.question}</span>
              <span className="atlas-linked-meta mono">{rel.shortMeta}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  )
}
