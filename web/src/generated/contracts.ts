/* AUTO-GENERATED FROM sonderance.api.contract_export — DO NOT EDIT BY HAND. */
/* Source of truth: sonderance.understanding.contracts & sonderance.api.schemas */


export type QueryModality = "chronological" | "spatial" | "relational" | "evidentiary_dispute" | "statistical_causal" | "forecast_or_abstention";
export const QueryModality_VALUES: readonly QueryModality[] = ["chronological", "spatial", "relational", "evidentiary_dispute", "statistical_causal", "forecast_or_abstention"] as const;

export type DisclosureDepth = "summary" | "contextual" | "scholarly" | "raw_evidence";
export const DisclosureDepth_VALUES: readonly DisclosureDepth[] = ["summary", "contextual", "scholarly", "raw_evidence"] as const;

export type EpistemicBadge = "corroborated" | "contested" | "single_source_provisional" | "partially_identified_bounds" | "hypothesis_under_test" | "methodological_abstention";
export const EpistemicBadge_VALUES: readonly EpistemicBadge[] = ["corroborated", "contested", "single_source_provisional", "partially_identified_bounds", "hypothesis_under_test", "methodological_abstention"] as const;

export type FreshnessStatus = "FRESH" | "STALE_DEPENDENCY" | "INVALIDATED_RETRACTED";
export const FreshnessStatus_VALUES: readonly FreshnessStatus[] = ["FRESH", "STALE_DEPENDENCY", "INVALIDATED_RETRACTED"] as const;

export type UncertaintySemantics = "none" | "sampling_confidence_interval" | "bayesian_credible_distribution" | "partial_identification_manski_bounds" | "historical_temporal_imprecision";
export const UncertaintySemantics_VALUES: readonly UncertaintySemantics[] = ["none", "sampling_confidence_interval", "bayesian_credible_distribution", "partial_identification_manski_bounds", "historical_temporal_imprecision"] as const;

export type ComprehensionMode = "SOURCE_INTENDED_MEANING" | "EVALUATED_HISTORICAL_ASSERTION" | "CANDIDATE_HYPOTHESIS";
export const ComprehensionMode_VALUES: readonly ComprehensionMode[] = ["SOURCE_INTENDED_MEANING", "EVALUATED_HISTORICAL_ASSERTION", "CANDIDATE_HYPOTHESIS"] as const;

export type Polarity = "AFFIRMED" | "EXPLICITLY_NEGATED" | "DOCUMENTED_ABSENCE_OF_EVIDENCE" | "OPEN_OR_UNDETERMINED";
export const Polarity_VALUES: readonly Polarity[] = ["AFFIRMED", "EXPLICITLY_NEGATED", "DOCUMENTED_ABSENCE_OF_EVIDENCE", "OPEN_OR_UNDETERMINED"] as const;

export type EvidentiaryStatus = "PRIMARY_CONTEMPORANEOUS" | "CORROBORATED_MULTI_SOURCE" | "SINGLE_SOURCE_UNCORROBORATED" | "RETROSPECTIVE_TESTIMONY_OR_MEMOIR" | "ALLEGED_UNVERIFIED" | "UNDER_ACTIVE_INVESTIGATION" | "CONTESTED_MULTI_PERSPECTIVE" | "HISTORICAL_CONSENSUS" | "REFUTED_BY_EVIDENCE" | "RETRACTED_BY_AUTHOR_OR_OUTLET" | "KNOWN_DISINFORMATION_OR_FABRICATION";
export const EvidentiaryStatus_VALUES: readonly EvidentiaryStatus[] = ["PRIMARY_CONTEMPORANEOUS", "CORROBORATED_MULTI_SOURCE", "SINGLE_SOURCE_UNCORROBORATED", "RETROSPECTIVE_TESTIMONY_OR_MEMOIR", "ALLEGED_UNVERIFIED", "UNDER_ACTIVE_INVESTIGATION", "CONTESTED_MULTI_PERSPECTIVE", "HISTORICAL_CONSENSUS", "REFUTED_BY_EVIDENCE", "RETRACTED_BY_AUTHOR_OR_OUTLET", "KNOWN_DISINFORMATION_OR_FABRICATION"] as const;

export type EvidenceStance = "SUPPORTS" | "CONTRADICTS" | "QUALIFIES_SCOPE" | "REPORTS_ALLEGATION_ONLY" | "DISPUTES_AUTHENTICITY";
export const EvidenceStance_VALUES: readonly EvidenceStance[] = ["SUPPORTS", "CONTRADICTS", "QUALIFIES_SCOPE", "REPORTS_ALLEGATION_ONLY", "DISPUTES_AUTHENTICITY"] as const;

