"""Comprehensive unit tests for Ring 0 Multi-Factor Mathematical Case Taxonomy,
Heterogeneous Record Completeness Algebra, MSE Capture-Matrix Extraction,
Alembic Migration 0004, ARK Resolution, and Declarative Batch Manifest Extensions.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml
from alembic import command
from alembic.config import Config
from pydantic import ValidationError
from sqlalchemy import func, inspect, select
from sqlalchemy.orm import Session, sessionmaker

from sonderance.community import R3FirewallViolationError
from sonderance.dynamics import AnalyticalSpec, EBShrinkageConfig, execute_analytical_run
from sonderance.dynamics.measurement import estimate_mse_dark_figure
from sonderance.ingestion.adapters import load_foundational_public_domain_corpus
from sonderance.ingestion.batch_manifests import (
    BatchCollectionManifest,
    BatchManifestValidationError,
    execute_batch_manifest,
    load_manifest_file,
)
from sonderance.kernel import (
    CANONICAL_CAPTURE_CHANNEL_ORDER,
    CANONICAL_CASE_OBSERVABILITY_SLOTS,
    CaptureChannel,
    CaseClassificationProfile,
    CaseFeatureVector,
    FieldObservabilityStatus,
    HarmAndMechanismCategory,
    InstitutionalActorCategory,
    LegalTrackPosture,
    MediaSalienceTier,
    MissingnessAndRedactionRegime,
    ScaleAndScopeStratum,
    SettingDomain,
    case_taxonomy,
    extract_mse_capture_matrix,
    summarize_case_feature_vectors,
    summarize_case_profiles,
    upsert_case_classification_profile,
)
from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.citations import (
    _ARK_MODEL_SPECS,
    generate_citation_bundle,
    resolve_ark_record,
    resolve_ark_representation,
)
from sonderance.kernel.db import Base, build_engine, build_session_factory, init_fts5_if_sqlite
from sonderance.kernel.epistemic import RiskTier
from sonderance.kernel.ids import (
    ArkObjectKind,
    SyntheticLeakageError,
    mint_ark,
    new_uuid7,
    synthetic_uuid,
)
from sonderance.kernel.models import (
    BatchIngestionCheckpoint,
    CommunityStewardshipPolicy,
    Entity,
    R3ContemporaryCaseEnvelope,
    StatisticalDataset,
)

REPO_ROOT = Path(__file__).resolve().parents[2]

FORBIDDEN_OUTER_RINGS = frozenset(
    {
        "ingestion",
        "discovery",
        "dynamics",
        "community",
        "understanding",
        "api",
        "worker",
        "config",
        "cli",
        "evaluation",
    }
)


@pytest.fixture()
def db_and_cas(tmp_path: Path) -> tuple[sessionmaker[Session], ContentAddressedStore]:
    engine = build_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    init_fts5_if_sqlite(engine)
    factory = build_session_factory(engine)
    cas = ContentAddressedStore(tmp_path / "cas")
    return factory, cas


# ===========================================================================
# 1. RING 0 ZERO-OUTER-IMPORT ISOLATION & TAXONOMY INVARIANTS
# ===========================================================================


def test_ring0_case_taxonomy_zero_outer_imports() -> None:
    mod_path = Path(case_taxonomy.__file__).resolve()
    tree = ast.parse(mod_path.read_text(encoding="utf-8"), filename=str(mod_path))

    allowed_external = set(sys.stdlib_module_names) | {"pydantic", "sqlalchemy"}

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                parts = alias.name.split(".")
                if parts[0] == "sonderance":
                    assert len(parts) >= 2 and parts[1] == "kernel", (
                        f"Forbidden outer-ring import in case_taxonomy.py: {alias.name}"
                    )
                else:
                    assert parts[0] in allowed_external, (
                        f"Unexpected dependency in case_taxonomy.py: {alias.name}"
                    )
        elif isinstance(node, ast.ImportFrom):
            mod_name = node.module or ""
            parts = mod_name.split(".")
            if parts[0] == "sonderance":
                assert len(parts) >= 2 and parts[1] not in FORBIDDEN_OUTER_RINGS, (
                    f"Ring 0 case_taxonomy.py imported forbidden outer ring: {mod_name}"
                )
                assert parts[1] == "kernel", (
                    f"Ring 0 case_taxonomy.py must only import from sonderance.kernel: {mod_name}"
                )
            else:
                assert parts[0] in allowed_external, (
                    f"Unexpected dependency in case_taxonomy.py: {mod_name}"
                )


def test_taxonomy_enums_and_case_feature_vector_validation() -> None:
    assert len(ScaleAndScopeStratum) == 6
    assert len(HarmAndMechanismCategory) == 11
    assert len(SettingDomain) == 10
    assert len(InstitutionalActorCategory) == 10
    assert len(LegalTrackPosture) == 10
    assert len(MediaSalienceTier) == 4
    assert len(MissingnessAndRedactionRegime) == 6
    assert len(CaptureChannel) == 6
    assert len(CANONICAL_CAPTURE_CHANNEL_ORDER) == 6
    assert len(FieldObservabilityStatus) == 5
    assert len(CANONICAL_CASE_OBSERVABILITY_SLOTS) == 12
    assert ArkObjectKind.CASE_PROFILE.value == "cp"

    # Order-preserving deduplication on harm_mechanisms, actor_categories, capture_channels
    vec = CaseFeatureVector(
        scale_stratum=ScaleAndScopeStratum.WORKPLACE_OR_COMMERCIAL_SITE,
        harm_mechanisms=(
            HarmAndMechanismCategory.MUNICIPAL_LICENSING_ZONING_OR_HOUSING_EXCLUSION,
            HarmAndMechanismCategory.LABOR_EXPLOITATION_WAGE_OR_OCCUPATIONAL_EXCLUSION,
            HarmAndMechanismCategory.MUNICIPAL_LICENSING_ZONING_OR_HOUSING_EXCLUSION,
        ),
        primary_setting_domain=SettingDomain.SMALL_BUSINESS_OR_SERVICE_WORKPLACE,
        actor_categories=(
            InstitutionalActorCategory.MUNICIPAL_COUNCIL_OR_LICENSING_BOARD,
            InstitutionalActorCategory.MUNICIPAL_COUNCIL_OR_LICENSING_BOARD,
        ),
        capture_channels=(
            CaptureChannel.JUDICIAL_OR_COURT_RECORD,
            CaptureChannel.POLICE_OR_ADMINISTRATIVE_LEDGER,
            CaptureChannel.JUDICIAL_OR_COURT_RECORD,
        ),
        affected_persons_lower=1,
        affected_persons_upper=5,
        scope_and_completeness_note="Municipal commercial permit denial dossier.",
    )
    assert len(vec.harm_mechanisms) == 2
    assert len(vec.actor_categories) == 1
    assert len(vec.capture_channels) == 2

    # Frozen immutability & extra="forbid"
    frozen_attr = "affected_persons_lower"
    with pytest.raises(ValidationError):
        setattr(vec, frozen_attr, 10)

    # Empty harm_mechanisms rejected
    with pytest.raises(ValidationError, match="harm_mechanisms"):
        CaseFeatureVector(
            scale_stratum=ScaleAndScopeStratum.INDIVIDUAL_OR_HOUSEHOLD_INCIDENT,
            harm_mechanisms=(),
            capture_channels=(CaptureChannel.CONTEMPORANEOUS_PERIODICAL_PRESS,),
            scope_and_completeness_note="Invalid empty harm vector",
        )

    # Empty capture_channels rejected
    with pytest.raises(ValidationError, match="capture_channels"):
        CaseFeatureVector(
            scale_stratum=ScaleAndScopeStratum.INDIVIDUAL_OR_HOUSEHOLD_INCIDENT,
            harm_mechanisms=(HarmAndMechanismCategory.VERBAL_HARASSMENT_THREAT_OR_INTIMIDATION,),
            capture_channels=(),
            scope_and_completeness_note="Invalid empty capture channels",
        )

    # Unknown field_observability slot rejected
    with pytest.raises(ValidationError, match="Unknown field_observability slot"):
        CaseFeatureVector(
            scale_stratum=ScaleAndScopeStratum.INDIVIDUAL_OR_HOUSEHOLD_INCIDENT,
            harm_mechanisms=(HarmAndMechanismCategory.VERBAL_HARASSMENT_THREAT_OR_INTIMIDATION,),
            capture_channels=(CaptureChannel.CIVIL_RIGHTS_ORG_OR_COMMUNITY_INTAKE,),
            field_observability={"nonexistent_slot": FieldObservabilityStatus.OBSERVED_VERIFIED},
            scope_and_completeness_note="Invalid slot test",
        )

    # Inverted affected_persons bounds rejected
    with pytest.raises(ValidationError, match="affected_persons_upper"):
        CaseFeatureVector(
            scale_stratum=ScaleAndScopeStratum.INDIVIDUAL_OR_HOUSEHOLD_INCIDENT,
            harm_mechanisms=(HarmAndMechanismCategory.NON_LETHAL_BODILY_ASSAULT_OR_BATTERY,),
            capture_channels=(CaptureChannel.POLICE_OR_ADMINISTRATIVE_LEDGER,),
            affected_persons_lower=10,
            affected_persons_upper=3,
            scope_and_completeness_note="Invalid bounds",
        )

    # Empty scope_and_completeness_note rejected
    with pytest.raises(ValidationError, match="scope_and_completeness_note"):
        CaseFeatureVector(
            scale_stratum=ScaleAndScopeStratum.INDIVIDUAL_OR_HOUSEHOLD_INCIDENT,
            harm_mechanisms=(HarmAndMechanismCategory.NON_LETHAL_BODILY_ASSAULT_OR_BATTERY,),
            capture_channels=(CaptureChannel.POLICE_OR_ADMINISTRATIVE_LEDGER,),
            scope_and_completeness_note="   ",
        )


# ===========================================================================
# 2. HETEROGENEOUS RECORD COMPLETENESS & UNCERTAINTY ENTROPY ALGEBRA
# ===========================================================================


def test_completeness_ratio_and_uncertainty_entropy_sparse_vs_redacted_r3_vs_landmark() -> None:
    # A. Sparse local archival trace: 3 verified, 2 partial, 7 omitted (defaulting to UNOBSERVED_MISSING)
    sparse_local = CaseFeatureVector(
        scale_stratum=ScaleAndScopeStratum.NEIGHBORHOOD_OR_TRANSIT_MICRO_SETTING,
        harm_mechanisms=(
            HarmAndMechanismCategory.PROPERTY_ARSON_VANDALISM_OR_SACRED_SITE_DESECRATION,
        ),
        primary_setting_domain=SettingDomain.SMALL_BUSINESS_OR_SERVICE_WORKPLACE,
        legal_track_posture=LegalTrackPosture.UNSOLVED_OR_NO_ARREST_RECORDED,
        media_salience_tier=MediaSalienceTier.S1_LOCAL_OR_ETHNIC_PRESS_ONLY,
        missingness_regime=MissingnessAndRedactionRegime.SPARSE_SURVIVING_ARCHIVAL_TRACE,
        capture_channels=(CaptureChannel.CONTEMPORANEOUS_PERIODICAL_PRESS,),
        field_observability={
            "temporal_anchor": FieldObservabilityStatus.OBSERVED_VERIFIED,
            "spatial_anchor": FieldObservabilityStatus.OBSERVED_VERIFIED,
            "harm_mechanism": FieldObservabilityStatus.OBSERVED_VERIFIED,
            "affected_persons_or_community": FieldObservabilityStatus.OBSERVED_PARTIAL_OR_UNCERTAIN,
            "primary_verbatim_quote": FieldObservabilityStatus.OBSERVED_PARTIAL_OR_UNCERTAIN,
        },
        affected_persons_lower=1,
        scope_and_completeness_note="Single four-line ethnic newspaper notice; police blotter lost.",
    )
    m_sparse = sparse_local.compute_metrics()
    assert len(m_sparse.normalized_observability) == 12
    assert m_sparse.observed_verified_count == 3
    assert m_sparse.observed_partial_count == 2
    assert m_sparse.unobserved_missing_count == 7
    assert m_sparse.redacted_count == 0
    assert m_sparse.not_applicable_count == 0
    assert m_sparse.applicable_unredacted_denominator == 12
    # (3 + 0.5 * 2) / 12 = 4 / 12 = 0.333333
    assert m_sparse.observed_dimension_ratio == pytest.approx(4.0 / 12.0, abs=1e-6)
    # 7 * 1.0 + 2 * 0.5 = 8.0 bits
    assert m_sparse.record_uncertainty_entropy_bits == pytest.approx(8.0, abs=1e-6)
    assert m_sparse.capture_signature == "001000"

    # B. Lawful minor-redacted R3 contemporary transit case:
    # 8 OBSERVED_VERIFIED, 3 REDACTED_BY_LAW_OR_ETHICS (juvenile respondent & living survivor PII),
    # 1 NOT_APPLICABLE -> denominator = 12 - 3 - 1 = 8, ratio = 8 / 8 = 1.0, entropy = 0.0 bits!
    redacted_r3_minor = CaseFeatureVector(
        scale_stratum=ScaleAndScopeStratum.NEIGHBORHOOD_OR_TRANSIT_MICRO_SETTING,
        harm_mechanisms=(
            HarmAndMechanismCategory.NON_LETHAL_BODILY_ASSAULT_OR_BATTERY,
            HarmAndMechanismCategory.VERBAL_HARASSMENT_THREAT_OR_INTIMIDATION,
        ),
        primary_setting_domain=SettingDomain.PUBLIC_TRANSIT_OR_CORRIDOR,
        actor_categories=(
            InstitutionalActorCategory.PRIVATE_INDIVIDUAL_OR_SMALL_GROUP,
            InstitutionalActorCategory.STATE_OR_JUVENILE_COURT,
        ),
        legal_track_posture=LegalTrackPosture.CRIMINAL_CHARGED_WITHOUT_BIAS_ENHANCEMENT,
        media_salience_tier=MediaSalienceTier.S2_REGIONAL_MULTI_OUTLET,
        missingness_regime=MissingnessAndRedactionRegime.STATUTORY_JUVENILE_OR_LIVING_PERSON_REDACTION,
        capture_channels=(
            CaptureChannel.JUDICIAL_OR_COURT_RECORD,
            CaptureChannel.POLICE_OR_ADMINISTRATIVE_LEDGER,
            CaptureChannel.CONTEMPORANEOUS_PERIODICAL_PRESS,
        ),
        field_observability={
            "temporal_anchor": FieldObservabilityStatus.OBSERVED_VERIFIED,
            "spatial_anchor": FieldObservabilityStatus.REDACTED_BY_LAW_OR_ETHICS,
            "affected_persons_or_community": FieldObservabilityStatus.REDACTED_BY_LAW_OR_ETHICS,
            "harm_mechanism": FieldObservabilityStatus.OBSERVED_VERIFIED,
            "setting_domain": FieldObservabilityStatus.OBSERVED_VERIFIED,
            "actor_profile": FieldObservabilityStatus.REDACTED_BY_LAW_OR_ETHICS,
            "official_response": FieldObservabilityStatus.OBSERVED_VERIFIED,
            "legal_disposition": FieldObservabilityStatus.OBSERVED_VERIFIED,
            "motive_evidence": FieldObservabilityStatus.OBSERVED_VERIFIED,
            "primary_verbatim_quote": FieldObservabilityStatus.OBSERVED_VERIFIED,
            "independent_corroboration": FieldObservabilityStatus.OBSERVED_VERIFIED,
            "quantitative_context": FieldObservabilityStatus.NOT_APPLICABLE,
        },
        affected_persons_lower=1,
        affected_persons_upper=1,
        scope_and_completeness_note=(
            "Juvenile transit docket sealed by state statute; survivor identity and exact station "
            "platform camera coordinates redacted by law without penalizing completeness."
        ),
    )
    m_r3 = redacted_r3_minor.compute_metrics()
    assert m_r3.redacted_count == 3
    assert m_r3.not_applicable_count == 1
    assert m_r3.unobserved_missing_count == 0
    assert m_r3.applicable_unredacted_denominator == 8
    assert m_r3.observed_dimension_ratio == 1.0
    assert m_r3.record_uncertainty_entropy_bits == 0.0
    assert m_r3.capture_signature == "111000"

    # C. Fully observed landmark case: 12/12 OBSERVED_VERIFIED across all 6 channels
    full_landmark = CaseFeatureVector(
        scale_stratum=ScaleAndScopeStratum.MUNICIPAL_OR_COUNTY_EPISODE,
        harm_mechanisms=(
            HarmAndMechanismCategory.MUNICIPAL_LICENSING_ZONING_OR_HOUSING_EXCLUSION,
        ),
        primary_setting_domain=SettingDomain.SMALL_BUSINESS_OR_SERVICE_WORKPLACE,
        actor_categories=(
            InstitutionalActorCategory.MUNICIPAL_COUNCIL_OR_LICENSING_BOARD,
            InstitutionalActorCategory.FEDERAL_APPELLATE_OR_SUPREME_COURT,
        ),
        legal_track_posture=LegalTrackPosture.CIVIL_CONSTITUTIONAL_OR_ADMINISTRATIVE_ADJUDICATION,
        media_salience_tier=MediaSalienceTier.S3_NATIONAL_OR_LANDMARK_SALIENCE,
        missingness_regime=MissingnessAndRedactionRegime.FULLY_OBSERVED_PUBLIC_RECORD,
        capture_channels=CANONICAL_CAPTURE_CHANNEL_ORDER,
        field_observability=dict.fromkeys(
            CANONICAL_CASE_OBSERVABILITY_SLOTS,
            FieldObservabilityStatus.OBSERVED_VERIFIED,
        ),
        affected_persons_lower=200,
        affected_persons_upper=200,
        scope_and_completeness_note="All 12 canonical observability dimensions verified.",
    )
    m_full = full_landmark.compute_metrics()
    assert m_full.applicable_unredacted_denominator == 12
    assert m_full.observed_dimension_ratio == 1.0
    assert m_full.record_uncertainty_entropy_bits == 0.0
    assert m_full.capture_signature == "111111"


# ===========================================================================
# 3. CORPUS STRATIFICATION, HEADLINE-BIAS DETECTION & MSE DARK-FIGURE PIPELINE
# ===========================================================================


def test_stratification_summary_headline_bias_warning_and_mse_capture_recapture() -> None:
    def _make_vec(
        scale: ScaleAndScopeStratum,
        salience: MediaSalienceTier,
        harm: HarmAndMechanismCategory,
        channels: tuple[CaptureChannel, ...],
    ) -> CaseFeatureVector:
        return CaseFeatureVector(
            scale_stratum=scale,
            harm_mechanisms=(harm,),
            primary_setting_domain=SettingDomain.STREET_OR_PUBLIC_SPACE,
            legal_track_posture=LegalTrackPosture.PRE_STATUTORY_ERA_NO_HATE_CRIME_LAW,
            media_salience_tier=salience,
            missingness_regime=MissingnessAndRedactionRegime.SPARSE_SURVIVING_ARCHIVAL_TRACE,
            capture_channels=channels,
            field_observability={
                "temporal_anchor": FieldObservabilityStatus.OBSERVED_VERIFIED,
                "spatial_anchor": FieldObservabilityStatus.OBSERVED_VERIFIED,
                "harm_mechanism": FieldObservabilityStatus.OBSERVED_VERIFIED,
            },
            scope_and_completeness_note="Synthetic stratification calibration vector.",
        )

    # 1. Headline-biased corpus: 5/6 = 83.3% S3 landmark cases -> triggers headline_bias_warning!
    biased_vectors = [
        _make_vec(
            ScaleAndScopeStratum.MUNICIPAL_OR_COUNTY_EPISODE,
            MediaSalienceTier.S3_NATIONAL_OR_LANDMARK_SALIENCE,
            HarmAndMechanismCategory.LETHAL_INTERPERSONAL_OR_COLLECTIVE_VIOLENCE,
            (CaptureChannel.JUDICIAL_OR_COURT_RECORD, CaptureChannel.CONTEMPORANEOUS_PERIODICAL_PRESS),
        )
        for _ in range(5)
    ] + [
        _make_vec(
            ScaleAndScopeStratum.INDIVIDUAL_OR_HOUSEHOLD_INCIDENT,
            MediaSalienceTier.S1_LOCAL_OR_ETHNIC_PRESS_ONLY,
            HarmAndMechanismCategory.NON_LETHAL_BODILY_ASSAULT_OR_BATTERY,
            (CaptureChannel.CONTEMPORANEOUS_PERIODICAL_PRESS,),
        )
    ]
    biased_summary = summarize_case_feature_vectors(biased_vectors)
    assert biased_summary.total_cases == 6
    assert biased_summary.s3_landmark_share == pytest.approx(5.0 / 6.0, abs=1e-6)
    assert biased_summary.headline_bias_warning is True
    assert biased_summary.non_lethal_case_share == pytest.approx(1.0 / 6.0, abs=1e-6)
    assert (
        biased_summary.scale_by_salience_contingency[
            ScaleAndScopeStratum.MUNICIPAL_OR_COUNTY_EPISODE.value
        ][MediaSalienceTier.S3_NATIONAL_OR_LANDMARK_SALIENCE.value]
        == 5
    )

    # 2. Balanced multi-stratum corpus across all 6 scale strata & all 4 salience tiers
    c1 = CaptureChannel.JUDICIAL_OR_COURT_RECORD
    c2 = CaptureChannel.CONTEMPORANEOUS_PERIODICAL_PRESS
    c3 = CaptureChannel.CIVIL_RIGHTS_ORG_OR_COMMUNITY_INTAKE

    capture_histories = (
        [(c1,)] * 6
        + [(c2,)] * 8
        + [(c3,)] * 5
        + [(c1, c2)] * 4
        + [(c1, c3)] * 3
        + [(c2, c3)] * 4
        + [(c1, c2, c3)] * 3
        + [(CaptureChannel.RETROSPECTIVE_ORAL_HISTORY_OR_MONOGRAPH,)] * 3
    )
    strata_cycle = tuple(ScaleAndScopeStratum)
    salience_cycle = tuple(MediaSalienceTier)
    balanced_vectors = [
        _make_vec(
            strata_cycle[idx % len(strata_cycle)],
            salience_cycle[idx % len(salience_cycle)],
            HarmAndMechanismCategory.MUNICIPAL_LICENSING_ZONING_OR_HOUSING_EXCLUSION,
            chans,
        )
        for idx, chans in enumerate(capture_histories)
    ]
    bal_summary = summarize_case_feature_vectors(balanced_vectors)
    assert bal_summary.total_cases == 36
    assert bal_summary.scale_stratum_shannon_evenness == pytest.approx(1.0, abs=1e-6)
    assert bal_summary.scale_stratum_hhi == pytest.approx(1.0 / 6.0, abs=1e-6)
    assert bal_summary.media_salience_shannon_evenness == pytest.approx(1.0, abs=1e-6)
    assert bal_summary.media_salience_hhi == pytest.approx(0.25, abs=1e-6)
    assert bal_summary.s3_landmark_share == pytest.approx(0.25, abs=1e-6)
    assert bal_summary.headline_bias_warning is False
    assert bal_summary.non_lethal_case_share == 1.0

    # 3. Extract K=2 and K=3 binary capture matrices (excluding the 3 oral-history-only rows
    # that are (0, 0, 0) wrt [c1, c2, c3]) and pipe directly into estimate_mse_dark_figure!
    mat_k2 = extract_mse_capture_matrix(balanced_vectors, (c1, c2))
    assert all(len(row) == 2 and any(row) for row in mat_k2)
    mse_k2 = estimate_mse_dark_figure(incident_matrix=mat_k2)
    assert mse_k2.num_lists == 2
    assert mse_k2.n_observed == float(len(mat_k2))
    assert mse_k2.dark_figure_estimate > 0.0
    assert mse_k2.total_prevalence_estimate > mse_k2.n_observed

    mat_k3 = extract_mse_capture_matrix(balanced_vectors, (c1, c2, c3))
    assert len(mat_k3) == 33
    assert all(len(row) == 3 and any(row) for row in mat_k3)
    mse_k3 = estimate_mse_dark_figure(incident_matrix=mat_k3)
    assert mse_k3.num_lists == 3
    assert mse_k3.n_observed == 33.0
    assert mse_k3.dark_figure_estimate > 0.0
    assert mse_k3.ci_lower >= mse_k3.n_observed

    # Invalid K or duplicate channels rejected
    with pytest.raises(ValueError, match="requires K in"):
        extract_mse_capture_matrix(balanced_vectors, (c1,))
    with pytest.raises(ValueError, match="distinct CaptureChannels"):
        extract_mse_capture_matrix(balanced_vectors, (c1, c1))


# ===========================================================================
# 4. FOUNDATIONAL MULTI-COMMUNITY CORPUS CASE PROFILES & MSE INTEGRATION
# ===========================================================================


def test_foundational_corpus_populates_stratified_case_profiles_idempotently(
    db_and_cas: tuple[sessionmaker[Session], ContentAddressedStore],
) -> None:
    session_factory, cas = db_and_cas
    with session_factory() as session:
        load_foundational_public_domain_corpus(session, cas)
        session.commit()

        profiles_first = session.scalars(select(CaseClassificationProfile)).all()
        assert len(profiles_first) >= 15

        # Idempotent second run produces zero duplicate CaseClassificationProfile rows
        load_foundational_public_domain_corpus(session, cas)
        session.commit()
        profiles_second = session.scalars(select(CaseClassificationProfile)).all()
        assert len(profiles_second) == len(profiles_first)

        # Verify Yick Wo municipal licensing classification and Vincent Chin split multi-track posture
        yick_wo_ent = session.scalar(
            select(Entity).where(Entity.canonical_label.like("Yick Wo v. Hopkins%"))
        )
        chin_ent = session.scalar(
            select(Entity).where(Entity.canonical_label.like("%Vincent Chin%"))
        )
        assert yick_wo_ent is not None and chin_ent is not None

        yick_wo_cp = session.scalar(
            select(CaseClassificationProfile).where(
                CaseClassificationProfile.event_entity_id == yick_wo_ent.id
            )
        )
        chin_cp = session.scalar(
            select(CaseClassificationProfile).where(
                CaseClassificationProfile.event_entity_id == chin_ent.id
            )
        )
        assert yick_wo_cp is not None
        assert (
            HarmAndMechanismCategory.MUNICIPAL_LICENSING_ZONING_OR_HOUSING_EXCLUSION.value
            in yick_wo_cp.harm_mechanisms_json
        )
        assert chin_cp is not None
        assert (
            chin_cp.legal_track_posture
            == LegalTrackPosture.SPLIT_MULTI_TRACK_OR_MULTI_JURISDICTION.value
        )

        # Corpus stratification summary confirms balanced multi-tier coverage without headline bias
        corpus_summary = summarize_case_profiles(profiles_second)
        assert corpus_summary.total_cases == len(profiles_second)
        assert corpus_summary.headline_bias_warning is False
        assert corpus_summary.non_lethal_case_share > 0.50
        assert corpus_summary.scale_stratum_shannon_evenness > 0.85
        assert corpus_summary.media_salience_shannon_evenness > 0.85

        # Pipe foundational corpus capture channels directly into two-list Chapman MSE
        foundational_vecs = [CaseFeatureVector.from_orm_profile(p) for p in profiles_second]
        corpus_k2 = extract_mse_capture_matrix(
            foundational_vecs,
            (
                CaptureChannel.JUDICIAL_OR_COURT_RECORD,
                CaptureChannel.CONTEMPORANEOUS_PERIODICAL_PRESS,
            ),
        )
        corpus_mse = estimate_mse_dark_figure(incident_matrix=corpus_k2)
        assert corpus_mse.n_observed == float(len(corpus_k2))
        assert corpus_mse.total_prevalence_estimate >= corpus_mse.n_observed


# ===========================================================================
# 5. DECLARATIVE YAML MANIFEST EXTENSIONS, R3 MINOR-DOXXING GUARD & DATASETS
# ===========================================================================


def test_declarative_yaml_manifest_case_profiles_r3_envelopes_and_statistical_datasets(
    db_and_cas: tuple[sessionmaker[Session], ContentAddressedStore],
    tmp_path: Path,
) -> None:
    session_factory, cas = db_and_cas

    with session_factory() as session:
        # Pre-seed an external historical entity to test `external_entity_canonical_label` linking
        external_ent = Entity(
            id=new_uuid7(),
            ark_id=mint_ark(ArkObjectKind.ENTITY, "external-tape-v-hurley-1885"),
            entity_type="COURT_CASE",
            canonical_label="Tape v. Hurley, 66 Cal. 473 (1885)",
            description="California Supreme Court ruling affirming Mamie Tape's right to public school access.",
            risk_tier=RiskTier.R0_PUBLIC_ARCHIVAL.value,
        )
        session.add(external_ent)
        session.commit()

        manifest_dict: dict[str, Any] = {
            "manifest_slug": "stratified-case-taxonomy-and-panel-test",
            "manifest_version": "2026.12.1",
            "title": "Stratified Local/R3 Case Profiles & Municipal Reporting Panel Manifest",
            "description": "Tests declarative ingestion of case_profiles, r3_case_envelopes, and statistical_datasets.",
            "entities": [
                {
                    "key": "r3_transit_juvenile_case_2024",
                    "canonical_label": "2024 Municipal Transit Corridor Redacted Juvenile Docket Exemplar",
                    "entity_type": "CONTEMPORARY_CASE",
                    "description": "Public municipal summary of adjudicated transit assault with juvenile & victim redaction.",
                    "risk_tier": "R3_LIVING_PERSON_OR_ACTIVE_LEGAL",
                }
            ],
            "case_profiles": [
                {
                    "key": "cp_r3_transit_2024",
                    "event_entity_key": "r3_transit_juvenile_case_2024",
                    "scale_stratum": "NEIGHBORHOOD_OR_TRANSIT_MICRO_SETTING",
                    "harm_mechanisms": [
                        "NON_LETHAL_BODILY_ASSAULT_OR_BATTERY",
                        "VERBAL_HARASSMENT_THREAT_OR_INTIMIDATION",
                    ],
                    "primary_setting_domain": "PUBLIC_TRANSIT_OR_CORRIDOR",
                    "actor_categories": [
                        "PRIVATE_INDIVIDUAL_OR_SMALL_GROUP",
                        "STATE_OR_JUVENILE_COURT",
                    ],
                    "legal_track_posture": "CRIMINAL_CHARGED_WITHOUT_BIAS_ENHANCEMENT",
                    "media_salience_tier": "S1_LOCAL_OR_ETHNIC_PRESS_ONLY",
                    "missingness_regime": "STATUTORY_JUVENILE_OR_LIVING_PERSON_REDACTION",
                    "capture_channels": [
                        "JUDICIAL_OR_COURT_RECORD",
                        "POLICE_OR_ADMINISTRATIVE_LEDGER",
                    ],
                    "field_observability": {
                        "temporal_anchor": "OBSERVED_VERIFIED",
                        "spatial_anchor": "REDACTED_BY_LAW_OR_ETHICS",
                        "affected_persons_or_community": "REDACTED_BY_LAW_OR_ETHICS",
                        "harm_mechanism": "OBSERVED_VERIFIED",
                        "setting_domain": "OBSERVED_VERIFIED",
                        "actor_profile": "REDACTED_BY_LAW_OR_ETHICS",
                        "official_response": "OBSERVED_VERIFIED",
                        "legal_disposition": "OBSERVED_VERIFIED",
                        "motive_evidence": "OBSERVED_PARTIAL_OR_UNCERTAIN",
                        "primary_verbatim_quote": "NOT_APPLICABLE",
                        "independent_corroboration": "OBSERVED_VERIFIED",
                        "quantitative_context": "NOT_APPLICABLE",
                    },
                    "affected_persons_lower": 1,
                    "affected_persons_upper": 1,
                    "scope_and_completeness_note": (
                        "Juvenile respondent and survivor PII redacted pursuant to state juvenile code."
                    ),
                },
                {
                    "key": "cp_external_tape_v_hurley",
                    "external_entity_canonical_label": "Tape v. Hurley, 66 Cal. 473 (1885)",
                    "scale_stratum": "INDIVIDUAL_OR_HOUSEHOLD_INCIDENT",
                    "harm_mechanisms": ["EDUCATIONAL_OR_PUBLIC_ACCOMMODATION_SEGREGATION"],
                    "primary_setting_domain": "SCHOOL_OR_CAMPUS",
                    "actor_categories": [
                        "MUNICIPAL_COUNCIL_OR_LICENSING_BOARD",
                        "STATE_OR_JUVENILE_COURT",
                    ],
                    "legal_track_posture": "CIVIL_CONSTITUTIONAL_OR_ADMINISTRATIVE_ADJUDICATION",
                    "media_salience_tier": "S2_REGIONAL_MULTI_OUTLET",
                    "missingness_regime": "FULLY_OBSERVED_PUBLIC_RECORD",
                    "capture_channels": [
                        "JUDICIAL_OR_COURT_RECORD",
                        "CONTEMPORANEOUS_PERIODICAL_PRESS",
                    ],
                    "field_observability": dict.fromkeys(
                        CANONICAL_CASE_OBSERVABILITY_SLOTS,
                        "OBSERVED_VERIFIED",
                    ),
                    "affected_persons_lower": 1,
                    "affected_persons_upper": 1,
                    "scope_and_completeness_note": "Published California Supreme Court appellate opinion.",
                },
            ],
            "r3_case_envelopes": [
                {
                    "key": "r3_env_transit_2024",
                    "event_entity_key": "r3_transit_juvenile_case_2024",
                    "documented_event_summary": (
                        "Public transit agency and juvenile court disposition summary documenting "
                        "non-lethal assault at municipal transit hub; all minor respondent and "
                        "private survivor identifiers redacted."
                    ),
                    "official_charges": [
                        {
                            "count": 1,
                            "offense": "Aggravated Battery on Public Transit",
                            "juvenile_proceeding": True,
                            "is_minor_respondent": True,
                            "respondent_designation": "Juvenile Respondent [SEALED]",
                        }
                    ],
                    "alleged_motives": [
                        {
                            "alleged_bias_category": "Anti-Asian Verbal Slurs Reported by Transit Witness",
                            "asserted_by": "Municipal Transit Police Incident Summary (Witness Redacted)",
                        }
                    ],
                    "adjudicated_findings": [
                        {
                            "forum": "County Juvenile Court",
                            "outcome": "CONVICTED_BASE_OFFENSE_ONLY",
                            "bias_enhancement_sustained": False,
                            "verified": True,
                        }
                    ],
                    "bias_motive_established_in_law": False,
                    "private_living_persons_redacted": True,
                    "disposition_verified_edtf": "2024-11",
                }
            ],
            "statistical_datasets": [
                {
                    "slug": "municipal-transit-corridor-audit-panel",
                    "version": "2026.12",
                    "title": "Municipal Transit Bias-Reporting Audit Panel (2020-2023)",
                    "unit_of_analysis": "corridor-year",
                    "universe_definition": "Four audited municipal transit districts (2020-2023).",
                    "denominator_methodology": "Annual Census commuter exposure denominator (`population`).",
                    "temporal_coverage_edtf": "2020/2023",
                    "geographic_scope": "Selected U.S. Metropolitan Transit Districts",
                    "source_modality": "ADMINISTRATIVE_POLICE",
                    "missingness_regime": "MAR",
                    "population_cols": ["population"],
                    "count_cols": ["count"],
                    "boundary_harmonized": True,
                    "denominator_harmonized": True,
                    "source_uri": "https://www.archives.gov/research/transit-reporting-audit-2026.json",
                    "rows": [
                        {"unit_id": "MUNI_A_2022", "year": 2022, "population": 420000.0, "count": 9},
                        {"unit_id": "MUNI_B_2022", "year": 2022, "population": 185000.0, "count": 3},
                        {"unit_id": "MUNI_C_2022", "year": 2022, "population": 95000.0, "count": 1},
                        {"unit_id": "MUNI_D_2022", "year": 2022, "population": 610000.0, "count": 14},
                    ],
                }
            ],
        }

        yaml_path = tmp_path / "stratified_manifest.yaml"
        yaml_path.write_text(yaml.safe_dump(manifest_dict, sort_keys=False), encoding="utf-8")
        parsed_manifest = load_manifest_file(yaml_path)

        # Dry run performs zero DB mutations
        dry_rep = execute_batch_manifest(session, cas, parsed_manifest, dry_run=True)
        assert dry_rep.dry_run is True
        assert dry_rep.total_items == 5
        assert dry_rep.counts_by_kind["case_profiles"] == 2
        assert dry_rep.counts_by_kind["r3_case_envelopes"] == 1
        assert dry_rep.counts_by_kind["statistical_datasets"] == 1
        assert session.scalar(select(func.count()).select_from(CaseClassificationProfile)) == 0
        assert session.scalar(select(func.count()).select_from(StatisticalDataset)) == 0

        # Execute first pass
        rep1 = execute_batch_manifest(session, cas, yaml_path)
        session.commit()
        assert rep1.ingested_count == 5
        assert rep1.skipped_idempotent_count == 0
        assert rep1.counts_by_kind["case_profiles"] == 2
        assert rep1.counts_by_kind["r3_case_envelopes"] == 1
        assert rep1.counts_by_kind["statistical_datasets"] == 1
        assert "case_profile:cp_r3_transit_2024" in rep1.minted_arks_by_item_key
        assert "case_profile:cp_external_tape_v_hurley" in rep1.minted_arks_by_item_key
        assert "r3_envelope:r3_env_transit_2024" in rep1.minted_arks_by_item_key
        assert "dataset:municipal-transit-corridor-audit-panel:2026.12" in rep1.minted_arks_by_item_key

        # Verify persisted R3 case profile does not penalize lawful redaction (3 redacted + 2 N/A -> denom 7)
        # 6 verified + 1 partial -> (6 + 0.5) / 7 = 6.5 / 7 = 0.928571
        r3_cp = session.scalar(
            select(CaseClassificationProfile).where(
                CaseClassificationProfile.ark_id
                == rep1.minted_arks_by_item_key["case_profile:cp_r3_transit_2024"]
            )
        )
        assert r3_cp is not None
        assert r3_cp.redacted_dimension_count == 3
        assert r3_cp.unobserved_dimension_count == 0
        assert r3_cp.observed_dimension_ratio == pytest.approx(6.5 / 7.0, abs=1e-6)
        assert r3_cp.record_uncertainty_entropy_bits == pytest.approx(0.5, abs=1e-6)

        # Verify persisted StatisticalDataset works end-to-end with AnalyticalRun (EBShrinkage)
        ingested_ds = session.scalar(
            select(StatisticalDataset).where(
                StatisticalDataset.slug == "municipal-transit-corridor-audit-panel"
            )
        )
        assert ingested_ds is not None and ingested_ds.row_count == 4
        eb_run = execute_analytical_run(
            session,
            cas,
            AnalyticalSpec(
                dataset_id=ingested_ds.id,
                research_question="Stabilize corridor per-capita audit rates via Empirical Bayes shrinkage.",
                unit_of_analysis="corridor-year",
                estimand_label="Clayton-Kaldor Stabilized Corridor Rates",
                method_config=EBShrinkageConfig(),
            ),
        )
        assert len(eb_run.estimates_json["units"]) == 4

        # Execute second pass -> 100% idempotent checkpoint skip
        rep2 = execute_batch_manifest(session, cas, yaml_path, resume=True)
        assert rep2.ingested_count == 0
        assert rep2.skipped_idempotent_count == 5
        assert session.scalar(select(func.count()).select_from(CaseClassificationProfile)) == 2
        assert session.scalar(select(func.count()).select_from(R3ContemporaryCaseEnvelope)) == 1
        assert session.scalar(select(func.count()).select_from(StatisticalDataset)) == 1
        assert session.scalar(select(func.count()).select_from(BatchIngestionCheckpoint)) == 5

        # Mutating an already-checkpointed case_profile without bumping manifest_version is rejected
        tampered_dict: dict[str, Any] = dict(manifest_dict)
        tampered_cp0: dict[str, Any] = dict(manifest_dict["case_profiles"][0])
        tampered_cp0["affected_persons_upper"] = 99
        tampered_dict["case_profiles"] = [
            tampered_cp0,
            manifest_dict["case_profiles"][1],
        ]
        tampered_manifest = BatchCollectionManifest.model_validate(tampered_dict)
        with pytest.raises(BatchManifestValidationError, match="Immutable checkpoint violation"):
            execute_batch_manifest(session, cas, tampered_manifest, resume=True)


def test_r3_manifest_firewall_rejects_unredacted_living_persons_and_minor_doxxing() -> None:
    base_entity = {
        "key": "r3_case_1",
        "canonical_label": "Redacted Contemporary Case 1",
        "entity_type": "CONTEMPORARY_CASE",
        "description": "Test R3 entity",
        "risk_tier": "R3_LIVING_PERSON_OR_ACTIVE_LEGAL",
    }

    # 1. private_living_persons_redacted=False -> R3FirewallViolationError
    with pytest.raises(R3FirewallViolationError, match="private_living_persons_redacted=True"):
        BatchCollectionManifest.model_validate(
            {
                "manifest_slug": "bad-r3-unredacted",
                "manifest_version": "1.0",
                "title": "Invalid R3",
                "description": "Unredacted living private person test",
                "entities": [base_entity],
                "r3_case_envelopes": [
                    {
                        "key": "env_bad_redaction",
                        "event_entity_key": "r3_case_1",
                        "documented_event_summary": "Summary text",
                        "private_living_persons_redacted": False,
                    }
                ],
            }
        )

    # 2. Juvenile / minor respondent doxxing (`is_minor_respondent: True` + `full_legal_name`)
    for flag_key, pii_key in (
        ("is_minor_respondent", "full_legal_name"),
        ("juvenile_proceeding", "suspect_name"),
    ):
        with pytest.raises(R3FirewallViolationError, match="Minor-respondent doxxing violation"):
            BatchCollectionManifest.model_validate(
                {
                    "manifest_slug": "bad-r3-minor-doxxing",
                    "manifest_version": "1.0",
                    "title": "Invalid Minor PII",
                    "description": "Minor respondent PII must be rejected",
                    "entities": [base_entity],
                    "r3_case_envelopes": [
                        {
                            "key": "env_minor_doxx",
                            "event_entity_key": "r3_case_1",
                            "documented_event_summary": "Juvenile proceeding summary",
                            "official_charges": [
                                {
                                    "offense": "Assault",
                                    flag_key: True,
                                    pii_key: "Unredacted Minor Name",
                                }
                            ],
                            "private_living_persons_redacted": True,
                        }
                    ],
                }
            )


# ===========================================================================
# 6. ARK RESOLUTION OF CASE CLASSIFICATION PROFILES & ALEMBIC MIGRATION 0004
# ===========================================================================


def test_ark_resolution_of_case_classification_profile_and_stewardship_gates(
    db_and_cas: tuple[sessionmaker[Session], ContentAddressedStore],
) -> None:
    assert any(
        kind == ArkObjectKind.CASE_PROFILE and model_cls is CaseClassificationProfile
        for kind, model_cls, _label in _ARK_MODEL_SPECS
    )

    session_factory, _cas = db_and_cas
    with session_factory() as session:
        session.add(
            CommunityStewardshipPolicy(
                community_slug="restricted-protocol-test",
                community_name="Restricted Cultural Protocol Stewards",
                access_level="COMMUNITY_STEWARD_GATED",
                require_trauma_content_gate=True,
                required_attribution_notice="Steward-gated case profile attribution.",
            )
        )
        ent = Entity(
            id=new_uuid7(),
            ark_id=mint_ark(ArkObjectKind.ENTITY, "yick-wo-profile-test"),
            entity_type="COURT_CASE",
            canonical_label="Yick Wo v. Hopkins, 118 U.S. 356 (1886)",
            description="Municipal laundry licensing equal-protection landmark.",
        )
        session.add(ent)
        session.flush()

        vec = CaseFeatureVector(
            scale_stratum=ScaleAndScopeStratum.MUNICIPAL_OR_COUNTY_EPISODE,
            harm_mechanisms=(
                HarmAndMechanismCategory.MUNICIPAL_LICENSING_ZONING_OR_HOUSING_EXCLUSION,
            ),
            primary_setting_domain=SettingDomain.SMALL_BUSINESS_OR_SERVICE_WORKPLACE,
            actor_categories=(InstitutionalActorCategory.MUNICIPAL_COUNCIL_OR_LICENSING_BOARD,),
            legal_track_posture=LegalTrackPosture.CIVIL_CONSTITUTIONAL_OR_ADMINISTRATIVE_ADJUDICATION,
            media_salience_tier=MediaSalienceTier.S3_NATIONAL_OR_LANDMARK_SALIENCE,
            missingness_regime=MissingnessAndRedactionRegime.FULLY_OBSERVED_PUBLIC_RECORD,
            capture_channels=(CaptureChannel.JUDICIAL_OR_COURT_RECORD,),
            field_observability=dict.fromkeys(
                CANONICAL_CASE_OBSERVABILITY_SLOTS,
                FieldObservabilityStatus.OBSERVED_VERIFIED,
            ),
            affected_persons_lower=200,
            affected_persons_upper=200,
            scope_and_completeness_note="Complete Supreme Court record.",
        )
        cp = upsert_case_classification_profile(
            session,
            event_entity_id=ent.id,
            feature_vector=vec,
        )
        assert cp.ark_id.startswith("ark:/99999/sond/cp/")

        # 1. Resolve via resolve_ark_record (JSON default + HTML + BibTeX + FAIR Signposting Linkset)
        resolved_json = resolve_ark_record(session, cp.ark_id)
        assert resolved_json.status_code == 200
        assert resolved_json.ark_id == cp.ark_id
        assert resolved_json.media_type == "application/json"
        assert isinstance(resolved_json.body, dict)
        assert resolved_json.body["content_sha256"] == cp.canonical_sha256
        assert 'rel="cite-as"' in resolved_json.headers["Link"]

        resolved_html = resolve_ark_representation(
            session,
            ark_id=cp.ark_id,
            format_override="html",
        )
        assert resolved_html.status_code == 200
        assert resolved_html.media_type == "text/html"
        assert isinstance(resolved_html.body, str)
        assert "Yick Wo v. Hopkins" in resolved_html.body

        bundle = generate_citation_bundle(session, ark_id=cp.ark_id)
        assert bundle["ark_id"] == cp.ark_id
        assert cp.canonical_sha256 in bundle["bibtex"]

        # 2. Steward-gated parent entity propagates Lattice-A 403 restriction to its CaseClassificationProfile
        gated_ent = Entity(
            id=new_uuid7(),
            ark_id=mint_ark(ArkObjectKind.ENTITY, "gated-case-entity"),
            entity_type="HISTORICAL_EVENT",
            canonical_label="Protocol-Restricted Community Record",
            risk_tier=RiskTier.R2_SENSITIVE_TRAUMA_OR_CULTURAL.value,
            stewardship_communities_json=["restricted-protocol-test"],
        )
        session.add(gated_ent)
        session.flush()
        gated_cp = upsert_case_classification_profile(
            session,
            event_entity_id=gated_ent.id,
            feature_vector=vec,
        )
        denied = resolve_ark_record(session, gated_cp.ark_id)
        assert denied.status_code == 403
        allowed = resolve_ark_record(
            session,
            gated_cp.ark_id,
            caller_communities=frozenset({"restricted-protocol-test"}),
            acknowledged_trauma_gate=True,
        )
        assert allowed.status_code == 200

        # 3. Production synthetic isolation guard blocks synthetic CaseClassificationProfile when allow_synthetic=False
        syn_ent = Entity(
            id=synthetic_uuid("syn-cp-ent"),
            ark_id=mint_ark(ArkObjectKind.ENTITY, "syn-cp-ent"),
            entity_type="HISTORICAL_EVENT",
            canonical_label="[SYNTHETIC] Calibration Event",
            is_synthetic=True,
        )
        session.add(syn_ent)
        session.flush()
        with pytest.raises(SyntheticLeakageError):
            upsert_case_classification_profile(
                session,
                event_entity_id=syn_ent.id,
                feature_vector=vec,
                is_synthetic=True,
                allow_synthetic=False,
            )
        syn_cp = upsert_case_classification_profile(
            session,
            event_entity_id=syn_ent.id,
            feature_vector=vec,
            is_synthetic=True,
            allow_synthetic=True,
        )
        with pytest.raises(SyntheticLeakageError):
            resolve_ark_record(session, syn_cp.ark_id, allow_synthetic=False)


def test_alembic_migration_0004_upgrade_and_downgrade_sqlite(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sqlite_path = tmp_path / "migration_0004_test.sqlite"
    sqlite_url = f"sqlite:///{sqlite_path}"
    monkeypatch.setenv("SONDERANCE_DATABASE_URL", sqlite_url)

    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(REPO_ROOT / "migrations"))
    cfg.attributes["configure_logger"] = False

    command.upgrade(cfg, "head")
    engine = build_engine(sqlite_url)
    try:
        tables_head = set(inspect(engine).get_table_names())
        assert "case_classification_profiles" in tables_head
        cols = {c["name"] for c in inspect(engine).get_columns("case_classification_profiles")}
        assert {
            "id",
            "ark_id",
            "event_entity_id",
            "scale_stratum",
            "primary_setting_domain",
            "legal_track_posture",
            "media_salience_tier",
            "missingness_regime",
            "harm_mechanisms_json",
            "actor_categories_json",
            "capture_channels_json",
            "capture_signature",
            "field_observability_json",
            "observed_dimension_ratio",
            "record_uncertainty_entropy_bits",
            "unobserved_dimension_count",
            "redacted_dimension_count",
            "affected_persons_lower",
            "affected_persons_upper",
            "scope_and_completeness_note",
            "canonical_sha256",
            "is_synthetic",
            "created_at",
            "updated_at",
        }.issubset(cols)

        # Downgrade 0004 -> 0003 drops case_classification_profiles cleanly
        command.downgrade(cfg, "0003_steward_attestations_and_crosswalks")
        assert "case_classification_profiles" not in set(inspect(engine).get_table_names())

        # Re-upgrade 0003 -> head (0004) recreates case_classification_profiles cleanly
        command.upgrade(cfg, "head")
        assert "case_classification_profiles" in set(inspect(engine).get_table_names())
    finally:
        engine.dispose()
