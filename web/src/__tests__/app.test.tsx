import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { AlbersSpatialMapChart } from '../components/charts/AlbersSpatialMapChart'
import { DualModalityReportingChart } from '../components/charts/DualModalityReportingChart'
import { EmpiricalBayesShrinkageChart } from '../components/charts/EmpiricalBayesShrinkageChart'
import { HonestDidBreakdownChart } from '../components/charts/HonestDidBreakdownChart'
import { ManskiBoundsChart } from '../components/charts/ManskiBoundsChart'
import { MseCaptureRecaptureChart } from '../components/charts/MseCaptureRecaptureChart'
import { PeltBreakOverlayChart } from '../components/charts/PeltBreakOverlayChart'
import { ProvenanceLineageDagChart } from '../components/charts/ProvenanceLineageDagChart'
import { QuantileDotplotChart } from '../components/charts/QuantileDotplotChart'
import { LegalScopeBanner } from '../components/community/LegalScopeBanner'
import { EpistemicAbstentionCard } from '../components/understanding/EpistemicAbstentionCard'
import { QuadripartiteR3FirewallCard } from '../components/understanding/QuadripartiteR3FirewallCard'
import { StalenessBanner } from '../components/understanding/StalenessBanner'
import { computeEpisodeBracketsFromRows } from '../utils/mseBrackets'
import type {
  AbstentionDiagnosticBlock,
  EvidenceDossierResponse,
  ResolvedUnderstandingResponse,
} from '../generated/contracts'