export type LegalProceedingType = "NONE" | "POLICE_CLASSIFICATION" | "CORONER_INQUEST" | "GRAND_JURY" | "CRIMINAL_PROSECUTION" | "HATE_CRIME_STATUTORY_ENHANCEMENT" | "CIVIL_RIGHTS_FEDERAL_PROSECUTION" | "CIVIL_TORT_OR_WRONGFUL_DEATH" | "ADMINISTRATIVE_OR_TRUTH_COMMISSION" | "LEGISLATIVE_OR_DIPLOMATIC_REPARATION" | "APPELLATE_OR_CORAM_NOBIS_REVIEW";
export const LegalProceedingType_VALUES: readonly LegalProceedingType[] = ["NONE", "POLICE_CLASSIFICATION", "CORONER_INQUEST", "GRAND_JURY", "CRIMINAL_PROSECUTION", "HATE_CRIME_STATUTORY_ENHANCEMENT", "CIVIL_RIGHTS_FEDERAL_PROSECUTION", "CIVIL_TORT_OR_WRONGFUL_DEATH", "ADMINISTRATIVE_OR_TRUTH_COMMISSION", "LEGISLATIVE_OR_DIPLOMATIC_REPARATION", "APPELLATE_OR_CORAM_NOBIS_REVIEW"] as const;

export type LegalOutcome = "NOT_APPLICABLE" | "NOT_STATUTORILY_AVAILABLE" | "NOT_INVESTIGATED" | "ACTIVE_INVESTIGATION_OR_PENDING" | "ENHANCEMENT_NOT_CHARGED_DISCRETION" | "ENHANCEMENT_DROPPED_IN_PLEA" | "NO_BILL_RETURNED" | "DISMISSED_PROCEDURAL" | "MISTRIAL_HUNG_JURY" | "ACQUITTED" | "CONVICTED" | "CIVIL_LIABLE" | "CIVIL_NOT_LIABLE" | "SETTLED_WITHOUT_ADMISSION" | "COMMISSION_FINDING_CONFIRMED" | "REPARATION_OR_INDEMNITY_ENACTED" | "CONVICTION_VACATED_OR_PARDONED";
export const LegalOutcome_VALUES: readonly LegalOutcome[] = ["NOT_APPLICABLE", "NOT_STATUTORILY_AVAILABLE", "NOT_INVESTIGATED", "ACTIVE_INVESTIGATION_OR_PENDING", "ENHANCEMENT_NOT_CHARGED_DISCRETION", "ENHANCEMENT_DROPPED_IN_PLEA", "NO_BILL_RETURNED", "DISMISSED_PROCEDURAL", "MISTRIAL_HUNG_JURY", "ACQUITTED", "CONVICTED", "CIVIL_LIABLE", "CIVIL_NOT_LIABLE", "SETTLED_WITHOUT_ADMISSION", "COMMISSION_FINDING_CONFIRMED", "REPARATION_OR_INDEMNITY_ENACTED", "CONVICTION_VACATED_OR_PARDONED"] as const;

export type BurdenOfProof = "NOT_APPLICABLE" | "BEYOND_REASONABLE_DOUBT" | "CLEAR_AND_CONVINCING" | "PREPONDERANCE_OF_EVIDENCE" | "PROBABLE_CAUSE" | "HISTORICAL_COMMISSION_INQUIRY";
export const BurdenOfProof_VALUES: readonly BurdenOfProof[] = ["NOT_APPLICABLE", "BEYOND_REASONABLE_DOUBT", "CLEAR_AND_CONVINCING", "PREPONDERANCE_OF_EVIDENCE", "PROBABLE_CAUSE", "HISTORICAL_COMMISSION_INQUIRY"] as const;

export type ExtractionOriginMode = "CURATED_HUMAN" | "DETERMINISTIC_RULE" | "HYBRID_MODEL_HUMAN_VERIFIED" | "UNVERIFIED_MACHINE_CANDIDATE";
export const ExtractionOriginMode_VALUES: readonly ExtractionOriginMode[] = ["CURATED_HUMAN", "DETERMINISTIC_RULE", "HYBRID_MODEL_HUMAN_VERIFIED", "UNVERIFIED_MACHINE_CANDIDATE"] as const;

export type HumanReviewStatus = "UNREVIEWED" | "PENDING_EXPERT_REVIEW" | "VERIFIED_BY_REVIEWER" | "DISPUTED_IN_REVIEW" | "REJECTED";
export const HumanReviewStatus_VALUES: readonly HumanReviewStatus[] = ["UNREVIEWED", "PENDING_EXPERT_REVIEW", "VERIFIED_BY_REVIEWER", "DISPUTED_IN_REVIEW", "REJECTED"] as const;

