import type { CaseInquiryItem } from '../../data/caseInquiries'
import type {
  DisclosureDepth,
  ResolvedUnderstandingResponse,
} from '../../generated/contracts'

export type GuideFeeling =
  | 'calm'
  | 'listening'
  | 'thinking'
  | 'solemn'
  | 'cautious'
  | 'verified'

export type GuideFormMode = 'human' | 'sphere'

export interface GuidePalette {
  /** Top crown / upper luminous mineral pigment [r, g, b] in 0..1 */
  colA: [number, number, number]
  /** Core face / mid luminous pigment [r, g, b] in 0..1 */
  colB: [number, number, number]
  /** Lower neck / shoulder wash pigment [r, g, b] in 0..1 */
  colC: [number, number, number]
  /** Subtle eye warmth/brightness tint */
  eyeAlpha: number
  /** Eye vertical openness (0.65 = reverent/soft, 1.0 = calm, 1.15 = attentive) */
  eyeOpen: number
  /** Eye inner tilt in radians (0 = level, slight negative = thoughtful/solemn) */
  eyeTilt: number
  /** Surface undulation / ripple intensity (kept very low on solemn R2/R3 states) */
  flowSpeed: number
  /** Subtle edge stipple fringe amplitude (0 on solemn, gentle on curious/thinking) */
  fringeAmp: number
  /** Human-readable dignified state word */
  label: string
}

/**
 * Archival Mineral Luminescence palettes tuned carefully for Daylight Paper (#F2EFEA)
 * and Deep Obsidian (#0B1012). Expressive, living, and memorable — never neon or flippant.
 */
export const GUIDE_PALETTES: Record<
  'light' | 'dark',
  Record<GuideFeeling, GuidePalette>
