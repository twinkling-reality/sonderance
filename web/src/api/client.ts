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
  AuditChainVerifyResponse,
  AuthMeResponse,
  BundledManifestItem,
  CaptureChannel,
  CaseProfileDetail,
  CaseProfilesFilterParams,
  CaseProfilesResponse,
  ConnectionDossier,
  ContributionItem,
  CorpusSearchResponse,
  CorpusStratificationResponse,
  CreateSourcePayload,
  CreateSourceResponse,
  CreateStewardshipPolicyPayload,
  DatasetDetail,
  DatasetRowsResponse,
  DatasetSummary,
  DevSessionResponse,
  DurableJobItem,
  EditionSummaryResponse,
  EntityDetail,
  EntitySummary,
  ExecuteManifestPayload,
  ExecuteManifestResponse,
  ExtractCandidatesPayload,
  ForecastRegistrationResponse,
  GovernanceAuditEventItem,
  HarmonizeCrosswalkRequestPayload,
  HarmonizeCrosswalkResponse,
  HealthResponse,
  MultimodalExtractionResponse,
  OrcidLoginResponse,
  PlaceRecord,
  PublicationSnapshotItem,
  R3CaseItem,
  RegisterStewardPayload,
  RegisterStewardResponse,
  ResearchTaskItem,
  RevokeStewardPayload,
  RevokeStewardResponse,
  ScoreForecastResponse,
  SeedFullCatalogResponse,
  SkosConceptItem,
  SnapshotVerificationResponse,
  SourceSummaryItem,
  SpatialCrosswalkItem,
  StewardIdentityItem,
  StewardshipHeaders,
  StewardshipPolicyItem,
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

const READ_CACHE_TTL_MS = 10_000
const inFlightGets = new Map<string, Promise<unknown>>()
const readResponseCache = new Map<string, { expiresAt: number; data: unknown }>()

function isCacheableGetPath(path: string): boolean {
  if (import.meta.env?.MODE === 'test') return false
  if (path.startsWith('/api/v1/health')) return false
  if (path.startsWith('/api/v1/auth/')) return false
  if (path.startsWith('/api/v1/jobs')) return false
  if (path.startsWith('/api/v1/understand/')) return false
  if (path.includes('/verify')) return false
  return true
}

export function clearApiReadCache(): void {
  readResponseCache.clear()
}

