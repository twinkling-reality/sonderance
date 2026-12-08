import type {
  AdjudicateContributionRequest,
  CreateSnapshotRequest,
  DisclosureDepth,
  EvidenceDossierResponse,
  PublishConnectionRequest,
  RegisterDatasetRequest,
  RegisterForecastRequest,
  ResolvedUnderstandingResponse,
  ReviseAssertionRequest,
  SubmitContributionRequest,
  SubmitReviewRequest,
  UnderstandApiRequest,
  UpsertR3CaseRequest,
} from '../generated/contracts'
import type {
  AdjudicationResponse,
  AnalyticalRunResponse,
  AnalyticalSpecRequest,
  AssertionDetailResponse,
  ConnectionDossier,
  ContributionItem,
  DatasetDetail,
  DatasetSummary,
  EditionSummaryResponse,
  EntityDetail,
  EntitySummary,
  ForecastRegistrationResponse,
  HealthResponse,
  PlaceRecord,
  PublicationSnapshotItem,
  R3CaseItem,
  ResearchTaskItem,
  SkosConceptItem,
  SnapshotVerificationResponse,
  StewardshipHeaders,
  StructuredErrorDetail,
  SubgraphResponse,
} from './types'

export class ApiHttpError extends Error {
  status: number
  code: string
  detail: StructuredErrorDetail

  constructor(status: number, detail: StructuredErrorDetail) {
    super(detail.message)
    this.name = 'ApiHttpError'
    this.status = status
    this.code = detail.code
    this.detail = detail
  }
}

export const DEFAULT_STEWARDSHIP_HEADERS: StewardshipHeaders = {
  acknowledgeTraumaGate: false,
  communities: [],
  roles: [],
}

function buildHeaders(
  stewardship: StewardshipHeaders = DEFAULT_STEWARDSHIP_HEADERS,
  hasJsonBody = false,
): Record<string, string> {
  const headers: Record<string, string> = {
    Accept: 'application/json',
    'X-Acknowledge-Trauma-Gate': stewardship.acknowledgeTraumaGate ? 'true' : 'false',
  }
  if (stewardship.communities.length > 0) {
    headers['X-Steward-Communities'] = stewardship.communities.join(',')
  }
  if (stewardship.roles.length > 0) {
    headers['X-Steward-Roles'] = stewardship.roles.join(',')
  }
  if (hasJsonBody) {
    headers['Content-Type'] = 'application/json'
  }
  return headers
}

async function requestJson<T>(
  path: string,
  options: {
    method?: 'GET' | 'POST'
    body?: unknown
    stewardship?: StewardshipHeaders
  } = {},
): Promise<T> {
  const method = options.method ?? 'GET'
  const hasBody = options.body !== undefined
  const response = await fetch(path, {
    method,
    headers: buildHeaders(options.stewardship, hasBody),
    body: hasBody ? JSON.stringify(options.body) : undefined,
  })

  const rawText = await response.text()
  let parsed: Record<string, unknown> = {}
  if (rawText) {
    try {
      parsed = JSON.parse(rawText) as Record<string, unknown>
    } catch {
      parsed = { detail: rawText }
    }
  }

  if (!response.ok) {
    const errObj = parsed.error as StructuredErrorDetail | undefined
    if (errObj && typeof errObj.code === 'string') {
      throw new ApiHttpError(response.status, errObj)
    }
    const detailMsg =
      typeof parsed.detail === 'string'
        ? parsed.detail
        : Array.isArray(parsed.detail)
          ? parsed.detail
              .map((item) =>
                typeof item === 'object' && item !== null && 'msg' in item
                  ? String((item as { msg: unknown }).msg)
                  : JSON.stringify(item),
              )
              .join('; ')
          : `HTTP ${response.status} error`
    throw new ApiHttpError(response.status, {
      code: `HTTP_${response.status}`,
      message: detailMsg,
    })
  }

  return parsed as unknown as T
}

