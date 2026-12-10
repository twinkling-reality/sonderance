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
  /** Upper crown luminous pigment [r, g, b] in 0..1 */
  colA: [number, number, number]
  /** Mid-face radiant core pigment [r, g, b] in 0..1 */
  colB: [number, number, number]
  /** Slender neck base pigment [r, g, b] in 0..1 */
  colC: [number, number, number]
  /** Subtle eye luminosity */
  eyeAlpha: number
  /** Eye vertical openness (0.72 = quiet/solemn, 1.0 = calm, 1.14 = attentive) */
  eyeOpen: number
  /** Eye inner tilt in radians (positive = bright/curious, negative = solemn/thoughtful) */
  eyeTilt: number
  /** Bottom-lid smile curve (0 = neutral oval, >0 = warm crescent) */
  eyeSmile: number
  /** Fluid internal gradient velocity */
  flowSpeed: number
  /** Delicate outer micro-rim fuzz length (very subtle on solemn, airy on listening/calm) */
  fringeAmp: number
  /** Short human state caption (optional, quiet — never a cheesy pill) */
  label: string
}

/**
 * Sculpted translucent mineral-light palettes inspired directly by @joshkim456's
 * luminous volumetric character studies — crisp, vibrant, silky, never muddy or murky,
 * tuned carefully for both Archival Paper (#F5F4F0) and Deep Obsidian (#0B0E11).
 */
export const GUIDE_PALETTES: Record<
  'light' | 'dark',
  Record<GuideFeeling, GuidePalette>
