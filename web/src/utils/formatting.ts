import {
  ContributionType_VALUES,
  type ContributionType,
  type DisclosureDepth,
  type EpistemicBadge,
  type RelationshipSemantics,
  type RiskTier,
  type SpatialPrecision,
} from '../generated/contracts'

const PYTHON_UNIX_EPOCH_ORDINAL = 719163
const NEG_INF_ORDINAL = -3_650_000
const POS_INF_ORDINAL = 3_650_000

export function ordinalToIsoDate(ordinal: number | null | undefined): string {
  if (ordinal === null || ordinal === undefined || !Number.isFinite(ordinal)) {
    return '—'
  }
  if (ordinal <= NEG_INF_ORDINAL + 100) {
    return 'Open Past (..)'
  }
  if (ordinal >= POS_INF_ORDINAL - 100) {
    return 'Present / Open (..)'
  }
  const ms = (Math.round(ordinal) - PYTHON_UNIX_EPOCH_ORDINAL) * 86_400_000
  const dt = new Date(ms)
  if (Number.isNaN(dt.getTime())) {
    return String(ordinal)
  }
  return dt.toISOString().slice(0, 10)
}

export function ordinalToDecimalYear(ordinal: number): number {
  const clamped = Math.max(-700_000, Math.min(800_000, ordinal))
  return 1970 + (clamped - PYTHON_UNIX_EPOCH_ORDINAL) / 365.2425
}

export function shortenArk(ark: string): string {
  if (!ark) return ''
  if (ark.length <= 28) return ark
  const parts = ark.split('/')
  const tail = parts[parts.length - 1] ?? ark
  const prefix = parts.slice(0, -1).join('/')
  if (tail.length > 16) {
    return `${prefix}/${tail.slice(0, 12)}…${tail.slice(-4)}`
  }
  return ark
}

export function shortenHash(sha: string | null | undefined, chars = 12): string {
  if (!sha) return '—'
  if (sha.length <= chars * 2) return sha
  return `${sha.slice(0, chars)}…${sha.slice(-6)}`
}

export function formatNumber(
  val: unknown,
  decimals = 3,
): string {
  if (typeof val === 'number' && Number.isFinite(val)) {
    if (Number.isInteger(val)) return val.toLocaleString('en-US')
    return val.toLocaleString('en-US', {
      minimumFractionDigits: decimals,
      maximumFractionDigits: decimals,
    })
  }
  if (typeof val === 'string') return val
  return '—'
}

export const DISCLOSURE_TIERS: ReadonlyArray<{
  depth: DisclosureDepth
  code: string
  label: string
  subtitle: string
}> = [
  {
    depth: 'summary',
    code: 'L0',
    label: 'L0 · Headline Summary',
    subtitle: 'Core epistemic badge, lead proposition & primary visual',
  },
  {
    depth: 'contextual',
    code: 'L1',
    label: 'L1 · Historical & Legal Context',
    subtitle: 'Scope divergences, coordinated views & Manski brackets',
  },
  {
    depth: 'scholarly',
    code: 'L2',
    label: 'L2 · Scholarly & Econometric Audit',
    subtitle: 'Dispute matrices, sensitivity bounds & lineage manifest',
  },
  {
    depth: 'raw_evidence',
    code: 'L3',
    label: 'L3 · Methodological & Raw Witness Spans',
    subtitle: 'Verbatim W3C quotes, character offsets, IIIF crops & SHA-256',
  },
]

export function epistemicBadgeLabel(badge: EpistemicBadge | string): string {
  switch (badge) {
    case 'corroborated':
      return 'Corroborated Multi-Chain'
    case 'contested':
      return 'Contested Archival Accounts'
    case 'single_source_provisional':
      return 'Single-Source Provisional'
    case 'partially_identified_bounds':
      return 'Partially Identified (Manski Bounds)'
    case 'hypothesis_under_test':
      return 'Falsifiable Hypothesis Under Test'
    case 'methodological_abstention':
      return 'Methodological Abstention Enforced'
    default:
      return String(badge).replace(/_/g, ' ')
  }
}

export function epistemicBadgeClass(badge: EpistemicBadge | string): string {
  switch (badge) {
    case 'corroborated':
      return 'epistemic-tag status-corroborated'
    case 'contested':
    case 'single_source_provisional':
      return 'epistemic-tag status-contested'
    case 'partially_identified_bounds':
    case 'hypothesis_under_test':
      return 'epistemic-tag status-bounds'
    case 'methodological_abstention':
      return 'epistemic-tag status-abstention'
    default:
      return 'epistemic-tag'
  }
}

export function riskTierClass(tier: RiskTier | string): string {
  if (tier.startsWith('R3')) return 'epistemic-tag status-r3'
  if (tier.startsWith('R2')) return 'epistemic-tag status-r2'
  if (tier.startsWith('R1')) return 'epistemic-tag status-prussian'
  return 'epistemic-tag status-corroborated'
}

export function riskTierShortLabel(tier: RiskTier | string): string {
  switch (tier) {
    case 'R0_PUBLIC_ARCHIVAL':
      return 'R0 · Public Archival'
    case 'R1_HISTORICAL_INTERPRETATION':
      return 'R1 · Historical Interpretation'
    case 'R2_SENSITIVE_TRAUMA_OR_CULTURAL':
      return 'R2 · Sensitive Trauma / Cultural'
    case 'R3_LIVING_PERSON_OR_ACTIVE_LEGAL':
      return 'R3 · Living Person / Active Legal'
    default:
      return tier
  }
}