export type EpistemicRelationType = "INDEPENDENT_CORROBORATION" | "WIRE_OR_DERIVATIVE_REPRINT" | "COMPLEMENTARY_COVERAGE" | "TEMPORAL_UPDATE" | "SCOPE_DIVERGENCE" | "INTERPRETIVE_FRAMING_DIVERGENCE" | "GENUINE_FACTUAL_CONTRADICTION";
export const EpistemicRelationType_VALUES: readonly EpistemicRelationType[] = ["INDEPENDENT_CORROBORATION", "WIRE_OR_DERIVATIVE_REPRINT", "COMPLEMENTARY_COVERAGE", "TEMPORAL_UPDATE", "SCOPE_DIVERGENCE", "INTERPRETIVE_FRAMING_DIVERGENCE", "GENUINE_FACTUAL_CONTRADICTION"] as const;

export type RelationshipSemantics = "DIRECTLY_DOCUMENTED" | "DOCUMENTED_HISTORICAL_INFLUENCE" | "SHARED_ENTITY_PARTICIPATION" | "SHARED_INSTITUTIONAL_CONTEXT" | "TEMPORAL_ASSOCIATION" | "GEOGRAPHIC_ASSOCIATION" | "STATISTICAL_ASSOCIATION" | "THEMATIC_CONSTELLATION_ANALOGY" | "CANDIDATE_CAUSAL_HYPOTHESIS" | "DISPUTED_RELATIONSHIP" | "REJECTED_RELATIONSHIP";
export const RelationshipSemantics_VALUES: readonly RelationshipSemantics[] = ["DIRECTLY_DOCUMENTED", "DOCUMENTED_HISTORICAL_INFLUENCE", "SHARED_ENTITY_PARTICIPATION", "SHARED_INSTITUTIONAL_CONTEXT", "TEMPORAL_ASSOCIATION", "GEOGRAPHIC_ASSOCIATION", "STATISTICAL_ASSOCIATION", "THEMATIC_CONSTELLATION_ANALOGY", "CANDIDATE_CAUSAL_HYPOTHESIS", "DISPUTED_RELATIONSHIP", "REJECTED_RELATIONSHIP"] as const;

export type SpatialPrecision = "EXACT_PARCEL_OR_STRUCTURE" | "STREET_SEGMENT_OR_INTERSECTION" | "NEIGHBORHOOD_WARD_OR_CAMP_SECTOR" | "SETTLEMENT_OR_MUNICIPALITY_CENTROID" | "COUNTY_OR_ADMIN_DISTRICT_POLYGON" | "HISTORICAL_POLITY_OR_TERRITORY" | "ROUTE_OR_CORRIDOR_BUFFER" | "UNLOCATED_ATTESTED_TOPONYM" | "LOCATION_UNKNOWN";
export const SpatialPrecision_VALUES: readonly SpatialPrecision[] = ["EXACT_PARCEL_OR_STRUCTURE", "STREET_SEGMENT_OR_INTERSECTION", "NEIGHBORHOOD_WARD_OR_CAMP_SECTOR", "SETTLEMENT_OR_MUNICIPALITY_CENTROID", "COUNTY_OR_ADMIN_DISTRICT_POLYGON", "HISTORICAL_POLITY_OR_TERRITORY", "ROUTE_OR_CORRIDOR_BUFFER", "UNLOCATED_ATTESTED_TOPONYM", "LOCATION_UNKNOWN"] as const;

export type PublicationState = "DRAFT_QUARANTINE" | "IN_REVIEW" | "PUBLISHED" | "SUPERSEDED" | "RETRACTED" | "TOMBSTONED_REDACTED";
export const PublicationState_VALUES: readonly PublicationState[] = ["DRAFT_QUARANTINE", "IN_REVIEW", "PUBLISHED", "SUPERSEDED", "RETRACTED", "TOMBSTONED_REDACTED"] as const;

export type RiskTier = "R0_PUBLIC_ARCHIVAL" | "R1_HISTORICAL_INTERPRETATION" | "R2_SENSITIVE_TRAUMA_OR_CULTURAL" | "R3_LIVING_PERSON_OR_ACTIVE_LEGAL";
export const RiskTier_VALUES: readonly RiskTier[] = ["R0_PUBLIC_ARCHIVAL", "R1_HISTORICAL_INTERPRETATION", "R2_SENSITIVE_TRAUMA_OR_CULTURAL", "R3_LIVING_PERSON_OR_ACTIVE_LEGAL"] as const;

