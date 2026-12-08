"""Canonical Epistemic State Vector, Risk Tiers, Spatial Precision, and Methodological Rungs.

Replaces naive scalar `confidence: 0.85` floats with orthogonal, enforceable epistemic dimensions.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator


class FrozenEpistemicModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class ComprehensionMode(StrEnum):
    """Factoid + CIDOC CRMinf v1.2.1 separation between source claims and evaluated beliefs."""

    SOURCE_INTENDED_MEANING = "SOURCE_INTENDED_MEANING"  # CRMinf I13: what source claims, truth-neutral
    EVALUATED_HISTORICAL_ASSERTION = "EVALUATED_HISTORICAL_ASSERTION"  # CRMinf I2: evaluated claim
    CANDIDATE_HYPOTHESIS = "CANDIDATE_HYPOTHESIS"  # Proposed inference under investigation


class Polarity(StrEnum):
    """Open-world polarity preventing the `NA -> 0` missing-data-as-absence fallacy (Seshat 2021)."""

    AFFIRMED = "AFFIRMED"
    EXPLICITLY_NEGATED = "EXPLICITLY_NEGATED"
    DOCUMENTED_ABSENCE_OF_EVIDENCE = "DOCUMENTED_ABSENCE_OF_EVIDENCE"
    OPEN_OR_UNDETERMINED = "OPEN_OR_UNDETERMINED"


class EvidentiaryStatus(StrEnum):
    PRIMARY_CONTEMPORANEOUS = "PRIMARY_CONTEMPORANEOUS"
    CORROBORATED_MULTI_SOURCE = "CORROBORATED_MULTI_SOURCE"
    SINGLE_SOURCE_UNCORROBORATED = "SINGLE_SOURCE_UNCORROBORATED"
    RETROSPECTIVE_TESTIMONY_OR_MEMOIR = "RETROSPECTIVE_TESTIMONY_OR_MEMOIR"
    ALLEGED_UNVERIFIED = "ALLEGED_UNVERIFIED"
    UNDER_ACTIVE_INVESTIGATION = "UNDER_ACTIVE_INVESTIGATION"
    CONTESTED_MULTI_PERSPECTIVE = "CONTESTED_MULTI_PERSPECTIVE"
    HISTORICAL_CONSENSUS = "HISTORICAL_CONSENSUS"
    REFUTED_BY_EVIDENCE = "REFUTED_BY_EVIDENCE"
    RETRACTED_BY_AUTHOR_OR_OUTLET = "RETRACTED_BY_AUTHOR_OR_OUTLET"
    KNOWN_DISINFORMATION_OR_FABRICATION = "KNOWN_DISINFORMATION_OR_FABRICATION"


class LegalProceedingType(StrEnum):
    NONE = "NONE"
    POLICE_CLASSIFICATION = "POLICE_CLASSIFICATION"
    CORONER_INQUEST = "CORONER_INQUEST"
    GRAND_JURY = "GRAND_JURY"
    CRIMINAL_PROSECUTION = "CRIMINAL_PROSECUTION"
    HATE_CRIME_STATUTORY_ENHANCEMENT = "HATE_CRIME_STATUTORY_ENHANCEMENT"
    CIVIL_RIGHTS_FEDERAL_PROSECUTION = "CIVIL_RIGHTS_FEDERAL_PROSECUTION"
    CIVIL_TORT_OR_WRONGFUL_DEATH = "CIVIL_TORT_OR_WRONGFUL_DEATH"
    ADMINISTRATIVE_OR_TRUTH_COMMISSION = "ADMINISTRATIVE_OR_TRUTH_COMMISSION"
    LEGISLATIVE_OR_DIPLOMATIC_REPARATION = "LEGISLATIVE_OR_DIPLOMATIC_REPARATION"
    APPELLATE_OR_CORAM_NOBIS_REVIEW = "APPELLATE_OR_CORAM_NOBIS_REVIEW"


class LegalOutcome(StrEnum):
    NOT_APPLICABLE = "NOT_APPLICABLE"
    NOT_STATUTORILY_AVAILABLE = "NOT_STATUTORILY_AVAILABLE"
    NOT_INVESTIGATED = "NOT_INVESTIGATED"
    ACTIVE_INVESTIGATION_OR_PENDING = "ACTIVE_INVESTIGATION_OR_PENDING"
    ENHANCEMENT_NOT_CHARGED_DISCRETION = "ENHANCEMENT_NOT_CHARGED_DISCRETION"
    ENHANCEMENT_DROPPED_IN_PLEA = "ENHANCEMENT_DROPPED_IN_PLEA"
    NO_BILL_RETURNED = "NO_BILL_RETURNED"
    DISMISSED_PROCEDURAL = "DISMISSED_PROCEDURAL"
    MISTRIAL_HUNG_JURY = "MISTRIAL_HUNG_JURY"
    ACQUITTED = "ACQUITTED"
    CONVICTED = "CONVICTED"
    CIVIL_LIABLE = "CIVIL_LIABLE"
    CIVIL_NOT_LIABLE = "CIVIL_NOT_LIABLE"
    SETTLED_WITHOUT_ADMISSION = "SETTLED_WITHOUT_ADMISSION"
    COMMISSION_FINDING_CONFIRMED = "COMMISSION_FINDING_CONFIRMED"
    REPARATION_OR_INDEMNITY_ENACTED = "REPARATION_OR_INDEMNITY_ENACTED"
    CONVICTION_VACATED_OR_PARDONED = "CONVICTION_VACATED_OR_PARDONED"


class BurdenOfProof(StrEnum):
    NOT_APPLICABLE = "NOT_APPLICABLE"
    BEYOND_REASONABLE_DOUBT = "BEYOND_REASONABLE_DOUBT"
    CLEAR_AND_CONVINCING = "CLEAR_AND_CONVINCING"
    PREPONDERANCE_OF_EVIDENCE = "PREPONDERANCE_OF_EVIDENCE"
    PROBABLE_CAUSE = "PROBABLE_CAUSE"
    HISTORICAL_COMMISSION_INQUIRY = "HISTORICAL_COMMISSION_INQUIRY"


class ExtractionOriginMode(StrEnum):
    CURATED_HUMAN = "CURATED_HUMAN"
    DETERMINISTIC_RULE = "DETERMINISTIC_RULE"
    HYBRID_MODEL_HUMAN_VERIFIED = "HYBRID_MODEL_HUMAN_VERIFIED"
    UNVERIFIED_MACHINE_CANDIDATE = "UNVERIFIED_MACHINE_CANDIDATE"


class HumanReviewStatus(StrEnum):
    UNREVIEWED = "UNREVIEWED"
    PENDING_EXPERT_REVIEW = "PENDING_EXPERT_REVIEW"
    VERIFIED_BY_REVIEWER = "VERIFIED_BY_REVIEWER"
    DISPUTED_IN_REVIEW = "DISPUTED_IN_REVIEW"
    REJECTED = "REJECTED"


class RiskTier(StrEnum):
    """Monotonic governance risk tiers driving review gates, redaction, and publication guards."""

    R0_PUBLIC_ARCHIVAL = "R0_PUBLIC_ARCHIVAL"
    R1_HISTORICAL_INTERPRETATION = "R1_HISTORICAL_INTERPRETATION"
    R2_SENSITIVE_TRAUMA_OR_CULTURAL = "R2_SENSITIVE_TRAUMA_OR_CULTURAL"
    R3_LIVING_PERSON_OR_ACTIVE_LEGAL = "R3_LIVING_PERSON_OR_ACTIVE_LEGAL"


class PublicationState(StrEnum):
    DRAFT_QUARANTINE = "DRAFT_QUARANTINE"
    IN_REVIEW = "IN_REVIEW"
    PUBLISHED = "PUBLISHED"
    SUPERSEDED = "SUPERSEDED"
    RETRACTED = "RETRACTED"
    TOMBSTONED_REDACTED = "TOMBSTONED_REDACTED"


class EvidenceStance(StrEnum):
    SUPPORTS = "SUPPORTS"
    CONTRADICTS = "CONTRADICTS"
    QUALIFIES_SCOPE = "QUALIFIES_SCOPE"
    REPORTS_ALLEGATION_ONLY = "REPORTS_ALLEGATION_ONLY"
    DISPUTES_AUTHENTICITY = "DISPUTES_AUTHENTICITY"


class EpistemicRelationType(StrEnum):
    """6-way historical epistemic relation between assertions or source accounts."""

    INDEPENDENT_CORROBORATION = "INDEPENDENT_CORROBORATION"
    WIRE_OR_DERIVATIVE_REPRINT = "WIRE_OR_DERIVATIVE_REPRINT"
    COMPLEMENTARY_COVERAGE = "COMPLEMENTARY_COVERAGE"
    TEMPORAL_UPDATE = "TEMPORAL_UPDATE"
    SCOPE_DIVERGENCE = "SCOPE_DIVERGENCE"
    INTERPRETIVE_FRAMING_DIVERGENCE = "INTERPRETIVE_FRAMING_DIVERGENCE"
    GENUINE_FACTUAL_CONTRADICTION = "GENUINE_FACTUAL_CONTRADICTION"


class RelationshipSemantics(StrEnum):
    """Explicit relationship ontology separating documented links from candidate hypotheses."""

    DIRECTLY_DOCUMENTED = "DIRECTLY_DOCUMENTED"
    DOCUMENTED_HISTORICAL_INFLUENCE = "DOCUMENTED_HISTORICAL_INFLUENCE"
    SHARED_ENTITY_PARTICIPATION = "SHARED_ENTITY_PARTICIPATION"
    SHARED_INSTITUTIONAL_CONTEXT = "SHARED_INSTITUTIONAL_CONTEXT"
    TEMPORAL_ASSOCIATION = "TEMPORAL_ASSOCIATION"
    GEOGRAPHIC_ASSOCIATION = "GEOGRAPHIC_ASSOCIATION"
    STATISTICAL_ASSOCIATION = "STATISTICAL_ASSOCIATION"
    THEMATIC_CONSTELLATION_ANALOGY = "THEMATIC_CONSTELLATION_ANALOGY"
    CANDIDATE_CAUSAL_HYPOTHESIS = "CANDIDATE_CAUSAL_HYPOTHESIS"
    DISPUTED_RELATIONSHIP = "DISPUTED_RELATIONSHIP"
    REJECTED_RELATIONSHIP = "REJECTED_RELATIONSHIP"


class SpatialPrecision(StrEnum):
    """9-tier World Historical Gazetteer / Pleiades spatial uncertainty taxonomy."""

    EXACT_PARCEL_OR_STRUCTURE = "EXACT_PARCEL_OR_STRUCTURE"
    STREET_SEGMENT_OR_INTERSECTION = "STREET_SEGMENT_OR_INTERSECTION"
    NEIGHBORHOOD_WARD_OR_CAMP_SECTOR = "NEIGHBORHOOD_WARD_OR_CAMP_SECTOR"
    SETTLEMENT_OR_MUNICIPALITY_CENTROID = "SETTLEMENT_OR_MUNICIPALITY_CENTROID"
    COUNTY_OR_ADMIN_DISTRICT_POLYGON = "COUNTY_OR_ADMIN_DISTRICT_POLYGON"
    HISTORICAL_POLITY_OR_TERRITORY = "HISTORICAL_POLITY_OR_TERRITORY"
    ROUTE_OR_CORRIDOR_BUFFER = "ROUTE_OR_CORRIDOR_BUFFER"
    UNLOCATED_ATTESTED_TOPONYM = "UNLOCATED_ATTESTED_TOPONYM"
    LOCATION_UNKNOWN = "LOCATION_UNKNOWN"


class AnalyticalEpistemicRung(StrEnum):
    """5-Rung Statistical & Causal Epistemic Ladder."""

    RUNG_1_DESCRIPTIVE_OBSERVED = "RUNG_1_DESCRIPTIVE_OBSERVED"
    RUNG_2_CONDITIONAL_ASSOCIATION = "RUNG_2_CONDITIONAL_ASSOCIATION"
    RUNG_3_PREDICTIVE_NOWCAST_FORECAST = "RUNG_3_PREDICTIVE_NOWCAST_FORECAST"
    RUNG_4_IDENTIFIED_OR_BOUNDED_CAUSAL = "RUNG_4_IDENTIFIED_OR_BOUNDED_CAUSAL"
    RUNG_5_GENERATIVE_SCENARIO_EXPLORATION = "RUNG_5_GENERATIVE_SCENARIO_EXPLORATION"


class LegalDetermination(FrozenEpistemicModel):
    """Scoped legal/procedural determination explicitly separated from historical truth."""

    applicable: bool = False
    proceeding_type: LegalProceedingType = LegalProceedingType.NONE
    outcome: LegalOutcome = LegalOutcome.NOT_APPLICABLE
    burden_of_proof: BurdenOfProof = BurdenOfProof.NOT_APPLICABLE
    jurisdiction_label: str | None = None
    determination_date_edtf: str | None = None
    divergence_note: str | None = None


class CorroborationProfile(FrozenEpistemicModel):
    """Source genealogy profile distinguishing media-reprint volume from independent provenance."""

    supporting_evidence_span_count: int = Field(default=0, ge=0)
    independent_provenance_chain_count: int = Field(default=0, ge=0)
    contradicting_assertion_count: int = Field(default=0, ge=0)
    absence_of_evidence_scope: str | None = None

    @model_validator(mode="after")
    def validate_genealogical_counts(self) -> CorroborationProfile:
        if (
            self.supporting_evidence_span_count > 0
            and self.independent_provenance_chain_count > self.supporting_evidence_span_count
        ):
            raise ValueError(
                "independent_provenance_chain_count cannot exceed supporting_evidence_span_count."
            )
        return self


class ExtractionCalibration(FrozenEpistemicModel):
    """Machine extraction metrics strictly isolated from historiographical evidentiary status."""

    origin_mode: ExtractionOriginMode = ExtractionOriginMode.CURATED_HUMAN
    extractor_id: str | None = None
    ocr_legibility_score: float | None = Field(default=None, ge=0.0, le=1.0)
    span_entailment_prob: float | None = Field(default=None, ge=0.0, le=1.0)
    human_review_status: HumanReviewStatus = HumanReviewStatus.UNREVIEWED
    reviewer_id: str | None = None

    @model_validator(mode="after")
    def validate_unverified_machine_status(self) -> ExtractionCalibration:
        if (
            self.origin_mode == ExtractionOriginMode.UNVERIFIED_MACHINE_CANDIDATE
            and self.human_review_status == HumanReviewStatus.VERIFIED_BY_REVIEWER
        ):
            raise ValueError(
                "UNVERIFIED_MACHINE_CANDIDATE must transition to HYBRID_MODEL_HUMAN_VERIFIED "
                "when human_review_status is VERIFIED_BY_REVIEWER."
            )
        return self


class EpistemicStateVector(FrozenEpistemicModel):
    """Canonical 5-Dimensional Epistemic State Vector attached to every AssertionRevision."""

    comprehension_mode: ComprehensionMode = ComprehensionMode.EVALUATED_HISTORICAL_ASSERTION
    polarity: Polarity = Polarity.AFFIRMED
    evidentiary_status: EvidentiaryStatus = EvidentiaryStatus.SINGLE_SOURCE_UNCORROBORATED
    legal_determination: LegalDetermination = Field(default_factory=LegalDetermination)
    corroboration_profile: CorroborationProfile = Field(default_factory=CorroborationProfile)
    extraction_calibration: ExtractionCalibration = Field(default_factory=ExtractionCalibration)

    @model_validator(mode="after")
    def enforce_epistemic_invariants(self) -> EpistemicStateVector:
        # Invariant 1 (Anti-Seshat NA!=0): Documented absence of evidence MUST specify search scope
        if (
            self.polarity == Polarity.DOCUMENTED_ABSENCE_OF_EVIDENCE
            and not self.corroboration_profile.absence_of_evidence_scope
        ):
            raise ValueError(
                "DOCUMENTED_ABSENCE_OF_EVIDENCE requires non-empty "
                "corroboration_profile.absence_of_evidence_scope."
            )

        # Invariant 2 (Anti-Wire-Echo): Multi-source corroboration requires >=2 independent chains
        if (
            self.evidentiary_status == EvidentiaryStatus.CORROBORATED_MULTI_SOURCE
            and self.corroboration_profile.independent_provenance_chain_count < 2
        ):
            raise ValueError(
                "CORROBORATED_MULTI_SOURCE requires independent_provenance_chain_count >= 2 "
                "(reprinted wire dispatches from a single root count as 1 chain)."
            )

        # Invariant 3 (FOUNDATION.md Principles P01 & P02): Unverified machine candidates cannot claim consensus
        if (
            self.extraction_calibration.origin_mode
            == ExtractionOriginMode.UNVERIFIED_MACHINE_CANDIDATE
            and self.evidentiary_status
            in {
                EvidentiaryStatus.HISTORICAL_CONSENSUS,
                EvidentiaryStatus.CORROBORATED_MULTI_SOURCE,
            }
        ):
            raise ValueError(
                "UNVERIFIED_MACHINE_CANDIDATE cannot assert HISTORICAL_CONSENSUS or "
                "CORROBORATED_MULTI_SOURCE prior to verification."
            )
        return self
