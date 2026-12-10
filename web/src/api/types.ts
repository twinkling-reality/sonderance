import type {
  AnalyticalEpistemicRung,
  CitationBundle,
  ConnectionClass,
  ContributionType,
  EpistemicStateVector,
  EvidenceDossierResponse,
  FreshnessStatus,
  ResolvedUnderstandingResponse,
  ReviewDecision,
  RiskTier,
  SpatialPrecision,
} from '../generated/contracts'

export interface StewardshipHeaders {
  acknowledgeTraumaGate: boolean
  communities: string[]
  roles: string[]
}

export interface StructuredErrorDetail {
  code: string
  message: string
  ark_id?: string
  risk_tier?: RiskTier | string
  requires_trauma_content_gate?: boolean
  attribution_notices?: string[]
  active_tk_bc_labels?: string[]
}

export interface HealthResponse {
  status: string
  version: string
  env: string
  auth_mode?: string
  edition_tag: string
  database_dialect: string
  llm_provider: string
  zero_llm_read_path: boolean
  allow_synthetic_records: boolean
}

export interface EditionSummaryResponse {
  edition_tag: string
  llm_provider: string
  database_dialect: string
  counts: {
    sources: number
    evidence_spans: number
    entities: number
    places: number
    published_assertions: number
    statistical_datasets: number
    analytical_runs: number
    forecast_registrations: number
    connection_hypotheses: number
    open_research_tasks: number
  }
}

export interface EntitySummary {
  id: string
  ark_id: string
  entity_type: string
  canonical_label: string
  persona_cluster_id: string | null
}

export interface CommunityNarrativeItem {
  id: string
  community_slug: string
  perspective_title: string
  contextual_narrative: string
  citing_assertion_ids: string[]
  steward_contributor_id: string
  created_at: string
}

export interface EntityDetail extends EntitySummary {
  description: string | null
  wikidata_qid: string | null
  aliases: Array<{
    name_variant: string
    language_code: string
    alias_kind: string
  }>
  community_narratives: CommunityNarrativeItem[]
  attribution_notices: string[]
}

export interface AssertionEvidenceItem {
  span_id: string
  span_ark: string
  source_id: string
  stance: string
  exact_quote: string
  char_start: number | null
  char_end: number | null
  iiif_canvas_uri: string | null
  iiif_xywh: string | null
}

export interface AssertionDetailResponse {
  id: string
  ark_id: string
  revision_ark_id: string
  version_number: number
  latest_version_number: number
  publication_state: string
  risk_tier: RiskTier
  subject_entity_id: string
  predicate: string
  object_entity_id: string | null
  object_value: Record<string, unknown> | null
  summary_statement: string
  valid_edtf: string
  valid_bounds: {
    min_start: number
    max_start: number
    min_end: number
    max_end: number
    precision: string
    set_semantics: string
  }
  epistemic_state: EpistemicStateVector
  evidence_links: AssertionEvidenceItem[]
  created_by: string
  reviewed_by: string | null
  change_rationale: string | null
  canonical_sha256: string
  stewardship_attribution_notices: string[]
  is_synthetic: boolean
}

export interface PlaceLocationItem {
  id: string
  spatial_precision: SpatialPrecision
  uncertainty_radius_meters: number | null
  latitude: number | null
  longitude: number | null
  geojson_geometry: Record<string, unknown> | null
  valid_edtf: string | null
}

export interface PlaceRelationItem {
  id: string
  child_place_id: string
  child_name: string | null
  parent_place_id: string
  parent_name: string | null
  relation_type: string
  valid_edtf: string | null
}

export interface PlaceRecord {
  id: string
  ark_id: string
  canonical_name: string
  feature_class: string
  attested_names: Array<Record<string, string>>
  locations: PlaceLocationItem[]
  relations: PlaceRelationItem[]
}

export interface SubgraphNode {
  entity_id: string
  ark_id: string
  canonical_label: string
  entity_type: string
  hop_distance: number
  community_narratives: CommunityNarrativeItem[]
}

