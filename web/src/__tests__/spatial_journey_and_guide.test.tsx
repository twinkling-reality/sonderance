import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { App } from '../App'
import { SpatialAtlasExplorer } from '../components/atlas/SpatialAtlasExplorer'
import { AlbersSpatialMapChart } from '../components/charts/AlbersSpatialMapChart'

describe('Sonderance 3-Stage Spatial Journey, Archival Guide Companion & Globe <-> Flat Equal-Area Atlas', () => {
  afterEach(() => {
    vi.restoreAllMocks()
    window.history.replaceState({}, '', '/')
    document.documentElement.setAttribute('data-theme', 'light')
  })

  it('opens on Stage 1 Orientation by default, morphs Archival Guide without DOM remount across beats, opens frosted Principles sheet, and enters Stage 2 Spatial Atlas', async () => {
    const fetchMock = vi.fn(async () => {
      return new Response(JSON.stringify({ count: 0, items: [] }), {
        status: 200,
      })
    })
    vi.stubGlobal('fetch', fetchMock)

    render(<App disableAutoBootstrap={true} />)

    // Stage 1 Orientation renders with single <h1> and living Archival Guide Companion
    const stage1 = screen.getByTestId('orientation-stage')
    expect(stage1).toBeInTheDocument()
    expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1)

    const guideBefore = screen.getByTestId('sentinel-canvas')
    expect(guideBefore).toHaveAttribute('data-sentinel-mode', 'human')
    expect(guideBefore).toHaveAttribute('data-guide-feeling', 'calm')

    // Step to Beat 02 (Honest uncertainty bounds) -> Guide morphs smoothly to sphere/thinking with ZERO DOM remount
    const beatTabs = screen.getAllByRole('tab')
    expect(beatTabs).toHaveLength(3)
    fireEvent.click(beatTabs[1])

    const guideBeat2 = screen.getByTestId('sentinel-canvas')
    expect(guideBeat2).toBe(guideBefore)
    expect(guideBeat2).toHaveAttribute('data-sentinel-mode', 'sphere')
    expect(guideBeat2).toHaveAttribute('data-guide-feeling', 'thinking')

    // Step to Beat 03 (Dignity & legal firewalls) -> Guide shifts to human/solemn with ZERO DOM remount
    fireEvent.click(beatTabs[2])
    const guideBeat3 = screen.getByTestId('sentinel-canvas')
    expect(guideBeat3).toBe(guideBefore)
    expect(guideBeat3).toHaveAttribute('data-sentinel-mode', 'human')
    expect(guideBeat3).toHaveAttribute('data-guide-feeling', 'solemn')

    // Frosted documentation sheet opens and closes via Escape
    fireEvent.click(screen.getByRole('button', { name: 'Principles' }))
    expect(screen.getByTestId('orientation-info-sheet')).toBeInTheDocument()
    fireEvent.keyDown(window, { key: 'Escape' })
    expect(screen.queryByTestId('orientation-info-sheet')).not.toBeInTheDocument()

    // Enter Stage 2 Interactive Globe / Flat Equal-Area Atlas
    fireEvent.click(screen.getByTestId('opening-start-btn'))
    const atlas = await screen.findByTestId('spatial-atlas-explorer')
    expect(atlas).toBeInTheDocument()
    expect(window.location.search).toContain('view=atlas')
  })

  it('renders Stage 2 SpatialAtlasExplorer with 3D Globe <-> Flat Albers Equal-Area morph ([M]), 51 state nodes, 3 Indigenous treaties, 4 spatial lenses, and focal dossier launch', async () => {
    const openedInquiries: string[] = []
    render(
      <SpatialAtlasExplorer
        theme="light"
        onOpenInquiry={(inq) => openedInquiries.push(inq.id)}
      />,
    )

    const atlas = screen.getByTestId('spatial-atlas-explorer')
    expect(atlas).toHaveAttribute('data-atlas-projection', 'globe')

    // Verify 50 US states + D.C. and 3 Indigenous treaty polygons + lineage arcs
    const statesLayer = screen.getByTestId('atlas-states-layer')
    expect(statesLayer.querySelectorAll('[data-state-abbr]').length).toBeGreaterThanOrEqual(48)
    const treatiesLayer = screen.getByTestId('atlas-treaties-layer')
    expect(treatiesLayer.querySelectorAll('[data-treaty-id]')).toHaveLength(3)
    expect(screen.getByTestId('atlas-lineage-arcs').querySelectorAll('path').length).toBeGreaterThanOrEqual(4)

    // Toggle Globe 3D <-> Flat Equal-Area via button and [M] shortcut
    fireEvent.click(screen.getByTestId('atlas-projection-flat'))
    expect(atlas).toHaveAttribute('data-atlas-projection', 'flat')
    expect(statesLayer.querySelectorAll('[data-state-abbr]')).toHaveLength(51)

    fireEvent.keyDown(window, { key: 'm' })
    expect(atlas).toHaveAttribute('data-atlas-projection', 'globe')

    // Switch across all 4 spatial lenses cleanly
    fireEvent.click(screen.getByTestId('atlas-lens-nibrs_coverage'))
    expect(screen.getByTestId('atlas-lens-nibrs_coverage')).toHaveAttribute('aria-pressed', 'true')
    fireEvent.click(screen.getByTestId('atlas-lens-lisa'))
    expect(screen.getByTestId('atlas-lens-lisa')).toHaveAttribute('aria-pressed', 'true')
    fireEvent.click(screen.getByTestId('atlas-lens-stratification'))
    expect(screen.getByTestId('atlas-lens-stratification')).toHaveAttribute('aria-pressed', 'true')
    fireEvent.click(screen.getByTestId('atlas-lens-archive'))

    // Inspect a state polygon & verify AtlasFocalCard updates
    const wyState = statesLayer.querySelector('[data-state-abbr="WY"]')
    expect(wyState).not.toBeNull()
    fireEvent.click(wyState!)
    expect(screen.getByTestId('atlas-focal-card')).toHaveTextContent(/Wyoming/i)

    // Inspect a treaty polygon & verify AtlasFocalCard updates
    const treatyNode = treatiesLayer.querySelector('[data-treaty-id]')
    expect(treatyNode).not.toBeNull()
    fireEvent.click(treatyNode!)
    expect(screen.getByTestId('atlas-focal-card')).toHaveTextContent(/Treaty/i)

    // Click an inquiry halo and launch into Stage 3 dossier reading
    const halos = screen.getByTestId('atlas-inquiry-halos')
    const jackyNode = halos.querySelector('[data-atlas-inquiry="inq-jacky-liang-2026"]')
    expect(jackyNode).not.toBeNull()
    fireEvent.click(jackyNode!)

    const openDossierBtn = screen.getByTestId('atlas-open-dossier-btn')
    fireEvent.click(openDossierBtn)
    expect(openedInquiries).toEqual(['inq-jacky-liang-2026'])
  })

  it('supports keyboard overlays (/ Ask veil, S Sources/Custody, W Epistemic Limits, G Atlas toggle) in Workspace chrome', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.startsWith('/api/v1/search')) {
        return new Response(
          JSON.stringify({
            query: 'Rosenwald',
            total_hits: 1,
            hits: [
              {
                doc_kind: 'ASSERTION',
                object_id: 'asrt-rosenwald',
                ark_id: 'ark:/99999/s4asrt_rosenwald',
                title_or_predicate: 'Rosenwald School Construction in Bolivar County',
                snippet: 'Over 5,000 schools built through Black community and Rosenwald partnership.',
                score: 1.0,
                risk_tier: 'R0_PUBLIC_HISTORICAL',
              },
            ],
          }),
          { status: 200 },
        )
      }
      return new Response(JSON.stringify({ count: 0, items: [] }), { status: 200 })
    })
    vi.stubGlobal('fetch', fetchMock)

    render(<App initialSection="understanding" disableAutoBootstrap={true} />)

    // Press "/" -> opens Ask veil overlay
    fireEvent.keyDown(window, { key: '/' })
    const askOverlay = await screen.findByTestId('ask-veil-overlay')
    expect(askOverlay).toBeInTheDocument()

    const askInput = screen.getByTestId('ask-veil-input')
    fireEvent.change(askInput, { target: { value: 'Rosenwald' } })
    await waitFor(() => {
      expect(within(askOverlay).getByText(/Rosenwald School Construction/i)).toBeInTheDocument()
    })

    // Close Ask veil with Escape
    fireEvent.keyDown(askInput, { key: 'Escape' })
    expect(screen.queryByTestId('ask-veil-overlay')).not.toBeInTheDocument()

    // Press "S" -> opens Sources, Custody & ARK frosted sheet
    fireEvent.keyDown(window, { key: 's' })
    const custodyOverlay = await screen.findByTestId('custody-limits-overlay')
    expect(custodyOverlay).toHaveTextContent(/Direct ARK provenance lookup/i)

    // Press "W" -> switches to Epistemic Limits & R2/R3 Trauma Gate tab
    fireEvent.keyDown(window, { key: 'w' })
    expect(custodyOverlay).toHaveTextContent(/Ring-0 guardrails/i)

    fireEvent.keyDown(window, { key: 'Escape' })
    expect(screen.queryByTestId('custody-limits-overlay')).not.toBeInTheDocument()

    // Press "G" -> jumps directly into Stage 2 Spatial Atlas
    fireEvent.keyDown(window, { key: 'g' })
    expect(await screen.findByTestId('spatial-atlas-explorer')).toBeInTheDocument()
  })

  it('allows switching AlbersSpatialMapChart inline between Flat Albers Equal-Area and 3D Globe view while preserving all 51 states and 3 treaty polygons', () => {
    render(
      <AlbersSpatialMapChart
        title="United States Spatial Uncertainty & NIBRS Coverage Map"
        gazetteerPlaces={[]}
      />,
    )

    const mapSvg = screen.getByTestId('albers-spatial-map')
    const statesLayer = screen.getByTestId('albers-states-layer')
    expect(statesLayer.querySelectorAll('[data-state-abbr]')).toHaveLength(51)
    expect(mapSvg.querySelectorAll('[data-treaty-id]')).toHaveLength(3)

    // Switch inline to 3D Globe projection
    const globeBtn = screen.getByRole('button', { name: /Globe 3D/i })
    fireEvent.click(globeBtn)
    expect(globeBtn).toHaveAttribute('aria-pressed', 'true')
    expect(statesLayer.querySelectorAll('[data-state-abbr]').length).toBeGreaterThanOrEqual(45)

    // Switch back to Flat Albers Equal-Area
    const flatBtn = screen.getByRole('button', { name: /Flat Albers/i })
    fireEvent.click(flatBtn)
    expect(flatBtn).toHaveAttribute('aria-pressed', 'true')
    expect(statesLayer.querySelectorAll('[data-state-abbr]')).toHaveLength(51)
  })
})