export type AnalyticalEpistemicRung = "RUNG_1_DESCRIPTIVE_OBSERVED" | "RUNG_2_CONDITIONAL_ASSOCIATION" | "RUNG_3_PREDICTIVE_NOWCAST_FORECAST" | "RUNG_4_IDENTIFIED_OR_BOUNDED_CAUSAL" | "RUNG_5_GENERATIVE_SCENARIO_EXPLORATION";
export const AnalyticalEpistemicRung_VALUES: readonly AnalyticalEpistemicRung[] = ["RUNG_1_DESCRIPTIVE_OBSERVED", "RUNG_2_CONDITIONAL_ASSOCIATION", "RUNG_3_PREDICTIVE_NOWCAST_FORECAST", "RUNG_4_IDENTIFIED_OR_BOUNDED_CAUSAL", "RUNG_5_GENERATIVE_SCENARIO_EXPLORATION"] as const;

export type ContributionType = "EVIDENCE_SUBMISSION" | "SOURCE_DISCOVERY" | "TRANSCRIPTION" | "TRANSLATION" | "ENTITY_CORRECTION" | "HISTORICAL_CONTEXTUALIZATION" | "RELATIONSHIP_PROPOSAL" | "CONTRADICTION_REPORT" | "TESTIMONY_SUBMISSION" | "FAMILY_HISTORY_PRESERVATION" | "RESEARCH_QUESTION_SUBMISSION" | "DATASET_CONTRIBUTION" | "STATISTICAL_INVESTIGATION" | "REPRODUCIBILITY_REVIEW" | "METHODOLOGICAL_CRITICISM" | "HISTORICAL_INTERPRETATION" | "EXPERT_VERIFICATION" | "APPEAL" | "CORRECTION_REQUEST";
export const ContributionType_VALUES: readonly ContributionType[] = ["EVIDENCE_SUBMISSION", "SOURCE_DISCOVERY", "TRANSCRIPTION", "TRANSLATION", "ENTITY_CORRECTION", "HISTORICAL_CONTEXTUALIZATION", "RELATIONSHIP_PROPOSAL", "CONTRADICTION_REPORT", "TESTIMONY_SUBMISSION", "FAMILY_HISTORY_PRESERVATION", "RESEARCH_QUESTION_SUBMISSION", "DATASET_CONTRIBUTION", "STATISTICAL_INVESTIGATION", "REPRODUCIBILITY_REVIEW", "METHODOLOGICAL_CRITICISM", "HISTORICAL_INTERPRETATION", "EXPERT_VERIFICATION", "APPEAL", "CORRECTION_REQUEST"] as const;

export type ReviewDecision = "APPROVE" | "DISPUTE" | "REQUEST_CHANGES" | "REJECT" | "REJECT_FABRICATION";
export const ReviewDecision_VALUES: readonly ReviewDecision[] = ["APPROVE", "DISPUTE", "REQUEST_CHANGES", "REJECT", "REJECT_FABRICATION"] as const;

export type ConnectionClass = "INSTITUTIONAL_OR_LEGAL_LINEAGE" | "ACTOR_OR_CAPITAL_CONTINUITY" | "SPATIAL_BOUNDARY_PERSISTENCE" | "SHARED_CAUSAL_MECHANISM_HYPOTHESIS" | "COMPARATIVE_HISTORICAL_ANALOGY";
export const ConnectionClass_VALUES: readonly ConnectionClass[] = ["INSTITUTIONAL_OR_LEGAL_LINEAGE", "ACTOR_OR_CAPITAL_CONTINUITY", "SPATIAL_BOUNDARY_PERSISTENCE", "SHARED_CAUSAL_MECHANISM_HYPOTHESIS", "COMPARATIVE_HISTORICAL_ANALOGY"] as const;

export type TombstoneReasonCode = "CONSENT_WITHDRAWN" | "LIVING_PERSON_PRIVACY_REDACTION" | "CULTURAL_PROTOCOL_RESTRICTION" | "PROVEN_FABRICATION_OR_DISINFORMATION" | "LEGAL_COMPLIANCE_REMOVAL";
export const TombstoneReasonCode_VALUES: readonly TombstoneReasonCode[] = ["CONSENT_WITHDRAWN", "LIVING_PERSON_PRIVACY_REDACTION", "CULTURAL_PROTOCOL_RESTRICTION", "PROVEN_FABRICATION_OR_DISINFORMATION", "LEGAL_COMPLIANCE_REMOVAL"] as const;

