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

export type CaptureChannel =
  | 'JUDICIAL_OR_COURT_RECORD'
  | 'POLICE_OR_ADMINISTRATIVE_LEDGER'
  | 'CONTEMPORANEOUS_PERIODICAL_PRESS'
  | 'GOVERNMENT_COMMISSION_OR_STATUTE'
  | 'CIVIL_RIGHTS_ORG_OR_COMMUNITY_INTAKE'
  | 'RETROSPECTIVE_ORAL_HISTORY_OR_MONOGRAPH'

export interface CaseProfileItem {
  id: string
  ark_id: string
  event_entity_id: string
  event_ark_id: string
  event_label: string
  entity_type: string
  risk_tier: RiskTier | string
  scale_stratum: string
  harm_mechanisms: string[]
  primary_setting_domain: string
  actor_categories: string[]
  legal_track_posture: string
  media_salience_tier: string
  missingness_regime: string
  capture_channels: CaptureChannel[]
  capture_signature: string
  field_observability: Record<string, string>
  observed_dimension_ratio: number
  record_uncertainty_entropy_bits: number
  unobserved_dimension_count: number
  redacted_dimension_count: number
  affected_persons_lower: number | null
  affected_persons_upper: number | null
  scope_and_completeness_note: string
  canonical_sha256: string
  is_synthetic: boolean
  has_r3_envelope: boolean
  bias_motive_established_in_law: boolean | null
  created_at: string
  updated_at: string
}

export interface CaseProfileDetail extends CaseProfileItem {
  r3_case_envelope: R3CaseItem | null
}

export interface CaseProfilesFilterParams {
  scale_stratum?: string
  harm_mechanism?: string
  setting_domain?: string
  actor_category?: string
  legal_track_posture?: string
  media_salience_tier?: string
  missingness_regime?: string
  capture_channel?: string
  min_observed_ratio?: number
  max_observed_ratio?: number
  has_r3_envelope?: boolean
  limit?: number
  offset?: number
}

export interface CaseProfilesResponse {
  total_matching: number
  count: number
  offset: number
  limit: number
  items: CaseProfileItem[]
}

export interface MseDarkFigureResult {
  n_observed: number
  dark_figure_estimate: number
  total_prevalence_estimate: number
  completeness_estimate: number
  ci_lower: number
  ci_upper: number
  std_error: number
  confidence_level: number
  selected_model: string
  selection_criterion: string
  interaction_terms?: Record<string, number>
  warnings?: string[]
}

export interface MseDarkFigureProjection {
  identifiable: boolean
  channels: CaptureChannel[]
  result?: MseDarkFigureResult
  reason?: string
}

export interface CorpusStratificationResponse {
  total_cases: number
  scale_stratum_counts: Record<string, number>
  harm_mechanism_counts: Record<string, number>
  primary_setting_domain_counts: Record<string, number>
  actor_category_counts: Record<string, number>
  legal_track_posture_counts: Record<string, number>
  media_salience_tier_counts: Record<string, number>
  missingness_regime_counts: Record<string, number>
  capture_channel_counts: Record<string, number>
  scale_by_salience_contingency: Record<string, Record<string, number>>
  legal_posture_by_harm_contingency: Record<string, Record<string, number>>
  scale_stratum_shannon_evenness: number
  scale_stratum_hhi: number
  media_salience_shannon_evenness: number
  media_salience_hhi: number
  s3_landmark_share: number
  non_lethal_case_share: number
  mean_observed_dimension_ratio: number
  min_observed_dimension_ratio: number
  max_observed_dimension_ratio: number
  mean_uncertainty_entropy_bits: number
  headline_bias_warning: boolean
  mse_dark_figure_projection: MseDarkFigureProjection | null
}

export interface ExecuteManifestPayload {
  bundled_manifest?: string
  manifest?: Record<string, unknown>
  resume?: boolean
  dry_run?: boolean
}

export interface ExecuteManifestResponse {
  mode?: string
  manifest_slug?: string
  manifest_version?: string
  manifest_sha256?: string
  dry_run: boolean
  executed_count?: number
  total_items: number
  ingested_count: number
  skipped_idempotent_count: number
  quarantined_count: number
  quarantined_items?: Array<{
    item_key: string
    reason: string
    matched_patterns: string[]
  }>
  counts_by_kind?: Record<string, number>
  fts_indexed_count?: number
}