async function fetchJsonUncached<T>(
  path: string,
  method: 'GET' | 'POST',
  headers: Record<string, string>,
  body: unknown,
): Promise<T> {
  const hasBody = body !== undefined
  const response = await fetch(path, {
    method,
    headers,
    credentials: 'same-origin',
    body: hasBody ? JSON.stringify(body) : undefined,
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
  const headers = buildHeaders(options.stewardship, hasBody)

  if (method !== 'GET') {
    readResponseCache.clear()
    return fetchJsonUncached<T>(path, method, headers, options.body)
  }

  const cacheKey = `${path}|${headers['X-Acknowledge-Trauma-Gate'] ?? ''}|${headers['X-Steward-Communities'] ?? ''}|${headers['X-Steward-Roles'] ?? ''}`
  const cacheable = isCacheableGetPath(path)

  if (cacheable) {
    const cached = readResponseCache.get(cacheKey)
    if (cached && cached.expiresAt > Date.now()) {
      return cached.data as T
    }
  }

  const existing = inFlightGets.get(cacheKey)
  if (existing) {
    return existing as Promise<T>
  }

  const pending = fetchJsonUncached<T>(path, 'GET', headers, undefined)
    .then((data) => {
      if (cacheable) {
        readResponseCache.set(cacheKey, {
          expiresAt: Date.now() + READ_CACHE_TTL_MS,
          data,
        })
      }
      return data
    })
    .finally(() => {
      inFlightGets.delete(cacheKey)
    })

  inFlightGets.set(cacheKey, pending)
  return pending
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
    return requestJson('/api/v1/entities?limit=500', { stewardship })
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
    return requestJson('/api/v1/assertions?limit=500', { stewardship })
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
    return requestJson('/api/v1/places?limit=200')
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

  getDatasetRows(
    datasetId: string,
    limit = 500,
  ): Promise<DatasetRowsResponse> {
    const params = new URLSearchParams({ limit: String(limit) })
    return requestJson<DatasetRowsResponse>(
      `/api/v1/dynamics/datasets/${encodeURIComponent(datasetId)}/rows?${params.toString()}`,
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

  scoreForecast(
    forecastId: string,
    realizedValues: number[],
  ): Promise<ScoreForecastResponse> {
    return requestJson<ScoreForecastResponse>(
      `/api/v1/dynamics/forecasts/${encodeURIComponent(forecastId)}/score`,
      {
        method: 'POST',
        body: { realized_values: realizedValues },
      },
    )
  },

  listCrosswalks(): Promise<{ items: SpatialCrosswalkItem[]; count: number }> {
    return requestJson('/api/v1/dynamics/crosswalks')
  },

  harmonizeCrosswalk(
    crosswalkId: string,
    req: HarmonizeCrosswalkRequestPayload,
  ): Promise<HarmonizeCrosswalkResponse> {
    return requestJson<HarmonizeCrosswalkResponse>(
      `/api/v1/dynamics/crosswalks/${encodeURIComponent(crosswalkId)}/harmonize`,
      {
        method: 'POST',
        body: req,
      },
    )
  },

  searchCorpus(
    q: string,
    limit = 12,
    stewardship?: StewardshipHeaders,
  ): Promise<CorpusSearchResponse> {
    const params = new URLSearchParams({
      q: q.trim(),
      limit: String(limit),
    })
    return requestJson<CorpusSearchResponse>(
      `/api/v1/search?${params.toString()}`,
      { stewardship },
    )
  },

  getAuthMe(): Promise<AuthMeResponse> {
    return requestJson<AuthMeResponse>('/api/v1/auth/me')
  },

  startOrcidLogin(): Promise<OrcidLoginResponse> {
    return requestJson<OrcidLoginResponse>('/api/v1/auth/orcid/login')
  },

  startDevStewardSession(
    actorId = 'local_steward',
    role: 'STEWARD' | 'ADMIN' | 'PUBLIC_READER' = 'STEWARD',
  ): Promise<DevSessionResponse> {
    const params = new URLSearchParams({ actor_id: actorId, role })
    return requestJson<DevSessionResponse>(
      `/api/v1/auth/dev-session?${params.toString()}`,
      { method: 'POST' },
    )
  },

  logout(): Promise<{ logged_out: boolean }> {
    return requestJson<{ logged_out: boolean }>('/api/v1/auth/logout', {
      method: 'POST',
    })
  },

  listAuditChain(limit = 50): Promise<{
    count: number
    offset: number
    limit: number
    items: GovernanceAuditEventItem[]
  }> {
    const params = new URLSearchParams({ limit: String(limit) })
    return requestJson(`/api/v1/community/audit-chain?${params.toString()}`)
  },

  verifyAuditChain(): Promise<AuditChainVerifyResponse> {
    return requestJson<AuditChainVerifyResponse>(
      '/api/v1/community/audit-chain/verify',
    )
  },

  listStewards(includeRevoked = false): Promise<{
    count: number
    items: StewardIdentityItem[]
  }> {
    const params = new URLSearchParams({
      include_revoked: includeRevoked ? 'true' : 'false',
    })
    return requestJson(`/api/v1/community/stewards?${params.toString()}`)
  },

  listIngestionManifests(): Promise<{
    count: number
    items: BundledManifestItem[]
  }> {
    return requestJson('/api/v1/ingestion/manifests')
  },

  listJobs(status?: string, limit = 25): Promise<{
    count: number
    items: DurableJobItem[]
  }> {
    const params = new URLSearchParams({ limit: String(limit) })
    if (status) params.set('status', status)
    return requestJson(`/api/v1/jobs?${params.toString()}`)
  },

  getJob(jobId: string): Promise<DurableJobItem> {
    return requestJson<DurableJobItem>(
      `/api/v1/jobs/${encodeURIComponent(jobId)}`,
    )
  },

  enqueueJob(req: {
    job_type: string
    payload?: Record<string, unknown>
    dedup_key?: string | null
  }): Promise<{
    id: string
    job_type: string
    status: string
    progress_pct: number
  }> {
    return requestJson('/api/v1/jobs', {
      method: 'POST',
      body: req,
    })
  },

  cancelJob(jobId: string): Promise<{
    id: string
    status: string
    cancel_requested: boolean
  }> {
    return requestJson(`/api/v1/jobs/${encodeURIComponent(jobId)}/cancel`, {
      method: 'POST',
    })
  },

  listResearchTasks(
    status?: string,
  ): Promise<{ tasks: ResearchTaskItem[]; count: number }> {
    const qs = status ? `?status=${encodeURIComponent(status)}` : ''
    return requestJson(`/api/v1/research-tasks${qs}`)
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

  listCaseProfiles(
    filters: CaseProfilesFilterParams = {},
  ): Promise<CaseProfilesResponse> {
    const params = new URLSearchParams()
    if (filters.scale_stratum) params.set('scale_stratum', filters.scale_stratum)
    if (filters.harm_mechanism) params.set('harm_mechanism', filters.harm_mechanism)
    if (filters.setting_domain) params.set('setting_domain', filters.setting_domain)
    if (filters.actor_category) params.set('actor_category', filters.actor_category)
    if (filters.legal_track_posture) {
      params.set('legal_track_posture', filters.legal_track_posture)
    }
    if (filters.media_salience_tier) {
      params.set('media_salience_tier', filters.media_salience_tier)
    }
    if (filters.missingness_regime) {
      params.set('missingness_regime', filters.missingness_regime)
    }
    if (filters.capture_channel) {
      params.set('capture_channel', filters.capture_channel)
    }
    if (typeof filters.min_observed_ratio === 'number') {
      params.set('min_observed_ratio', String(filters.min_observed_ratio))
    }
    if (typeof filters.max_observed_ratio === 'number') {
      params.set('max_observed_ratio', String(filters.max_observed_ratio))
    }
    if (typeof filters.has_r3_envelope === 'boolean') {
      params.set('has_r3_envelope', filters.has_r3_envelope ? 'true' : 'false')
    }
    if (typeof filters.limit === 'number') params.set('limit', String(filters.limit))
    if (typeof filters.offset === 'number') params.set('offset', String(filters.offset))
    const qs = params.toString()
    return requestJson<CaseProfilesResponse>(
      `/api/v1/cases/profiles${qs ? `?${qs}` : ''}`,
    )
  },

  getCaseProfile(entityId: string): Promise<CaseProfileDetail> {
    return requestJson<CaseProfileDetail>(
      `/api/v1/cases/profiles/${encodeURIComponent(entityId)}`,
    )
  },

  getCaseStratification(
    mseChannels?: CaptureChannel[],
  ): Promise<CorpusStratificationResponse> {
    const qs =
      mseChannels && mseChannels.length >= 2
        ? `?mse_channels=${encodeURIComponent(mseChannels.join(','))}`
        : ''
    return requestJson<CorpusStratificationResponse>(
      `/api/v1/cases/stratification${qs}`,
    )
  },

  executeBatchManifest(
    req: ExecuteManifestPayload,
  ): Promise<ExecuteManifestResponse> {
    return requestJson<ExecuteManifestResponse>(
      '/api/v1/ingestion/manifests/execute',
      {
        method: 'POST',
        body: req,
      },
    )
  },

  seedFullCatalog(
    opts: { include_curated?: boolean; mint_snapshot?: boolean } = {},
  ): Promise<SeedFullCatalogResponse> {
    const params = new URLSearchParams()
    if (typeof opts.include_curated === 'boolean') {
      params.set('include_curated', opts.include_curated ? 'true' : 'false')
    }
    if (typeof opts.mint_snapshot === 'boolean') {
      params.set('mint_snapshot', opts.mint_snapshot ? 'true' : 'false')
    }
    const qs = params.toString()
    return requestJson<SeedFullCatalogResponse>(
      `/api/v1/ingestion/seed-full-catalog${qs ? `?${qs}` : ''}`,
      { method: 'POST' },
    )
  },

  registerStewardIdentity(
    req: RegisterStewardPayload,
  ): Promise<RegisterStewardResponse> {
    return requestJson<RegisterStewardResponse>('/api/v1/community/stewards', {
      method: 'POST',
      body: req,
    })
  },

  revokeStewardIdentity(
    actorId: string,
    req: RevokeStewardPayload,
  ): Promise<RevokeStewardResponse> {
    return requestJson<RevokeStewardResponse>(
      `/api/v1/community/stewards/${encodeURIComponent(actorId)}/revoke`,
      {
        method: 'POST',
        body: req,
      },
    )
  },

  listStewardshipPolicies(): Promise<{
    count: number
    items: StewardshipPolicyItem[]
  }> {
    return requestJson('/api/v1/community/stewardship-policies')
  },

  createStewardshipPolicy(
    req: CreateStewardshipPolicyPayload,
  ): Promise<{ id: string; community_slug: string; access_level: string }> {
    return requestJson('/api/v1/community/stewardship-policies', {
      method: 'POST',
      body: req,
    })
  },

  listSources(
    limit = 50,
    offset = 0,
    stewardship?: StewardshipHeaders,
  ): Promise<{
    items: SourceSummaryItem[]
    count: number
    offset: number
    limit: number
  }> {
    const params = new URLSearchParams({
      limit: String(limit),
      offset: String(offset),
    })
    return requestJson(`/api/v1/sources?${params.toString()}`, { stewardship })
  },

  createSource(req: CreateSourcePayload): Promise<CreateSourceResponse> {
    return requestJson<CreateSourceResponse>('/api/v1/sources', {
      method: 'POST',
      body: req,
    })
  },

  extractSourceMultimodal(
    sourceId: string,
    req: ExtractCandidatesPayload = {},
  ): Promise<MultimodalExtractionResponse> {
    return requestJson<MultimodalExtractionResponse>(
      `/api/v1/sources/${encodeURIComponent(sourceId)}/extract-multimodal`,
      {
        method: 'POST',
        body: req,
      },
    )
  },
}

/**
 * Deterministically initializes the curated Public Domain archival corpus,
 * contemporary R3 cases (including the 2026 Killing of Jie Cai "Jacky" Liang
 * and 2023 Shepard-Byrd Act exemplar), and all 5 CAS Parquet empirical panels
 * with 6 live analytical runs via `/api/v1/sources/seed-curated`.
 */
export async function ensureFoundationalEditionSeeded(): Promise<EditionSummaryResponse> {
  let summary = await sonderanceApi.getEditionSummary()

  if (
    summary.counts.sources === 0 ||
    summary.counts.statistical_datasets < 5 ||
    summary.counts.analytical_runs < 6
  ) {
    await sonderanceApi.seedCuratedCorpus()
    summary = await sonderanceApi.getEditionSummary()
  }

  if (summary.counts.connection_hypotheses === 0) {
    await sonderanceApi.discoverConnections()
  }

  if (summary.counts.open_research_tasks === 0) {
    await sonderanceApi.prioritizeResearchTasks()
  }

  const [snapshots, assertions] = await Promise.all([
    sonderanceApi.listSnapshots(),
    sonderanceApi.listAssertions({
      acknowledgeTraumaGate: true,
      communities: [],
      roles: [],
    }),
  ])

  if (snapshots.count === 0 && assertions.items.length > 0) {
    await sonderanceApi.createSnapshot({
      edition_tag: summary.edition_tag || '2026.12',
      title: 'Foundational Public-Domain Historical & Econometric Edition Snapshot',
      assertion_ids: assertions.items.slice(0, 8).map((a) => a.id),
      responsible_contributors: [
        'sonderance_editorial_board',
        'foundational_public_domain_curator',
      ],
    })
  }

  summary = await sonderanceApi.getEditionSummary()
  return summary
}