export interface AbstentionDiagnosticBlock {
  block_id: string;
  block_type?: "abstention_diagnostic";
  failed_gate: "GATE_1_UNIDENTIFIED_REPORTING_DYNAMICS" | "GATE_2_ETHICAL_PERFORMATIVITY_AND_STIGMA_RISK" | "GATE_3_STRUCTURAL_REGIME_OR_TAXONOMY_BREAK" | "GATE_4_FAILED_OUT_OF_SAMPLE_CALIBRATION" | "GATE_5_PARTIAL_IDENTIFICATION_ONLY";
  fallback_bounds_block_id?: string | null;
  formal_obstruction_summary: AnchoredTextRun;
  min_disclosure_depth?: DisclosureDepth;
  requested_target_description: string;
  unlock_requirements: string[];
}

export interface AnchoredTextRun {
  assertion_ids?: string[];
  epistemic_status: EpistemicBadge;
  evidence_span_ids?: string[];
  metric_tokens?: MetricTokenPointer[];
  min_disclosure_depth?: DisclosureDepth;
  segment_id: string;
  template_text: string;
}

export interface ChannelEncoding {
  denominator_note?: string | null;
  field: string;
  semantic_type: "quantitative_measure" | "quantitative_rate_per_capita" | "temporal_instant" | "temporal_fuzzy_bound" | "nominal_category" | "ordinal_era" | "spatial_geometry_id" | "epistemic_stance";
  unit_label?: string | null;
}

export interface CorroborationProfile {
  absence_of_evidence_scope?: string | null;
  contradicting_assertion_count?: number;
  independent_provenance_chain_count?: number;
  supporting_evidence_span_count?: number;
}

export interface CrossViewSelection {
  bound_field: string;
  selection_id: string;
  source_block_id: string;
  target_block_ids: string[];
  trigger_kind: "temporal_brush" | "entity_focus" | "spatial_region_select" | "sensitivity_slider";
}

export interface DataBindingRef {
  binding_id: string;
  expected_content_sha256: string;
  filters?: FilterPredicate[];
  projected_fields: string[];
  source_kind: "statistical_dataset_version" | "analytical_run_table" | "forecast_registration_bounds" | "temporal_assertion_query" | "spatial_assertion_query" | "entity_lineage_subgraph" | "contestation_evidence_matrix";
  spatial_crosswalk_id?: string | null;
  target_artifact_id: string;
}

export interface EvidentiaryDisputeBlock {
  block_id: string;
  block_type?: "evidentiary_dispute";
  comparison_axes: Array<"primary_witness_proximity" | "institutional_custody_bias" | "corroborating_span_count" | "contradicting_span_count" | "temporal_recording_lag">;
  competing_assertion_ids: string[];
  data_binding_id: string;
  focal_question: string;
  min_disclosure_depth?: DisclosureDepth;
}

export interface ExtractionCalibration {
  extractor_id?: string | null;
  human_review_status?: HumanReviewStatus;
  ocr_legibility_score?: number | null;
  origin_mode?: ExtractionOriginMode;
  reviewer_id?: string | null;
  span_entailment_prob?: number | null;
}

export interface FilterPredicate {
  bound_param_key: string;
  field_name: string;
  op: "eq" | "neq" | "in" | "gte" | "lte" | "between";
}

export interface FreshnessBanner {
  banner_message?: string | null;
  stale_upstream_arks?: string[];
  status: FreshnessStatus;
  warning_active?: boolean;
}

export interface GrammarVisualBlock {
  block_id: string;
  block_type?: "grammar_visual";
  data_binding_id: string;
  emits_selection_ids?: string[];
  encodings: Record<string, ChannelEncoding>;
  forbid_central_point_line?: boolean;
  mark_intent: "temporal_event_spans" | "regime_annotated_series" | "choropleth_boundary_layer" | "did_event_study_coefficients" | "manski_bounds_bracket" | "quantile_dotplot" | "distribution_interval_strip";
  min_disclosure_depth?: DisclosureDepth;
  modality: "chronological" | "spatial" | "statistical_causal" | "forecast_or_abstention";
  sensitivity_parameter_field?: string | null;
  title_semantic: string;
  uncertainty_semantics: UncertaintySemantics;
}

export interface LegalDetermination {
  applicable?: boolean;
  burden_of_proof?: BurdenOfProof;
  determination_date_edtf?: string | null;
  divergence_note?: string | null;
  jurisdiction_label?: string | null;
  outcome?: LegalOutcome;
  proceeding_type?: LegalProceedingType;
}

export interface LineageFreshnessManifest {
  merkle_lineage_sha256: string;
  overall_freshness: FreshnessStatus;
  revalidation_job_id?: string | null;
  stale_upstream_triggers?: string[];
}

