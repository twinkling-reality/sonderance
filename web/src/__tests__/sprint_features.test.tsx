import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
} from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { App } from '../App'
import { CrosswalksAndScoringPanels } from '../components/dynamics/CrosswalksAndScoringPanels'
import { StewardGovernancePanels } from '../components/community/StewardGovernancePanels'
import {
  buildUrlSearchFromState,
  readUrlState,
} from '../utils/urlSync'

describe('Sonderance Sprint Features — Deep-Linking, Dataset-First Artifacts, Search, Governance & Crosswalks', () => {
  afterEach(() => {
    vi.restoreAllMocks()
    window.history.replaceState({}, '', '/')
    document.documentElement.setAttribute('data-theme', 'light')
  })

  it('round-trips shareable URL deep-linking parameters and handles browser Back/Forward popstate sync cleanly', async () => {
    const search = buildUrlSearchFromState({
      section: 'understanding',
      inquiryId: 'inq-dual-modality-gap',
      depth: 'scholarly',
      ark: 'ark:/99999/s4ds_dual_01',
      theme: 'dark',
    })
    const parsed = readUrlState(search)
    expect(parsed).toEqual({
      section: 'understanding',
      inquiryId: 'inq-dual-modality-gap',
      depth: 'scholarly',
      ark: 'ark:/99999/s4ds_dual_01',
      theme: 'dark',
    })

    // Hydrate App directly from URL (?view=dynamics&theme=dark)
    window.history.replaceState({}, '', '/?view=dynamics&theme=dark')
    const fetchMock = vi.fn(async () => {
      return new Response(JSON.stringify({ count: 0, items: [] }), {
        status: 200,
      })
    })
    vi.stubGlobal('fetch', fetchMock)

    render(<App disableAutoBootstrap={true} />)

    expect(document.documentElement.getAttribute('data-theme')).toBe('dark')
    await waitFor(() => {
      expect(screen.getByTestId('crosswalks-panel')).toBeInTheDocument()
      expect(screen.getByTestId('forecast-scoring-ledger')).toBeInTheDocument()
    })

    // Simulate browser Back/Forward popstate to Stewardship view
    act(() => {
      window.history.replaceState({}, '', '/?view=community&theme=light')
      window.dispatchEvent(new PopStateEvent('popstate'))
    })

    await waitFor(() => {
      expect(screen.getByTestId('auth-session-panel')).toBeInTheDocument()
      expect(document.documentElement.getAttribute('data-theme')).toBe('light')
    })
  })

  it('renders dataset-first artifact_arks citation badges and keeps /api/v1/search hidden inside the collapsible custom inquiry drawer', async () => {
    const datasetArk = 'ark:/99999/s4ds_dual_modality_01'
    const searchHitArk = 'ark:/99999/s4asrt_rosenwald_01'

    const fetchMock = vi.fn(
      async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input)
        const method = init?.method ?? 'GET'
        if (url.startsWith('/api/v1/dynamics/datasets') && !url.includes('/rows')) {
          return new Response(
            JSON.stringify({
              count: 1,
              items: [
                {
                  id: 'ds-dual-1',
                  ark_id: datasetArk,
                  slug: 'dual-modality-fbi-cde-bjs-ncvs-national',
                  version: '1.0.0',
                  title: 'Dual-Modality BJS NCVS vs. FBI CDE National Panel',
                  unit_of_analysis: 'national-year',
                  row_count: 10,
                  parquet_sha256: 'a'.repeat(64),
                  is_synthetic: false,
                },
              ],
            }),
            { status: 200 },
          )
        }
        if (url.startsWith('/api/v1/understand') && method === 'POST') {
          return new Response(
            JSON.stringify({
              requested_depth: 'contextual',
              response_sha256: 'c'.repeat(64),
              freshness_banner: {
                status: 'FRESH',
                warning_active: false,
                stale_upstream_arks: [],
              },
              plan: {
                plan_id: '01950000-0000-7000-8000-000000000501',
                edition_tag: '2026.12',
                generated_at: '2026-12-09T00:00:00Z',
                planner_mode: 'deterministic_template_compiler',
                primary_modality: 'statistical_causal',
                active_disclosure_depth: 'contextual',
                epistemic_headline_badge: 'corroborated',
                layout_intent: 'single_focus_with_caveats',
                query_text: 'Compare BJS NCVS vs FBI UCR/NIBRS reporting gap',
                synthesis_ark_id: 'ark:/99999/s4plan_dual_01',
                lineage_manifest: {
                  merkle_lineage_sha256: 'd'.repeat(64),
                  overall_freshness: 'FRESH',
                  stale_upstream_triggers: [],
                },
                narrative_runs: [],
                view_blocks: [],
              },
              visible_interactions: [],
              visible_view_blocks: [],
              resolved_data_slices: {},
              visible_narrative_segments: [
                {
                  segment_id: 'seg_dual_l0',
                  min_disclosure_depth: 'summary',
                  rendered_text:
                    'Across the verified dual-modality panel, BJS NCVS hate victimizations exceed FBI police totals by ~30.1x while 2021 NIBRS coverage fell to 64.8%.',
                  resolved_metrics: {
                    mean_ncvs_fbi_gap_ratio: 30.1,
                    nibrs_2021_coverage_pct: 64.8,
                  },
                  assertion_arks: [],
                  evidence_span_arks: [],
                  artifact_arks: [datasetArk],
                  epistemic_status: 'corroborated',
                },
              ],
            }),
            { status: 200 },
          )
        }
        if (url.startsWith('/api/v1/search')) {
          return new Response(
            JSON.stringify({
              total_hits: 1,
              filtered_by_stewardship_count: 0,
              hits: [
                {
                  doc_kind: 'ASSERTION',
                  object_id: 'asrt-rosenwald-1',
                  ark_id: searchHitArk,
                  title_or_predicate: 'Rosenwald School Construction in Bolivar County',
                  snippet: 'Over 4,977 rural schools co-funded by Black communities and Julius Rosenwald Fund.',
                  combined_score: 0.94,
                  valid_edtf: '1917/1932',
                  evidentiary_status: 'CORROBORATED',
                },
              ],
            }),
            { status: 200 },
          )
        }
        if (url.startsWith('/api/v1/evidence/by-ark')) {
          const requestedArk = new URL(`http://localhost${url}`).searchParams.get('ark') ?? datasetArk
          return new Response(
            JSON.stringify({
              ark_id: requestedArk,
              object_kind: 'STATISTICAL_DATASET',
              title: 'Dual-Modality BJS NCVS vs. FBI CDE National Panel',
              summary: 'Verified CAS Apache Parquet frame.',
              evidence_spans: [],
              citation_bundle: {
                ark_id: requestedArk,
                bibtex: '@misc{sonderance_dual}',
                csl_json: { id: requestedArk },
              },
            }),
            { status: 200 },
          )
        }
        return new Response(JSON.stringify({ count: 0, items: [] }), {
          status: 200,
        })
      },
    )
    vi.stubGlobal('fetch', fetchMock)

    render(<App disableAutoBootstrap={true} initialPhase="workspace" />)

    // Verify landing Inquiry stage has ZERO visible search inputs (v19 calm invariant)
    expect(screen.queryByTestId('collapsible-corpus-search-panel')).not.toBeInTheDocument()
    expect(screen.queryByTestId('corpus-search-input')).not.toBeInTheDocument()

    // Verify dataset-first narrative & clickable artifact_arks citation badge opens EvidenceDrawer
    const artifactBadge = await screen.findByTestId('artifact-citation-badge')
    expect(artifactBadge).toHaveTextContent(/Artifact/i)
    fireEvent.click(artifactBadge)
    await waitFor(() => {
      expect(screen.getByTestId('evidence-drawer')).toBeInTheDocument()
      expect(window.location.search).toContain(encodeURIComponent(datasetArk))
    })

    // Open collapsible custom inquiry drawer -> live /api/v1/search lookup works
    fireEvent.click(screen.getByTestId('toggle-custom-inquiry-btn'))
    const searchInput = await screen.findByTestId('corpus-search-input')
    fireEvent.change(searchInput, { target: { value: 'Rosenwald' } })
    fireEvent.click(screen.getByTestId('corpus-search-btn'))

    await waitFor(() => {
      expect(screen.getByTestId('corpus-search-results')).toHaveTextContent(
        /Rosenwald School Construction in Bolivar County/i,
      )
    })
  })

  it('surfaces StewardGovernancePanels (auth/me dev session, Ed25519 audit-chain verify, steward roster, 11 manifests & jobs)', async () => {
    let signedInActor = 'anonymous'
    let signedInMethod = 'local_open'

    const fetchMock = vi.fn(
      async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input)
        const method = init?.method ?? 'GET'
        if (url === '/api/v1/auth/me') {
          return new Response(
            JSON.stringify({
              actor_id: signedInActor,
              role: signedInActor === 'anonymous' ? 'PUBLIC_READER' : 'STEWARD',
              auth_method: signedInMethod,
              orcid_id: null,
              effective_auth_mode: 'open_local',
              orcid_oauth_configured: false,
              dev_steward_session_available: true,
            }),
            { status: 200 },
          )
        }
        if (url.startsWith('/api/v1/auth/dev-session') && method === 'POST') {
          signedInActor = 'dr_chen_steward'
          signedInMethod = 'dev_steward_session'
          return new Response(
            JSON.stringify({
              authenticated: true,
              principal: {
                actor_id: signedInActor,
                role: 'STEWARD',
                auth_method: signedInMethod,
                orcid_id: null,
              },
            }),
            { status: 200 },
          )
        }
        if (url.startsWith('/api/v1/community/audit-chain/verify')) {
          return new Response(
            JSON.stringify({
              is_valid: true,
              checked_event_count: 7,
              head_event_sha256: 'e'.repeat(64),
              first_broken_sequence: null,
              violation_detail: null,
            }),
            { status: 200 },
          )
        }
        if (url.startsWith('/api/v1/community/audit-chain')) {
          return new Response(
            JSON.stringify({
              count: 1,
              offset: 0,
              limit: 30,
              items: [
                {
                  id: 'ev-1',
                  sequence_number: 1,
                  event_type: 'CONTRIBUTION_ADJUDICATED',
                  actor_id: 'dr_chen_steward',
                  target_ark_id: 'ark:/99999/s4contrib_01',
                  attestation_mode: 'ED25519_ORCID',
                  ed25519_signature_hex: 'a'.repeat(128),
                  signed_nonce: 'nonce-1',
                  payload_sha256: 'b'.repeat(64),
                  event_metadata: {},
                  prev_event_sha256: '0'.repeat(64),
                  event_sha256: 'e'.repeat(64),
                  occurred_at: '2026-12-09T00:00:00Z',
                },
              ],
            }),
            { status: 200 },
          )
        }
        if (url.startsWith('/api/v1/community/stewards')) {
          return new Response(
            JSON.stringify({
              count: 1,
              items: [
                {
                  id: 'st-1',
                  actor_id: 'dr_chen_steward',
                  display_label: 'Dr. Mei Chen (Archival Steward)',
                  attestation_mode: 'ED25519_ORCID',
                  orcid_id: '0000-0002-1825-0097',
                  orcid_verified_at: '2026-12-01T00:00:00Z',
                  key_fingerprint_sha256: 'f'.repeat(64),
                  communities: ['chinese-american-delta-history'],
                  roles: ['SCHOLAR_REVIEWER'],
                  affiliation_institution: 'Pacific Archival Consortium',
                  registered_at: '2026-12-01T00:00:00Z',
                  revoked_at: null,
                  revocation_reason: null,
                },
              ],
            }),
            { status: 200 },
          )
        }
        if (url === '/api/v1/ingestion/manifests') {
          return new Response(
            JSON.stringify({
              count: 1,
              items: [
                {
                  filename: '01_exclusion_era.yaml',
                  manifest_slug: 'exclusion-era-records',
                  manifest_version: '1.0.0',
                  title: 'Exclusion Era Primary Congressional & Consular Records',
                  description: 'Offline deterministic batch manifest.',
                  counts: { sources: 4, entities: 6, assertions: 12 },
                },
              ],
            }),
            { status: 200 },
          )
        }
        if (url.startsWith('/api/v1/jobs')) {
          return new Response(
            JSON.stringify({
              count: 1,
              items: [
                {
                  id: 'job-0001-aaaa',
                  job_type: 'seed_full_catalog',
                  status: 'SUCCEEDED',
                  progress_pct: 100,
                  progress_message: 'Materialized 11 manifests cleanly.',
                },
              ],
            }),
            { status: 200 },
          )
        }
        return new Response(JSON.stringify({ count: 0, items: [] }), {
          status: 200,
        })
      },
    )
    vi.stubGlobal('fetch', fetchMock)

    const onInspectArk = vi.fn()
    render(
      <StewardGovernancePanels
        editionReadyVersion={1}
        onInspectArk={onInspectArk}
      />,
    )

    await waitFor(() => {
      expect(screen.getByTestId('steward-roster-panel')).toHaveTextContent(
        'Dr. Mei Chen (Archival Steward)',
      )
      expect(screen.getByTestId('manifests-jobs-panel')).toHaveTextContent(
        'Exclusion Era Primary Congressional & Consular Records',
      )
    })

    // Start local dev steward session
    fireEvent.click(screen.getByTestId('start-dev-session-btn'))
    await waitFor(() => {
      expect(screen.getByTestId('auth-session-panel')).toHaveTextContent(
        'dr_chen_steward',
      )
    })

    // Verify Ed25519 hash chain
    fireEvent.click(screen.getByTestId('verify-audit-chain-btn'))
    await waitFor(() => {
      expect(
        screen.getByTestId('audit-chain-verification-result'),
      ).toHaveTextContent('Ed25519 Audit Chain Verified (7 events intact)')
    })
  })

  it('surfaces CrosswalksAndScoringPanels (CT-2022 mass-conservation preview and /forecasts/{id}/score ledger)', async () => {
    const onInspectArk = vi.fn()
    const onForecastScored = vi.fn(async () => {})

    const fetchMock = vi.fn(
      async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input)
        const method = init?.method ?? 'GET'
        if (url === '/api/v1/dynamics/crosswalks') {
          return new Response(
            JSON.stringify({
              count: 1,
              items: [
                {
                  id: 'xw-ct-2022',
                  ark_id: 'ark:/99999/s4xw_ct2022',
                  slug: 'ct-2022-counties-to-planning-regions',
                  version: '1.0.0',
                  title: 'Connecticut 2022 8-County to 9-Planning-Region Crosswalk',
                  source_geography_regime: 'CT_8_LEGACY_COUNTIES',
                  target_geography_regime: 'CT_9_PLANNING_REGIONS_2022',
                  valid_edtf: '2022-06/..',
                  weighting_method: 'POPULATION_WEIGHTED_INTERSECTION',
                  methodology_note:
                    'Conserves extensive county totals across the 2022 Census county-equivalent transition.',
                  source_uri: null,
                  license_uri: null,
                  canonical_sha256: '9'.repeat(64),
                  is_synthetic: false,
                  weight_count: 2,
                  weights: [
                    {
                      source_unit_code: '09003',
                      source_unit_label: 'Hartford County',
                      target_unit_code: '09110',
                      target_unit_label: 'Capitol Planning Region',
                      allocation_weight: 0.75,
                      overlap_area_sq_km: 1450.2,
                    },
                    {
                      source_unit_code: '09003',
                      source_unit_label: 'Hartford County',
                      target_unit_code: '09140',
                      target_unit_label: 'Naugatuck Valley Planning Region',
                      allocation_weight: 0.25,
                      overlap_area_sq_km: 482.5,
                    },
                  ],
                },
              ],
            }),
            { status: 200 },
          )
        }
        if (url.includes('/score') && method === 'POST') {
          return new Response(
            JSON.stringify({
              id: 'fc-eligible-1',
              ark_id: 'ark:/99999/s4fc_ncvs_01',
              realized_evaluation: {
                status: 'SCORED_CALIBRATED_FORECAST',
                mean_crps: 2.41,
                mean_winkler_80: 9.85,
                mean_winkler_95: 14.2,
                realized_coverage_80: 1.0,
                realized_coverage_95: 1.0,
              },
            }),
            { status: 200 },
          )
        }
        return new Response(JSON.stringify({ count: 0, items: [] }), {
          status: 200,
        })
      },
    )
    vi.stubGlobal('fetch', fetchMock)

    render(
      <CrosswalksAndScoringPanels
        forecasts={[
          {
            id: 'fc-eligible-1',
            ark_id: 'ark:/99999/s4fc_ncvs_01',
            target_quantity: 'Audited Household Survey Rate',
            geographic_scope: 'US National',
            eligibility_gate_passed: true,
            failed_gate_code: null,
            abstention_rationale: null,
            preregistration_sha256: '8'.repeat(64),
            backtest_metrics: {
              n_origins: 10,
              n_evaluations: 40,
              candidate_crps: 5.1,
              seasonal_naive_crps: 11.2,
              drift_crps: 12.4,
              winkler_80: 21.0,
              winkler_95: 32.0,
              empirical_coverage_80: 0.82,
              empirical_coverage_95: 0.95,
            },
            forecast_intervals: [
              {
                horizon_step: 1,
                q025: 30,
                q10: 35,
                q25: 38,
                q50: 42,
                q75: 46,
                q90: 49,
                q975: 54,
              },
            ],
            manski_bounds_fallback: [],
            freshness_status: 'FRESH',
          },
        ]}
        onInspectArk={onInspectArk}
        onForecastScored={onForecastScored}
      />,
    )

    // Verify CT-2022 crosswalk & mass-conservation delta == 0.0000
    await waitFor(() => {
      expect(
        screen.getByTestId('crosswalk-harmonization-preview'),
      ).toHaveTextContent('Δ = 0.0000')
      expect(
        screen.getByTestId('crosswalk-harmonization-preview'),
      ).toHaveTextContent('Capitol Planning Region')
    })

    // Submit realized outcomes to /api/v1/dynamics/forecasts/{id}/score
    fireEvent.click(screen.getByTestId('submit-forecast-score-btn'))
    await waitFor(() => {
      expect(screen.getByTestId('forecast-scoring-ledger')).toHaveTextContent(
        /SCORED_CALIBRATED_FORECAST/i,
      )
      expect(onForecastScored).toHaveBeenCalledTimes(1)
    })
  })

  it('walks through the 3-stage Siterra journey: Opening -> 2-Step Detroit Setup -> Workspace -> / Ask & S/W Sources/Limits overlays', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.startsWith('/api/v1/search')) {
        return new Response(
          JSON.stringify({
            total_hits: 1,
            filtered_by_stewardship_count: 0,
            hits: [
              {
                doc_kind: 'entity',
                object_id: 'ent-rock-springs',
                ark_id: 'ark:/99999/s4ent_rock_springs',
                title_or_predicate: 'Rock Springs Massacre (1885)',
                snippet: 'Wyoming Territory primary record',
                combined_score: 0.99,
                valid_edtf: '1885-09-02',
                evidentiary_status: 'corroborated',
              },
            ],
          }),
          { status: 200 },
        )
      }
      return new Response(JSON.stringify({ count: 0, items: [] }), {
        status: 200,
      })
    })
    vi.stubGlobal('fetch', fetchMock)

    render(<App disableAutoBootstrap={true} />)

    // Stage 1: OpeningStage with 4-beat carousel & Press Enter to start
    expect(screen.getByTestId('opening-start-btn')).toBeInTheDocument()
    fireEvent.click(screen.getByTestId('opening-start-btn'))

    // Stage 2: Detroit 2-Step Setup (1/2 -> 2/2 -> Launch)
    expect(
      screen.getByText(/Which historical archive or empirical panel/i),
    ).toBeInTheDocument()
    fireEvent.click(screen.getByTestId('setup-primary-action-btn'))
    expect(
      screen.getByText(/Focus on a specific inquiry, or ask your own question/i),
    ).toBeInTheDocument()

    // Jump straight into Stage 3 Workspace via Space / Open Full Workspace button
    fireEvent.click(screen.getByRole('button', { name: /OPEN FULL WORKSPACE/i }))

    await waitFor(() => {
      expect(screen.getByTestId('nav-understanding')).toBeInTheDocument()
    })

    // "/" opens Siterra AskOverlay with live corpus search
    fireEvent.keyDown(window, { key: '/' })
    const askOverlay = await screen.findByTestId('siterra-ask-overlay')
    expect(askOverlay).toBeInTheDocument()
    fireEvent.keyDown(window, { key: 'Escape' })
    await waitFor(() => {
      expect(screen.queryByTestId('siterra-ask-overlay')).not.toBeInTheDocument()
    })

    // "S" opens Siterra Sources & Custody overlay, "W" switches to Limits & Trauma Gate
    fireEvent.keyDown(window, { key: 's' })
    const sourcesOverlay = await screen.findByTestId('sources-limits-overlay')
    expect(sourcesOverlay).toHaveTextContent(/Direct ARK provenance lookup/i)
    fireEvent.keyDown(window, { key: 'w' })
    expect(sourcesOverlay).toHaveTextContent(/R2\/R3 Archival Trauma Content Gate/i)
    fireEvent.keyDown(window, { key: 'Escape' })
    await waitFor(() => {
      expect(
        screen.queryByTestId('sources-limits-overlay'),
      ).not.toBeInTheDocument()
    })
  })
})
