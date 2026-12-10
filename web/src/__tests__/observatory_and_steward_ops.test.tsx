import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { R3CaseItem } from '../api/types'
import { R3FirewallBrowser } from '../components/community/R3FirewallBrowser'
import { StewardGovernancePanels } from '../components/community/StewardGovernancePanels'
import { DynamicsWorkbench } from '../components/dynamics/DynamicsWorkbench'
import { CaseStratificationObservatory } from '../components/explorer/CaseStratificationObservatory'

describe('Observatory, Regional 11-Manifest Switcher, 17-Case R3 Browser & Steward Operations RBAC', () => {
  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('CaseStratificationObservatory queries live /api/v1/cases/stratification?mse_channels=... and filters profiles with clickable ARKs', async () => {
    const requestedStratUrls: string[] = []
    const requestedProfileUrls: string[] = []
    const inspectedArks: string[] = []

    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.startsWith('/api/v1/cases/stratification')) {
        requestedStratUrls.push(url)
        const isTwoChannel =
          decodeURIComponent(url).split('mse_channels=')[1]?.split(',').length === 2
        return new Response(
          JSON.stringify({
            total_cases: 90,
            scale_stratum_counts: {
              INDIVIDUAL_OR_HOUSEHOLD_INCIDENT: 22,
              MUNICIPAL_OR_COUNTY_EPISODE: 24,
              NATIONAL_OR_FEDERAL_SYSTEMIC_REGIME: 18,
              REGIONAL_OR_MULTI_SITE_CAMPAIGN: 14,
              WORKPLACE_OR_COMMERCIAL_SITE: 12,
            },
            harm_mechanism_counts: {
              LETHAL_INTERPERSONAL_OR_COLLECTIVE_VIOLENCE: 28,
              NON_LETHAL_BODILY_ASSAULT_OR_BATTERY: 26,
              FORCED_DISPLACEMENT_EXPULSION_OR_INTERNMENT: 19,
            },
            primary_setting_domain_counts: { STREET_OR_PUBLIC_SPACE: 35 },
            actor_category_counts: { PRIVATE_INDIVIDUAL_OR_SMALL_GROUP: 40 },
            legal_track_posture_counts: {
              SPLIT_MULTI_TRACK_OR_MULTI_JURISDICTION: 12,
              STATUTORY_HATE_CRIME_OR_CIVIL_RIGHTS_ADJUDICATED: 18,
            },
            media_salience_tier_counts: {
              S0_ARCHIVAL_TRACE_ONLY: 20,
              S1_LOCAL_OR_ETHNIC_PRESS_ONLY: 24,
              S2_REGIONAL_MULTI_OUTLET: 20,
              S3_NATIONAL_OR_LANDMARK_SALIENCE: 26,
            },
            missingness_regime_counts: {
              SPARSE_SURVIVING_ARCHIVAL_TRACE: 31,
              FULLY_OBSERVED_PUBLIC_RECORD: 28,
              STATUTORY_JUVENILE_OR_LIVING_PERSON_REDACTION: 17,
            },
            capture_channel_counts: {
              JUDICIAL_OR_COURT_RECORD: 54,
              POLICE_OR_ADMINISTRATIVE_LEDGER: 31,
              CONTEMPORANEOUS_PERIODICAL_PRESS: 68,
              GOVERNMENT_COMMISSION_OR_STATUTE: 42,
              CIVIL_RIGHTS_ORG_OR_COMMUNITY_INTAKE: 39,
              RETROSPECTIVE_ORAL_HISTORY_OR_MONOGRAPH: 46,
            },
            scale_by_salience_contingency: {},
            legal_posture_by_harm_contingency: {},
            scale_stratum_shannon_evenness: 0.941,
            scale_stratum_hhi: 0.194,
            media_salience_shannon_evenness: 0.985,
            media_salience_hhi: 0.256,
            s3_landmark_share: 0.289,
            non_lethal_case_share: 0.689,
            mean_observed_dimension_ratio: 0.872,
            min_observed_dimension_ratio: 0.5,
            max_observed_dimension_ratio: 1.0,
            mean_uncertainty_entropy_bits: 1.14,
            headline_bias_warning: false,
            mse_dark_figure_projection: isTwoChannel
              ? {
                  identifiable: false,
                  channels: [
                    'JUDICIAL_OR_COURT_RECORD',
                    'CONTEMPORANEOUS_PERIODICAL_PRESS',
                  ],
                  reason:
                    'Sparse 2-list capture contingency triggers Fienberg-Rinaldo abstention.',
                }
              : {
                  identifiable: true,
                  channels: [
                    'JUDICIAL_OR_COURT_RECORD',
                    'CONTEMPORANEOUS_PERIODICAL_PRESS',
                    'GOVERNMENT_COMMISSION_OR_STATUTE',
                  ],
                  result: {
                    n_observed: 84,
                    dark_figure_estimate: 14.5,
                    total_prevalence_estimate: 98.5,
                    completeness_estimate: 0.853,
                    ci_lower: 88.2,
                    ci_upper: 118.6,
                    std_error: 7.4,
                    confidence_level: 0.95,
                    selected_model: 'M_indep_with_judicial_press',
                    selection_criterion: 'aicc',
                  },
                },
          }),
          { status: 200 },
        )
      }

      if (url.startsWith('/api/v1/cases/profiles')) {
        requestedProfileUrls.push(url)
        const onlyR3 = url.includes('has_r3_envelope=true')
        return new Response(
          JSON.stringify({
            total_matching: onlyR3 ? 1 : 2,
            count: onlyR3 ? 1 : 2,
            offset: 0,
            limit: 10,
            items: [
              {
                id: 'cp-liang',
                ark_id: 'ark:/99999/sond/cp_liang_01',
                event_entity_id: 'ent-liang',
                event_ark_id: 'ark:/99999/sond/ent_liang_01',
                event_label: '2026 Killing of Jie Cai "Jacky" Liang (Brooklyn)',
                entity_type: 'EVENT',
                risk_tier: 'R3_CONTEMPORARY_LEGAL_SENSITIVE',
                scale_stratum: 'INDIVIDUAL_OR_HOUSEHOLD_INCIDENT',
                harm_mechanisms: ['LETHAL_INTERPERSONAL_OR_COLLECTIVE_VIOLENCE'],
                primary_setting_domain: 'STREET_OR_PUBLIC_SPACE',
                actor_categories: ['PRIVATE_INDIVIDUAL_OR_SMALL_GROUP'],
                legal_track_posture: 'SPLIT_MULTI_TRACK_OR_MULTI_JURISDICTION',
                media_salience_tier: 'S3_NATIONAL_OR_LANDMARK_SALIENCE',
                missingness_regime: 'STATUTORY_JUVENILE_OR_LIVING_PERSON_REDACTION',
                capture_channels: [
                  'JUDICIAL_OR_COURT_RECORD',
                  'CONTEMPORANEOUS_PERIODICAL_PRESS',
                ],
                capture_signature: '101000',
                field_observability: {
                  temporal_anchor: 'OBSERVED_VERIFIED',
                  affected_persons_or_community: 'REDACTED_BY_LAW_OR_ETHICS',
                },
                observed_dimension_ratio: 0.95,
                record_uncertainty_entropy_bits: 0.5,
                unobserved_dimension_count: 0,
                redacted_dimension_count: 1,
                affected_persons_lower: 1,
                affected_persons_upper: 1,
                scope_and_completeness_note:
                  'Living juvenile/private persons redacted under P06.',
                canonical_sha256: 'a'.repeat(64),
                is_synthetic: false,
                has_r3_envelope: true,
                bias_motive_established_in_law: false,
                created_at: '2026-12-09T00:00:00Z',
                updated_at: '2026-12-09T00:00:00Z',
              },
            ],
          }),
          { status: 200 },
        )
      }

      return new Response(JSON.stringify({ count: 0, items: [] }), { status: 200 })
    })
    vi.stubGlobal('fetch', fetchMock)

    render(
      <CaseStratificationObservatory
        onInspectArk={(ark) => inspectedArks.push(ark)}
        defaultExpanded={true}
      />,
    )

    // Initial 3-channel load renders summary & MSE dark-figure SVG
    await waitFor(() => {
      expect(screen.getByTestId('stratification-total-cases')).toHaveTextContent(
        /90 active cases/i,
      )
      expect(screen.getByTestId('stratification-mse-svg')).toBeInTheDocument()
      expect(screen.getByTestId('headline-bias-badge')).toHaveTextContent(
        /Anti-Headline-Bias Guard Passed/i,
      )
    })

    // Uncheck 3rd channel -> calls /api/v1/cases/stratification?mse_channels=... live with 2 channels
    const govCheckbox = screen.getByTestId(
      'mse-channel-checkbox-GOVERNMENT_COMMISSION_OR_STATUTE',
    )
    fireEvent.click(govCheckbox)

    await waitFor(() => {
      expect(
        screen.getByTestId('stratification-mse-abstention'),
      ).toHaveTextContent(/Fienberg–Rinaldo Sparsity Abstention/i)
    })
    expect(requestedStratUrls.length).toBeGreaterThanOrEqual(2)

    // Filter profiles by R3 envelope & click Profile ARK into EvidenceDrawer
    fireEvent.change(screen.getByTestId('obs-r3-filter'), {
      target: { value: 'true' },
    })
    await waitFor(() => {
      expect(
        requestedProfileUrls.some((u) => u.includes('has_r3_envelope=true')),
      ).toBe(true)
    })

    const arkBtn = await screen.findByTestId('case-profile-ark-btn')
    fireEvent.click(arkBtn)
    expect(inspectedArks).toContain('ark:/99999/sond/cp_liang_01')
  })

  it('DynamicsWorkbench switches between National FBI/NCVS and Regional NYC NYPD, NYS 62-County DCJS, and Municipal Panels with zero central Manski lines', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url === '/api/v1/dynamics/datasets') {
        return new Response(
          JSON.stringify({
            count: 5,
            items: [
              {
                id: 'ds-nat',
                ark_id: 'ark:/99999/sond/ds_nat',
                slug: 'dual-modality-fbi-cde-bjs-ncvs-national',
                version: '1.0.0',
                title: 'National FBI/NCVS Dual-Modality Panel',
                unit_of_analysis: 'national-year',
                row_count: 3,
                parquet_sha256: 'a'.repeat(64),
                is_synthetic: false,
              },
              {
                id: 'ds-50st',
                ark_id: 'ark:/99999/sond/ds_50st',
                slug: 'us-50state-nibrs-coverage-and-spatial-panel',
                version: '1.0.0',
                title: '50-State + D.C. NIBRS Spatial Panel',
                unit_of_analysis: 'state',
                row_count: 2,
                parquet_sha256: 'b'.repeat(64),
                is_synthetic: false,
              },
              {
                id: 'ds-nyc',
                ark_id: 'ark:/99999/sond/ds_nyc',
                slug: 'nyc_nypd_hate_crimes_borough_panel_2019_2026',
                version: '1.0.0',
                title: 'NYC NYPD Five-Borough Hate Crimes (2019-2026 Q3)',
                unit_of_analysis: 'borough-year',
                row_count: 7,
                parquet_sha256: 'c'.repeat(64),
                is_synthetic: false,
              },
              {
                id: 'ds-ny62',
                ark_id: 'ark:/99999/sond/ds_ny62',
                slug: 'ny_state_dcjs_hate_crimes_by_county_2010_2024',
                version: '1.0.0',
                title: 'NYS DCJS 62-County Panel (2010-2024)',
                unit_of_analysis: 'county-year',
                row_count: 62,
                parquet_sha256: 'd'.repeat(64),
                is_synthetic: false,
              },
              {
                id: 'ds-muni',
                ark_id: 'ark:/99999/sond/ds_muni',
                slug: 'us_multi_region_municipal_bias_panels_2016_2026',
                version: '1.0.0',
                title: 'Multi-Region Municipal Bias Panels (2016-2026)',
                unit_of_analysis: 'jurisdiction-year',
                row_count: 4,
                parquet_sha256: 'e'.repeat(64),
                is_synthetic: false,
              },
            ],
          }),
          { status: 200 },
        )
      }
      if (url === '/api/v1/dynamics/runs') {
        return new Response(
          JSON.stringify({
            count: 4,
            items: [
              {
                id: 'run-pelt-nat',
                ark_id: 'ark:/99999/sond/run_pelt_nat',
                dataset_id: 'ds-nat',
                method_family: 'PELT_BREAKS',
                epistemic_rung: 'RUNG_1_DESCRIPTIVE_OBSERVED',
                spec_sha256: '1'.repeat(64),
                canonical_sha256: '2'.repeat(64),
                freshness_status: 'FRESH',
                estimates: { attributed_breaks: [] },
                uncertainty: {},
                sensitivity: {},
                diagnostics: {},
                limitations: [],
              },
              {
                id: 'run-pelt-nyc',
                ark_id: 'ark:/99999/sond/run_pelt_nyc',
                dataset_id: 'ds-nyc',
                method_family: 'PELT_BREAKS',
                epistemic_rung: 'RUNG_1_DESCRIPTIVE_OBSERVED',
                spec_sha256: '3'.repeat(64),
                canonical_sha256: '4'.repeat(64),
                freshness_status: 'FRESH',
                estimates: {
                  citywide_annual_counts: [
                    { year: 2019, incident_count: 420 },
                    { year: 2020, incident_count: 266 },
                    { year: 2021, incident_count: 525 },
                  ],
                  attributed_breaks: [
                    {
                      break_index: 2,
                      break_period: 2021,
                      pre_mean: 343,
                      post_mean: 525,
                      relative_change: 0.53,
                      classification: 'DOCUMENTED_MEASUREMENT_REGIME_SHIFT',
                      matched_known_break_label: '2021 NYPD HCTF Outreach Surge',
                    },
                  ],
                },
                uncertainty: {},
                sensitivity: {},
                diagnostics: {
                  right_truncation_guard_note:
                    'Partial-year Q1-Q3 2026 excluded prior to PELT segmentation.',
                },
                limitations: [],
              },
              {
                id: 'run-sp-50',
                ark_id: 'ark:/99999/sond/run_sp_50',
                dataset_id: 'ds-50st',
                method_family: 'SPATIAL_MORAN',
                epistemic_rung: 'RUNG_2_CONDITIONAL_ASSOCIATION',
                spec_sha256: '5'.repeat(64),
                canonical_sha256: '6'.repeat(64),
                freshness_status: 'FRESH',
                estimates: {
                  morans_i: 0.21,
                  expected_i: -0.02,
                  cluster_counts: { HIGH_HIGH: 1, NOT_SIGNIFICANT: 1 },
                  lisa_units: [
                    {
                      unit_id: 'NY',
                      value: 5.2,
                      local_i: 0.9,
                      p_value_fdr_bh: 0.02,
                      cluster: 'HIGH_HIGH',
                    },
                  ],
                },
                uncertainty: {},
                sensitivity: {},
                diagnostics: {},
                limitations: [],
              },
              {
                id: 'run-sp-ny62',
                ark_id: 'ark:/99999/sond/run_sp_ny62',
                dataset_id: 'ds-ny62',
                method_family: 'SPATIAL_MORAN',
                epistemic_rung: 'RUNG_2_CONDITIONAL_ASSOCIATION',
                spec_sha256: '7'.repeat(64),
                canonical_sha256: '8'.repeat(64),
                freshness_status: 'FRESH',
                estimates: {
                  morans_i: 0.312,
                  expected_i: -0.016,
                  z_score: 4.12,
                  p_value_permutation: 0.002,
                  cluster_counts: { HIGH_HIGH: 3, LOW_LOW: 2, NOT_SIGNIFICANT: 57 },
                  lisa_units: [
                    {
                      unit_id: '36061',
                      county_fips: '36061',
                      county_name: 'New York County',
                      value: 9.8,
                      z_deviation: 2.1,
                      spatial_lag: 1.4,
                      local_i: 2.94,
                      p_value_fdr_bh: 0.012,
                      cluster: 'HIGH_HIGH',
                    },
                    {
                      unit_id: '36047',
                      county_fips: '36047',
                      county_name: 'Kings County',
                      value: 7.4,
                      z_deviation: 1.5,
                      spatial_lag: 1.2,
                      local_i: 1.8,
                      p_value_fdr_bh: 0.031,
                      cluster: 'HIGH_HIGH',
                    },
                  ],
                },
                uncertainty: { fdr_alpha: 0.05 },
                sensitivity: {},
                diagnostics: {
                  anti_stigma_ecological_disclaimer:
                    'ECOLOGICAL_LEVEL_DIAGNOSTIC_ONLY (62 NY counties).',
                },
                limitations: [],
              },
            ],
          }),
          { status: 200 },
        )
      }
      if (url === '/api/v1/dynamics/forecasts') {
        return new Response(
          JSON.stringify({
            count: 2,
            items: [
              {
                id: 'fc-nat',
                ark_id: 'ark:/99999/sond/fc_nat',
                dataset_id: 'ds-nat',
                target_quantity: 'FBI UCR/NIBRS National Incidents',
                geographic_scope: 'United States',
                eligibility_gate_passed: false,
                failed_gate_code: 'GATE_1_UNIDENTIFIED_REPORTING_DYNAMICS',
                abstention_rationale: 'MNAR reporting dynamics forbid point forecasts.',
                preregistration_sha256: 'a'.repeat(64),
                backtest_metrics: null,
                forecast_intervals: [],
                manski_bounds_fallback: [
                  {
                    horizon_or_period: '2027',
                    gamma_lower: 0.35,
                    gamma_upper: 1.0,
                    bound_lower: 11000,
                    bound_upper: 31428,
                  },
                ],
                freshness_status: 'FRESH',
              },
              {
                id: 'fc-nyc',
                ark_id: 'ark:/99999/sond/fc_nyc',
                dataset_id: 'ds-nyc',
                target_quantity: 'NYC NYPD Complete-Year Complaints',
                geographic_scope: 'New York City Five Boroughs',
                eligibility_gate_passed: false,
                failed_gate_code: 'GATE_1_UNIDENTIFIED_REPORTING_DYNAMICS',
                abstention_rationale: 'NYPD HCTF complaints are MNAR.',
                preregistration_sha256: 'b'.repeat(64),
                backtest_metrics: null,
                forecast_intervals: [],
                manski_bounds_fallback: [
                  {
                    period: 2024,
                    horizon_or_period: '2024 (gamma=0.50)',
                    gamma: 0.5,
                    gamma_lower: 0.5,
                    gamma_upper: 1.0,
                    bound_lower: 641,
                    bound_upper: 1282,
                  },
                ],
                freshness_status: 'FRESH',
              },
            ],
          }),
          { status: 200 },
        )
      }
      if (url.includes('/ds-nat/rows')) {
        return new Response(
          JSON.stringify({
            dataset_id: 'ds-nat',
            ark_id: 'ark:/99999/sond/ds_nat',
            slug: 'dual-modality-fbi-cde-bjs-ncvs-national',
            title: 'National Panel',
            unit_of_analysis: 'national-year',
            row_count: 2,
            returned_rows: 2,
            columns: ['year', 'fbi_initial_release_incidents', 'ncvs_estimated_hate_victimizations'],
            rows: [
              { year: 2020, fbi_initial_release_incidents: 8263, ncvs_estimated_hate_victimizations: 245000, fbi_initial_coverage_share: 0.89 },
              { year: 2021, fbi_initial_release_incidents: 7262, ncvs_estimated_hate_victimizations: 246000, fbi_initial_coverage_share: 0.648 },
            ],
            known_measurement_breaks: [],
            census_taxonomy_breaks: [],
          }),
          { status: 200 },
        )
      }
      if (url.includes('/ds-muni/rows')) {
        return new Response(
          JSON.stringify({
            dataset_id: 'ds-muni',
            ark_id: 'ark:/99999/sond/ds_muni',
            slug: 'us_multi_region_municipal_bias_panels_2016_2026',
            title: 'Municipal Panels',
            unit_of_analysis: 'jurisdiction-year',
            row_count: 3,
            returned_rows: 3,
            columns: ['jurisdiction_key', 'jurisdiction_name', 'census_region', 'reporting_scope_regime', 'year', 'is_partial_year_right_truncated', 'incident_count'],
            rows: [
              { jurisdiction_key: 'mcpd_md', jurisdiction_name: 'Montgomery County, MD', census_region: 'South', reporting_scope_regime: 'MCPD_CRIMINAL_AND_NONCRIMINAL_BIAS_INCIDENTS', year: 2024, is_partial_year_right_truncated: false, incident_count: 142 },
              { jurisdiction_key: 'mcpd_md', jurisdiction_name: 'Montgomery County, MD', census_region: 'South', reporting_scope_regime: 'MCPD_CRIMINAL_AND_NONCRIMINAL_BIAS_INCIDENTS', year: 2025, is_partial_year_right_truncated: false, incident_count: 160 },
              { jurisdiction_key: 'mcpd_md', jurisdiction_name: 'Montgomery County, MD', census_region: 'South', reporting_scope_regime: 'MCPD_CRIMINAL_AND_NONCRIMINAL_BIAS_INCIDENTS', year: 2026, is_partial_year_right_truncated: true, incident_count: 45 },
            ],
            known_measurement_breaks: [],
            census_taxonomy_breaks: [],
          }),
          { status: 200 },
        )
      }
      if (url.includes('/rows')) {
        return new Response(
          JSON.stringify({
            dataset_id: 'ds-other',
            ark_id: 'ark:/99999/sond/ds_other',
            slug: 'other',
            title: 'Other',
            unit_of_analysis: 'unit',
            row_count: 1,
            returned_rows: 1,
            columns: ['state_abbr', 'nibrs_2021_coverage_share'],
            rows: [{ state_abbr: 'NY', nibrs_2021_coverage_share: 0.72 }],
            known_measurement_breaks: [],
            census_taxonomy_breaks: [],
          }),
          { status: 200 },
        )
      }
      if (url.startsWith('/api/v1/dynamics/datasets/')) {
        return new Response(
          JSON.stringify({
            id: 'ds',
            ark_id: 'ark:/99999/sond/ds',
            slug: 'panel',
            version: '1.0.0',
            title: 'Panel',
            unit_of_analysis: 'unit',
            row_count: 10,
            parquet_sha256: 'a'.repeat(64),
            is_synthetic: false,
            universe_definition: 'Public',
            denominator_methodology: '2020 Decennial Census',
            temporal_coverage_edtf: '2019/2025',
            geographic_scope: 'Regional',
            source_modality: 'ADMINISTRATIVE_POLICE_RECORD',
            missingness_regime: 'MNAR',
            schema: {},
          }),
          { status: 200 },
        )
      }
      return new Response(JSON.stringify({ count: 0, items: [] }), { status: 200 })
    })
    vi.stubGlobal('fetch', fetchMock)

    render(
      <DynamicsWorkbench
        onInspectArk={() => {}}
        onBootstrapEdition={async () => {}}
      />,
    )

    // Switch Manski selector to Multi-Region Municipal Bias Panels -> verifies comparability guardrail + zero central SVG elements!
    const manskiSelect = await screen.findByTestId('manski-dataset-selector')
    fireEvent.change(manskiSelect, { target: { value: 'ds-muni' } })

    await waitFor(() => {
      expect(
        screen.getByTestId('municipal-comparability-guardrail'),
      ).toHaveTextContent(/MCPD_CRIMINAL_AND_NONCRIMINAL_BIAS_INCIDENTS/i)
    })

    const manskiSvg = screen.getByTestId('manski-bounds-chart')
    expect(manskiSvg.getAttribute('data-forbid-central-line')).toBe('true')
    expect(
      manskiSvg.querySelectorAll('path, polyline, line, circle, linearGradient').length,
    ).toBe(0)

    // Switch PELT selector to NYC NYPD -> shows right-truncation guard note
    fireEvent.change(screen.getByTestId('pelt-dataset-selector'), {
      target: { value: 'ds-nyc' },
    })
    await waitFor(() => {
      expect(screen.getByTestId('pelt-regional-guard-note')).toHaveTextContent(
        /Partial-year Q1-Q3 2026 excluded/i,
      )
    })

    // Switch Spatial selector to NYS DCJS 62-County -> renders 62-county Moran scatterplot instead of empty state map
    fireEvent.change(screen.getByTestId('spatial-dataset-selector'), {
      target: { value: 'ds-ny62' },
    })
    await waitFor(() => {
      expect(screen.getByTestId('county-spatial-moran-panel')).toBeInTheDocument()
      expect(screen.getByTestId('county-moran-scatter-svg')).toBeInTheDocument()
      expect(screen.getByTestId('county-moran-readout')).toHaveTextContent(
        /New York County/i,
      )
    })
  })

  it('R3FirewallBrowser filters and paginates across 17 R3 cases by bias status, jurisdiction, and keyword', () => {
    const mockCases: R3CaseItem[] = Array.from({ length: 17 }, (_, idx) => ({
      id: `r3-${idx + 1}`,
      event_entity_id: `ent-${idx + 1}`,
      event_ark_id: `ark:/99999/sond/ent_r3_${idx + 1}`,
      event_label:
        idx === 0
          ? '2026 Killing of Jie Cai "Jacky" Liang (Brooklyn, NY)'
          : idx === 1
            ? '2023 Shepard-Byrd Federal Civil Rights Conviction (El Paso, Texas)'
            : `Contemporary Case #${idx + 1} (California)`,
      documented_event_summary:
        idx === 0
          ? 'Brooklyn New York street assault; split across criminal, family, and juvenile tracks.'
          : idx === 1
            ? 'El Paso Texas federal Shepard-Byrd Act hate-crime conviction.'
            : `Documented California contemporary incident #${idx + 1}.`,
      official_charges: [{ statute: idx === 0 ? 'N.Y. Penal Law § 125.25' : '18 U.S.C. § 249' }],
      alleged_motives: [{ claim: 'Contested motive claim' }],
      adjudicated_findings: [{ finding: idx === 1 ? 'Bias motive established' : 'Pending' }],
      bias_motive_established_in_law: idx === 1,
      private_living_persons_redacted: true,
      disposition_last_verified_at: '2026-12-09T00:00:00Z',
    }))

    render(<R3FirewallBrowser cases={mockCases} onInspectArk={() => {}} />)

    // Paginated: 6 rows on page 1 of 3, full count shows 17 of 17
    expect(screen.getByTestId('r3-matching-count')).toHaveTextContent('17 of 17 cases')
    expect(screen.getAllByTestId('r3-case-row')).toHaveLength(6)
    expect(screen.getByTestId('legal-scope-banner')).toBeInTheDocument()

    // Navigate to page 2
    fireEvent.click(screen.getByTestId('r3-next-page-btn'))
    expect(screen.getAllByTestId('r3-case-row')).toHaveLength(6)

    // Filter by Bias Motive Established in Law -> narrows to 1 case
    fireEvent.change(screen.getByTestId('r3-bias-status-filter'), {
      target: { value: 'established' },
    })
    expect(screen.getByTestId('r3-matching-count')).toHaveTextContent('1 of 17 cases')
    expect(screen.getByTestId('legal-scope-banner')).toHaveTextContent(/El Paso/i)

    // Reset & filter by keyword "Liang" + jurisdiction "New York"
    fireEvent.change(screen.getByTestId('r3-bias-status-filter'), {
      target: { value: 'all' },
    })
    fireEvent.change(screen.getByTestId('r3-jurisdiction-filter'), {
      target: { value: 'New York' },
    })
    fireEvent.change(screen.getByTestId('r3-keyword-filter'), {
      target: { value: 'Liang' },
    })
    expect(screen.getByTestId('r3-matching-count')).toHaveTextContent('1 of 17 cases')
    expect(screen.getByTestId('legal-scope-banner')).toHaveTextContent(/Jacky/i)
  })

  it('StewardGovernancePanels enforces RBAC button gating (PUBLIC_READER vs STEWARD vs ADMIN) and renders ALTO-IIIF + CaMeL quarantine results', async () => {
    let activeRole: 'PUBLIC_READER' | 'STEWARD' | 'ADMIN' = 'PUBLIC_READER'

    const fetchMock = vi.fn(
      async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input)
        const method = init?.method ?? 'GET'
        if (url === '/api/v1/auth/me') {
          return new Response(
            JSON.stringify({
              actor_id: activeRole === 'PUBLIC_READER' ? 'anonymous' : `${activeRole.toLowerCase()}_01`,
              role: activeRole,
              auth_method: activeRole === 'PUBLIC_READER' ? 'anonymous' : 'bearer_token',
              orcid_id: null,
              effective_auth_mode: 'enforced',
              orcid_oauth_configured: false,
              dev_steward_session_available: false,
            }),
            { status: 200 },
          )
        }
        if (url.startsWith('/api/v1/ingestion/manifests') && method === 'GET') {
          return new Response(
            JSON.stringify({
              count: 1,
              items: [
                {
                  filename: '01_manifest.yaml',
                  manifest_slug: 'foundational_manifest_01',
                  manifest_version: '1.0.0',
                  title: 'Foundational Manifest',
                  description: 'Test',
                  counts: { sources: 5 },
                },
              ],
            }),
            { status: 200 },
          )
        }
        if (url === '/api/v1/ingestion/manifests/execute' && method === 'POST') {
          return new Response(
            JSON.stringify({
              manifest_slug: 'foundational_manifest_01',
              dry_run: true,
              total_items: 5,
              ingested_count: 0,
              skipped_idempotent_count: 5,
              quarantined_count: 0,
            }),
            { status: 200 },
          )
        }
        if (url.startsWith('/api/v1/sources') && method === 'GET') {
          return new Response(
            JSON.stringify({
              count: 1,
              offset: 0,
              limit: 40,
              items: [
                {
                  id: 'src-alto-1',
                  ark_id: 'ark:/99999/sond/src_alto_1',
                  uri: 'https://chroniclingamerica.loc.gov/test',
                  title: 'Rock Springs ALTO-XML Folio',
                  source_type: 'NEWSPAPER',
                  reported_edtf: '1885-09-04',
                  content_sha256: 'a'.repeat(64),
                  effective_access_level: 'PUBLIC_OPEN',
                  attribution_notices: [],
                },
              ],
            }),
            { status: 200 },
          )
        }
        if (url.includes('/extract-multimodal') && method === 'POST') {
          return new Response(
            JSON.stringify({
              source_id: 'src-alto-1',
              extracted_span_count: 1,
              rejected_ungrounded_count: 0,
              ocr_degradation: {
                ocr_legibility_score: 0.61,
                glyph_confusion_anomaly_rate: 0.14,
                broken_token_ratio: 0.11,
                requires_diplomatic_human_transcription: true,
              },
              span_alignments: [
                {
                  iiif_xywh: 'xywh=90,140,818,44',
                  iiif_region_crop_uri: 'https://tile.loc.gov/iiif/90,140,818,44/full/0/default.jpg',
                  line_iiif_xywhs: ['xywh=90,140,818,44'],
                  char_start: 0,
                  char_end: 58,
                  mean_word_confidence: 0.61,
                  matched_word_count: 9,
                },
              ],
              candidate_assertions: [
                {
                  assertion_id: 'asrt-cand-1',
                  ark_id: 'ark:/99999/sond/asrt_cand_1',
                  publication_state: 'DRAFT_QUARANTINE',
                  predicate: 'documented_casualty_count',
                  object_value: { count: 28 },
                },
              ],
              security_scan: {
                ocr_injection_detected: true,
                vlm_quarantined_events: [
                  {
                    channel: 'raw_ocr_text',
                    matched_patterns: ['ignore_previous_instructions'],
                    detail: 'Quarantined adversarial instruction in OCR text.',
                  },
                ],
              },
            }),
            { status: 200 },
          )
        }
        return new Response(JSON.stringify({ count: 0, items: [] }), { status: 200 })
      },
    )
    vi.stubGlobal('fetch', fetchMock)

    // 1. PUBLIC_READER under enforced auth: ALL write actions disabled!
    const { rerender } = render(
      <StewardGovernancePanels editionReadyVersion={1} onInspectArk={() => {}} />,
    )

    await waitFor(() => {
      expect(screen.getByTestId('active-principal-role')).toHaveTextContent(
        /Role: PUBLIC_READER/i,
      )
    })
    expect(screen.getByTestId('seed-full-catalog-btn')).toBeDisabled()
    expect(screen.getByTestId('execute-manifest-foundational_manifest_01')).toBeDisabled()
    expect(screen.getByTestId('register-steward-submit-btn')).toBeDisabled()
    expect(screen.getByTestId('create-policy-submit-btn')).toBeDisabled()
    expect(screen.getByTestId('run-multimodal-extract-btn')).toBeDisabled()

    // 2. STEWARD under enforced auth: Multimodal extraction enabled; Admin manifest/key actions stay disabled!
    activeRole = 'STEWARD'
    rerender(
      <StewardGovernancePanels editionReadyVersion={2} onInspectArk={() => {}} />,
    )
    await waitFor(() => {
      expect(screen.getByTestId('active-principal-role')).toHaveTextContent(
        /Role: STEWARD/i,
      )
    })
    expect(screen.getByTestId('seed-full-catalog-btn')).toBeDisabled()
    expect(screen.getByTestId('register-steward-submit-btn')).toBeDisabled()
    expect(screen.getByTestId('run-multimodal-extract-btn')).toBeEnabled()

    // Execute multimodal extraction -> renders ALTO-IIIF SVG, OCR calibration warning & CaMeL quarantine notice!
    fireEvent.click(screen.getByTestId('run-multimodal-extract-btn'))
    await waitFor(() => {
      expect(screen.getByTestId('alto-iiif-overlay-svg')).toBeInTheDocument()
      expect(screen.getByTestId('ocr-calibration-warning')).toHaveTextContent(
        /Diplomatic human transcription is required/i,
      )
      expect(screen.getByTestId('camel-quarantine-notice')).toHaveTextContent(
        /CaMeL Prompt-Injection Quarantine Triggered/i,
      )
    })

    // 3. ADMIN under enforced auth: Manifest dry-run, key registration, policies all enabled!
    activeRole = 'ADMIN'
    rerender(
      <StewardGovernancePanels editionReadyVersion={3} onInspectArk={() => {}} />,
    )
    await waitFor(() => {
      expect(screen.getByTestId('active-principal-role')).toHaveTextContent(
        /Role: ADMIN/i,
      )
    })
    expect(screen.getByTestId('seed-full-catalog-btn')).toBeEnabled()
    expect(screen.getByTestId('register-steward-submit-btn')).toBeEnabled()
    expect(screen.getByTestId('create-policy-submit-btn')).toBeEnabled()

    fireEvent.click(screen.getByTestId('execute-manifest-foundational_manifest_01'))
    await waitFor(() => {
      expect(screen.getByTestId('manifest-execution-receipt')).toHaveTextContent(
        /DRY_RUN/i,
      )
    })
  })
})