export interface MetricTokenPointer {
  analytical_run_id?: string | null;
  assertion_id?: string | null;
  dataset_id?: string | null;
  forecast_registration_id?: string | null;
  metric_name: string;
  token_key: string;
}

export interface RawEvidenceWitness {
  char_end?: number | null;
  char_start?: number | null;
  copyright_status_uri: string;
  evidence_span_id: string;
  exact_quote: string;
  iiif_canvas_uri?: string | null;
  iiif_xywh?: string | null;
  source_ark_id: string;
  source_content_sha256: string;
  source_title: string;
  source_uri: string;
  span_ark_id: string;
  span_sha256: string;
}

export interface RelationalSubgraphBlock {
  allowed_connection_classes: Array<"INSTITUTIONAL_OR_LEGAL_LINEAGE" | "ACTOR_OR_CAPITAL_CONTINUITY" | "SPATIAL_BOUNDARY_PERSISTENCE" | "SHARED_CAUSAL_MECHANISM_HYPOTHESIS" | "COMPARATIVE_HISTORICAL_ANALOGY">;
  block_id: string;
  block_type?: "relational_subgraph";
  data_binding_id: string;
  max_verified_hops: number;
  min_disclosure_depth?: DisclosureDepth;
  require_contrast_and_negative_controls?: boolean;
  require_edge_evidence_counts?: boolean;
  title_semantic: string;
}

export interface ResolvedDataSlice {
  binding_id: string;
  columns: string[];
  row_count: number;
  rows: Record<string, unknown>[];
  slice_sha256: string;
  source_content_sha256: string;
  source_kind: "statistical_dataset_version" | "analytical_run_table" | "forecast_registration_bounds" | "temporal_assertion_query" | "spatial_assertion_query" | "entity_lineage_subgraph" | "contestation_evidence_matrix";
  target_artifact_id: string;
}

export interface ResolvedNarrativeSegment {
  artifact_arks?: string[];
  assertion_arks?: string[];
  epistemic_status: EpistemicBadge;
  evidence_span_arks?: string[];
  min_disclosure_depth: DisclosureDepth;
  rendered_text: string;
  resolved_metrics?: Record<string, number | string>;
  segment_id: string;
}

export interface StewardAttestationEnvelope {
  action: string;
  actor_id: string;
  nonce: string;
  payload_sha256: string;
  signature_hex: string;
  signed_at: string;
  target_identifier: string;
}

export interface UnderstandingPlan {
  active_disclosure_depth: DisclosureDepth;
  contract_version?: "sonderance.understanding_plan.v1";
  data_bindings?: DataBindingRef[];
  edition_tag: string;
  epistemic_headline_badge: EpistemicBadge;
  generated_at: string;
  interactions?: CrossViewSelection[];
  layout_intent: "single_focus_with_caveats" | "coordinated_spatial_chronicle" | "relational_constellation_dossier" | "evidentiary_dispute_triptych" | "econometric_identification_workbench" | "abstention_and_partial_bounds_brief";
  lineage_manifest: LineageFreshnessManifest;
  narrative_runs: AnchoredTextRun[];
  plan_id: string;
  planner_mode: "llm_verified_compiler" | "deterministic_template_compiler";
  primary_modality: QueryModality;
  query_text?: string | null;
  synthesis_ark_id?: string | null;
  view_blocks: Array<GrammarVisualBlock | RelationalSubgraphBlock | EvidentiaryDisputeBlock | AbstentionDiagnosticBlock>;
}

export interface EpistemicStateVector {
  comprehension_mode?: ComprehensionMode;
  corroboration_profile?: CorroborationProfile;
  evidentiary_status?: EvidentiaryStatus;
  extraction_calibration?: ExtractionCalibration;
  legal_determination?: LegalDetermination;
  polarity?: Polarity;
}

export interface ResolvedUnderstandingResponse {
  freshness_banner: FreshnessBanner;
  plan: UnderstandingPlan;
  raw_evidence_witnesses?: RawEvidenceWitness[];
  requested_depth: DisclosureDepth;
  resolved_data_slices: Record<string, ResolvedDataSlice>;
  response_sha256: string;
  visible_interactions: CrossViewSelection[];
  visible_narrative_segments: ResolvedNarrativeSegment[];
  visible_view_blocks: Array<GrammarVisualBlock | RelationalSubgraphBlock | EvidentiaryDisputeBlock | AbstentionDiagnosticBlock>;
}