export interface SubgraphEdge {
  edge_id: string
  ark_id: string
  from_entity_id: string
  to_entity_id: string
  relation_type: string
  relationship_semantics: string
  supporting_span_count: number
  contradicting_span_count: number
}

export interface SubgraphResponse {
  seed_entity_id: string
  max_hops: number
  cycles_prevented_count: number
  nodes: SubgraphNode[]
  edges: SubgraphEdge[]
  competing_assertions: Array<{
    assertion_id: string
    paired_assertion_id: string | null
    epistemic_relation_type: string
    summary_statement: string
  }>
}

export interface ConnectionDossier {
  id: string
  ark_id: string
  connection_class: ConnectionClass
  from_entity_id?: string
  from_entity_label?: string
  to_entity_id?: string
  to_entity_label?: string
  title: string
  proposed_mechanism?: string
  supporting_assertion_ids?: string[]
  supporting_assertion_arks?: string[]
  contradicting_assertion_ids?: string[]
  contradicting_assertion_arks?: string[]
  structural_divergences: string[]
  negative_control_summary: Record<string, unknown>
  falsification_criteria: string
  required_assumptions?: string[]
  status: string
  created_at?: string
}

export interface DatasetSummary {
  id: string
  ark_id: string
  slug: string
  version: string
  title: string
  unit_of_analysis: string
  row_count: number
  parquet_sha256: string
  is_synthetic: boolean
}

export interface CensusTaxonomyBreakRecord {
  year: number
  edtf?: string
  code: string
  description: string
  comparability_impact?: string
}

export interface DatasetDetail extends DatasetSummary {
  universe_definition: string
  denominator_methodology: string
  temporal_coverage_edtf: string
  geographic_scope: string
  source_modality: string
  missingness_regime: string
  known_measurement_breaks?: Array<Record<string, unknown>>
  schema: Record<string, string>
}

export interface DatasetRowsResponse {
  dataset_id: string
  ark_id: string
  slug: string
  title: string
  unit_of_analysis: string
  row_count: number
  returned_rows: number
  columns: string[]
  rows: Array<Record<string, unknown>>
  known_measurement_breaks: Array<Record<string, unknown>>
  census_taxonomy_breaks: CensusTaxonomyBreakRecord[]
}

export interface EBUnitEstimate {
  unit_id: string
  count: number
  population: number
  crude_rate: number
  shrunk_rate: number
  shrinkage_weight: number
  credible_lower?: number
  credible_upper?: number
  ci_lower?: number
  ci_upper?: number
}

export interface AttributedBreakItem {
  break_index: number
  break_period: string | number
  pre_mean: number
  post_mean: number
  relative_change: number
  classification: string
  matched_known_break_label?: string | null
  coverage_drop_detected?: boolean
  rationale?: string
}

export interface DynamicEventStudyPoint {
  relative_time: number
  att: number
  bootstrap_se: number
  pointwise_ci_lower: number
  pointwise_ci_upper: number
  simultaneous_ci_lower: number
  simultaneous_ci_upper: number
}

export interface AnalyticalRunResponse {
  id: string
  ark_id: string
  dataset_id: string
  research_question?: string
  method_family: string
  epistemic_rung: AnalyticalEpistemicRung | string
  spec_sha256: string
  canonical_sha256: string
  freshness_status: FreshnessStatus | string
  stale_reason?: Record<string, unknown> | null
  estimates: Record<string, unknown>
  uncertainty: Record<string, unknown>
  sensitivity: Record<string, unknown>
  diagnostics: Record<string, unknown>
  limitations: string[]
  created_at?: string
}

export interface ForecastQuantileIntervalItem {
  horizon_step: number
  q025: number
  q10: number
  q25: number
  q50: number
  q75: number
  q90: number
  q975: number
}

export interface ManskiFallbackBoundItem {
  horizon_or_period: string
  gamma_lower: number
  gamma_upper: number
  bound_lower: number
  bound_upper: number
  forbid_central_point_line?: boolean
}