> = {
  light: {
    calm: {
      colA: [0.47, 0.62, 0.51], // Mineral sage
      colB: [0.76, 0.63, 0.44], // Warm archival ochre
      colC: [0.36, 0.55, 0.63], // Seafoam slate
      eyeAlpha: 0.96,
      eyeOpen: 1.0,
      eyeTilt: 0.0,
      flowSpeed: 0.45,
      fringeAmp: 0.012,
      label: 'Calm · Guiding',
    },
    listening: {
      colA: [0.24, 0.48, 0.67], // Prussian slate
      colB: [0.41, 0.66, 0.67], // Mineral teal
      colC: [0.64, 0.72, 0.61], // Soft celadon
      eyeAlpha: 0.98,
      eyeOpen: 1.12,
      eyeTilt: 0.04,
      flowSpeed: 0.62,
      fringeAmp: 0.018,
      label: 'Listening · Exploring',
    },
    thinking: {
      colA: [0.21, 0.44, 0.64], // Deep prussian
      colB: [0.45, 0.44, 0.66], // Soft mineral indigo
      colC: [0.74, 0.56, 0.34], // Warm amber gold
      eyeAlpha: 0.98,
      eyeOpen: 0.96,
      eyeTilt: 0.02,
      flowSpeed: 0.85,
      fringeAmp: 0.032,
      label: 'Computing · Bounds',
    },
    solemn: {
      colA: [0.31, 0.35, 0.44], // Quiet dusk slate
      colB: [0.56, 0.41, 0.35], // Muted archival umber/bronze
      colC: [0.39, 0.42, 0.46], // Stone grey
      eyeAlpha: 0.92,
      eyeOpen: 0.78,
      eyeTilt: -0.05,
      flowSpeed: 0.22,
      fringeAmp: 0.004,
      label: 'Witnessing · Protected',
    },
    cautious: {
      colA: [0.68, 0.47, 0.24], // Mineral ochre-amber
      colB: [0.54, 0.52, 0.48], // Warm alabaster slate
      colC: [0.32, 0.46, 0.56], // Cool steel blue
      eyeAlpha: 0.96,
      eyeOpen: 0.92,
      eyeTilt: -0.02,
      flowSpeed: 0.38,
      fringeAmp: 0.014,
      label: 'Cautious · Bounded',
    },
    verified: {
      colA: [0.22, 0.52, 0.39], // Archival verdigris sage
      colB: [0.68, 0.62, 0.44], // Parchment brass
      colC: [0.26, 0.49, 0.62], // Prussian calm
      eyeAlpha: 0.98,
      eyeOpen: 1.02,
      eyeTilt: 0.03,
      flowSpeed: 0.4,
      fringeAmp: 0.01,
      label: 'Corroborated · Verified',
    },
  },
  dark: {
    calm: {
      colA: [0.42, 0.72, 0.58], // Luminous sage
      colB: [0.8, 0.65, 0.43], // Warm amber mineral
      colC: [0.34, 0.61, 0.76], // Atmospheric cerulean
      eyeAlpha: 0.98,
      eyeOpen: 1.0,
      eyeTilt: 0.0,
      flowSpeed: 0.45,
      fringeAmp: 0.014,
      label: 'Calm · Guiding',
    },
    listening: {
      colA: [0.38, 0.69, 0.88], // Sky prussian
      colB: [0.42, 0.76, 0.71], // Luminous mineral teal
      colC: [0.58, 0.64, 0.8], // Soft twilight periwinkle
      eyeAlpha: 0.98,
      eyeOpen: 1.12,
      eyeTilt: 0.04,
      flowSpeed: 0.62,
      fringeAmp: 0.02,
      label: 'Listening · Exploring',
    },
    thinking: {
      colA: [0.4, 0.67, 0.89], // Prussian light
      colB: [0.62, 0.54, 0.86], // Soft mineral violet
      colC: [0.86, 0.66, 0.4], // Warm gold-ochre
      eyeAlpha: 1.0,
      eyeOpen: 0.96,
      eyeTilt: 0.02,
      flowSpeed: 0.88,
      fringeAmp: 0.034,
      label: 'Computing · Bounds',
    },
    solemn: {
      colA: [0.38, 0.44, 0.56], // Reverent indigo slate
      colB: [0.66, 0.48, 0.4], // Quiet warm bronze
      colC: [0.32, 0.38, 0.44], // Deep charcoal mist
      eyeAlpha: 0.94,
      eyeOpen: 0.78,
      eyeTilt: -0.05,
      flowSpeed: 0.22,
      fringeAmp: 0.004,
      label: 'Witnessing · Protected',
    },
    cautious: {
      colA: [0.85, 0.64, 0.34], // Warm ochre light
      colB: [0.56, 0.58, 0.62], // Cool stone mist
      colC: [0.38, 0.58, 0.72], // Calm steel
      eyeAlpha: 0.97,
      eyeOpen: 0.92,
      eyeTilt: -0.02,
      flowSpeed: 0.38,
      fringeAmp: 0.015,
      label: 'Cautious · Bounded',
    },
    verified: {
      colA: [0.38, 0.76, 0.58], // Mineral emerald sage
      colB: [0.82, 0.72, 0.48], // Soft warm gold
      colC: [0.42, 0.68, 0.84], // Clear prussian
      eyeAlpha: 0.99,
      eyeOpen: 1.02,
      eyeTilt: 0.03,
      flowSpeed: 0.4,
      fringeAmp: 0.012,
      label: 'Corroborated · Verified',
    },
  },
}

const SOLEMN_INQUIRY_IDS = new Set([
  'inq-jacky-liang-2026',
  'inq-vincent-chin-1982',
  'inq-rock-springs-chrono',
  'inq-rock-springs-dispute',
  'inq-la-massacre-1871',
  'inq-tulsa-1921-mse',
  'inq-elaine-1919',
  'inq-boarding-schools',
  'inq-shepard-byrd-2023',
])