export interface CreateSourceRequest {
  copyright_status_uri?: string;
  holding_institution?: string | null;
  is_synthetic?: boolean;
  language_code?: string;
  metadata?: Record<string, unknown>;
  ocr_legibility_score?: number | null;
  provenance_chain_root_id?: string | null;
  raw_text?: string | null;
  reported_edtf?: string | null;
  risk_tier?: RiskTier;
  source_type?: string;
  stewardship_communities?: string[];
  title: string;
  tk_bc_labels?: string[];
  uri: string;
}

export interface ExtractCandidatesRequest {
  default_subject_label?: string | null;
  default_valid_edtf?: string | null;
  detect_relations?: boolean;
  subject_entity_id?: string | null;
}

export interface CreateEntityRequest {
  aliases?: Record<string, string>[];
  canonical_label: string;
  description?: string | null;
  entity_type?: string;
  is_living_person?: boolean;
  is_synthetic?: boolean;
  risk_tier?: RiskTier;
  stewardship_communities?: string[];
  wikidata_qid?: string | null;
}

export interface ResolveEntitiesRequest {
  cannot_link_pairs?: [string, string][];
  entity_ids?: string[] | null;
  match_threshold?: number;
}

export interface PublishAssertionRequest {
  competing_with_assertion_id?: string | null;
  epistemic_relation_type?: EpistemicRelationType;
  evidentiary_status?: EvidentiaryStatus | null;
  preserve_as_plural_disagreement?: boolean;
  review_rationale?: string;
  reviewer_id: string;
}

export interface ReviseAssertionRequest {
  attestation?: StewardAttestationEnvelope | null;
  change_rationale: string;
  epistemic_effective_edtf?: string | null;
  reviewed_by?: string | null;
  revised_by: string;
  supporting_evidence_span_ids?: string[] | null;
  updated_summary_statement: string;
  updated_valid_edtf?: string | null;
}

export interface TombstoneRequest {
  public_tombstone_note: string;
  reason_code: TombstoneReasonCode;
}

export interface CreateSnapshotRequest {
  assertion_ids: string[];
  edition_tag?: string;
  responsible_contributors: string[];
  title: string;
}

export interface PublishConnectionRequest {
  connection_class: ConnectionClass;
  contradicting_assertion_ids?: string[];
  falsification_criteria: string;
  from_entity_id: string;
  proposed_mechanism: string;
  required_assumptions?: string[];
  structural_divergences: string[];
  supporting_assertion_ids: string[];
  title: string;
  to_entity_id: string;
}

export interface RegisterDatasetRequest {
  denominator_methodology: string;
  geographic_scope: string;
  is_synthetic?: boolean;
  known_measurement_breaks?: Record<string, unknown>[];
  license_uri?: string;
  missingness_regime?: "MCAR" | "MAR" | "MNAR";
  rows: Record<string, unknown>[];
  slug: string;
  source_modality?: string;
  source_uri?: string | null;
  temporal_coverage_edtf: string;
  title: string;
  unit_of_analysis?: string;
  universe_definition: string;
  version?: string;
}

export interface RegisterForecastRequest {
  ascertainment_audited?: boolean;
  coverage_col?: string | null;
  dataset_id: string;
  geographic_scope: string;
  has_unbridged_regime_break?: boolean;
  horizon_periods?: number;
  model_family?: "damped_poisson_state" | "linear_trend_glm";
  reporting_rate_bounds?: [number, number] | null;
  seasonal_period?: number;
  target_quantity: string;
  time_col?: string;
  training_period: string;
  value_col?: string;
}

export interface ScoreForecastRequest {
  realized_values: number[];
}

export interface SubmitContributionRequest {
  attestation?: StewardAttestationEnvelope | null;
  conflict_of_interest_declaration?: string;
  contribution_type: ContributionType;
  contributor_affiliation?: string | null;
  contributor_id: string;
  payload: Record<string, unknown>;
  research_task_id?: string | null;
  risk_tier?: RiskTier | null;
}

export interface SubmitReviewRequest {
  attestation?: StewardAttestationEnvelope | null;
  conflict_of_interest_declaration?: string;
  decision: ReviewDecision;
  evidentiary_rationale: string;
  has_coi_conflict?: boolean;
  preserve_as_plural_disagreement?: boolean;
  reviewer_expertise_tags?: string[];
  reviewer_id: string;
}

export interface AdjudicateContributionRequest {
  attestation?: StewardAttestationEnvelope | null;
  epistemic_relation_type?: EpistemicRelationType | null;
  preserve_as_plural_disagreement?: boolean | null;
}