describe('Sonderance Editorial Web Platform — Epistemic & Ethical Visual Invariants', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('ManskiBoundsChart strictly omits any midpoint or central trend line when forbid_central_point_line is true', () => {
    const onSelectGamma = vi.fn()
    render(
      <ManskiBoundsChart
        title="Manski Underreporting Sensitivity Bounds"
        forbidCentralPointLine={true}
        onSelectGamma={onSelectGamma}
        rows={[
          { label: 'gamma_0.15', gamma: 0.15, lower: 12.4, upper: 82.6 },
          { label: 'gamma_0.25', gamma: 0.25, lower: 12.4, upper: 49.6 },
          { label: 'gamma_0.50', gamma: 0.5, lower: 12.4, upper: 24.8 },
          { label: 'gamma_0.75', gamma: 0.75, lower: 12.4, upper: 16.5 },
        ]}
      />,
    )

    const svg = screen.getByTestId('manski-bounds-chart')
    expect(svg).toHaveAttribute('data-forbid-central-line', 'true')

    // Constitutional invariant: zero <path>, <polyline>, <line>, <circle>, or <linearGradient> trend/fan elements
    expect(svg.querySelectorAll('path')).toHaveLength(0)
    expect(svg.querySelectorAll('polyline')).toHaveLength(0)
    expect(svg.querySelectorAll('line')).toHaveLength(0)
    expect(svg.querySelectorAll('circle')).toHaveLength(0)
    expect(svg.querySelectorAll('linearGradient')).toHaveLength(0)

    const slider = screen.getByTestId('manski-gamma-slider')
    fireEvent.change(slider, { target: { value: '2' } })
    expect(onSelectGamma).toHaveBeenCalledWith(0.5)
  })

  it('renders QuantileDotplotChart, EmpiricalBayesShrinkageChart, and PeltBreakOverlayChart from structured data', () => {
    render(
      <div>
        <QuantileDotplotChart
          title="Calibrated NCVS Survey Forecast"
          intervals={[
            {
              horizon_step: 1,
              q025: 180,
              q10: 192,
              q25: 204,
              q50: 216,
              q75: 229,
              q90: 241,
              q975: 255,
            },
          ]}
          scorecard={{
            n_origins: 8,
            n_evaluations: 8,
            candidate_crps: 4.12,
            seasonal_naive_crps: 7.85,
            drift_crps: 6.44,
            winkler_80: 29.1,
            winkler_95: 44.2,
            empirical_coverage_80: 0.875,
            empirical_coverage_95: 1.0,
          }}
          preregistrationSha256="a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4e5f6a1b2"
        />
        <EmpiricalBayesShrinkageChart
          title="Small-Area County Shrinkage"
          globalReferenceRate={4.5}
          units={[
            {
              unit_id: 'Alpine County, CA',
              count: 1,
              population: 1190,
              crude_rate: 84.03,
              shrunk_rate: 6.12,
              shrinkage_weight: 0.04,
              credible_lower: 1.9,
              credible_upper: 13.4,
            },
          ]}
        />
        <PeltBreakOverlayChart
          title="FBI SRS-to-NIBRS Participation Series"
          series={[
            { period: 2020, value: 8263, coverage: 0.934 },
            { period: 2021, value: 7262, coverage: 0.648 },
            { period: 2022, value: 11634, coverage: 0.912 },
          ]}
          breaks={[
            {
              break_index: 1,
              break_period: 2021,
              pre_mean: 8263,
              post_mean: 7262,
              relative_change: -0.121,
              classification: 'MEASUREMENT_COVERAGE_BREAK',
              matched_known_break_label:
                '2021 FBI SRS Retirement & Initial NIBRS Participation Drop (64.8% coverage)',
            },
          ]}
        />
      </div>,
    )

    const dotplot = screen.getByTestId('quantile-dotplot')
    expect(dotplot.querySelectorAll('circle')).toHaveLength(20)
    expect(screen.getByText(/4\.120/)).toBeInTheDocument()

    expect(screen.getByTestId('eb-shrinkage-chart')).toBeInTheDocument()
    expect(screen.getByTestId('pelt-break-marker')).toBeInTheDocument()
    expect(screen.getByText(/MEASUREMENT_COVERAGE_BREAK/)).toBeInTheDocument()
  })

  it('renders EpistemicAbstentionCard and StalenessBanner with upstream stale ARKs', () => {
    const abstentionBlock: AbstentionDiagnosticBlock = {
      block_id: 'blk_abstention_diagnostic',
      block_type: 'abstention_diagnostic',
      failed_gate: 'GATE_1_UNIDENTIFIED_REPORTING_DYNAMICS',
      requested_target_description:
        'Annual Police-Recorded Bias Incident Count (United States)',
      formal_obstruction_summary: {
        segment_id: 'seg_obs',
        epistemic_status: 'methodological_abstention',
        template_text:
          'Observed administrative series conflates latent prevalence Y* with unanchored agency reporting p_t.',
      },
      fallback_bounds_block_id: 'blk_manski_historical_bounds',
      unlock_requirements: [
        'Independent capture-recapture (MSE) or representative victimization survey audit',
        'Consistent reporting regime without unmodeled statutory reclassification',
      ],
    }

    const onInspectArk = vi.fn()
    render(
      <div>
        <StalenessBanner
          freshnessBanner={{
            status: 'STALE_DEPENDENCY',
            warning_active: true,
            banner_message:
              'Upstream assertion revision updated after synthesis compilation.',
            stale_upstream_arks: ['ark:/99999/s4asrt_rock_springs_v2'],
          }}
          lineageManifest={{
            merkle_lineage_sha256:
              'f0e1d2c3b4a5f0e1d2c3b4a5f0e1d2c3b4a5f0e1d2c3b4a5f0e1d2c3b4a5f0e1',
            overall_freshness: 'STALE_DEPENDENCY',
            stale_upstream_triggers: ['ark:/99999/s4asrt_rock_springs_v2'],
          }}
          canSimulateUpstreamRevision={false}
          simulatingRevision={false}
          onSimulateUpstreamRevision={() => {}}
          onRecompileFresh={() => {}}
          onInspectArk={onInspectArk}
        />
        <EpistemicAbstentionCard
          block={abstentionBlock}
          synthesisArkId="ark:/99999/s4plan_abstention_01"
          onInspectArk={onInspectArk}
        />
      </div>,
    )

    const banner = screen.getByTestId('staleness-banner')
    expect(within(banner).getByText(/STALE_DEPENDENCY/)).toBeInTheDocument()
    expect(
      within(banner).getByText(/Upstream assertion revision updated/),
    ).toBeInTheDocument()

    const abstention = screen.getByTestId('epistemic-abstention-card')
    expect(
      within(abstention).getByText(/GATE_1_UNIDENTIFIED_REPORTING_DYNAMICS/),
    ).toBeInTheDocument()
    expect(
      within(abstention).getByText(/Independent capture-recapture \(MSE\)/),
    ).toBeInTheDocument()
    expect(
      within(abstention).getByRole('link', {
        name: /Jump to Fallback Manski Bounds/i,
      }),
    ).toHaveAttribute('href', '#block-blk_manski_historical_bounds')
  })

  it(' enforces LegalDeterminationStatus divergence callouts and R3 quadripartite legal-scope separation', () => {
    render(
      <div>
        <LegalScopeBanner
          legalDetermination={{
            applicable: true,
            proceeding_type: 'GRAND_JURY',
            outcome: 'NO_BILL_RETURNED',
            burden_of_proof: 'PROBABLE_CAUSE',
            jurisdiction_label:
              'Third Judicial District Court, Sweetwater County, Wyoming Territory',
            determination_date_edtf: '1885-10-07',
            divergence_note:
              'Local grand jury refused indictment claiming community silence, starkly diverging from Congressional indemnity findings.',
          }}
        />
        <LegalScopeBanner
          r3Case={{
            id: 'r3-case-01',
            event_entity_id: 'ent-01',
            event_ark_id: 'ark:/99999/s4ent_case_01',
            event_label: 'Municipal Community Center Vandalism Docket',
            documented_event_summary:
              'Documented physical damage on municipal court docket; private witnesses redacted.',
            official_charges: [
              {
                docket_category: 'Felony Institutional Property Damage',
                filing_stage: 'INFORMATION_FILED',
              },
            ],
            alleged_motives: [
              {
                alleged_motive: 'Bias animus alleged from scene graffiti',
                asserted_by: 'Municipal Civil Rights Intake',
              },
            ],
            adjudicated_findings: [
              {
                outcome: 'ENHANCEMENT_NOT_CHARGED_DISCRETION',
                proceeding: 'District Court Plea Disposition',
              },
            ],
            bias_motive_established_in_law: false,
            private_living_persons_redacted: true,
            disposition_last_verified_at: '2026-12-01T00:00:00Z',
          }}
        />
      </div>,
    )

    const banners = screen.getAllByTestId('legal-scope-banner')
    expect(banners).toHaveLength(2)

    expect(banners[0]).toHaveTextContent('NO_BILL_RETURNED')
    expect(banners[0]).toHaveTextContent(
      'Local grand jury refused indictment claiming community silence',
    )

    expect(banners[1]).toHaveTextContent('1. Documented Event Summary')
    expect(banners[1]).toHaveTextContent('2. Official Charging Instruments')
    expect(banners[1]).toHaveTextContent('3. Attributed Alleged Motives')
    expect(banners[1]).toHaveTextContent('4. Adjudicated Legal Findings')
    expect(banners[1]).toHaveTextContent('Living Private Persons Redacted: true')
    expect(banners[1]).toHaveTextContent('No (Unadjudicated / Base Plea)')
  })

  it('switches progressive disclosure tiers (L0..L3) via GET /api/v1/understand/{plan_id} and enforces R2/R3 Trauma Content Gate opt-in unlock flow', async () => {
    const planId = '01950000-0000-7000-8000-000000000101'
    const witnessArk = 'ark:/99999/s4span_rock_springs_memorial_28'

    const makeUnderstandingPayload = (
      depth: 'summary' | 'contextual' | 'scholarly' | 'raw_evidence',
    ): ResolvedUnderstandingResponse => ({
      requested_depth: depth,
      response_sha256:
        '1122334455667788112233445566778811223344556677881122334455667788',
      freshness_banner: {
        status: 'FRESH',
        warning_active: false,
        stale_upstream_arks: [],
      },
      plan: {
        plan_id: planId,
        edition_tag: '2026.12',
        generated_at: '2026-12-08T00:00:00Z',
        planner_mode: 'deterministic_template_compiler',
        primary_modality: 'chronological',
        active_disclosure_depth: depth,
        epistemic_headline_badge: 'corroborated',
        layout_intent: 'single_focus_with_caveats',
        query_text: '1885 Rock Springs Massacre chronology',
        synthesis_ark_id: 'ark:/99999/s4plan_rs_01',
        lineage_manifest: {
          merkle_lineage_sha256:
            '9988776655443322998877665544332299887766554433229988776655443322',
          overall_freshness: 'FRESH',
          stale_upstream_triggers: [],
        },
        narrative_runs: [
          {
            segment_id: 'seg_summary',
            min_disclosure_depth: 'summary',
            template_text: 'Lead chronological synthesis.',
            assertion_ids: ['01950000-0000-7000-8000-000000000201'],
            evidence_span_ids: ['01950000-0000-7000-8000-000000000301'],
            epistemic_status: 'corroborated',
          },
        ],
        view_blocks: [],
      },
      visible_interactions: [],
      visible_view_blocks: [],
      resolved_data_slices: {},
      visible_narrative_segments: [
        {
          segment_id: 'seg_summary',
          min_disclosure_depth: 'summary',
          rendered_text:
            'Chinese diplomatic memorial documents 28 Chinese miners killed on 1885-09-02.',
          resolved_metrics: { lead_edtf: '1885-09-02', supporting_spans: 1 },
          assertion_arks: ['ark:/99999/s4asrt_rs_28'],
          evidence_span_arks: [witnessArk],
          epistemic_status: 'corroborated',
        },
        ...(depth === 'scholarly' || depth === 'raw_evidence'
          ? [
              {
                segment_id: 'seg_scholarly',
                min_disclosure_depth: 'scholarly' as const,
                rendered_text:
                  'Compiled 4-bound EDTF interval guarantees 1 continuous core day at revision v1.',
                resolved_metrics: { core_days: 1, rev_num: 1 },
                assertion_arks: ['ark:/99999/s4asrt_rs_28'],
                evidence_span_arks: [],
                epistemic_status: 'corroborated' as const,
              },
            ]
          : []),
      ],
      raw_evidence_witnesses:
        depth === 'raw_evidence'
          ? [
              {
                evidence_span_id: '01950000-0000-7000-8000-000000000301',
                span_ark_id: witnessArk,
                source_ark_id: 'ark:/99999/s4src_frus_1885',
                source_title:
                  'Chinese Diplomatic Note & Miners’ Memorial on Rock Springs Massacre (FRUS 1885)',
                source_uri:
                  'https://history.state.gov/historicaldocuments/frus1885/rock-springs-memorial',
                copyright_status_uri:
                  'http://rightsstatements.org/vocab/NoC-US/1.0/',
                exact_quote:
                  '28 Chinese miners were killed, 15 Chinese miners were wounded, and 79 dwellings were burned',
                char_start: 192,
                char_end: 283,
                span_sha256:
                  'aaaa1111bbbb2222cccc3333dddd4444aaaa1111bbbb2222cccc3333dddd4444',
                source_content_sha256:
                  'bbbb2222cccc3333dddd4444eeee5555bbbb2222cccc3333dddd4444eeee5555',
              },
            ]
          : [],
    })

    const unlockedDossier: EvidenceDossierResponse = {
      kind: 'EVIDENCE_SPAN',
      ark_id: witnessArk,
      witness: {
        span_id: '01950000-0000-7000-8000-000000000301',
        span_ark: witnessArk,
        stance: 'SUPPORTS',
        exact_quote:
          '28 Chinese miners were killed, 15 Chinese miners were wounded, and 79 dwellings were burned',
        prefix_context: 'Rock Springs, Sweetwater County, Wyoming Territory; ',
        suffix_context: ' with property losses appraised at $147,748.74.',
        char_start: 192,
        char_end: 283,
        iiif_canvas_uri: 'https://www.loc.gov/iiif/frus1885/p1',
        iiif_xywh: '140,220,640,160',
        is_uncertain_transcription: false,
        contains_harmful_historical_language: false,
        translation_en: null,
        span_sha256:
          'aaaa1111bbbb2222cccc3333dddd4444aaaa1111bbbb2222cccc3333dddd4444',
        source: {
          id: '01950000-0000-7000-8000-000000000401',
          ark_id: 'ark:/99999/s4src_frus_1885',
          uri: 'https://history.state.gov/historicaldocuments/frus1885/rock-springs-memorial',
          title:
            'Chinese Diplomatic Note & Miners’ Memorial on Rock Springs Massacre (FRUS 1885)',
          source_type: 'DIPLOMATIC_MEMORIAL',
          holding_institution: 'US Department of State (FRUS)',
          reported_edtf: '1885-11-30',
          copyright_status_uri: 'http://rightsstatements.org/vocab/NoC-US/1.0/',
          tk_bc_labels: [],
          stewardship_communities: [
            'chinese-american-railroad-and-mining-descendants',
          ],
          risk_tier: 'R2_SENSITIVE_TRAUMA_OR_CULTURAL',
          content_sha256:
            'bbbb2222cccc3333dddd4444eeee5555bbbb2222cccc3333dddd4444eeee5555',
          language_code: 'en',
          ocr_legibility_score: 0.99,
          provenance_chain_root_id: null,
          provenance_root_ark: 'ark:/99999/s4src_frus_1885',
          provenance_root_title:
            'Chinese Diplomatic Note & Miners’ Memorial on Rock Springs Massacre (FRUS 1885)',
          metadata: {},
        },
      },
      linked_assertions: [
        {
          assertion_id: '01950000-0000-7000-8000-000000000201',
          ark_id: 'ark:/99999/s4asrt_rs_28',
          revision_ark_id: 'ark:/99999/s4asrt_rs_28.v1',
          predicate: 'casualty_count_killed',
          summary_statement:
            'Chinese diplomatic memorial documents 28 Chinese miners killed.',
          valid_edtf: '1885-09-02',
          epistemic_state: {
            comprehension_mode: 'EVALUATED_HISTORICAL_ASSERTION',
            polarity: 'AFFIRMED',
            evidentiary_status: 'PRIMARY_CONTEMPORANEOUS',
            corroboration_profile: {
              supporting_evidence_span_count: 1,
              independent_provenance_chain_count: 1,
            },
          },
        },
      ],
      stewardship: {
        effective_access_level: 'ATTRIBUTION_AND_WARNING_REQUIRED',
        requires_trauma_content_gate: true,
        public_accountability_floor_applied: false,
        attribution_notices: [
          '[Chinese Railroad & Mining Descendants] Honor named and unnamed victims without spectacle.',
        ],
        active_tk_bc_labels: [],
      },
      citation_bundle: {
        ark_id: 'ark:/99999/s4src_frus_1885',
        status: 'ACTIVE',
        bibtex: '@misc{frus1885_rock_springs, title={Chinese Diplomatic Note}}',
      },
    }

    let postUnderstandCount = 0
    const getDepthCalls: string[] = []

    const fetchMock = vi.fn(
      async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input)
        const headers = (init?.headers ?? {}) as Record<string, string>
        const traumaHeader = headers['X-Acknowledge-Trauma-Gate']

        if (url.startsWith('/api/v1/entities')) {
          return new Response(
            JSON.stringify({
              count: 1,
              items: [
                {
                  id: '01950000-0000-7000-8000-000000000001',
                  ark_id: 'ark:/99999/s4ent_rs',
                  entity_type: 'HISTORICAL_EVENT',
                  canonical_label: '1885 Rock Springs Massacre',
                  persona_cluster_id: null,
                },
              ],
            }),
            { status: 200 },
          )
        }
        if (
          url.startsWith('/api/v1/assertions') ||
          url.startsWith('/api/v1/dynamics/')
        ) {
          return new Response(JSON.stringify({ count: 0, items: [] }), {
            status: 200,
          })
        }
        if (url === '/api/v1/understand' && init?.method === 'POST') {
          postUnderstandCount += 1
          return new Response(
            JSON.stringify(makeUnderstandingPayload('contextual')),
            { status: 200 },
          )
        }
        if (url.startsWith(`/api/v1/understand/${planId}`)) {
          const parsedUrl = new URL(url, 'http://localhost')
          const depth = (parsedUrl.searchParams.get('depth') ??
            'contextual') as
            | 'summary'
            | 'contextual'
            | 'scholarly'
            | 'raw_evidence'
          getDepthCalls.push(depth)
          return new Response(
            JSON.stringify(makeUnderstandingPayload(depth)),
            { status: 200 },
          )
        }
        if (url.startsWith('/api/v1/evidence/by-ark')) {
          if (traumaHeader !== 'true') {
            return new Response(
              JSON.stringify({
                error: {
                  code: 'TRAUMA_CONTENT_GATE_REQUIRED',
                  message:
                    'Opt-in distressing/graphic historical content acknowledgment required before viewing.',
                  ark_id: witnessArk,
                  risk_tier: 'R2_SENSITIVE_TRAUMA_OR_CULTURAL',
                  requires_trauma_content_gate: true,
                  attribution_notices: [
                    '[Chinese Railroad & Mining Descendants] Honor named and unnamed victims without spectacle.',
                  ],
                  active_tk_bc_labels: ['BC_CV'],
                },
              }),
              { status: 403 },
            )
          }
          return new Response(JSON.stringify(unlockedDossier), { status: 200 })
        }
        return new Response(JSON.stringify({}), { status: 200 })
      },
    )

    vi.stubGlobal('fetch', fetchMock)

    render(<App initialSection="understanding" disableAutoBootstrap={true} />)

    // Verify single <h1> per view and default unacknowledged trauma gate toggle
    expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1)
    const traumaToggle = screen.getByTestId('trauma-gate-toggle')
    expect(traumaToggle).toHaveAttribute('aria-pressed', 'false')

    // Wait for initial UnderstandingPlan render
    await waitFor(() => {
      expect(
        screen.getByText(/Chinese diplomatic memorial documents 28 Chinese miners killed/),
      ).toBeInTheDocument()
    })
    expect(postUnderstandCount).toBe(1)

    // Switch progressive disclosure tiers L0 -> L2 -> L3 without re-invoking POST /api/v1/understand!
    const switcher = screen.getByTestId('disclosure-depth-switcher')
    fireEvent.click(within(switcher).getByRole('tab', { name: /L2/i }))
    await waitFor(() => {
      expect(
        screen.getByText(/Compiled 4-bound EDTF interval guarantees 1 continuous core day/),
      ).toBeInTheDocument()
    })

    fireEvent.click(within(switcher).getByRole('tab', { name: /L3/i }))
    await waitFor(() => {
      expect(
        screen.getByTestId('raw-evidence-witnesses-panel'),
      ).toBeInTheDocument()
    })
    expect(postUnderstandCount).toBe(1)
    expect(getDepthCalls).toEqual(['scholarly', 'raw_evidence'])

    // Click inline Witness Span citation badge -> triggers 403 TRAUMA_CONTENT_GATE_REQUIRED interstitial
    const witnessButtons = screen.getAllByTestId('citation-badge')
    const spanBadge = witnessButtons.find((btn) =>
      btn.textContent?.includes('Witness Span'),
    )
    expect(spanBadge).toBeDefined()
    fireEvent.click(spanBadge!)

    const gateInterstitial = await screen.findByTestId('trauma-content-gate')
    expect(gateInterstitial).toHaveTextContent(/Opt-In Archival Witness Record/i)
    expect(gateInterstitial).toHaveTextContent(/BC_CV/)
    expect(screen.queryByTestId('evidence-exact-quote')).not.toBeInTheDocument()

    // Opt-in to unlock primary archival witness
    fireEvent.click(
      within(gateInterstitial).getByRole('button', {
        name: /Acknowledge Context & View Primary Archival Record/i,
      }),
    )

    // Verify header toggle reflects rolling opt-in agency and full witness folio renders
    await waitFor(() => {
      expect(screen.getByTestId('trauma-gate-toggle')).toHaveAttribute(
        'aria-pressed',
        'true',
      )
      expect(screen.getByTestId('evidence-exact-quote')).toHaveTextContent(
        '28 Chinese miners were killed, 15 Chinese miners were wounded, and 79 dwellings were burned',
      )
    })

    expect(screen.getByTestId('iiif-region-viewer')).toHaveTextContent(
      'https://www.loc.gov/iiif/frus1885/p1/140,220,640,160/max/0/default.jpg',
    )
    expect(screen.getByTestId('epistemic-5d-vector')).toHaveTextContent(
      'EVALUATED_HISTORICAL_ASSERTION',
    )
    expect(screen.getByTestId('citation-receipt')).toHaveTextContent(
      '@misc{frus1885_rock_springs',
    )
  })

  it('renders ChronicleExplorer 1-4 hop provenance subgraph, Lattice-B parallel community narratives, and >=3 ConnectionHypothesis divergences', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.startsWith('/api/v1/entities/ent-gong-lum')) {
        return new Response(
          JSON.stringify({
            id: 'ent-gong-lum',
            ark_id: 'ark:/99999/s4ent_gong_lum',
            entity_type: 'LEGAL_CASE',
            canonical_label: 'Gong Lum v. Rice, 275 U.S. 78 (1927)',
            persona_cluster_id: null,
            description: '1927 Supreme Court ruling',
            wikidata_qid: 'Q5581674',
            aliases: [],
            attribution_notices: [],
            community_narratives: [
              {
                id: 'layer-1',
                community_slug: 'chinese-american-delta-history',
                perspective_title:
                  'Mississippi Delta Chinese Families & Educational Survival',
                contextual_narrative:
                  'Delta Chinese families organized community mission schools across Bolivar County.',
                citing_assertion_ids: [],
                steward_contributor_id: 'steward_cn',
                created_at: '2026-12-01T00:00:00Z',
              },
              {
                id: 'layer-2',
                community_slug: 'black-mississippi-delta-history',
                perspective_title:
                  'Shared Jim Crow Constitutional Architecture in Bolivar County',
                contextual_narrative:
                  'Section 207 enforced a racialized schooling hierarchy challenged through civil rights organizing.',
                citing_assertion_ids: [],
                steward_contributor_id: 'steward_blk',
                created_at: '2026-12-01T00:00:00Z',
              },
            ],
          }),
          { status: 200 },
        )
      }
      if (url.startsWith('/api/v1/entities')) {
        return new Response(
          JSON.stringify({
            count: 1,
            items: [
              {
                id: 'ent-gong-lum',
                ark_id: 'ark:/99999/s4ent_gong_lum',
                entity_type: 'LEGAL_CASE',
                canonical_label: 'Gong Lum v. Rice, 275 U.S. 78 (1927)',
                persona_cluster_id: null,
              },
            ],
          }),
          { status: 200 },
        )
      }
      if (url.startsWith('/api/v1/graph/subgraph/')) {
        return new Response(
          JSON.stringify({
            seed_entity_id: 'ent-gong-lum',
            max_hops: 2,
            cycles_prevented_count: 1,
            nodes: [
              {
                entity_id: 'ent-gong-lum',
                ark_id: 'ark:/99999/s4ent_gong_lum',
                canonical_label: 'Gong Lum v. Rice, 275 U.S. 78 (1927)',
                entity_type: 'LEGAL_CASE',
                hop_distance: 0,
                community_narratives: [],
              },
              {
                entity_id: 'ent-martha-lum',
                ark_id: 'ark:/99999/s4ent_martha_lum',
                canonical_label: 'Martha Lum',
                entity_type: 'PERSON',
                hop_distance: 1,
                community_narratives: [],
              },
            ],
            edges: [
              {
                edge_id: 'edge-1',
                ark_id: 'ark:/99999/s4rel_gong_lum',
                from_entity_id: 'ent-martha-lum',
                to_entity_id: 'ent-gong-lum',
                relation_type: 'PLAINTIFF_SUBJECT_IN_CONSTITUTIONAL_CASE',
                relationship_semantics: 'SHARED_ENTITY_PARTICIPATION',
                supporting_span_count: 1,
                contradicting_span_count: 0,
              },
            ],
            competing_assertions: [],
          }),
          { status: 200 },
        )
      }
      if (url.startsWith('/api/v1/connections')) {
        return new Response(
          JSON.stringify({
            count: 1,
            items: [
              {
                id: 'conn-1',
                ark_id: 'ark:/99999/s4conn_01',
                connection_class: 'INSTITUTIONAL_OR_LEGAL_LINEAGE',
                title: 'Equal Protection & School Segregation Precedent Lineage',
                proposed_mechanism:
                  'Fourteenth Amendment classification doctrine cited across state appellate courts.',
                structural_divergences: [
                  'Divergence 1: Sovereign treaty context vs. state constitutional school clause.',
                  'Divergence 2: Territorial coal camp labor regime vs. Delta agricultural municipality.',
                  'Divergence 3: Diplomatic indemnity appropriation vs. judicial appellate review.',
                ],
                negative_control_summary: { baseline_overlap_rate: 0.04 },
                falsification_criteria:
                  'Falsified if zero doctrinal citations connect the opinions.',
                status: 'PUBLISHED',
              },
            ],
          }),
          { status: 200 },
        )
      }
      if (url.startsWith('/api/v1/places')) {
        return new Response(
          JSON.stringify({
            count: 1,
            items: [
              {
                id: 'pl-1',
                ark_id: 'ark:/99999/s4pl_sweetwater',
                canonical_name: 'Sweetwater County',
                feature_class: 'A',
                attested_names: [],
                locations: [
                  {
                    id: 'loc-1',
                    spatial_precision: 'COUNTY_OR_ADMIN_DISTRICT_POLYGON',
                    uncertainty_radius_meters: 45000,
                    latitude: 41.65,
                    longitude: -108.87,
                    geojson_geometry: null,
                    valid_edtf: '1867/..',
                  },
                ],
                relations: [
                  {
                    id: 'rel-1',
                    child_place_id: 'pl-1',
                    child_name: 'Sweetwater County',
                    parent_place_id: 'pl-2',
                    parent_name:
                      'Eastern Shoshone and Bannock Treaty Country (Fort Bridger Treaty 1868)',
                    relation_type: 'OVERLAPS_INDIGENOUS_TERRITORY',
                    valid_edtf: '1868-07-03/..',
                  },
                ],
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
    render(<App initialSection="explorer" disableAutoBootstrap={true} />)

    await waitFor(() => {
      expect(screen.getByTestId('provenance-subgraph-svg')).toBeInTheDocument()
    })

    expect(
      screen.getByText(/Mississippi Delta Chinese Families & Educational Survival/),
    ).toBeInTheDocument()
    expect(
      screen.getByText(/Shared Jim Crow Constitutional Architecture in Bolivar County/),
    ).toBeInTheDocument()

    const divContainer = screen.getByTestId('connection-divergences')
    expect(within(divContainer).getAllByRole('listitem')).toHaveLength(3)
    expect(screen.getByText(/OVERLAPS_INDIGENOUS_TERRITORY/)).toBeInTheDocument()
  })

  it('supports 19-type contributions (CT-01..CT-19), surfaces 403 SELF_REVIEW_FORBIDDEN & 409 REVIEW_QUORUM_NOT_MET banners, and verifies Salted Merkle roots', async () => {
    const fetchMock = vi.fn(
      async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input)
        if (
          url === '/api/v1/community/contributions' &&
          (init?.method ?? 'GET') === 'GET'
        ) {
          return new Response(
            JSON.stringify({
              count: 1,
              items: [
                {
                  id: 'contrib-01',
                  ark_id: 'ark:/99999/s4contrib_01',
                  contribution_type: 'TESTIMONY_SUBMISSION',
                  research_task_id: null,
                  contributor_id: 'dr_lin_archival_historian',
                  contributor_affiliation: 'History Clinic',
                  risk_tier: 'R2_SENSITIVE_TRAUMA_OR_CULTURAL',
                  status: 'PENDING_REVIEW',
                  incorporated_object_ark: null,
                  submitted_at: '2026-12-08T00:00:00Z',
                  reviews: [],
                },
              ],
            }),
            { status: 200 },
          )
        }
        if (
          url.endsWith('/api/v1/community/contributions/contrib-01/reviews') &&
          init?.method === 'POST'
        ) {
          return new Response(
            JSON.stringify({
              error: {
                code: 'SELF_REVIEW_FORBIDDEN',
                message:
                  'Contributor dr_lin_archival_historian cannot review their own submission.',
              },
            }),
            { status: 403 },
          )
        }
        if (
          url.endsWith('/api/v1/community/contributions/contrib-01/adjudicate') &&
          init?.method === 'POST'
        ) {
          return new Response(
            JSON.stringify({
              error: {
                code: 'REVIEW_QUORUM_NOT_MET',
                message:
                  'R2_SENSITIVE_TRAUMA_OR_CULTURAL requires at least 2 independent approvals (0 recorded).',
              },
            }),
            { status: 409 },
          )
        }
        if (url === '/api/v1/snapshots') {
          return new Response(
            JSON.stringify({
              count: 1,
              items: [
                {
                  id: 'snap-01',
                  ark_id: 'ark:/99999/s4snap_2026_12',
                  edition_tag: '2026.12',
                  title: 'Foundational Public-Domain Historical Edition',
                  merkle_root_sha256:
                    'abcd1234abcd1234abcd1234abcd1234abcd1234abcd1234abcd1234abcd1234',
                  leaf_count: 9,
                  responsible_contributors: ['sonderance_editorial_board'],
                  license_uri: 'https://creativecommons.org/publicdomain/zero/1.0/',
                  published_at: '2026-12-08T00:00:00Z',
                },
              ],
            }),
            { status: 200 },
          )
        }
        if (url === '/api/v1/snapshots/snap-01/verify') {
          return new Response(
            JSON.stringify({
              id: 'snap-01',
              ark_id: 'ark:/99999/s4snap_2026_12',
              edition_tag: '2026.12',
              stored_merkle_root_sha256:
                'abcd1234abcd1234abcd1234abcd1234abcd1234abcd1234abcd1234abcd1234',
              recomputed_merkle_root_sha256:
                'abcd1234abcd1234abcd1234abcd1234abcd1234abcd1234abcd1234abcd1234',
              verified: true,
              leaf_count: 9,
            }),
            { status: 200 },
          )
        }
        if (url.startsWith('/api/v1/research-tasks')) {
          return new Response(JSON.stringify({ count: 0, tasks: [] }), {
            status: 200,
          })
        }
        return new Response(JSON.stringify({ count: 0, items: [] }), {
          status: 200,
        })
      },
    )

    vi.stubGlobal('fetch', fetchMock)
    render(<App initialSection="community" disableAutoBootstrap={true} />)

    // Verify all 19 ContributionType options CT-01..CT-19 exist
    const ctSelect = await screen.findByLabelText(
      /Contribution Workflow Type \(CT-01 \.\. CT-19\)/i,
    )
    expect(within(ctSelect).getAllByRole('option')).toHaveLength(19)

    await waitFor(() => {
      expect(screen.getByTestId('verify-merkle-snapshot-btn')).toBeInTheDocument()
    })

    // Trigger self-review -> verify structured 403 SELF_REVIEW_FORBIDDEN error banner
    fireEvent.click(
      screen.getByRole('button', { name: /Record Signed Review/i }),
    )
    await waitFor(() => {
      expect(screen.getByTestId('governance-error-banner')).toHaveTextContent(
        'SELF_REVIEW_FORBIDDEN',
      )
    })

    // Trigger adjudication -> verify structured 409 REVIEW_QUORUM_NOT_MET error banner
    fireEvent.click(
      screen.getByRole('button', { name: /Adjudicate Quorum & Incorporate/i }),
    )
    await waitFor(() => {
      expect(screen.getByTestId('governance-error-banner')).toHaveTextContent(
        'REVIEW_QUORUM_NOT_MET',
      )
    })

    // Verify Salted RFC 6962 Merkle root live verification
    fireEvent.click(screen.getByTestId('verify-merkle-snapshot-btn'))
    await waitFor(() => {
      expect(screen.getByTestId('merkle-verification-proof')).toHaveTextContent(
        'RFC 6962 Salted Merkle Proof Verified (100% Match)',
      )
    })
  })

  it('renders QuadripartiteR3FirewallCard for the 2026 Killing of Jie Cai "Jacky" Liang with P06 redaction, NY 3-way statutory split, cross-community solidarity, and DA § 485.05 divergence', () => {
    const onInspectArk = vi.fn()
    render(
      <QuadripartiteR3FirewallCard
        r3Case={{
          id: 'r3-jacky-liang-2026',
          event_entity_id: 'ent-jacky-liang-2026',
          event_ark_id: 'ark:/99999/s4ent_jacky_liang_2026',
          event_label:
            "2026 Killing of Jie Cai 'Jacky' Liang (Brooklyn Fort Hamilton Parkway D-Train Subway Platform)",
          documented_event_summary:
            'On November 25, 2026, 42-year-old Chinese immigrant restaurant chef Jie Cai "Jacky" Liang was assaulted on the Fort Hamilton Parkway D-train platform after an 11-hour shift, suffered a 9-day coma at Maimonides Medical Center, died December 4, 2026 with organ donation, and was ruled a homicide by NYC OCME on December 5, 2026.',
          official_charges: [
            {
              docket_category:
                'Kings County Supreme Court Youth Part (17-year-old youth, P06 redacted)',
              filing_stage: 'CHARGED_PENDING_TRIAL',
              statutory_framework: 'NY Penal Law § 10.00 / Raise the Age',
              charged_offenses: [
                'Murder in the Second Degree',
                'Manslaughter in the First Degree',
              ],
              is_minor_respondent: true,
              note: 'Kings County Grand Jury indictment; presumption of innocence preserved.',
            },
            {
              docket_category:
                'New York Family Court (12-year-old youth at date of offense, P06 redacted)',
              filing_stage: 'CHARGED_PENDING_TRIAL',
              statutory_framework: 'NY Family Court Act / Penal Law § 10.00',
              is_minor_respondent: true,
              note: 'Ineligible for adult or juvenile-offender criminal court under NY Penal Law § 10.00.',
            },
            {
              docket_category:
                'New York Family Court (15-year-old youth, P06 redacted)',
              filing_stage: 'CHARGED_PENDING_TRIAL',
              statutory_framework: 'NY Family Court Misdemeanor Docket',
              is_minor_respondent: true,
              note: 'Misdemeanor counts after police determined non-participation in the platform beating.',
            },
          ],
          alleged_motives: [
            {
              alleged_motive:
                'AAJC, Stop AAPI Hate, OCA, and CAPAC called for full investigation and hospital language-access reforms.',
              asserted_by: 'AAJC, Stop AAPI Hate, OCA, and CAPAC',
            },
            {
              alleged_motive:
                'Cross-community solidarity statements rejected anti-Black instrumentalization.',
              asserted_by:
                'Liang family via Jiming Wu, AAJC, Congressional Tri-Caucus, and The King Center',
            },
          ],
          adjudicated_findings: [
            {
              proceeding: 'Kings County District Attorney Charging Determination',
              outcome: 'ENHANCEMENT_NOT_CHARGED_INSUFFICIENT_STATUTORY_EVIDENCE',
              divergence_note:
                'Brooklyn DA Eric Gonzalez stated Liang acted solely in self-defense while prosecutors lacked statutory evidence establishing bias motivation under NY Penal Law § 485.05; absence of a hate-crime enhancement does not erase lived harm or language-access barriers.',
            },
          ],
          bias_motive_established_in_law: false,
          private_living_persons_redacted: true,
          disposition_last_verified_at: '2026-12-09T00:00:00Z',
        }}
        witnessArks={['ark:/99999/s4asrt_jacky_liang_ocme']}
        onInspectArk={onInspectArk}
      />,
    )

    const card = screen.getByTestId('quadripartite-r3-firewall')
    expect(card).toBeInTheDocument()
    expect(screen.getByTestId('p06-redaction-badge')).toHaveTextContent(
      'P06 Minors & Living Persons Redacted: True',
    )
    expect(screen.getByTestId('r3-slot-documented-event')).toHaveTextContent(
      /Maimonides Medical Center/,
    )
    expect(screen.getByTestId('r3-slot-official-charges')).toHaveTextContent(
      /NY Penal Law § 10\.00/,
    )
    expect(screen.getByTestId('r3-slot-official-charges')).toHaveTextContent(
      /CHARGED_PENDING_TRIAL/,
    )
    expect(screen.getByTestId('r3-slot-alleged-motives')).toHaveTextContent(
      /The King Center/,
    )
    expect(screen.getByTestId('r3-slot-adjudicated-findings')).toHaveTextContent(
      /NY Penal Law § 485\.05/,
    )

    fireEvent.click(within(card).getAllByTestId('citation-badge')[0])
    expect(onInspectArk).toHaveBeenCalledWith(
      'ark:/99999/s4ent_jacky_liang_2026',
    )
  })

  it('renders AlbersSpatialMapChart with all 50 states + D.C., 3 Indigenous treaty polygons, LISA clusters, and CT-2022 FIPS guard', () => {
    const onInspectArk = vi.fn()
    render(
      <AlbersSpatialMapChart
        title="50-State + D.C. Historical Gazetteer & Spatial Diagnostics"
        defaultMode="gazetteer"
        gazetteerPlaces={[
          {
            placeName: 'Sweetwater County, Wyoming Territory',
            spatialPrecision: 'COUNTY_OR_ADMIN_DISTRICT_POLYGON',
            uncertaintyRadiusMeters: 45000,
            latitude: 41.65,
            longitude: -108.87,
            validEdtf: '1885-09-02',
            assertionArk: 'ark:/99999/s4asrt_rock_springs',
          },
        ]}
        moranSummary={{
          morans_i: 0.412,
          expected_i: -0.02,
          z_score: 4.18,
          p_value_permutation: 0.005,
          fdr_alpha: 0.05,
          cluster_counts: { HIGH_HIGH: 4, LOW_LOW: 3 },
          lisa_units: [
            {
              unit_id: 'NY',
              value: 6.2,
              z_deviation: 1.8,
              spatial_lag: 1.4,
              local_i: 2.52,
              p_value_fdr_bh: 0.01,
              cluster: 'HIGH_HIGH',
            },
            {
              unit_id: 'CT',
              value: 3.1,
              z_deviation: 0.4,
              spatial_lag: 0.9,
              local_i: 0.36,
              p_value_fdr_bh: 0.22,
              cluster: 'NOT_SIGNIFICANT',
            },
          ],
        }}
        stateCoverageRows={[
          {
            state_abbr: 'CA',
            state_name: 'California',
            nibrs_2021_coverage_share: 0.14,
            nibrs_2024_coverage_share: 0.96,
            reported_rate_per_100k: 5.1,
          },
          {
            state_abbr: 'CT',
            state_name: 'Connecticut',
            nibrs_2021_coverage_share: 0.99,
            nibrs_2024_coverage_share: 1.0,
            reported_rate_per_100k: 3.1,
            ct_2022_fips_guard: true,
          },
        ]}
        onInspectArk={onInspectArk}
      />,
    )

    const statesLayer = screen.getByTestId('albers-states-layer')
    expect(statesLayer.querySelectorAll('[data-state-abbr]')).toHaveLength(51)
    const treatyLayer = screen.getByTestId('treaty-polygons-layer')
    expect(treatyLayer.querySelectorAll('path')).toHaveLength(3)

    // Switch to Moran's I / LISA mode and verify global Moran's I + CT-2022 FIPS guard
    fireEvent.click(screen.getByRole('button', { name: /Moran’s I \/ LISA/i }))
    expect(screen.getByTestId('albers-spatial-map')).toHaveTextContent(
      /0\.412/,
    )

    fireEvent.click(screen.getByRole('button', { name: /2021 NIBRS Coverage/i }))
    expect(screen.getByTestId('albers-spatial-map')).toHaveTextContent(
      /CT-2022/i,
    )
  })

  it('HonestDidBreakdownChart strictly enforces forbid_central_point_line with zero central lines/paths/circles', () => {
    render(
      <HonestDidBreakdownChart
        honestDid={{
          restriction: 'relative_magnitudes',
          target_estimate: 1.42,
          max_pretrend_violation: 0.12,
          breakdown_m_star: 2.05,
          forbid_central_point_line: true,
          grid: [
            {
              m_bar: 0.0,
              identified_set_lower: 1.42,
              identified_set_upper: 1.42,
              ci_lower: 1.05,
              ci_upper: 1.79,
              includes_zero: false,
            },
            {
              m_bar: 1.0,
              identified_set_lower: 0.95,
              identified_set_upper: 1.89,
              ci_lower: 0.58,
              ci_upper: 2.26,
              includes_zero: false,
            },
            {
              m_bar: 2.0,
              identified_set_lower: 0.02,
              identified_set_upper: 2.82,
              ci_lower: -0.35,
              ci_upper: 3.19,
              includes_zero: true,
            },
          ],
        }}
      />,
    )

    const svg = screen.getByTestId('honest-did-chart')
    expect(svg).toHaveAttribute('data-forbid-central-line', 'true')
    expect(svg.querySelectorAll('path')).toHaveLength(0)
    expect(svg.querySelectorAll('polyline')).toHaveLength(0)
    expect(svg.querySelectorAll('line')).toHaveLength(0)
    expect(svg.querySelectorAll('circle')).toHaveLength(0)
    expect(svg.querySelectorAll('linearGradient')).toHaveLength(0)
    expect(screen.getByText(/Breakdown M̄\* = 2\.05/i)).toBeInTheDocument()
  })

  it('renders DualModalityReportingChart (~30x gap + Census taxonomy breaks), ProvenanceLineageDagChart, and MseCaptureRecaptureChart', () => {
    const onInspectArk = vi.fn()
    const mseEpisodes = computeEpisodeBracketsFromRows(
      [
        {
          episode_slug: 'rock_springs_1885',
          episode_label: '1885 Rock Springs Massacre',
          year: 1885,
          list_press: 1,
          list_commission: 1,
          list_municipal_registry: 0,
        },
        {
          episode_slug: 'rock_springs_1885',
          episode_label: '1885 Rock Springs Massacre',
          year: 1885,
          list_press: 0,
          list_commission: 1,
          list_municipal_registry: 1,
        },
      ],
      {
        n_observed: 120,
        dark_figure_estimate: 64,
        total_prevalence_estimate: 184,
        ci_lower: 152,
        ci_upper: 229,
        completeness_estimate: 0.652,
        selected_model: 'M_pairwise_12',
      },
    )

    render(
      <div>
        <DualModalityReportingChart
          rows={[
            {
              year: 2020,
              fbi_initial_release_incidents: 8263,
              ncvs_estimated_hate_victimizations: 246000,
              fbi_initial_coverage_share: 0.934,
              ncvs_police_nonreporting_share: 0.54,
            },
            {
              year: 2021,
              fbi_initial_release_incidents: 7262,
              fbi_supplemental_backfill_incidents: 10840,
              ncvs_estimated_hate_victimizations: 245000,
              fbi_initial_coverage_share: 0.648,
              ncvs_police_nonreporting_share: 0.56,
            },
          ]}
          taxonomyBreaks={[
            {
              year: 1870,
              code: 'CENSUS_1870_CHINESE_ENUMERATED',
              description: 'First federal census enumerating Chinese separately.',
            },
            {
              year: 2000,
              code: 'OMB_1997_MULTIRACE_CHECK_ALL',
              description: 'Introduction of multi-race selection and separate Asian/NHPI categories.',
            },
          ]}
          datasetArk="ark:/99999/s4ds_dual_modality"
          onInspectArk={onInspectArk}
        />

        <ProvenanceLineageDagChart
          title="Wire-Reprint Deduplication & Legal Lineage DAG"
          maxVerifiedHops={2}
          edges={[
            {
              edge_ark: 'ark:/99999/s4rel_liang_chin',
              from_entity_label: '1982 Killing of Vincent Chin',
              to_entity_label: '2026 Killing of Jie Cai "Jacky" Liang',
              relation_type: 'INSTITUTIONAL_OR_LEGAL_LINEAGE',
              relationship_semantics: 'SHARED_INSTITUTIONAL_CONTEXT',
              hop_depth: 1,
              supporting_span_count: 4,
              independent_chain_count: 1,
              valid_edtf: '1982/2026',
            },
          ]}
          onInspectArk={onInspectArk}
        />

        <MseCaptureRecaptureChart
          episodes={mseEpisodes}
          selectedModel="M_pairwise_12"
          runArk="ark:/99999/s4run_mse_01"
          onInspectArk={onInspectArk}
        />
      </div>,
    )

    expect(
      screen.getByTestId('dual-modality-reporting-chart'),
    ).toBeInTheDocument()
    expect(screen.getByTestId('census-taxonomy-breaks-strip')).toHaveTextContent(
      '2000',
    )
    expect(screen.getByTestId('provenance-lineage-dag')).toBeInTheDocument()
    expect(screen.getByTestId('provenance-lineage-dag')).toHaveTextContent(
      /3/i,
    )
    expect(screen.getByTestId('mse-capture-recapture-chart')).toHaveTextContent(
      /Pooled K=3 Log-Linear MSE/i,
    )
  })

  it('toggles Light/Dark theme via [T] button and keyboard shortcut and keeps SentinelCanvas mounted with zero DOM remounts on question hover', async () => {
    const fetchMock = vi.fn(async () => {
      return new Response(JSON.stringify({ count: 0, items: [] }), {
        status: 200,
      })
    })
    vi.stubGlobal('fetch', fetchMock)

    render(<App initialSection="understanding" disableAutoBootstrap={true} />)

    // Allow initial mount catalog fetch Promise.all to settle cleanly inside Testing Library act()
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledTimes(7)
    })

    // Verify default Light theme (#F3F1EC Daylight Porcelain) and [T] keyboard shortcut toggle
    expect(document.documentElement.getAttribute('data-theme')).toBe('light')
    const themeBtn = screen.getByTestId('theme-toggle')
    expect(themeBtn).toHaveAttribute('aria-pressed', 'false')

    fireEvent.keyDown(window, { key: 'T' })
    expect(document.documentElement.getAttribute('data-theme')).toBe('dark')
    expect(themeBtn).toHaveAttribute('aria-pressed', 'true')

    fireEvent.click(themeBtn)
    expect(document.documentElement.getAttribute('data-theme')).toBe('light')

    // Verify 8-facet progressive selector renders all 8 facets
    const facetRail = screen.getByTestId('inquiry-facet-rail')
    expect(within(facetRail).getAllByRole('button')).toHaveLength(8)

    // Verify ZERO DOM remount of SentinelCanvas when hovering across human-witness & quantitative questions
    const canvasBefore = screen.getByTestId('sentinel-canvas')
    expect(canvasBefore).toHaveAttribute('data-sentinel-mode', 'human')

    const quantQuestion = screen.getByTestId('question-honest-did')
    fireEvent.mouseEnter(quantQuestion)
    const canvasDuringQuantHover = screen.getByTestId('sentinel-canvas')
    expect(canvasDuringQuantHover).toBe(canvasBefore)
    expect(canvasDuringQuantHover).toHaveAttribute('data-sentinel-mode', 'sphere')

    const liangQuestion = screen.getByTestId('question-jacky-liang-2026')
    fireEvent.mouseEnter(liangQuestion)
    const canvasDuringHumanHover = screen.getByTestId('sentinel-canvas')
    expect(canvasDuringHumanHover).toBe(canvasBefore)
    expect(canvasDuringHumanHover).toHaveAttribute('data-sentinel-mode', 'human')
  })
})