export function spatialPrecisionRankAndLabel(precision: SpatialPrecision | string): {
  tier: string
  label: string
} {
  const map: Record<string, { tier: string; label: string }> = {
    EXACT_PARCEL_OR_STRUCTURE: { tier: 'Tier 1/9', label: 'Exact Parcel or Structure' },
    STREET_SEGMENT_OR_INTERSECTION: { tier: 'Tier 2/9', label: 'Street Segment / Intersection' },
    NEIGHBORHOOD_WARD_OR_CAMP_SECTOR: { tier: 'Tier 3/9', label: 'Neighborhood / Camp Sector' },
    SETTLEMENT_OR_MUNICIPALITY_CENTROID: { tier: 'Tier 4/9', label: 'Municipality Centroid' },
    COUNTY_OR_ADMIN_DISTRICT_POLYGON: { tier: 'Tier 5/9', label: 'County / Admin District' },
    HISTORICAL_POLITY_OR_TERRITORY: { tier: 'Tier 6/9', label: 'Historical Polity / Treaty Territory' },
    ROUTE_OR_CORRIDOR_BUFFER: { tier: 'Tier 7/9', label: 'Route or Corridor Buffer' },
    UNLOCATED_ATTESTED_TOPONYM: { tier: 'Tier 8/9', label: 'Unlocated Attested Toponym' },
    LOCATION_UNKNOWN: { tier: 'Tier 9/9', label: 'Location Unknown' },
  }
  return map[precision] ?? { tier: 'Tier —', label: precision }
}

export function relationshipStrokeStyle(semantics: RelationshipSemantics | string): {
  stroke: string
  dashArray?: string
  strokeWidth: number
  isDouble?: boolean
  categoryLabel: string
} {
  switch (semantics) {
    case 'DIRECTLY_DOCUMENTED':
      return {
        stroke: 'hsl(206, 58%, 24%)',
        strokeWidth: 2.3,
        categoryLabel: 'Directly Documented (Solid)',
      }
    case 'DOCUMENTED_HISTORICAL_INFLUENCE':
      return {
        stroke: 'hsl(152, 46%, 24%)',
        strokeWidth: 2.1,
        categoryLabel: 'Documented Historical Influence (Solid)',
      }
    case 'SHARED_ENTITY_PARTICIPATION':
    case 'SHARED_INSTITUTIONAL_CONTEXT':
      return {
        stroke: 'hsl(215, 24%, 30%)',
        strokeWidth: 1.8,
        categoryLabel: 'Shared Actor / Institutional Context',
      }
    case 'THEMATIC_CONSTELLATION_ANALOGY':
      return {
        stroke: 'hsl(33, 76%, 32%)',
        dashArray: '6 4',
        strokeWidth: 1.8,
        isDouble: true,
        categoryLabel: 'Thematic Constellation Analogy (Double Dashed)',
      }
    case 'CANDIDATE_CAUSAL_HYPOTHESIS':
    case 'STATISTICAL_ASSOCIATION':
      return {
        stroke: 'hsl(206, 44%, 38%)',
        dashArray: '4 3',
        strokeWidth: 1.7,
        categoryLabel: 'Candidate Hypothesis / Statistical Association (Dashed)',
      }
    case 'DISPUTED_RELATIONSHIP':
    case 'REJECTED_RELATIONSHIP':
      return {
        stroke: 'hsl(8, 62%, 32%)',
        dashArray: '7 3 2 3',
        strokeWidth: 2.2,
        isDouble: true,
        categoryLabel: 'Disputed / Contested Relationship (Oxblood Dash-Dot)',
      }
    default:
      return {
        stroke: 'hsl(215, 18%, 40%)',
        dashArray: '3 3',
        strokeWidth: 1.5,
        categoryLabel: semantics.replace(/_/g, ' '),
      }
  }
}

export function contributionTypeCode(ct: ContributionType): string {
  const idx = ContributionType_VALUES.indexOf(ct)
  const num = idx >= 0 ? String(idx + 1).padStart(2, '0') : '00'
  return `CT-${num}`
}

export function parseIiifRegion(
  canvasUri: string | null | undefined,
  xywhRaw: string | null | undefined,
): {
  x: number
  y: number
  w: number
  h: number
  cropUri: string | null
  hasExplicitRegion: boolean
} {
  let x = 120
  let y = 210
  let w = 680
  let h = 190
  let hasExplicitRegion = false

  if (xywhRaw) {
    const cleaned = xywhRaw.replace(/^xywh=/i, '').replace(/^pixel:/i, '').trim()
    const parts = cleaned.split(',').map((n) => Number(n.trim()))
    if (parts.length === 4 && parts.every((n) => Number.isFinite(n) && n >= 0)) {
      ;[x, y, w, h] = parts
      hasExplicitRegion = true
    }
  }

  const base = canvasUri ? canvasUri.replace(/\/+$/, '') : null
  const cropUri = base
    ? `${base}/${Math.round(x)},${Math.round(y)},${Math.round(w)},${Math.round(h)}/max/0/default.jpg`
    : null

  return { x, y, w, h, cropUri, hasExplicitRegion }
}