export interface CreateStewardshipPolicyRequest {
  access_level?: "PUBLIC_OPEN" | "ATTRIBUTION_AND_WARNING_REQUIRED" | "COMMUNITY_STEWARD_GATED" | "EMBARGOED_OR_SACRED";
  community_name: string;
  community_slug: string;
  forbid_generative_training?: boolean;
  preferred_terminology_scheme?: string | null;
  require_trauma_content_gate?: boolean;
  required_attribution_notice?: string | null;
}

export interface UpsertR3CaseRequest {
  adjudicated_findings?: Record<string, unknown>[];
  alleged_motives?: Record<string, unknown>[];
  bias_motive_established_in_law?: boolean;
  documented_event_summary: string;
  event_entity_id: string;
  official_charges?: Record<string, unknown>[];
  private_living_persons_redacted?: boolean;
}

export interface UnderstandApiRequest {
  competing_assertion_ids?: string[];
  disclosure_depth?: DisclosureDepth;
  focal_analytical_run_id?: string | null;
  focal_dataset_id?: string | null;
  focal_entity_id?: string | null;
  focal_forecast_id?: string | null;
  modality_hint?: QueryModality | null;
  parameter_bindings?: Record<string, unknown>;
  query_text: string;
}

export interface EnqueueJobRequest {
  dedup_key?: string | null;
  job_type: string;
  payload?: Record<string, unknown>;
}

export type ViewBlock =
  | GrammarVisualBlock
  | RelationalSubgraphBlock
  | EvidentiaryDisputeBlock
  | AbstentionDiagnosticBlock;

export interface SourceWitnessSummary {
  id: string;
  ark_id: string;
  uri: string;
  title: string;
  source_type: string;
  holding_institution: string | null;
  reported_edtf: string | null;
  copyright_status_uri: string;
  tk_bc_labels: string[];
  stewardship_communities: string[];
  risk_tier: RiskTier;
  content_sha256: string;
  language_code: string;
  ocr_legibility_score: number | null;
  provenance_chain_root_id: string | null;
  provenance_root_ark: string;
  provenance_root_title: string;
  metadata: Record<string, unknown>;
}

export interface EvidenceSpanWitness {
  span_id: string;
  span_ark: string;
  stance: string;
  exact_quote: string;
  prefix_context: string | null;
  suffix_context: string | null;
  char_start: number | null;
  char_end: number | null;
  iiif_canvas_uri: string | null;
  iiif_xywh: string | null;
  is_uncertain_transcription: boolean;
  contains_harmful_historical_language: boolean;
  translation_en: string | null;
  span_sha256: string;
  source: SourceWitnessSummary;
}

export interface CitationBundle {
  ark_id: string;
  status: "ACTIVE" | "TOMBSTONED_REDACTED";
  csl_json?: Record<string, unknown>;
  bibtex?: string;
  apa_7th?: string;
  json_ld?: Record<string, unknown>;
  tombstone?: Record<string, unknown>;
}

export interface EvidenceDossierResponse {
  kind: "EVIDENCE_SPAN" | "ASSERTION" | "SOURCE" | "CITABLE_ARTIFACT" | "TOMBSTONED_ASSERTION" | "TOMBSTONED_SOURCE";
  ark_id: string;
  witness?: EvidenceSpanWitness;
  witnesses?: EvidenceSpanWitness[];
  assertion?: {
    id: string;
    ark_id: string;
    revision_ark_id: string;
    version_number: number;
    latest_version_number: number;
    publication_state: PublicationState;
    risk_tier: RiskTier;
    subject_entity_id: string;
    subject_label: string | null;
    predicate: string;
    object_entity_id: string | null;
    object_label: string | null;
    object_value: Record<string, unknown> | null;
    place_name: string | null;
    summary_statement: string;
    valid_edtf: string;
    valid_bounds: {
      min_start: number;
      max_start: number;
      min_end: number;
      max_end: number;
      precision: string;
      set_semantics: string;
    };
    epistemic_effective_edtf: string | null;
    epistemic_state: EpistemicStateVector;
    independent_provenance_chain_count: number;
    canonical_sha256: string;
    stewardship_attribution_notices: string[];
  };
  linked_assertions?: Array<{
    assertion_id: string;
    ark_id: string;
    revision_ark_id: string;
    predicate: string;
    summary_statement: string;
    valid_edtf: string;
    epistemic_state: EpistemicStateVector;
  }>;
  stewardship?: {
    effective_access_level: string;
    requires_trauma_content_gate: boolean;
    public_accountability_floor_applied: boolean;
    attribution_notices: string[];
    active_tk_bc_labels: string[];
  };
  citation_bundle: CitationBundle;
}