export interface RollingOriginScorecardItem {
  n_origins: number
  n_evaluations: number
  candidate_crps: number
  seasonal_naive_crps: number
  drift_crps: number
  winkler_80: number
  winkler_95: number
  empirical_coverage_80: number
  empirical_coverage_95: number
}

export interface ForecastRegistrationResponse {
  id: string
  ark_id: string
  dataset_id?: string
  target_quantity?: string
  geographic_scope?: string
  training_period?: string
  horizon_periods?: number
  eligibility_gate_passed: boolean
  failed_gate_code: string | null
  abstention_rationale: string | null
  preregistration_sha256: string
  backtest_metrics: RollingOriginScorecardItem | null
  forecast_intervals: ForecastQuantileIntervalItem[]
  manski_bounds_fallback: ManskiFallbackBoundItem[]
  realized_evaluation?: Record<string, unknown> | null
  invalidation_conditions?: string[]
  limitations?: string[]
  freshness_status: FreshnessStatus | string
}

export interface AuthMeResponse {
  actor_id: string
  role: string
  auth_method: string
  orcid_id: string | null
  effective_auth_mode: string
  orcid_oauth_configured: boolean
  dev_steward_session_available: boolean
}

export interface DevSessionResponse {
  authenticated: boolean
  principal: {
    actor_id: string
    role: string
    auth_method: string
    orcid_id: string | null
  }
}

export interface OrcidLoginResponse {
  authorize_url: string
  state: string
  pkce_method: string
}

export interface GovernanceAuditEventItem {
  id: string
  sequence_number: number
  event_type: string
  actor_id: string
  target_ark_id: string | null
  attestation_mode: string
  ed25519_signature_hex: string | null
  signed_nonce: string | null
  payload_sha256: string
  event_metadata: Record<string, unknown>
  prev_event_sha256: string
  event_sha256: string
  occurred_at: string
}

export interface AuditChainVerifyResponse {
  is_valid: boolean
  checked_event_count: number
  head_event_sha256: string | null
  first_broken_sequence: number | null
  violation_detail: string | null
}

export interface StewardIdentityItem {
  id: string
  actor_id: string
  display_label: string
  attestation_mode: string
  orcid_id: string | null
  orcid_verified_at: string | null
  key_fingerprint_sha256: string | null
  communities: string[]
  roles: string[]
  affiliation_institution: string | null
  registered_at: string
  revoked_at: string | null
  revocation_reason: string | null
}

export interface BundledManifestItem {
  filename: string
  manifest_slug: string
  manifest_version: string
  title: string
  description: string
  counts: Record<string, number>
}

export interface DurableJobItem {
  id: string
  job_type: string
  status: string
  progress_pct: number
  progress_message?: string | null
  cancel_requested?: boolean
  attempts?: number
  error_message?: string | null
  result?: Record<string, unknown> | null
  created_at?: string
  updated_at?: string
}

export interface SpatialCrosswalkWeightItem {
  source_unit_code: string
  source_unit_label: string | null
  target_unit_code: string
  target_unit_label: string | null
  allocation_weight: number
  overlap_area_sq_km: number | null
}

export interface SpatialCrosswalkItem {
  id: string
  ark_id: string
  slug: string
  version: string
  title: string
  source_geography_regime: string
  target_geography_regime: string
  valid_edtf: string
  weighting_method: string
  methodology_note: string
  source_uri: string | null
  license_uri: string | null
  canonical_sha256: string
  is_synthetic: boolean
  weight_count: number
  weights: SpatialCrosswalkWeightItem[]
}

export interface HarmonizeCrosswalkRequestPayload {
  dataset_id: string
  unit_col: string
  time_col: string
  extensive_count_cols: string[]
  intensive_rate_cols?: string[]
  population_col?: string | null
  output_slug?: string | null
  output_version?: string
}