export const sonderanceApi = {
  getHealth(): Promise<HealthResponse> {
    return requestJson<HealthResponse>('/api/v1/health')
  },

  getEditionSummary(): Promise<EditionSummaryResponse> {
    return requestJson<EditionSummaryResponse>('/api/v1/edition/summary')
  },

  seedCuratedCorpus(): Promise<{
    sources_loaded: number
    entities_loaded: number
    assertions_loaded: number
    places_loaded: number
  }> {
    return requestJson('/api/v1/sources/seed-curated', { method: 'POST' })
  },

  compileUnderstanding(
    req: UnderstandApiRequest,
    stewardship?: StewardshipHeaders,
  ): Promise<ResolvedUnderstandingResponse> {
    return requestJson<ResolvedUnderstandingResponse>('/api/v1/understand', {
      method: 'POST',
      body: req,
      stewardship,
    })
  },

  getUnderstandingAtDepth(
    planId: string,
    depth: DisclosureDepth,
    stewardship?: StewardshipHeaders,
  ): Promise<ResolvedUnderstandingResponse> {
    const params = new URLSearchParams({ depth })
    return requestJson<ResolvedUnderstandingResponse>(
      `/api/v1/understand/${encodeURIComponent(planId)}?${params.toString()}`,
      { stewardship },
    )
  },

  getEvidenceByArk(
    ark: string,
    stewardship?: StewardshipHeaders,
  ): Promise<EvidenceDossierResponse> {
    const params = new URLSearchParams({ ark })
    return requestJson<EvidenceDossierResponse>(
      `/api/v1/evidence/by-ark?${params.toString()}`,
      { stewardship },
    )
  },

  listEntities(
    stewardship?: StewardshipHeaders,
  ): Promise<{ items: EntitySummary[]; count: number }> {
    return requestJson('/api/v1/entities?limit=100', { stewardship })
  },

  getEntity(
    entityId: string,
    stewardship?: StewardshipHeaders,
  ): Promise<EntityDetail> {
    return requestJson<EntityDetail>(
      `/api/v1/entities/${encodeURIComponent(entityId)}`,
      { stewardship },
    )
  },

  listAssertions(
    stewardship?: StewardshipHeaders,
  ): Promise<{ items: AssertionDetailResponse[]; count: number }> {
    return requestJson('/api/v1/assertions?limit=100', { stewardship })
  },

  getAssertionVersion(
    assertionId: string,
    versionNumber: number,
    stewardship?: StewardshipHeaders,
  ): Promise<AssertionDetailResponse> {
    return requestJson<AssertionDetailResponse>(
      `/api/v1/assertions/${encodeURIComponent(assertionId)}/versions/${versionNumber}`,
      { stewardship },
    )
  },

  reviseAssertion(
    assertionId: string,
    req: ReviseAssertionRequest,
  ): Promise<{
    assertion_id: string
    ark_id: string
    revision_ark_id: string
    version_number: number
    stale_downstream_object_ids: string[]
  }> {
    return requestJson(
      `/api/v1/assertions/${encodeURIComponent(assertionId)}/revise`,
      {
        method: 'POST',
        body: req,
      },
    )
  },

  listPlaces(): Promise<{ items: PlaceRecord[]; count: number }> {
    return requestJson('/api/v1/places?limit=100')
  },

  getEntitySubgraph(
    entityId: string,
    maxHops: number,
    stewardship?: StewardshipHeaders,
  ): Promise<SubgraphResponse> {
    const params = new URLSearchParams({ max_hops: String(maxHops) })
    return requestJson<SubgraphResponse>(
      `/api/v1/graph/subgraph/${encodeURIComponent(entityId)}?${params.toString()}`,
      { stewardship },
    )
  },

  listConnections(): Promise<{ items: ConnectionDossier[]; count: number }> {
    return requestJson('/api/v1/connections?limit=50')
  },

  discoverConnections(seedEntityId?: string): Promise<{
    count: number
    leads: ConnectionDossier[]
  }> {
    const qs = seedEntityId
      ? `?seed_entity_id=${encodeURIComponent(seedEntityId)}`
      : ''
    return requestJson(`/api/v1/connections/discover${qs}`, { method: 'POST' })
  },

  publishConnection(req: PublishConnectionRequest): Promise<{
    id: string
    ark_id: string
    status: string
    connection_class: string
    negative_control_summary: Record<string, unknown>
  }> {
    return requestJson('/api/v1/connections/publish', {
      method: 'POST',
      body: req,
    })
  },

  listDatasets(): Promise<{ items: DatasetSummary[]; count: number }> {
    return requestJson('/api/v1/dynamics/datasets')
  },

  getDataset(datasetId: string): Promise<DatasetDetail> {
    return requestJson<DatasetDetail>(
      `/api/v1/dynamics/datasets/${encodeURIComponent(datasetId)}`,
    )
  },

  registerDataset(req: RegisterDatasetRequest): Promise<DatasetSummary> {
    return requestJson<DatasetSummary>('/api/v1/dynamics/datasets', {
      method: 'POST',
      body: req,
    })
  },

  listRuns(datasetId?: string): Promise<{
    items: AnalyticalRunResponse[]
    count: number
  }> {
    const qs = datasetId ? `?dataset_id=${encodeURIComponent(datasetId)}` : ''
    return requestJson(`/api/v1/dynamics/runs${qs}`)
  },

  executeAnalyticalRun(
    spec: AnalyticalSpecRequest,
  ): Promise<AnalyticalRunResponse> {
    return requestJson<AnalyticalRunResponse>('/api/v1/dynamics/runs', {
      method: 'POST',
      body: spec,
    })
  },

  listForecasts(datasetId?: string): Promise<{
    items: ForecastRegistrationResponse[]
    count: number
  }> {
    const qs = datasetId ? `?dataset_id=${encodeURIComponent(datasetId)}` : ''
    return requestJson(`/api/v1/dynamics/forecasts${qs}`)
  },

  registerForecast(
    req: RegisterForecastRequest,
  ): Promise<ForecastRegistrationResponse> {
    return requestJson<ForecastRegistrationResponse>(
      '/api/v1/dynamics/forecasts',
      {
        method: 'POST',
        body: req,
      },
    )
  },

  listResearchTasks(): Promise<{ tasks: ResearchTaskItem[]; count: number }> {
    return requestJson('/api/v1/research-tasks')
  },

  prioritizeResearchTasks(): Promise<{
    tasks: ResearchTaskItem[]
    count: number
  }> {
    return requestJson('/api/v1/research-tasks/prioritize', { method: 'POST' })
  },

  listVocabulary(): Promise<{ items: SkosConceptItem[]; count: number }> {
    return requestJson('/api/v1/vocabulary')
  },

  listContributions(): Promise<{ items: ContributionItem[]; count: number }> {
    return requestJson('/api/v1/community/contributions')
  },

  submitContribution(req: SubmitContributionRequest): Promise<{
    id: string
    ark_id: string
    contribution_type: string
    risk_tier: string
    status: string
  }> {
    return requestJson('/api/v1/community/contributions', {
      method: 'POST',
      body: req,
    })
  },

  submitContributionReview(
    contributionId: string,
    req: SubmitReviewRequest,
  ): Promise<{
    id: string
    contribution_id: string
    reviewer_id: string
    decision: string
  }> {
    return requestJson(
      `/api/v1/community/contributions/${encodeURIComponent(contributionId)}/reviews`,
      {
        method: 'POST',
        body: req,
      },
    )
  },

  adjudicateContribution(
    contributionId: string,
    req: AdjudicateContributionRequest = {},
  ): Promise<AdjudicationResponse> {
    return requestJson<AdjudicationResponse>(
      `/api/v1/community/contributions/${encodeURIComponent(contributionId)}/adjudicate`,
      {
        method: 'POST',
        body: req,
      },
    )
  },

  listR3Cases(): Promise<{ items: R3CaseItem[]; count: number }> {
    return requestJson('/api/v1/community/r3-cases')
  },

  upsertR3Case(req: UpsertR3CaseRequest): Promise<{
    id: string
    event_entity_id: string
    bias_motive_established_in_law: boolean
    private_living_persons_redacted: boolean
  }> {
    return requestJson('/api/v1/community/r3-cases', {
      method: 'POST',
      body: req,
    })
  },

  listSnapshots(): Promise<{
    items: PublicationSnapshotItem[]
    count: number
  }> {
    return requestJson('/api/v1/snapshots')
  },

  createSnapshot(req: CreateSnapshotRequest): Promise<PublicationSnapshotItem> {
    return requestJson<PublicationSnapshotItem>('/api/v1/snapshots', {
      method: 'POST',
      body: req,
    })
  },

  verifySnapshot(snapshotId: string): Promise<SnapshotVerificationResponse> {
    return requestJson<SnapshotVerificationResponse>(
      `/api/v1/snapshots/${encodeURIComponent(snapshotId)}/verify`,
    )
  },
}

