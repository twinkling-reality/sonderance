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
  onClose,
}: AtlasFocalCardProps) {
  if (!selection) return null

  if (selection.kind === 'treaty' && selection.treaty) {
    const t = selection.treaty
    return (
      <aside
        className="atlas-focal-card"
        data-testid="atlas-focal-card"
        aria-label={`Inspecting treaty territory ${t.label}`}
      >
        <div className="atlas-focal-head">
          <div>
            <div className="atlas-focal-kicker">
              Diachronic Treaty Polygon · {t.statuteRef}
            </div>
            <h3 className="atlas-focal-title">{t.label}</h3>
          </div>
          {onClose && (
            <button
              type="button"
              className="atlas-focal-close"
              onClick={onClose}
              aria-label="Close focal inspector"
            >
              ×
            </button>
          )}
        </div>

        <div className="atlas-focal-metrics">
          <div>
            <span className="atlas-metric-val">{t.edtf.slice(0, 4)}</span>
            <span className="atlas-metric-lbl">Treaty Year</span>
          </div>
          <div>
            <span className="atlas-metric-val">Polygon</span>
            <span className="atlas-metric-lbl">Never Exact Pin</span>
          </div>
          <div>
            <span className="atlas-metric-val">
              {connectedInquiries.length}
            </span>
            <span className="atlas-metric-lbl">Linked Inquiries</span>
          </div>
        </div>

        <p className="atlas-focal-summary">{t.description}</p>

        {connectedInquiries.length > 0 && (
          <div className="atlas-focal-links">
            <div className="atlas-focal-subhead">Connected archival dossiers</div>
            {connectedInquiries.slice(0, 3).map((inq) => (
              <button
                key={inq.id}
                type="button"
                className="atlas-linked-row"
                onClick={() => onOpenInquiry(inq)}
              >
                <span>{inq.question}</span>
                <span className="mono atlas-linked-meta">{inq.shortMeta}</span>
              </button>
            ))}
          </div>
        )}
      </aside>
    )
  }

  if (selection.kind === 'state' && selection.stateAbbr) {
    const cov21 = selection.coverage?.nibrs_2021_coverage_share
    const cov24 = selection.coverage?.nibrs_2024_coverage_share
    const rate = selection.lisa?.value ?? selection.coverage?.reported_rate_per_100k
    const inquiries = selection.stateInquiries ?? []

    return (
      <aside
        className="atlas-focal-card"
        data-testid="atlas-focal-card"
        aria-label={`Inspecting jurisdiction ${selection.stateName ?? selection.stateAbbr}`}
      >
        <div className="atlas-focal-head">
          <div>
            <div className="atlas-focal-kicker">
              State Jurisdiction · FIPS {selection.stateFips ?? '—'}
              {selection.stateAbbr === 'CT' ? ' · CT-2022 Guard' : ''}
            </div>
            <h3 className="atlas-focal-title">
              {selection.stateName ?? selection.stateAbbr} ({selection.stateAbbr})
            </h3>
          </div>
          {onClose && (
            <button
              type="button"
              className="atlas-focal-close"
              onClick={onClose}
              aria-label="Close focal inspector"
            >
              ×
            </button>
          )}
        </div>

        <div className="atlas-focal-metrics">
          <div>
            <span className="atlas-metric-val">
              {typeof cov21 === 'number' ? `${Math.round(cov21 * 100)}%` : '—'}
            </span>
            <span className="atlas-metric-lbl">2021 NIBRS Cov</span>
          </div>
          <div>
            <span className="atlas-metric-val">
              {typeof cov24 === 'number' ? `${Math.round(cov24 * 100)}%` : '—'}
            </span>
            <span className="atlas-metric-lbl">2024 NIBRS Cov</span>
          </div>
          <div>
            <span className="atlas-metric-val">
              {typeof rate === 'number' ? formatNumber(rate, 2) : '—'}
            </span>
            <span className="atlas-metric-lbl">Rate / 100k</span>
          </div>
        </div>

        {selection.lisa && (
          <p className="atlas-focal-summary">
            BH-FDR Anselin LISA status:{' '}
            <strong>{selection.lisa.cluster.replace(/_/g, ' ')}</strong> (Local{' '}
            I = {formatNumber(selection.lisa.local_i, 3)}, p ={' '}
            {formatNumber(selection.lisa.p_value_fdr_bh, 3)}). Aggregate
            ecological reporting measure only — sub-municipal targeting is
            prohibited.
          </p>
        )}

        {selection.stateAbbr === 'CT' && (
          <div className="atlas-focal-notice">
            CT-2022 FIPS crosswalk active: 8 legacy counties (09001–09015)
            harmonized to 9 planning regions (09110–09190) with mass
            conservation.
          </div>
        )}

        {inquiries.length > 0 ? (
          <div className="atlas-focal-links">
            <div className="atlas-focal-subhead">
              Verified dossiers anchored in {selection.stateAbbr}
            </div>
            {inquiries.slice(0, 3).map((inq) => (
              <button
                key={inq.id}
                type="button"
                className="atlas-linked-row"
                onClick={() => onOpenInquiry(inq)}
              >
                <span>{inq.question}</span>
                <span className="mono atlas-linked-meta">{inq.shortMeta}</span>
              </button>
            ))}
          </div>
        ) : (
          <p className="atlas-focal-summary">
            Click any luminous archival halo on the globe or switch to the
            Quantitative workbench to inspect state-level NIBRS reporting bounds.
          </p>
        )}
      </aside>
    )
  }

  if (selection.kind === 'place' && selection.place) {
    const pl = selection.place
    const tier = spatialPrecisionRankAndLabel(pl.spatialPrecision)
    const witnessArk = pl.assertionArk ?? pl.placeArk
    return (
      <aside
        className="atlas-focal-card"
        data-testid="atlas-focal-card"
        aria-label={`Inspecting historical gazetteer halo ${pl.placeName}`}
      >
        <div className="atlas-focal-head">
          <div>
            <div className="atlas-focal-kicker">
              Gazetteer Uncertainty Halo · {tier.tier}
            </div>
            <h3 className="atlas-focal-title">{pl.placeName}</h3>
          </div>
          {onClose && (
            <button
              type="button"
              className="atlas-focal-close"
              onClick={onClose}
              aria-label="Close focal inspector"
            >
              ×
            </button>
          )}
        </div>

        <div className="atlas-focal-metrics">
          <div>
            <span className="atlas-metric-val">
              {pl.uncertaintyRadiusMeters
                ? `${Math.round(pl.uncertaintyRadiusMeters / 1000)} km`
                : 'Region'}
            </span>
            <span className="atlas-metric-lbl">Halo Radius</span>
          </div>
          <div>
            <span className="atlas-metric-val">{pl.validEdtf ?? '—'}</span>
            <span className="atlas-metric-lbl">EDTF Span</span>
          </div>
          <div>
            <span className="atlas-metric-val">No Pin</span>
            <span className="atlas-metric-lbl">Honest Extent</span>
          </div>
        </div>

        <p className="atlas-focal-summary">
          Spatial precision tier: <strong>{tier.label}</strong>. Historical
          locations are always drawn as honest uncertainty halos so approximate
          archival provenance is never mistaken for exact GPS precision.
        </p>

        {witnessArk && onInspectArk && (
          <button
            type="button"
            className="atlas-primary-cta"
            onClick={() => onInspectArk(witnessArk)}
          >
            <kbd className="keycap keycap-accent">↵</kbd>
            <span>Inspect Primary Witness ({shortenArk(witnessArk)})</span>
          </button>
        )}
      </aside>
    )
  }

  // Default: Inquiry selection card
  const inq = selection.inquiry
  const anchor = selection.anchor
  if (!inq || !anchor) return null

  const isR3 = inq.visualKind === 'r3_firewall'

  return (
    <aside
      className={`atlas-focal-card ${isR3 ? 'is-r3' : ''}`}
      data-testid="atlas-focal-card"
      aria-label={`Inspecting archival inquiry ${inq.question}`}
    >
      <div className="atlas-focal-head">
        <div>
          <div className="atlas-focal-kicker">
            {anchor.regionLabel} · {anchor.eraLabel}
          </div>
          <h3 className="atlas-focal-title">{inq.question}</h3>
        </div>
        {onClose && (
          <button
            type="button"
            className="atlas-focal-close"
            onClick={onClose}
            aria-label="Close focal inspector"
          >
            ×
          </button>
        )}
      </div>

      <div className="atlas-focal-metrics">
        <div>
          <span className="atlas-metric-val">{anchor.stateAbbr}</span>
          <span className="atlas-metric-lbl">Jurisdiction</span>
        </div>
        <div>
          <span className="atlas-metric-val">
            {Math.round(anchor.uncertaintyRadiusMeters / 1000)} km
          </span>
          <span className="atlas-metric-lbl">Halo Extent</span>
        </div>
        <div>
          <span className="atlas-metric-val">{connectedInquiries.length}</span>
          <span className="atlas-metric-lbl">Lineage Links</span>
        </div>
      </div>

      <p className="atlas-focal-summary">{anchor.plainSummary}</p>

      {isR3 && (
        <div className="atlas-focal-notice">
          R3 Legal Firewall &amp; P06 Redaction active: separates documented
          harm, pending charges under presumption of innocence, and statutory
          findings.
        </div>
      )}

      <button
        type="button"
        className="atlas-primary-cta"
        data-testid="atlas-open-dossier-btn"
        onClick={() => onOpenInquiry(inq)}
      >
        <kbd className="keycap keycap-accent">↵</kbd>
        <span>Open Verified Dossier</span>
      </button>

      {connectedInquiries.length > 0 && (
        <div className="atlas-focal-links">
          <div className="atlas-focal-subhead">
            Connected across space &amp; law
          </div>
          {connectedInquiries.slice(0, 3).map((rel) => (
            <button
              key={rel.id}
              type="button"
              className="atlas-linked-row"
              onClick={() => onSelectInquiryPreview(rel)}
            >
              <span>{rel.question}</span>
              <span className="mono atlas-linked-meta">{rel.shortMeta}</span>
            </button>
          ))}
        </div>
      )}
    </aside>
  )
}