export interface HarmonizeCrosswalkResponse {
  dataset_id: string
  ark_id: string
  slug: string
  version: string
  parquet_sha256: string
  upstream_dataset_id: string
  crosswalk_id: string
  crosswalk_ark_id: string
  source_units_matched: number
  target_row_count: number
  upstream_extensive_totals: Record<string, number>
  harmonized_extensive_totals: Record<string, number>
  mass_conservation_deltas: Record<string, number>
}

export interface ScoreForecastResponse {
  id: string
  ark_id: string
  realized_evaluation: Record<string, unknown> | null
}

export interface CorpusSearchHit {
  doc_kind: string
  object_id: string
  ark_id: string
  title_or_predicate: string
  snippet: string
  combined_score: number
  valid_edtf: string | null
  evidentiary_status: string | null
}

export interface CorpusSearchResponse {
  total_hits: number
  filtered_by_stewardship_count: number
  hits: CorpusSearchHit[]
}

export interface ResearchTaskItem {
  id: string
  ark_id: string
  gap_category: string
  title: string
  description?: string
  priority_score: number
  priority_breakdown: Record<string, number>
  required_expertise_tags?: string[]
  status: string
}

export interface SkosConceptItem {
  id: string
  ark_id: string
  scheme_code: string
  concept_slug: string
  pref_label_en: string
  scope_note: string
  labels_xl: Array<{
    literal: string
    role?: string
    lexical_role?: string
    edtf?: string
  }>
  indexes_hidden_archival_exonyms: boolean
}

export interface ContributionReviewItem {
  id: string
  reviewer_id: string
  decision: ReviewDecision
  evidentiary_rationale: string
  reviewer_expertise_tags: string[]
  preserve_as_plural_disagreement: boolean
  reviewed_at: string
}

export interface ContributionItem {
  id: string
  ark_id: string
  contribution_type: ContributionType
  research_task_id: string | null
  contributor_id: string
  contributor_affiliation: string | null
  risk_tier: RiskTier
  status: string
  incorporated_object_ark: string | null
  submitted_at: string
  reviews: ContributionReviewItem[]
}

export interface AdjudicationResponse {
  contribution_id: string
  contribution_ark: string
  status: string
  effective_risk_tier: RiskTier
  required_approvals: number
  qualified_approval_count: number
  incorporated_object_ark: string | null
  plural_disagreement_preserved: boolean
  dispute_relationship_ark: string | null
  stale_downstream_ids: string[]
}

export interface R3CaseItem {
  id: string
  event_entity_id: string
  event_ark_id: string | null
  event_label: string
  documented_event_summary: string
  official_charges: Array<Record<string, unknown>>
  alleged_motives: Array<Record<string, unknown>>
  adjudicated_findings: Array<Record<string, unknown>>
  bias_motive_established_in_law: boolean
  private_living_persons_redacted: boolean
  disposition_last_verified_at: string
}

export interface PublicationSnapshotItem {
  id: string
  ark_id: string
  edition_tag: string
  title: string
  merkle_root_sha256: string
  leaf_count: number
  responsible_contributors: string[]
  license_uri: string
  published_at: string
}

export interface SnapshotVerificationResponse {
  id: string
  ark_id: string
  edition_tag: string
  stored_merkle_root_sha256: string
  recomputed_merkle_root_sha256: string
  verified: boolean
  leaf_count: number
}

export interface AnalyticalSpecRequest {
  dataset_id: string
  research_question: string
  epistemic_rung?: AnalyticalEpistemicRung
  unit_of_analysis?: string
  target_inferential_level?:
    | 'AGGREGATE_ECOLOGICAL'
    | 'INSTITUTIONAL_POLICY'
    | 'INDIVIDUAL_BEHAVIOR_OR_MOTIVE'
    | 'INDIVIDUAL_RISK_SCORE'
    | 'PATROL_OR_ENFORCEMENT_ALLOCATION'
  estimand_label: string
  treatment_variable?: string | null
  institutional_mechanism?: string | null
  identification_assumptions?: string[]
  method_config: Record<string, unknown>
  random_seed?: number
}

export type {
  CitationBundle,
  EvidenceDossierResponse,
  ResolvedUnderstandingResponse,
}