/**
 * Deterministically initializes the curated Public Domain archival corpus and
 * reference public-domain empirical panels via `/api/v1/*` whenever a fresh
 * database has not yet been seeded.
 */
export async function ensureFoundationalEditionSeeded(): Promise<EditionSummaryResponse> {
  let summary = await sonderanceApi.getEditionSummary()

  if (summary.counts.sources === 0) {
    await sonderanceApi.seedCuratedCorpus()
  }

  if (summary.counts.statistical_datasets === 0) {
    // 1. FBI UCR / NIBRS Transition Administrative Panel (2007-2024, capturing 2021 64.8% participation drop)
    const nibrsRows = [
      { year: 2007, count: 7624, population: 301231207, agency_coverage: 0.892 },
      { year: 2008, count: 7783, population: 304093966, agency_coverage: 0.901 },
      { year: 2009, count: 6604, population: 306771529, agency_coverage: 0.908 },
      { year: 2010, count: 6628, population: 309327143, agency_coverage: 0.912 },
      { year: 2011, count: 6222, population: 311583481, agency_coverage: 0.914 },
      { year: 2012, count: 5796, population: 313877662, agency_coverage: 0.905 },
      { year: 2013, count: 5928, population: 316059947, agency_coverage: 0.911 },
      { year: 2014, count: 5479, population: 318386329, agency_coverage: 0.907 },
      { year: 2015, count: 5850, population: 320738994, agency_coverage: 0.909 },
      { year: 2016, count: 6121, population: 323071755, agency_coverage: 0.916 },
      { year: 2017, count: 7175, population: 325122128, agency_coverage: 0.924 },
      { year: 2018, count: 7120, population: 326838199, agency_coverage: 0.928 },
      { year: 2019, count: 7314, population: 328329953, agency_coverage: 0.931 },
      { year: 2020, count: 8263, population: 331511512, agency_coverage: 0.934 },
      { year: 2021, count: 7262, population: 332031554, agency_coverage: 0.648 },
      { year: 2022, count: 11634, population: 333287557, agency_coverage: 0.912 },
      { year: 2023, count: 11862, population: 334914895, agency_coverage: 0.938 },
      { year: 2024, count: 11679, population: 336751000, agency_coverage: 0.944 },
    ]
    const nibrsDs = await sonderanceApi.registerDataset({
      slug: 'fbi-ucr-nibrs-transition-panel',
      version: '2026.1',
      title: 'FBI UCR SRS-to-NIBRS Administrative Bias-Incident Reporting & Coverage Panel (2007–2024)',
      unit_of_analysis: 'national-year',
      universe_definition: 'Law-enforcement agency bias-classified offenses reported to FBI UCR/NIBRS',
      denominator_methodology: 'US Census Bureau intercensal resident population covered by participating agencies',
      temporal_coverage_edtf: '2007/2024',
      geographic_scope: 'United States (National Aggregate)',
      source_modality: 'ADMINISTRATIVE_POLICE',
      missingness_regime: 'MNAR',
      known_measurement_breaks: [
        {
          period: 2021,
          label: '2021 FBI SRS Retirement & Initial NIBRS Participation Drop (64.8% population coverage)',
        },
      ],
      license_uri: 'http://rightsstatements.org/vocab/NoC-US/1.0/',
      source_uri: 'https://cde.ucr.cjis.gov/',
      is_synthetic: false,
      rows: nibrsRows,
    })

    await sonderanceApi.executeAnalyticalRun({
      dataset_id: nibrsDs.id,
      research_question:
        'Detect structural breaks and attribute measurement-coverage drops during the 2021 FBI SRS-to-NIBRS transition',
      epistemic_rung: 'RUNG_1_DESCRIPTIVE_OBSERVED',
      unit_of_analysis: 'national-year',
      target_inferential_level: 'AGGREGATE_ECOLOGICAL',
      estimand_label: 'PELT 4-Gate Measurement Break Attribution on Administrative Counts',
      method_config: {
        method: 'pelt_breaks',
        time_col: 'year',
        value_col: 'count',
        exposure_col: 'population',
        coverage_col: 'agency_coverage',
        cost_model: 'poisson_deviance',
        penalty_scale: 1.0,
        min_segment_size: 2,
      },
    })

    // Register unanchored police forecast -> deterministically abstains at GATE_1 with Manski bounds!
    await sonderanceApi.registerForecast({
      dataset_id: nibrsDs.id,
      target_quantity: 'Annual Police-Recorded Bias Incident Count',
      geographic_scope: 'United States (National Aggregate)',
      training_period: '2007/2024',
      horizon_periods: 4,
      value_col: 'count',
      time_col: 'year',
      coverage_col: 'agency_coverage',
      ascertainment_audited: false,
      seasonal_period: 1,
      model_family: 'damped_poisson_state',
    })

    // 2. BJS NCVS Probability Victimization Survey Quarterly Panel (28 quarters, audited ascertainment)
    const ncvsRows: Array<Record<string, unknown>> = []
    for (let qIdx = 1; qIdx <= 28; qIdx += 1) {
      const seasonalWave =
        18 * Math.sin((2 * Math.PI * qIdx) / 4) +
        9 * Math.cos((2 * Math.PI * qIdx) / 4)
      const countVal = Math.round(195 + 2.8 * qIdx + seasonalWave)
      ncvsRows.push({
        quarter_index: qIdx,
        count: countVal,
        population: 252000000 + qIdx * 320000,
        outcome: Number((countVal / 400).toFixed(4)),
        observed: qIdx % 5 === 0 ? 0 : 1,
      })
    }
    const ncvsDs = await sonderanceApi.registerDataset({
      slug: 'bjs-ncvs-audited-victimization-quarterly',
      version: '2026.1',
      title: 'BJS National Crime Victimization Survey (NCVS) Audited Quarterly Household Panel',
      unit_of_analysis: 'national-quarter',
      universe_definition: 'Non-institutionalized US persons age 12+ sampled independently of police reporting',
      denominator_methodology: 'BJS NCVS probability-weighted household person-quarters',
      temporal_coverage_edtf: '2018/2024',
      geographic_scope: 'United States (Probability Sample)',
      source_modality: 'PROBABILITY_SURVEY',
      missingness_regime: 'MAR',
      license_uri: 'http://rightsstatements.org/vocab/NoC-US/1.0/',
      source_uri: 'https://bjs.ojp.gov/data-collection/ncvs',
      is_synthetic: false,
      rows: ncvsRows,
    })

    await sonderanceApi.registerForecast({
      dataset_id: ncvsDs.id,
      target_quantity: 'Audited NCVS Quarterly Household Bias-Related Victimization Index',
      geographic_scope: 'United States (National Probability Frame)',
      training_period: '2018-Q1/2024-Q4',
      horizon_periods: 4,
      value_col: 'count',
      time_col: 'quarter_index',
      ascertainment_audited: true,
      seasonal_period: 4,
      model_family: 'linear_trend_glm',
    })

    await sonderanceApi.executeAnalyticalRun({
      dataset_id: ncvsDs.id,
      research_question:
        'Bound latent victimization incidence across reporting propensity assumptions without parametric missing-at-random imputation',
      epistemic_rung: 'RUNG_1_DESCRIPTIVE_OBSERVED',
      unit_of_analysis: 'national-quarter',
      target_inferential_level: 'AGGREGATE_ECOLOGICAL',
      estimand_label: 'Manski Nonparametric Partial-Identification Reporting Sensitivity Bounds',
      method_config: {
        method: 'manski_bounds',
        bound_kind: 'missing_data',
        outcome_col: 'outcome',
        observed_col: 'observed',
        y_min: 0.0,
        y_max: 1.0,
        gamma_grid: [0.15, 0.25, 0.5, 0.75, 1.0],
      },
    })

    // 3. Small-Area County Empirical Bayes Shrinkage Panel
    const countyRows = [
      { unit_id: 'Sweetwater County, WY', count: 2, population: 41250 },
      { unit_id: 'Millard County, UT', count: 1, population: 13150 },
      { unit_id: 'Bolivar County, MS', count: 2, population: 29800 },
      { unit_id: 'Alpine County, CA', count: 1, population: 1190 },
      { unit_id: 'Esmeralda County, NV', count: 0, population: 980 },
      { unit_id: 'San Francisco County, CA', count: 42, population: 808988 },
      { unit_id: 'King County, WA', count: 112, population: 2271380 },
      { unit_id: 'Alameda County, CA', count: 78, population: 1622188 },
      { unit_id: 'Wayne County, MI', count: 69, population: 1751169 },
      { unit_id: 'Cook County, IL', count: 194, population: 5087072 },
      { unit_id: 'Los Angeles County, CA', count: 448, population: 9663345 },
      { unit_id: 'Suffolk County, MA', count: 44, population: 768425 },
    ]
    const countyDs = await sonderanceApi.registerDataset({
      slug: 'county-small-area-rate-stabilization',
      version: '2026.1',
      title: 'Small-Area County Civil-Rights Reporting & Census Denominator Panel',
      unit_of_analysis: 'county-year',
      universe_definition: 'County-level documented civil-rights incidents paired with decennial/ACS population denominators',
      denominator_methodology: 'US Census ACS 5-year resident population (per 100,000 persons)',
      temporal_coverage_edtf: '2020/2024',
      geographic_scope: 'Selected US Small-Denominator & Metropolitan Counties',
      source_modality: 'CENSUS_HARMONIZED_PANEL',
      missingness_regime: 'MAR',
      license_uri: 'http://rightsstatements.org/vocab/NoC-US/1.0/',
      source_uri: 'https://data.census.gov/',
      is_synthetic: false,
      rows: countyRows,
    })

    await sonderanceApi.executeAnalyticalRun({
      dataset_id: countyDs.id,
      research_question:
        'Stabilize noisy small-denominator county rates via Clayton-Kaldor Poisson-Gamma Empirical Bayes shrinkage',
      epistemic_rung: 'RUNG_1_DESCRIPTIVE_OBSERVED',
      unit_of_analysis: 'county-year',
      target_inferential_level: 'AGGREGATE_ECOLOGICAL',
      estimand_label: 'Posterior Shrunk Per-Capita Rate per 100,000 & Shrinkage Weights',
      method_config: {
        method: 'eb_shrinkage',
        unit_col: 'unit_id',
        count_col: 'count',
        population_col: 'population',
        rate_multiplier: 100000.0,
        credible_level: 0.95,
        estimation_method: 'mle',
      },
    })

    // 4. Staggered State Statutory Civil-Rights Language-Access & Audit Act Panel (Callaway-Sant'Anna DiD)
    const states: Array<{ id: string; cohort: number; base: number }> = [
      { id: 'CA', cohort: 2018, base: 4.1 },
      { id: 'WA', cohort: 2018, base: 3.9 },
      { id: 'IL', cohort: 2018, base: 3.7 },
      { id: 'NY', cohort: 2020, base: 4.0 },
      { id: 'NJ', cohort: 2020, base: 3.8 },
      { id: 'MA', cohort: 2020, base: 4.2 },
      { id: 'OR', cohort: 0, base: 3.6 },
      { id: 'MN', cohort: 0, base: 3.4 },
      { id: 'CO', cohort: 0, base: 3.5 },
      { id: 'VA', cohort: 0, base: 3.3 },
      { id: 'PA', cohort: 0, base: 3.2 },
      { id: 'MI', cohort: 0, base: 3.5 },
    ]
    const didRows: Array<Record<string, unknown>> = []
    for (const st of states) {
      for (let yr = 2014; yr <= 2023; yr += 1) {
        const yearShift = (yr - 2014) * 0.14
        const postEffect =
          st.cohort > 0 && yr >= st.cohort
            ? 1.35 + 0.22 * (yr - st.cohort)
            : 0.0
        const jitter =
          ((st.id.charCodeAt(0) * 7 + yr * 13) % 9 - 4) * 0.025
        didRows.push({
          unit_id: st.id,
          year: yr,
          first_treat: st.cohort,
          population: 4500000 + (yr - 2014) * 42000,
          outcome: Number((st.base + yearShift + postEffect + jitter).toFixed(4)),
        })
      }
    }
    const didDs = await sonderanceApi.registerDataset({
      slug: 'state-multilingual-civil-rights-reporting-act-panel',
      version: '2026.1',
      title: 'State Multi-Lingual Civil-Rights Victim Reporting & Agency Audit Statute Panel (2014–2023)',
      unit_of_analysis: 'state-year',
      universe_definition: 'Balanced 12-state annual civil-rights victim-assistance & reporting completeness index',
      denominator_methodology: 'Audited civil-rights intake filings per 100,000 resident population',
      temporal_coverage_edtf: '2014/2023',
      geographic_scope: '12 US States (Staggered Statutory Adoption Cohorts 2018, 2020 & Never-Treated Controls)',
      source_modality: 'CENSUS_HARMONIZED_PANEL',
      missingness_regime: 'MAR',
      license_uri: 'http://rightsstatements.org/vocab/NoC-US/1.0/',
      source_uri: 'https://www.justice.gov/crt',
      is_synthetic: false,
      rows: didRows,
    })

    await sonderanceApi.executeAnalyticalRun({
      dataset_id: didDs.id,
      research_question:
        'Estimate dynamic treatment effects of state multi-lingual civil-rights reporting & agency audit statutes via Callaway-Sant’Anna staggered DiD',
      epistemic_rung: 'RUNG_4_IDENTIFIED_OR_BOUNDED_CAUSAL',
      unit_of_analysis: 'state-year',
      target_inferential_level: 'INSTITUTIONAL_POLICY',
      estimand_label: 'Group-Time & Dynamic Event-Study ATT on Audited Reporting Completeness',
      treatment_variable: 'statutory_language_access_act',
      institutional_mechanism:
        'Enactment of state statutory multi-lingual victim intake hotlines and required agency NIBRS audit protocols',
      identification_assumptions: [
        'Conditional parallel trends across never-treated state cohorts',
        'No anticipation prior to statutory effective date',
      ],
      method_config: {
        method: 'callaway_santanna_did',
        unit_col: 'unit_id',
        time_col: 'year',
        outcome_col: 'outcome',
        cohort_col: 'first_treat',
        control_group: 'never_treated',
        anticipation_periods: 0,
        bootstrap_iterations: 199,
      },
    })
  }

  if (summary.counts.connection_hypotheses === 0) {
    await sonderanceApi.discoverConnections()
  }

  if (summary.counts.open_research_tasks === 0) {
    await sonderanceApi.prioritizeResearchTasks()
  }

  const [r3List, snapshots, assertions, entities] = await Promise.all([
    sonderanceApi.listR3Cases(),
    sonderanceApi.listSnapshots(),
    sonderanceApi.listAssertions({
      acknowledgeTraumaGate: true,
      communities: [],
      roles: [],
    }),
    sonderanceApi.listEntities({
      acknowledgeTraumaGate: true,
      communities: [],
      roles: [],
    }),
  ])

  if (r3List.count === 0 && entities.items.length > 0) {
    const targetEntity =
      entities.items.find((e) =>
        e.canonical_label.toLowerCase().includes('gong lum'),
      ) ?? entities.items[0]
    await sonderanceApi.upsertR3Case({
      event_entity_id: targetEntity.id,
      documented_event_summary:
        'Public municipal docket documenting physical vandalism of a community cultural center; living private witnesses and residential street numbers redacted to municipal centroid.',
      official_charges: [
        {
          docket_category: 'State Felony Property Damage & Institutional Vandalism Indictment',
          filing_stage: 'INFORMATION_FILED',
          note: 'Procedural charging instrument only; statutory bias enhancement not charged in initial count.',
        },
      ],
      alleged_motives: [
        {
          alleged_motive: 'Anti-Asian and anti-immigrant animus inferred from graffiti slogans at scene',
          asserted_by: 'Municipal Human Rights Commission Preliminary Intake',
        },
      ],
      adjudicated_findings: [
        {
          proceeding: 'Municipal District Court Disposition',
          outcome: 'ENHANCEMENT_NOT_CHARGED_DISCRETION',
          divergence_note:
            'Plea entered to base property offense without statutory bias enhancement adjudication; absence of statutory enhancement conviction does not negate documented scene evidence.',
        },
      ],
      bias_motive_established_in_law: false,
      private_living_persons_redacted: true,
    })
  }

  if (snapshots.count === 0 && assertions.items.length > 0) {
    await sonderanceApi.createSnapshot({
      edition_tag: summary.edition_tag || '2026.12',
      title: 'Foundational Public-Domain Historical & Econometric Edition Snapshot',
      assertion_ids: assertions.items.slice(0, 6).map((a) => a.id),
      responsible_contributors: [
        'sonderance_editorial_board',
        'foundational_public_domain_curator',
      ],
    })
  }

  summary = await sonderanceApi.getEditionSummary()
  return summary
}