export function resolveGuideState(params: {
  activeInquiry: CaseInquiryItem | null
  hoveredMode: GuideFormMode | null
  response: ResolvedUnderstandingResponse | null
  depth: DisclosureDepth
  isCompiling: boolean
  isAtlasHover?: boolean
}): {
  mode: GuideFormMode
  feeling: GuideFeeling
  note: string
} {
  const { activeInquiry, hoveredMode, response, depth, isCompiling, isAtlasHover } =
    params

  const baseMode: GuideFormMode =
    hoveredMode ?? activeInquiry?.sentinelMode ?? 'human'

  if (isCompiling) {
    return {
      mode: 'sphere',
      feeling: 'thinking',
      note: 'Compiling verified primary witnesses and checksummed Parquet frames — zero AI-invented numbers.',
    }
  }

  if (hoveredMode === 'sphere') {
    return {
      mode: 'sphere',
      feeling: 'thinking',
      note: 'This question enters quantitative uncertainty bounds — click to inspect verifiable intervals and assumptions.',
    }
  }

  if (hoveredMode === 'human' || isAtlasHover) {
    return {
      mode: 'human',
      feeling: 'listening',
      note: 'Hovering an archival lineage — select any question or region to inspect primary records and legal context.',
    }
  }

  const isStale =
    response?.freshness_banner?.status === 'STALE_DEPENDENCY' ||
    Boolean(response?.freshness_banner?.warning_active)
  if (isStale) {
    return {
      mode: baseMode,
      feeling: 'cautious',
      note: 'An upstream archival record changed after this page was compiled — recompile to refresh every citation.',
    }
  }

  if (
    activeInquiry?.modality === 'forecast_or_abstention' ||
    response?.plan?.epistemic_headline_badge === 'methodological_abstention'
  ) {
    return {
      mode: 'sphere',
      feeling: 'cautious',
      note: 'Why there is no middle forecast line: when police reporting is incomplete, every value inside the shaded Manski bracket fits the record equally well.',
    }
  }

  if (activeInquiry && SOLEMN_INQUIRY_IDS.has(activeInquiry.id)) {
    if (activeInquiry.visualKind === 'r3_firewall') {
      return {
        mode: 'human',
        feeling: 'solemn',
        note: 'This dossier separates documented harm, active court charges under presumption of innocence, community context, and statutory findings — with minors redacted.',
      }
    }
    if (activeInquiry.visualKind === 'mse_capture_recapture') {
      return {
        mode: 'sphere',
        feeling: 'solemn',
        note: 'No single historical list recorded every victim. Overlap across three independent archives bounds how many casualties were missed.',
      }
    }
    return {
      mode: 'human',
      feeling: 'solemn',
      note: 'Approaching sensitive archival testimony. Verbatim distressing quotes remain behind the R2/R3 trauma gate until you explicitly opt in.',
    }
  }

  if (activeInquiry?.visualKind === 'dual_modality_gap') {
    return {
      mode: 'sphere',
      feeling: 'cautious',
      note: 'Household surveys count roughly 30× more bias victimizations than police logs — and in 2021, voluntary FBI reporting dropped to 64.8% coverage.',
    }
  }

  if (activeInquiry?.visualKind === 'honest_did_causal') {
    return {
      mode: 'sphere',
      feeling: 'thinking',
      note: 'These brackets stress-test whether a policy effect survives even if treated and comparison states had drifted apart on their own.',
    }
  }

  if (activeInquiry?.visualKind === 'albers_spatial_lisa') {
    return {
      mode: 'sphere',
      feeling: 'listening',
      note: 'State clusters show where reporting rates correlate across borders — never where individuals live. Sub-municipal targeting is blocked by Ring-0 policy.',
    }
  }

  if (depth === 'raw_evidence') {
    return {
      mode: baseMode,
      feeling: 'verified',
      note: 'L3 Raw Witness view active: inspect exact diplomatic quotes, character offsets, IIIF scan crops, and cryptographic SHA-256 hashes.',
    }
  }

  if (baseMode === 'sphere') {
    return {
      mode: 'sphere',
      feeling: 'thinking',
      note: 'Every interval below is computed deterministically from immutable Apache Parquet slices with explicit reporting assumptions.',
    }
  }

  return {
    mode: 'human',
    feeling: response ? 'verified' : 'calm',
    note: 'Every statement below links directly to primary witnesses. Click any citation chip or chart mark to open the split-screen evidence folio.',
  }
}
