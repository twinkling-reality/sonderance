import type { SonderanceTheme } from '../components/canvas/SentinelCanvas'
import type { DisclosureDepth } from '../generated/contracts'

export type MonographSection =
  | 'atlas'
  | 'understanding'
  | 'dynamics'
  | 'explorer'
  | 'community'

export type UrlViewParam =
  | 'atlas'
  | 'inquiry'
  | 'dynamics'
  | 'explorer'
  | 'community'

export interface DeepLinkState {
  section?: MonographSection
  inquiryId?: string
  depth?: DisclosureDepth
  ark?: string | null
  theme?: SonderanceTheme
}

const VALID_DEPTHS: ReadonlySet<string> = new Set([
  'summary',
  'contextual',
  'scholarly',
  'raw_evidence',
])

export function sectionToUrlView(section: MonographSection): UrlViewParam {
  return section === 'understanding' ? 'inquiry' : section
}

export function urlViewToSection(
  raw: string | null,
): MonographSection | undefined {
  if (!raw) return undefined
  const norm = raw.trim().toLowerCase()
  if (norm === 'atlas' || norm === 'globe') return 'atlas'
  if (norm === 'inquiry' || norm === 'understanding') return 'understanding'
  if (norm === 'dynamics') return 'dynamics'
  if (norm === 'explorer') return 'explorer'
  if (norm === 'community') return 'community'
  return undefined
}

export function readUrlState(search?: string): DeepLinkState {
  const qs =
    search !== undefined
      ? search
      : typeof window !== 'undefined'
        ? window.location.search
        : ''
  if (!qs) return {}

  const params = new URLSearchParams(qs)
  const out: DeepLinkState = {}

  const section = urlViewToSection(params.get('view'))
  if (section) out.section = section

  const inquiry = params.get('inquiry')?.trim()
  if (inquiry) out.inquiryId = inquiry

  const depth = params.get('depth')?.trim()
  if (depth && VALID_DEPTHS.has(depth)) {
    out.depth = depth as DisclosureDepth
  }

  const ark = params.get('ark')?.trim()
  if (ark) {
    out.ark = ark
  } else if (params.has('ark')) {
    out.ark = null
  }

  const theme = params.get('theme')?.trim().toLowerCase()
  if (theme === 'light' || theme === 'dark') {
    out.theme = theme
  }

  return out
}

export function buildUrlSearchFromState(state: {
  section: MonographSection
  inquiryId?: string | null
  depth?: DisclosureDepth | null
  ark?: string | null
  theme?: SonderanceTheme | null
}): string {
  const params = new URLSearchParams()
  params.set('view', sectionToUrlView(state.section))

  if (state.section === 'understanding') {
    if (state.inquiryId && state.inquiryId !== 'custom') {
      params.set('inquiry', state.inquiryId)
    }
    if (state.depth && state.depth !== 'contextual') {
      params.set('depth', state.depth)
    }
  }

  if (state.ark) {
    params.set('ark', state.ark)
  }

  if (state.theme === 'dark') {
    params.set('theme', 'dark')
  }

  const encoded = params.toString()
  return encoded ? `?${encoded}` : ''
}

export function syncUrlHistory(
  state: {
    section: MonographSection
    inquiryId?: string | null
    depth?: DisclosureDepth | null
    ark?: string | null
    theme?: SonderanceTheme | null
  },
  mode: 'push' | 'replace' = 'replace',
): void {
  if (typeof window === 'undefined' || !window.history) return
  try {
    const nextSearch = buildUrlSearchFromState(state)
    const currentSearch = window.location.search
    if (nextSearch === currentSearch) return
    const nextUrl = `${window.location.pathname}${nextSearch}${window.location.hash}`
    if (mode === 'push') {
      window.history.pushState(state, '', nextUrl)
    } else {
      window.history.replaceState(state, '', nextUrl)
    }
  } catch {
    // Gracefully ignore history API restrictions (e.g., opaque origins)
  }
}