> = {
  light: {
    calm: {
      colA: [0.32, 0.72, 0.96], // Luminous sky cerulean
      colB: [0.56, 0.87, 0.72], // Silky seafoam mint
      colC: [0.95, 0.79, 0.44], // Sunlit honey neck
      eyeAlpha: 1.0,
      eyeOpen: 1.0,
      eyeTilt: 0.02,
      eyeSmile: 0.14,
      flowSpeed: 0.52,
      fringeAmp: 0.028,
      label: 'Here to guide you',
    },
    listening: {
      colA: [0.27, 0.64, 0.98], // Bright clear azure
      colB: [0.36, 0.84, 0.88], // Luminous aqua
      colC: [0.54, 0.84, 0.62], // Fresh botanical green
      eyeAlpha: 1.0,
      eyeOpen: 1.12,
      eyeTilt: 0.06,
      eyeSmile: 0.18,
      flowSpeed: 0.68,
      fringeAmp: 0.036,
      label: 'Listening',
    },
    thinking: {
      colA: [0.34, 0.56, 0.96], // Clear cobalt
      colB: [0.64, 0.52, 0.95], // Translucent iris-lavender
      colC: [0.38, 0.82, 0.88], // Cool luminous cyan
      eyeAlpha: 1.0,
      eyeOpen: 0.96,
      eyeTilt: 0.03,
      eyeSmile: 0.0,
      flowSpeed: 0.86,
      fringeAmp: 0.024,
      label: 'Checking bounds',
    },
    solemn: {
      colA: [0.35, 0.43, 0.66], // Dignified twilight indigo
      colB: [0.56, 0.62, 0.78], // Quiet silver-blue
      colC: [0.52, 0.48, 0.68], // Soft dusk slate
      eyeAlpha: 0.96,
      eyeOpen: 0.78,
      eyeTilt: -0.09,
      eyeSmile: 0.0,
      flowSpeed: 0.24,
      fringeAmp: 0.012,
      label: 'Sensitive record',
    },
    cautious: {
      colA: [0.96, 0.62, 0.40], // Warm sunlit apricot
      colB: [0.96, 0.82, 0.44], // Luminous amber gold
      colC: [0.88, 0.46, 0.50], // Soft rose-terracotta
      eyeAlpha: 1.0,
      eyeOpen: 0.92,
      eyeTilt: -0.05,
      eyeSmile: 0.0,
      flowSpeed: 0.44,
      fringeAmp: 0.026,
      label: 'Mind the gaps',
    },
    verified: {
      colA: [0.22, 0.76, 0.62], // Crisp emerald jade
      colB: [0.58, 0.90, 0.68], // Luminous mint
      colC: [0.32, 0.72, 0.94], // Clear sky
      eyeAlpha: 1.0,
      eyeOpen: 1.04,
      eyeTilt: 0.04,
      eyeSmile: 0.22,
      flowSpeed: 0.46,
      fringeAmp: 0.024,
      label: 'Source verified',
    },
  },
  dark: {
    calm: {
      colA: [0.38, 0.78, 1.0], // Radiant sky cerulean
      colB: [0.52, 0.92, 0.76], // Luminous seafoam
      colC: [0.98, 0.80, 0.46], // Warm sunlit amber
      eyeAlpha: 1.0,
      eyeOpen: 1.0,
      eyeTilt: 0.02,
      eyeSmile: 0.14,
      flowSpeed: 0.52,
      fringeAmp: 0.032,
      label: 'Here to guide you',
    },
    listening: {
      colA: [0.34, 0.72, 1.0], // Luminous azure
      colB: [0.42, 0.90, 0.94], // Crisp ice-aqua
      colC: [0.58, 0.88, 0.68], // Fresh mint
      eyeAlpha: 1.0,
      eyeOpen: 1.12,
      eyeTilt: 0.06,
      eyeSmile: 0.18,
      flowSpeed: 0.68,
      fringeAmp: 0.038,
      label: 'Listening',
    },
    thinking: {
      colA: [0.42, 0.66, 1.0], // Bright sapphire
      colB: [0.72, 0.58, 0.98], // Luminous lavender
      colC: [0.44, 0.88, 0.94], // Ice cyan
      eyeAlpha: 1.0,
      eyeOpen: 0.96,
      eyeTilt: 0.03,
      eyeSmile: 0.0,
      flowSpeed: 0.86,
      fringeAmp: 0.026,
      label: 'Checking bounds',
    },
    solemn: {
      colA: [0.46, 0.56, 0.82], // Calm luminous indigo
      colB: [0.68, 0.74, 0.90], // Silver mist
      colC: [0.58, 0.54, 0.78], // Soft twilight
      eyeAlpha: 0.98,
      eyeOpen: 0.78,
      eyeTilt: -0.09,
      eyeSmile: 0.0,
      flowSpeed: 0.24,
      fringeAmp: 0.014,
      label: 'Sensitive record',
    },
    cautious: {
      colA: [1.0, 0.68, 0.44], // Glowing peach-amber
      colB: [1.0, 0.86, 0.52], // Warm gold
      colC: [0.94, 0.52, 0.56], // Soft coral
      eyeAlpha: 1.0,
      eyeOpen: 0.92,
      eyeTilt: -0.05,
      eyeSmile: 0.0,
      flowSpeed: 0.44,
      fringeAmp: 0.028,
      label: 'Mind the gaps',
    },
    verified: {
      colA: [0.30, 0.84, 0.68], // Luminous jade
      colB: [0.64, 0.94, 0.74], // Soft mint
      colC: [0.40, 0.78, 0.98], // Sky glow
      eyeAlpha: 1.0,
      eyeOpen: 1.04,
      eyeTilt: 0.04,
      eyeSmile: 0.22,
      flowSpeed: 0.46,
      fringeAmp: 0.026,
      label: 'Source verified',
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
      note: 'Pulling the original sources and checking the numbers for this story.',
    }
  }

  if (hoveredMode === 'sphere') {
    return {
      mode: 'sphere',
      feeling: 'thinking',
      note: 'This chapter looks at data with real blind spots — click to see the honest range.',
    }
  }

  if (hoveredMode === 'human' || isAtlasHover) {
    return {
      mode: 'human',
      feeling: 'listening',
      note: 'Click any story or place to walk through the primary records together.',
    }
  }

  const isStale =
    response?.freshness_banner?.status === 'STALE_DEPENDENCY' ||
    Boolean(response?.freshness_banner?.warning_active)
  if (isStale) {
    return {
      mode: baseMode,
      feeling: 'cautious',
      note: 'One of the underlying records changed since this page was built — refresh to see the updated version.',
    }
  }

  if (
    activeInquiry?.modality === 'forecast_or_abstention' ||
    response?.plan?.epistemic_headline_badge === 'methodological_abstention'
  ) {
    return {
      mode: 'sphere',
      feeling: 'cautious',
      note: 'Notice there is no middle forecast line: when reporting is incomplete, any point inside the shaded bracket fits the record equally well.',
    }
  }

  if (activeInquiry && SOLEMN_INQUIRY_IDS.has(activeInquiry.id)) {
    if (activeInquiry.visualKind === 'r3_firewall') {
      return {
        mode: 'human',
        feeling: 'solemn',
        note: 'This is a live case. I keep what happened, active court charges, community statements, and legal findings in separate lanes — with minors redacted.',
      }
    }
    if (activeInquiry.visualKind === 'mse_capture_recapture') {
      return {
        mode: 'sphere',
        feeling: 'solemn',
        note: 'No single historical record counted everyone lost. Comparing three independent archives shows how many names were likely missed.',
      }
    }
    return {
      mode: 'human',
      feeling: 'solemn',
      note: 'This chapter includes distressing historical testimony. Graphic quotes stay tucked away until you choose to reveal them.',
    }
  }

  if (activeInquiry?.visualKind === 'dual_modality_gap') {
    return {
      mode: 'sphere',
      feeling: 'cautious',
      note: 'Household surveys count roughly 30× more bias incidents than police logs — and in 2021, voluntary FBI reporting dropped to 64.8% coverage.',
    }
  }

  if (activeInquiry?.visualKind === 'honest_did_causal') {
    return {
      mode: 'sphere',
      feeling: 'thinking',
      note: 'Drag or scan across the brackets to see whether a policy effect holds up even when underlying trends shift.',
    }
  }

  if (activeInquiry?.visualKind === 'albers_spatial_lisa') {
    return {
      mode: 'sphere',
      feeling: 'listening',
      note: 'Highlighted states show where reporting rates cluster across borders — never where individuals live.',
    }
  }

  if (depth === 'raw_evidence') {
    return {
      mode: baseMode,
      feeling: 'verified',
      note: 'You are viewing the raw primary archive — click any source link to open the original scan, verbatim quote, and citation.',
    }
  }

  if (baseMode === 'sphere') {
    return {
      mode: 'sphere',
      feeling: 'thinking',
      note: 'Every range below comes straight from published data with its missing-data assumptions shown in plain sight.',
    }
  }

  return {
    mode: 'human',
    feeling: response ? 'verified' : 'calm',
    note: 'Every line below traces back to an original letter, court filing, or witness — click any source to read it side by side.',
  }
}