export interface SeedFullCatalogResponse {
  manifests_executed_count: number
  manifest_items_ingested: number
  manifest_items_skipped: number
  analytical_runs_created: number
  forecasts_created: number
  hypotheses_created: number
  fts_indexed_count: number
  snapshot_ark_id?: string | null
  table_counts?: Record<string, number>
}

export interface RegisterStewardPayload {
  actor_id: string
  display_label: string
  ed25519_public_key_hex: string
  attestation_mode?:
    | 'ORCID_VERIFIED'
    | 'PSEUDONYMOUS_STEWARD_KEY'
    | 'INSTITUTIONAL_ROLE'
  orcid_id?: string | null
  orcid_verified?: boolean
  communities?: string[]
  roles?: string[]
  affiliation_institution?: string | null
}

export interface RegisterStewardResponse {
  id: string
  actor_id: string
  display_label: string
  attestation_mode: string
  orcid_id: string | null
  orcid_verified: boolean
  key_fingerprint_sha256: string | null
  registered_at: string
}

export interface RevokeStewardPayload {
  reason: string
  revoked_by: string
}

export interface RevokeStewardResponse {
  actor_id: string
  revoked: boolean
  revoked_at: string | null
  revocation_reason: string | null
}

export interface StewardshipPolicyItem {
  id: string
  community_slug: string
  community_name: string
  access_level:
    | 'PUBLIC_OPEN'
    | 'ATTRIBUTION_AND_WARNING_REQUIRED'
    | 'COMMUNITY_STEWARD_GATED'
    | 'EMBARGOED_OR_SACRED'
  require_trauma_content_gate: boolean
  forbid_generative_training: boolean
  required_attribution_notice: string | null
  preferred_terminology_scheme: string | null
}

export interface CreateStewardshipPolicyPayload {
  community_slug: string
  community_name: string
  access_level:
    | 'PUBLIC_OPEN'
    | 'ATTRIBUTION_AND_WARNING_REQUIRED'
    | 'COMMUNITY_STEWARD_GATED'
    | 'EMBARGOED_OR_SACRED'
  require_trauma_content_gate?: boolean
  forbid_generative_training?: boolean
  required_attribution_notice?: string | null
  preferred_terminology_scheme?: string | null
}

export interface SourceSummaryItem {
  id: string
  ark_id: string
  uri: string
  title: string
  source_type: string
  reported_edtf: string | null
  content_sha256: string
  effective_access_level: string
  attribution_notices: string[]
}

export interface CreateSourcePayload {
  uri: string
  title: string
  source_type?: string
  raw_text?: string | null
  holding_institution?: string | null
  reported_edtf?: string | null
  copyright_status_uri?: string
  tk_bc_labels?: string[]
  stewardship_communities?: string[]
  risk_tier?: RiskTier
  language_code?: string
  ocr_legibility_score?: number | null
  metadata?: Record<string, unknown>
  is_synthetic?: boolean
}

export interface CreateSourceResponse {
  id: string
  ark_id: string
  uri: string
  title: string
  source_type: string
  content_sha256: string
  reported_edtf: string | null
  risk_tier: string
  is_synthetic: boolean
}

export interface ExtractCandidatesPayload {
  subject_entity_id?: string | null
  default_subject_label?: string | null
  default_valid_edtf?: string | null
  detect_relations?: boolean
}

export interface MultimodalSpanAlignmentItem {
  iiif_xywh: string | null
  iiif_region_crop_uri: string | null
  line_iiif_xywhs: string[]
  char_start: number | null
  char_end: number | null
  mean_word_confidence: number | null
  matched_word_count: number
}

export interface MultimodalExtractionResponse {
  source_id: string
  extracted_span_count: number
  rejected_ungrounded_count: number
  ocr_degradation: {
    ocr_legibility_score: number
    glyph_confusion_anomaly_rate: number
    broken_token_ratio: number
    requires_diplomatic_human_transcription: boolean
  }
  span_alignments: MultimodalSpanAlignmentItem[]
  candidate_assertions: Array<{
    assertion_id: string
    ark_id: string
    publication_state: string
    predicate: string
    object_value: Record<string, unknown> | null
  }>
  security_scan: {
    ocr_injection_detected: boolean
    vlm_quarantined_events: Array<{
      channel: string
      matched_patterns: string[]
      detail: string
    }>
  }
}

export type {
  CitationBundle,
  EvidenceDossierResponse,
  ResolvedUnderstandingResponse,
}
