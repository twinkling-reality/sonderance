"""Unit & end-to-end tests for Public Understanding Contracts (`UnderstandingPlan` v1),
Zero-Hallucination Compiler/Verifier, and 30-Year "Pet Rock" Archival Edition Exporter.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from sonderance.config import Settings
from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.citations import (
    TombstoneReasonCode,
    execute_assertion_tombstone,
    execute_source_tombstone,
)
from sonderance.kernel.db import Base, build_engine, build_session_factory, init_fts5_if_sqlite
from sonderance.kernel.edtf import parse_edtf
from sonderance.kernel.epistemic import (
    AnalyticalEpistemicRung,
    ComprehensionMode,
    CorroborationProfile,
    EpistemicStateVector,
    EvidenceStance,
    EvidentiaryStatus,
    Polarity,
    PublicationState,
    RelationshipSemantics,
    RiskTier,
    SpatialPrecision,
)
from sonderance.kernel.ids import (
    ArkObjectKind,
    canonical_sha256,
    generate_record_salt,
    mint_ark,
    new_uuid7,
    salted_envelope_commitment,
    synthetic_uuid,
)
from sonderance.kernel.lineage import (
    propagate_stale_dependency,
    register_lineage_node,
)
from sonderance.kernel.models import (
    AnalyticalRun,
    Assertion,
    AssertionEvidenceLink,
    AssertionRevision,
    CommunityStewardshipPolicy,
    ConnectionHypothesisRecord,
    Entity,
    EntityAlias,
    EvidenceSpan,
    ForecastRegistration,
    HistoricalRelationship,
    LineageEdge,
    LineageNode,
    Place,
    PlaceLocation,
    SkosConcept,
    SourceArtifact,
    StatisticalDataset,
    SynthesisArtifact,
)
from sonderance.understanding import (
    RO_CRATE_1_2_CONTEXT,
    AnchoredTextRun,
    ArchivalIntegrityError,
    ChannelEncoding,
    DataBindingRef,
    DeterministicUnderstandingCompiler,
    DisclosureDepth,
    EpistemicBadge,
    EvidentiaryDisputeBlock,
    FreshnessStatus,
    GrammarVisualBlock,
    LineageFreshnessManifest,
    MetricTokenPointer,
    PlanVerificationError,
    QueryModality,
    RelationalSubgraphBlock,
    UncertaintySemantics,
    UnderstandingPlan,
    UnderstandingPlannerProtocol,
    UnderstandingQuery,
    export_archival_edition,
    resolve_understanding_plan,
    verify_archival_edition,
    verify_understanding_plan,
)

# ---------------------------------------------------------------------------
# FIXTURE HELPERS
# ---------------------------------------------------------------------------


def _seed_comprehensive_corpus(
    session: Session, cas: ContentAddressedStore
) -> dict[str, Any]:
    """Seed a realistic historical + econometric corpus alongside quarantined/tombstoned/synthetic records."""
    # 1. Stewardship policies (public attribution vs sacred embargo vs community gated)
    pol_open_attr = CommunityStewardshipPolicy(
        community_slug="rock-springs-descendants",
        community_name="Rock Springs Chinese Descendants Heritage Council",
        access_level="ATTRIBUTION_AND_WARNING_REQUIRED",
        require_trauma_content_gate=True,
        required_attribution_notice="Cite memorial archive with community historical context.",
    )
    pol_sacred = CommunityStewardshipPolicy(
        community_slug="sacred-protocol-council",
        community_name="Sacred Ceremonial Stewardship Council",
        access_level="EMBARGOED_OR_SACRED",
        require_trauma_content_gate=True,
        forbid_generative_training=True,
    )
    pol_gated = CommunityStewardshipPolicy(
        community_slug="steward-gated-oral",
        community_name="Community Steward Gated Oral Vault",
        access_level="COMMUNITY_STEWARD_GATED",
        require_trauma_content_gate=True,
    )
    session.add_all([pol_open_attr, pol_sacred, pol_gated])
    session.flush()

    # 2. SKOS-XL concept (with contemporary prefLabel + hidden historical slur)
    concept = SkosConcept(
        ark_id=mint_ark(ArkObjectKind.VOCAB, "chinese-miners-19c"),
        scheme_code="HISTORICAL_GROUPS",
        concept_slug="chinese-immigrant-miners",
        pref_label_en="19th-Century Chinese Immigrant Coal Miners",
        scope_note="Reparative controlled concept preserving primary searchability without slur facets.",
        labels_xl_json=[
            {
                "literal_form": "Chinese Laborers",
                "lexical_role": "HISTORICAL_ADMINISTRATIVE",
            },
            {
                "literal_form": "[historical-exonym-redacted-from-ui]",
                "lexical_role": "DEROGATORY_HISTORICAL_SLUR",
            },
        ],
    )
    session.add(concept)

    # 3. Places + Precision-graded PlaceLocations
    place_rs = Place(
        ark_id=mint_ark(ArkObjectKind.PLACE, "wy-rock-springs-chinatown"),
        canonical_name="Rock Springs Chinatown, Sweetwater County (Wyoming Territory)",
        feature_class="P",
    )
    session.add(place_rs)
    session.flush()

    loc_rs = PlaceLocation(
        place_id=place_rs.id,
        spatial_precision=SpatialPrecision.NEIGHBORHOOD_WARD_OR_CAMP_SECTOR.value,
        uncertainty_radius_meters=450.0,
        latitude=41.5875,
        longitude=-109.2029,
        valid_edtf="1875/1890",
        valid_min_start=parse_edtf("1875").min_start,
        valid_max_end=parse_edtf("1890").max_end,
    )
    session.add(loc_rs)

    # 4. Sources & EvidenceSpans (2 independent public chains + 1 statute under floor + 1 sacred + 1 tombstoned + 1 synthetic)
    src_consular_bytes = b"Consular memorial documenting 28 miners killed on September 2, 1885."
    consular_sha, consular_rel = cas.put_bytes(src_consular_bytes)
    rep_consular = parse_edtf("1885-11-18")
    src_consular = SourceArtifact(
        ark_id=mint_ark(ArkObjectKind.SOURCE, "qing-consular-1885"),
        uri="https://catalog.archives.gov/id/qing-note-1885",
        title="Qing Legation Diplomatic Note & Survivor Depositions (Nov 1885)",
        source_type="DIPLOMATIC_DISPATCH",
        holding_institution="US National Archives (NARA)",
        stewardship_communities_json=["rock-springs-descendants"],
        reported_edtf="1885-11-18",
        reported_min_ord=rep_consular.min_start,
        reported_max_ord=rep_consular.max_end,
        content_sha256=consular_sha,
        cas_relpath=consular_rel,
        raw_text=src_consular_bytes.decode("utf-8"),
    )

    src_inquest_bytes = b"Sweetwater County Coroner Jury report claiming identities of rioters unknown."
    inquest_sha, inquest_rel = cas.put_bytes(src_inquest_bytes)
    rep_inquest = parse_edtf("1885-09-05")
    src_inquest = SourceArtifact(
        ark_id=mint_ark(ArkObjectKind.SOURCE, "sweetwater-inquest-1885"),
        uri="https://wyostatearchives.gov/sweetwater-inquest-1885",
        title="Sweetwater County Coroner Inquest & Grand Jury Return (Sept 1885)",
        source_type="CORONER_DOCKET",
        holding_institution="Wyoming State Archives",
        reported_edtf="1885-09-05",
        reported_min_ord=rep_inquest.min_start,
        reported_max_ord=rep_inquest.max_end,
        content_sha256=inquest_sha,
        cas_relpath=inquest_rel,
        raw_text=src_inquest_bytes.decode("utf-8"),
    )

    src_statute_bytes = b"An Act to indemnify certain Chinese subjects for losses at Rock Springs (24 Stat. 418)."
    statute_sha, statute_rel = cas.put_bytes(src_statute_bytes)
    src_statute = SourceArtifact(
        ark_id=mint_ark(ArkObjectKind.SOURCE, "indemnity-act-1887"),
        uri="https://govinfo.gov/statute/24-stat-418",
        title="Diplomatic Indemnity Act of February 24, 1887 (24 Stat. 418)",
        source_type="STATUTE",
        holding_institution="US Congress",
        # Tagged with sacred policy to verify PUBLIC_HISTORICAL_ACCOUNTABILITY_FLOOR keeps statutes public!
        stewardship_communities_json=["sacred-protocol-council"],
        reported_edtf="1887-02-24",
        content_sha256=statute_sha,
        cas_relpath=statute_rel,
        raw_text=src_statute_bytes.decode("utf-8"),
    )

    src_sacred_bytes = b"Restricted ceremonial oral recording governed by TK SS."
    sacred_sha, sacred_rel = cas.put_bytes(src_sacred_bytes)
    src_sacred = SourceArtifact(
        ark_id=mint_ark(ArkObjectKind.SOURCE, "sacred-oral-1"),
        uri="https://community-vault.example/sacred-1",
        title="Restricted Ceremonial Oral History",
        source_type="ORAL_HISTORY",
        tk_bc_labels_json=["TK SS"],
        stewardship_communities_json=["sacred-protocol-council"],
        risk_tier=RiskTier.R2_SENSITIVE_TRAUMA_OR_CULTURAL.value,
        content_sha256=sacred_sha,
        cas_relpath=sacred_rel,
        raw_text=src_sacred_bytes.decode("utf-8"),
    )

    src_to_tombstone_bytes = b"Private survivor family letter withdrawn upon descendant request."
    tomb_src_sha, tomb_src_rel = cas.put_bytes(src_to_tombstone_bytes)
    src_tombstoned = SourceArtifact(
        ark_id=mint_ark(ArkObjectKind.SOURCE, "withdrawn-letter-1"),
        uri="https://archive.example/private-letter-1",
        title="Withdrawn Family Letter",
        source_type="MANUSCRIPT_LETTER",
        content_sha256=tomb_src_sha,
        cas_relpath=tomb_src_rel,
        raw_text=src_to_tombstone_bytes.decode("utf-8"),
    )

    syn_src_id = synthetic_uuid("syn-source-1")
    src_synthetic = SourceArtifact(
        id=syn_src_id,
        ark_id=mint_ark(ArkObjectKind.SOURCE, syn_src_id),
        uri="SYNTHETIC://fixtures/source-1",
        title="Synthetic Benchmark Newspaper",
        source_type="NEWSPAPER",
        content_sha256="ab" * 32,
        is_synthetic=True,
    )

    session.add_all(
        [src_consular, src_inquest, src_statute, src_sacred, src_tombstoned, src_synthetic]
    )
    session.flush()

    execute_source_tombstone(
        session,
        cas,
        source_id=src_tombstoned.id,
        reason_code=TombstoneReasonCode.CONSENT_WITHDRAWN,
        public_tombstone_note="Withdrawn per donor agreement.",
    )

    sp_consular = EvidenceSpan(
        ark_id=mint_ark(ArkObjectKind.SPAN, "sp-consular-1"),
        source_id=src_consular.id,
        exact_quote="28 miners killed on September 2, 1885",
        char_start=31,
        char_end=68,
        iiif_canvas_uri="https://iiif.archives.gov/qing-1885/canvas/p1",
        iiif_xywh="120,240,600,140",
        span_sha256=canonical_sha256({"q": "28 miners killed on September 2, 1885"}),
    )
    sp_statute = EvidenceSpan(
        ark_id=mint_ark(ArkObjectKind.SPAN, "sp-statute-1"),
        source_id=src_statute.id,
        exact_quote="indemnify certain Chinese subjects for losses at Rock Springs",
        char_start=10,
        char_end=71,
        span_sha256=canonical_sha256({"q": "indemnify certain Chinese subjects"}),
    )
    sp_inquest = EvidenceSpan(
        ark_id=mint_ark(ArkObjectKind.SPAN, "sp-inquest-1"),
        source_id=src_inquest.id,
        exact_quote="identities of rioters unknown",
        char_start=45,
        char_end=74,
        span_sha256=canonical_sha256({"q": "identities of rioters unknown"}),
    )
    sp_sacred = EvidenceSpan(
        ark_id=mint_ark(ArkObjectKind.SPAN, "sp-sacred-1"),
        source_id=src_sacred.id,
        exact_quote="Restricted ceremonial passage",
        span_sha256=canonical_sha256({"q": "Restricted ceremonial passage"}),
    )
    session.add_all([sp_consular, sp_statute, sp_inquest, sp_sacred])
    session.flush()

    # 5. Entities (2 public historical entities + 1 living private person + 1 synthetic entity)
    ent_event = Entity(
        ark_id=mint_ark(ArkObjectKind.ENTITY, "rock-springs-massacre-1885"),
        entity_type="HISTORICAL_EVENT",
        canonical_label="Rock Springs Massacre (1885)",
        wikidata_qid="Q2032009",
        stewardship_communities_json=["rock-springs-descendants"],
    )
    ent_statute = Entity(
        ark_id=mint_ark(ArkObjectKind.ENTITY, "indemnity-statute-1887"),
        entity_type="STATUTE",
        canonical_label="US Diplomatic Indemnity Act of 1887",
    )
    ent_living = Entity(
        ark_id=mint_ark(ArkObjectKind.ENTITY, "living-witness-private"),
        entity_type="PERSON",
        canonical_label="Private Living Witness",
        is_living_person=True,
        risk_tier=RiskTier.R3_LIVING_PERSON_OR_ACTIVE_LEGAL.value,
    )
    syn_ent_id = synthetic_uuid("syn-entity-1")
    ent_synthetic = Entity(
        id=syn_ent_id,
        ark_id=mint_ark(ArkObjectKind.ENTITY, syn_ent_id),
        entity_type="HISTORICAL_EVENT",
        canonical_label="Synthetic Riot Fixture",
        is_synthetic=True,
    )
    session.add_all([ent_event, ent_statute, ent_living, ent_synthetic])
    session.flush()

    session.add(
        EntityAlias(
            entity_id=ent_event.id,
            name_variant="1885 Rock Springs Anti-Chinese Riot",
            language_code="en",
        )
    )

    # 6. Assertions:
    # - asrt_corroborated (PUBLISHED, 2 independent chains)
    # - asrt_competing_inquest (PUBLISHED, SOURCE_INTENDED_MEANING competing claim)
    # - asrt_draft (DRAFT_QUARANTINE)
    # - asrt_tombstoned (PUBLISHED then tombstoned)
    # - asrt_sacred (PUBLISHED but gated under sacred community policy)
    # - asrt_synthetic (PUBLISHED with is_synthetic=True)
    def _make_assertion(
        *,
        record_id: Any = None,
        subj_id: Any,
        obj_id: Any = None,
        place_id: Any = None,
        predicate: str,
        summary: str,
        edtf_str: str,
        pub_state: str,
        vec: EpistemicStateVector,
        span_links: list[tuple[EvidenceSpan, EvidenceStance]],
        communities: list[str] | None = None,
        risk_tier: str = RiskTier.R0_PUBLIC_ARCHIVAL.value,
        is_synthetic: bool = False,
    ) -> Assertion:
        aid = record_id or new_uuid7()
        salt = generate_record_salt()
        b = parse_edtf(edtf_str)
        payload = {"predicate": predicate, "summary": summary, "edtf": edtf_str}
        digest = canonical_sha256(payload)
        commit = salted_envelope_commitment(salt, payload)

        asrt = Assertion(
            id=aid,
            ark_id=mint_ark(ArkObjectKind.ASSERTION, aid),
            subject_entity_id=subj_id,
            object_entity_id=obj_id,
            place_id=place_id,
            predicate=predicate,
            publication_state=pub_state,
            risk_tier=risk_tier,
            stewardship_communities_json=communities or [],
            record_salt_hex=salt,
            is_synthetic=is_synthetic,
        )
        session.add(asrt)
        session.flush()

        rev = AssertionRevision(
            id= synthetic_uuid(f"rev-{aid}") if is_synthetic else new_uuid7(),
            ark_id=mint_ark(ArkObjectKind.ASSERTION, aid, version=1),
            assertion_id=asrt.id,
            version_number=1,
            summary_statement=summary,
            valid_edtf=edtf_str,
            valid_min_start=b.min_start,
            valid_max_start=b.max_start,
            valid_min_end=b.min_end,
            valid_max_end=b.max_end,
            valid_precision=b.precision.value,
            valid_set_semantics=b.set_semantics.value,
            comprehension_mode=vec.comprehension_mode.value,
            polarity=vec.polarity.value,
            evidentiary_status=vec.evidentiary_status.value,
            epistemic_vector_json=vec.model_dump(mode="json"),
            created_by="curator_1",
            change_rationale="Verified primary archival entry",
            canonical_sha256=digest,
            salted_commitment_hex=commit,
        )
        session.add(rev)
        session.flush()
        asrt.current_revision_id = rev.id

        for sp, stance in span_links:
            session.add(
                AssertionEvidenceLink(
                    assertion_revision_id=rev.id,
                    evidence_span_id=sp.id,
                    stance=stance.value,
                )
            )
        session.flush()
        return asrt

    vec_corroborated = EpistemicStateVector(
        comprehension_mode=ComprehensionMode.EVALUATED_HISTORICAL_ASSERTION,
        polarity=Polarity.AFFIRMED,
        evidentiary_status=EvidentiaryStatus.CORROBORATED_MULTI_SOURCE,
        corroboration_profile=CorroborationProfile(
            supporting_evidence_span_count=2,
            independent_provenance_chain_count=2,
            contradicting_assertion_count=1,
        ),
    )
    asrt_corroborated = _make_assertion(
        subj_id=ent_event.id,
        obj_id=ent_statute.id,
        place_id=place_rs.id,
        predicate="resulted_in_killed_miners_and_indemnity",
        summary="At least 28 Chinese coal miners were killed at Rock Springs on Sept 2, 1885, leading to the 1887 US Diplomatic Indemnity Act.",
        edtf_str="1885-09-02",
        pub_state=PublicationState.PUBLISHED.value,
        vec=vec_corroborated,
        span_links=[
            (sp_consular, EvidenceStance.SUPPORTS),
            (sp_statute, EvidenceStance.SUPPORTS),
        ],
        communities=["rock-springs-descendants"],
    )

    vec_inquest = EpistemicStateVector(
        comprehension_mode=ComprehensionMode.SOURCE_INTENDED_MEANING,
        polarity=Polarity.EXPLICITLY_NEGATED,
        evidentiary_status=EvidentiaryStatus.SINGLE_SOURCE_UNCORROBORATED,
        corroboration_profile=CorroborationProfile(
            supporting_evidence_span_count=1,
            independent_provenance_chain_count=1,
            contradicting_assertion_count=1,
        ),
    )
    asrt_competing = _make_assertion(
        subj_id=ent_event.id,
        place_id=place_rs.id,
        predicate="perpetrator_identifiability_claim",
        summary="Territorial coroner inquest asserted that no perpetrators could be identified among local townspeople.",
        edtf_str="1885-09-05",
        pub_state=PublicationState.PUBLISHED.value,
        vec=vec_inquest,
        span_links=[(sp_inquest, EvidenceStance.SUPPORTS)],
    )

    asrt_draft = _make_assertion(
        subj_id=ent_event.id,
        predicate="unverified_draft_claim",
        summary="Unreviewed machine candidate draft assertion.",
        edtf_str="1885-09",
        pub_state=PublicationState.DRAFT_QUARANTINE.value,
        vec=EpistemicStateVector(evidentiary_status=EvidentiaryStatus.ALLEGED_UNVERIFIED),
        span_links=[],
    )

    asrt_tombstoned = _make_assertion(
        subj_id=ent_event.id,
        predicate="redacted_private_testimony",
        summary="Sensitive testimony later withdrawn.",
        edtf_str="1885-09-02",
        pub_state=PublicationState.PUBLISHED.value,
        vec=EpistemicStateVector(evidentiary_status=EvidentiaryStatus.PRIMARY_CONTEMPORANEOUS),
        span_links=[],
    )
    execute_assertion_tombstone(
        session,
        assertion_id=asrt_tombstoned.id,
        reason_code=TombstoneReasonCode.CONSENT_WITHDRAWN,
        public_tombstone_note="Redacted upon descendant consent withdrawal.",
    )

    asrt_sacred = _make_assertion(
        subj_id=ent_event.id,
        predicate="sacred_ceremonial_protocol_claim",
        summary="Restricted sacred community assertion.",
        edtf_str="1885",
        pub_state=PublicationState.PUBLISHED.value,
        vec=EpistemicStateVector(evidentiary_status=EvidentiaryStatus.PRIMARY_CONTEMPORANEOUS),
        span_links=[(sp_sacred, EvidenceStance.SUPPORTS)],
        communities=["sacred-protocol-council"],
        risk_tier=RiskTier.R2_SENSITIVE_TRAUMA_OR_CULTURAL.value,
    )

    syn_asrt_id = synthetic_uuid("syn-asrt-1")
    asrt_synthetic = _make_assertion(
        record_id=syn_asrt_id,
        subj_id=ent_synthetic.id,
        predicate="synthetic_benchmark_claim",
        summary="Synthetic evaluation assertion.",
        edtf_str="1900-01-01",
        pub_state=PublicationState.PUBLISHED.value,
        vec=EpistemicStateVector(evidentiary_status=EvidentiaryStatus.SINGLE_SOURCE_UNCORROBORATED),
        span_links=[],
        is_synthetic=True,
    )

    # 7. HistoricalRelationship + ConnectionHypothesisRecord for Relational Subgraph
    hist_rel = HistoricalRelationship(
        ark_id=mint_ark(ArkObjectKind.RELATIONSHIP, "rs-to-indemnity-1887"),
        from_entity_id=ent_event.id,
        to_entity_id=ent_statute.id,
        relationship_semantics=RelationshipSemantics.DOCUMENTED_HISTORICAL_INFLUENCE.value,
        relation_type="PROMPTED_CONGRESSIONAL_INDEMNITY",
        backing_assertion_id=asrt_corroborated.id,
        competing_assertion_id=asrt_competing.id,
        valid_edtf="1885-09-02/1887-02-24",
        rationale="Qing diplomatic protest over unprosecuted massacre prompted 24 Stat. 418.",
    )
    hyp = ConnectionHypothesisRecord(
        ark_id=mint_ark(ArkObjectKind.HYPOTHESIS, "hyp-rs-indemnity"),
        connection_class="INSTITUTIONAL_OR_LEGAL_LINEAGE",
        from_entity_id=ent_event.id,
        to_entity_id=ent_statute.id,
        title="Federal Diplomatic Indemnity Precedent",
        proposed_mechanism="Federal executive indemnity substituting for territorial grand jury nullification.",
        supporting_assertion_ids_json=[str(asrt_corroborated.id)],
        contradicting_assertion_ids_json=[str(asrt_competing.id)],
        structural_divergences_json=[
            "Territorial vs Statehood jurisdiction",
            "Treaty-protected foreign nationals vs domestic citizens",
            "Ex gratia indemnity without domestic criminal indictment",
        ],
        negative_control_summary_json={"evaluated_episodes": 12, "non_indemnified_count": 9},
        falsification_criteria="Discovery of domestic criminal convictions prior to indemnity.",
        required_assumptions_json=["Consular records complete"],
        status="PUBLISHED_HYPOTHESIS",
    )
    session.add_all([hist_rel, hyp])

    # 8. StatisticalDataset (real + synthetic) + AnalyticalRun + ForecastRegistration (abstained + Manski bounds)
    panel_rows = [
        {"year": 1880, "incidents_per_100k": 12.5, "reporting_completeness": 0.65},
        {"year": 1885, "incidents_per_100k": 48.2, "reporting_completeness": 0.72},
        {"year": 1890, "incidents_per_100k": 19.4, "reporting_completeness": 0.78},
    ]
    pq_sha, pq_rel, pq_schema = cas.put_parquet_rows(panel_rows)
    ds_real = StatisticalDataset(
        ark_id=mint_ark(ArkObjectKind.DATASET, "wyoming-labor-violence-panel"),
        slug="wyoming-labor-violence",
        version="1.0.0",
        title="Territorial Anti-Chinese Labor Violence Panel (1880-1890)",
        unit_of_analysis="territory-quinquennium",
        universe_definition="Western US rail & coal settlements",
        denominator_methodology="Decennial US Census Chinese resident enumerations",
        temporal_coverage_edtf="1880/1890",
        geographic_scope="Wyoming Territory",
        source_modality="MULTI_ARCHIVE_COMPILATION",
        missingness_regime="MNAR",
        license_uri="https://creativecommons.org/licenses/by/4.0/",
        parquet_sha256=pq_sha,
        parquet_cas_relpath=pq_rel,
        row_count=len(panel_rows),
        schema_json=pq_schema,
        is_synthetic=False,
    )

    syn_ds_id = synthetic_uuid("syn-dataset-1")
    syn_pq_sha, syn_pq_rel, syn_pq_schema = cas.put_parquet_rows([{"year": 2099, "val": 1.0}])
    ds_synthetic = StatisticalDataset(
        id=syn_ds_id,
        ark_id=mint_ark(ArkObjectKind.DATASET, syn_ds_id),
        slug="synthetic-abm-panel",
        version="0.0.1",
        title="Synthetic ABM Sandbox Output",
        unit_of_analysis="tick",
        universe_definition="Simulated agents",
        denominator_methodology="Synthetic N=1000",
        temporal_coverage_edtf="2099",
        geographic_scope="SYNTHETIC",
        source_modality="SIMULATION",
        license_uri="https://creativecommons.org/publicdomain/zero/1.0/",
        parquet_sha256=syn_pq_sha,
        parquet_cas_relpath=syn_pq_rel,
        row_count=1,
        schema_json=syn_pq_schema,
        is_synthetic=True,
    )
    session.add_all([ds_real, ds_synthetic])
    session.flush()

    run_payload = {
        "att_estimate": -0.214,
        "pretrend_wald_p": 0.68,
        "rows": [
            {"term": "pre_1880", "estimate": -0.012, "lower_bound": -0.08, "upper_bound": 0.05},
            {"term": "post_1885_expulsion", "estimate": -0.214, "lower_bound": -0.31, "upper_bound": -0.12},
        ],
    }
    run_sha = canonical_sha256(run_payload)
    run_real = AnalyticalRun(
        ark_id=mint_ark(ArkObjectKind.ANALYTICAL_RUN, "did-settlement-persistence-1"),
        dataset_id=ds_real.id,
        research_question="Effect of 1885 expulsion violence on post-1885 Chinese employment share",
        method_family="DOUBLY_ROBUST_DID",
        epistemic_rung=AnalyticalEpistemicRung.RUNG_4_IDENTIFIED_OR_BOUNDED_CAUSAL.value,
        spec_ast_json={"estimator": "dr_did", "treatment": "expulsion_1885"},
        spec_sha256=canonical_sha256({"estimator": "dr_did"}),
        code_version="0.1.0",
        estimates_json=run_payload,
        uncertainty_json={"ci_95": [-0.31, -0.12]},
        diagnostics_json={"pretrend_wald_p": 0.68},
        canonical_sha256=run_sha,
    )
    session.add(run_real)

    manski_grid = [
        {
            "year": 1880,
            "gamma_min_reporting_prob": 0.5,
            "bound_lower_per_100k": 12.5,
            "bound_upper_per_100k": 25.0,
        },
        {
            "year": 1885,
            "gamma_min_reporting_prob": 0.5,
            "bound_lower_per_100k": 48.2,
            "bound_upper_per_100k": 96.4,
        },
        {
            "year": 1885,
            "gamma_min_reporting_prob": 0.8,
            "bound_lower_per_100k": 48.2,
            "bound_upper_per_100k": 60.25,
        },
    ]
    fc_sha = canonical_sha256({"target": "anti_asian_hate_crime_2027_2031", "manski": manski_grid})
    fc_abstained = ForecastRegistration(
        ark_id=mint_ark(ArkObjectKind.FORECAST, "fcst-abstain-1"),
        dataset_id=ds_real.id,
        target_quantity="County-Level Anti-Asian Hate Crime Rate (2027-2031)",
        geographic_scope="Sweetwater County",
        training_period="1880/1890",
        horizon_periods=5,
        eligibility_gate_passed=False,
        failed_gate_code="GATE_1_UNIDENTIFIED_REPORTING_DYNAMICS",
        abstention_rationale=(
            "Administrative reporting probability P(recorded) is unidentifiable without an "
            "independent victimization survey across {{metric:horizon_periods}} projection periods."
        ),
        model_spec_json={"gate": "ForecastEligibilityGate_v1"},
        backtest_metrics_json={"coverage_95_gap": 0.19},
        manski_bounds_fallback_json=manski_grid,
        invalidation_conditions_json=[
            "Independent MSE capture-recapture list",
            "Agency NIBRS participation >= 95% across >= 20 quarters",
        ],
        preregistration_sha256=fc_sha,
    )
    session.add(fc_abstained)
    session.commit()

    return {
        "place_rs": place_rs,
        "src_consular": src_consular,
        "src_inquest": src_inquest,
        "src_statute": src_statute,
        "src_sacred": src_sacred,
        "src_tombstoned": src_tombstoned,
        "src_synthetic": src_synthetic,
        "sp_consular": sp_consular,
        "sp_statute": sp_statute,
        "sp_inquest": sp_inquest,
        "sp_sacred": sp_sacred,
        "ent_event": ent_event,
        "ent_statute": ent_statute,
        "ent_living": ent_living,
        "ent_synthetic": ent_synthetic,
        "asrt_corroborated": asrt_corroborated,
        "asrt_competing": asrt_competing,
        "asrt_draft": asrt_draft,
        "asrt_tombstoned": asrt_tombstoned,
        "asrt_sacred": asrt_sacred,
        "asrt_synthetic": asrt_synthetic,
        "ds_real": ds_real,
        "ds_synthetic": ds_synthetic,
        "run_real": run_real,
        "fc_abstained": fc_abstained,
    }


# ---------------------------------------------------------------------------
# 1. CONTRACT SCHEMA INVARIANT TESTS
# ---------------------------------------------------------------------------


def test_understanding_plan_schema_invariants_manski_and_zero_inline_data() -> None:
    # 1a. DataBindingRef strictly forbids inline numeric arrays (`extra="forbid"`)
    with pytest.raises(ValidationError):
        DataBindingRef.model_validate(
            {
                "binding_id": "bad_inline_binding",
                "source_kind": "analytical_run_table",
                "target_artifact_id": str(new_uuid7()),
                "expected_content_sha256": "a" * 64,
                "projected_fields": ("year", "rate"),
                "inline_values": [{"year": 2026, "rate": 99.9}],
            }
        )

    # 1b. GrammarVisualBlock MUST enforce forbid_central_point_line=True on Manski bounds
    with pytest.raises(ValidationError, match="forbid_central_point_line=True"):
        GrammarVisualBlock(
            block_id="blk_bad_manski",
            min_disclosure_depth=DisclosureDepth.SUMMARY,
            modality=QueryModality.FORECAST_OR_ABSTENTION,
            title_semantic="Invalid Manski Midpoint Illusion",
            data_binding_id="b1",
            mark_intent="manski_bounds_bracket",
            encodings={
                "x": ChannelEncoding(field="year", semantic_type="temporal_instant"),
                "y_lower": ChannelEncoding(field="lo", semantic_type="quantitative_measure"),
                "y_upper": ChannelEncoding(field="hi", semantic_type="quantitative_measure"),
            },
            uncertainty_semantics=UncertaintySemantics.PARTIAL_IDENTIFICATION_MANSKI_BOUNDS,
            forbid_central_point_line=False,
        )

    # Also blocked even if mark_intent is not manski_bounds_bracket when uncertainty_semantics is MANSKI
    with pytest.raises(ValidationError, match="forbid_central_point_line=True"):
        GrammarVisualBlock(
            block_id="blk_bad_manski_sem",
            min_disclosure_depth=DisclosureDepth.SUMMARY,
            modality=QueryModality.STATISTICAL_CAUSAL,
            title_semantic="Invalid Partial-ID Line",
            data_binding_id="b1",
            mark_intent="regime_annotated_series",
            encodings={
                "x": ChannelEncoding(field="year", semantic_type="temporal_instant"),
                "y_lower": ChannelEncoding(field="lo", semantic_type="quantitative_measure"),
                "y_upper": ChannelEncoding(field="hi", semantic_type="quantitative_measure"),
            },
            uncertainty_semantics=UncertaintySemantics.PARTIAL_IDENTIFICATION_MANSKI_BOUNDS,
            forbid_central_point_line=False,
        )

    # Also blocks central 'y' point channel on manski_bounds_bracket
    with pytest.raises(ValidationError, match="central 'y'"):
        GrammarVisualBlock(
            block_id="blk_bad_manski_y",
            min_disclosure_depth=DisclosureDepth.SUMMARY,
            modality=QueryModality.FORECAST_OR_ABSTENTION,
            title_semantic="Sneaky Central Channel",
            data_binding_id="b1",
            mark_intent="manski_bounds_bracket",
            encodings={
                "x": ChannelEncoding(field="year", semantic_type="temporal_instant"),
                "y": ChannelEncoding(field="mid", semantic_type="quantitative_measure"),
            },
            uncertainty_semantics=UncertaintySemantics.PARTIAL_IDENTIFICATION_MANSKI_BOUNDS,
            forbid_central_point_line=True,
        )

    # Valid Manski block passes and is frozen
    valid_manski = GrammarVisualBlock(
        block_id="blk_valid_manski",
        min_disclosure_depth=DisclosureDepth.CONTEXTUAL,
        modality=QueryModality.FORECAST_OR_ABSTENTION,
        title_semantic="Honest Manski Partial-ID Bounds",
        data_binding_id="b1",
        mark_intent="manski_bounds_bracket",
        encodings={
            "x": ChannelEncoding(field="year", semantic_type="temporal_instant"),
            "y_lower": ChannelEncoding(field="lo", semantic_type="quantitative_measure"),
            "y_upper": ChannelEncoding(field="hi", semantic_type="quantitative_measure"),
        },
        uncertainty_semantics=UncertaintySemantics.PARTIAL_IDENTIFICATION_MANSKI_BOUNDS,
        forbid_central_point_line=True,
    )
    assert valid_manski.forbid_central_point_line is True
    with pytest.raises(ValidationError):
        valid_manski.forbid_central_point_line = False

    # 1c. RelationalSubgraphBlock hops bounded in [1..4]
    with pytest.raises(ValidationError):
        RelationalSubgraphBlock(
            block_id="blk_rel_too_deep",
            min_disclosure_depth=DisclosureDepth.SUMMARY,
            title_semantic="Unbounded Apophenia Walk",
            data_binding_id="b1",
            max_verified_hops=5,
            allowed_connection_classes=("INSTITUTIONAL_OR_LEGAL_LINEAGE",),
        )

    # 1d. EvidentiaryDisputeBlock requires >= 2 distinct competing assertions
    same_id = new_uuid7()
    with pytest.raises(ValidationError):
        EvidentiaryDisputeBlock(
            block_id="blk_fake_dispute",
            min_disclosure_depth=DisclosureDepth.SUMMARY,
            focal_question="Self dispute?",
            data_binding_id="b1",
            competing_assertion_ids=(same_id, same_id),
            comparison_axes=("corroborating_span_count",),
        )

    # 1e. AnchoredTextRun forbids ungrounded prose or undeclared metric placeholders
    with pytest.raises(ValidationError, match="must cite at least one"):
        AnchoredTextRun(
            segment_id="seg_unanchored",
            template_text="Free-floating LLM opinion with zero citations.",
            epistemic_status=EpistemicBadge.CORROBORATED,
        )

    with pytest.raises(ValidationError, match="undeclared metric token"):
        AnchoredTextRun(
            segment_id="seg_missing_decl",
            template_text="Effect was {{metric:ghost_beta}}.",
            assertion_ids=(new_uuid7(),),
            epistemic_status=EpistemicBadge.CORROBORATED,
        )


# ---------------------------------------------------------------------------
# 2. ZERO-TRUST KERNEL PLAN VERIFIER TESTS
# ---------------------------------------------------------------------------


def test_kernel_plan_verifier_blocks_unverified_draft_tombstoned_and_tampered_plans(
    tmp_path: Path,
) -> None:
    engine = build_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    init_fts5_if_sqlite(engine)
    SessionLocal = build_session_factory(engine)
    cas = ContentAddressedStore(tmp_path / "cas")

    with SessionLocal() as session:
        fx = _seed_comprehensive_corpus(session, cas)
        compiler = DeterministicUnderstandingCompiler(
            settings=Settings(env="development", llm_provider="none", allow_synthetic_records=False)
        )
        valid_plan = compiler.compile_plan(
            session,
            UnderstandingQuery(
                query_text="Causal effect of 1885 expulsion violence on employment panel",
                focal_analytical_run_id=fx["run_real"].id,
            ),
            cas=cas,
        )
        # Baseline verifies cleanly
        verify_understanding_plan(session, valid_plan, cas=cas, allow_synthetic=False)

        # Case A: Non-existent UUID in AnchoredTextRun.assertion_ids
        bad_missing_uuid = valid_plan.model_copy(
            update={
                "narrative_runs": (
                    AnchoredTextRun(
                        segment_id="seg_hallucinated_id",
                        template_text="Fabricated citation.",
                        assertion_ids=(new_uuid7(),),
                        epistemic_status=EpistemicBadge.CORROBORATED,
                    ),
                )
            }
        )
        with pytest.raises(PlanVerificationError, match="non-existent Assertion"):
            verify_understanding_plan(session, bad_missing_uuid, cas=cas)

        # Case B: DRAFT_QUARANTINE assertion cited
        bad_draft = valid_plan.model_copy(
            update={
                "narrative_runs": (
                    AnchoredTextRun(
                        segment_id="seg_draft_cite",
                        template_text="Citing quarantined machine candidate.",
                        assertion_ids=(fx["asrt_draft"].id,),
                        epistemic_status=EpistemicBadge.SINGLE_SOURCE_PROVISIONAL,
                    ),
                )
            }
        )
        with pytest.raises(PlanVerificationError, match="DRAFT_QUARANTINE"):
            verify_understanding_plan(session, bad_draft, cas=cas)

        # Case C: TOMBSTONED_REDACTED assertion cited
        bad_tombstone = valid_plan.model_copy(
            update={
                "narrative_runs": (
                    AnchoredTextRun(
                        segment_id="seg_tomb_cite",
                        template_text="Attempting to cite redacted survivor record.",
                        assertion_ids=(fx["asrt_tombstoned"].id,),
                        epistemic_status=EpistemicBadge.CORROBORATED,
                    ),
                )
            }
        )
        with pytest.raises(PlanVerificationError, match="TOMBSTONED_REDACTED"):
            verify_understanding_plan(session, bad_tombstone, cas=cas)

        # Case D: Sacred / embargoed EvidenceSpan cited by public caller
        bad_sacred = valid_plan.model_copy(
            update={
                "narrative_runs": (
                    AnchoredTextRun(
                        segment_id="seg_sacred_leak",
                        template_text="Unauthorized sacred oral quote.",
                        evidence_span_ids=(fx["sp_sacred"].id,),
                        epistemic_status=EpistemicBadge.SINGLE_SOURCE_PROVISIONAL,
                    ),
                )
            }
        )
        with pytest.raises(PlanVerificationError, match="restricted by stewardship"):
            verify_understanding_plan(session, bad_sacred, cas=cas)

        # Case E: Tampered expected_content_sha256 on DataBindingRef
        tampered_binding = valid_plan.data_bindings[0].model_copy(
            update={"expected_content_sha256": "f" * 64}
        )
        bad_sha_plan = valid_plan.model_copy(
            update={"data_bindings": (tampered_binding, *valid_plan.data_bindings[1:])}
        )
        with pytest.raises(PlanVerificationError, match="SHA-256 mismatch"):
            verify_understanding_plan(session, bad_sha_plan, cas=cas)

        # Case F: Missing metric key on MetricTokenPointer
        bad_metric_plan = valid_plan.model_copy(
            update={
                "narrative_runs": (
                    AnchoredTextRun(
                        segment_id="seg_missing_metric",
                        template_text="Invented coefficient {{metric:nonexistent_coef}}.",
                        metric_tokens=(
                            MetricTokenPointer(
                                token_key="nonexistent_coef",
                                analytical_run_id=fx["run_real"].id,
                                metric_name="hallucinated_ols_beta",
                            ),
                        ),
                        epistemic_status=EpistemicBadge.CORROBORATED,
                    ),
                )
            }
        )
        with pytest.raises(PlanVerificationError, match="Missing metric key"):
            verify_understanding_plan(session, bad_metric_plan, cas=cas)

        # Case G: Synthetic assertion blocked when allow_synthetic=False
        bad_syn_plan = valid_plan.model_copy(
            update={
                "narrative_runs": (
                    AnchoredTextRun(
                        segment_id="seg_syn_cite",
                        template_text="Leaking synthetic fixture.",
                        assertion_ids=(fx["asrt_synthetic"].id,),
                        epistemic_status=EpistemicBadge.SINGLE_SOURCE_PROVISIONAL,
                    ),
                )
            }
        )
        with pytest.raises(PlanVerificationError, match="synthetic"):
            verify_understanding_plan(session, bad_syn_plan, cas=cas, allow_synthetic=False)

        # Case H: Point/fan forecast block sneaking onto an abstained ForecastRegistration
        abstained_fc: ForecastRegistration = fx["fc_abstained"]
        sneaky_fan_plan = UnderstandingPlan(
            plan_id=new_uuid7(),
            edition_tag="2026.12",
            generated_at=datetime.now(UTC),
            planner_mode="llm_verified_compiler",
            primary_modality=QueryModality.FORECAST_OR_ABSTENTION,
            active_disclosure_depth=DisclosureDepth.SUMMARY,
            epistemic_headline_badge=EpistemicBadge.CORROBORATED,
            layout_intent="single_focus_with_caveats",
            lineage_manifest=LineageFreshnessManifest(
                merkle_lineage_sha256="0" * 64,
                overall_freshness=FreshnessStatus.FRESH,
            ),
            data_bindings=(
                DataBindingRef(
                    binding_id="sneaky_fc_binding",
                    source_kind="forecast_registration_bounds",
                    target_artifact_id=abstained_fc.id,
                    expected_content_sha256=abstained_fc.preregistration_sha256,
                    projected_fields=("year", "bound_lower_per_100k"),
                ),
            ),
            narrative_runs=(
                AnchoredTextRun(
                    segment_id="seg_sneaky",
                    template_text="Point projection over {{metric:h}} years.",
                    metric_tokens=(
                        MetricTokenPointer(
                            token_key="h",
                            forecast_registration_id=abstained_fc.id,
                            metric_name="horizon_periods",
                        ),
                    ),
                    epistemic_status=EpistemicBadge.CORROBORATED,
                ),
            ),
            view_blocks=(
                GrammarVisualBlock(
                    block_id="blk_sneaky_dotplot",
                    min_disclosure_depth=DisclosureDepth.SUMMARY,
                    modality=QueryModality.FORECAST_OR_ABSTENTION,
                    title_semantic="Unauthorized Fan Chart on Abstained Target",
                    data_binding_id="sneaky_fc_binding",
                    mark_intent="quantile_dotplot",
                    encodings={
                        "x": ChannelEncoding(field="year", semantic_type="temporal_instant"),
                        "y": ChannelEncoding(
                            field="bound_lower_per_100k", semantic_type="quantitative_measure"
                        ),
                    },
                    uncertainty_semantics=UncertaintySemantics.BAYESIAN_CREDIBLE_DISTRIBUTION,
                ),
            ),
        )
        with pytest.raises(PlanVerificationError, match="abstained ForecastRegistration"):
            verify_understanding_plan(session, sneaky_fan_plan, cas=cas)


# ---------------------------------------------------------------------------
# 3. ALL 6 MODALITIES, METRIC INTERPOLATION, DEPTH FILTERING & STALE BANNER
# ---------------------------------------------------------------------------


def test_deterministic_compiler_all_six_modalities_depth_filtering_and_stale_banner(
    tmp_path: Path,
) -> None:
    engine = build_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    init_fts5_if_sqlite(engine)
    SessionLocal = build_session_factory(engine)
    cas = ContentAddressedStore(tmp_path / "cas")

    settings = Settings(
        env="development",
        llm_provider="none",
        allow_synthetic_records=False,
        edition_tag="2026.12",
    )
    compiler = DeterministicUnderstandingCompiler(settings=settings)
    assert isinstance(compiler, UnderstandingPlannerProtocol)
    assert settings.llm_provider == "none"

    with SessionLocal() as session:
        fx = _seed_comprehensive_corpus(session, cas)

        modality_queries: list[tuple[QueryModality, UnderstandingQuery]] = [
            (
                QueryModality.CHRONOLOGICAL,
                UnderstandingQuery(
                    query_text="Timeline of the 1885 Rock Springs Massacre",
                    focal_entity_id=fx["ent_event"].id,
                    disclosure_depth=DisclosureDepth.SCHOLARLY,
                ),
            ),
            (
                QueryModality.SPATIAL,
                UnderstandingQuery(
                    query_text="Historical geography and boundary map of Rock Springs Territory",
                    focal_entity_id=fx["ent_event"].id,
                    disclosure_depth=DisclosureDepth.SCHOLARLY,
                ),
            ),
            (
                QueryModality.RELATIONAL,
                UnderstandingQuery(
                    query_text="Institutional lineage network connecting Rock Springs to Indemnity Act",
                    focal_entity_id=fx["ent_event"].id,
                    disclosure_depth=DisclosureDepth.SCHOLARLY,
                ),
            ),
            (
                QueryModality.EVIDENTIARY_DISPUTE,
                UnderstandingQuery(
                    query_text="Contested dispute between consular survivor accounts vs coroner inquest",
                    competing_assertion_ids=(
                        fx["asrt_corroborated"].id,
                        fx["asrt_competing"].id,
                    ),
                    disclosure_depth=DisclosureDepth.SCHOLARLY,
                ),
            ),
            (
                QueryModality.STATISTICAL_CAUSAL,
                UnderstandingQuery(
                    query_text="Causal difference-in-differences econometric regression run",
                    focal_analytical_run_id=fx["run_real"].id,
                    disclosure_depth=DisclosureDepth.SCHOLARLY,
                ),
            ),
            (
                QueryModality.FORECAST_OR_ABSTENTION,
                UnderstandingQuery(
                    query_text="Forecast hate crime trends in Sweetwater County from 2027 to 2031",
                    focal_forecast_id=fx["fc_abstained"].id,
                    disclosure_depth=DisclosureDepth.SCHOLARLY,
                ),
            ),
        ]

        compiled_by_modality: dict[QueryModality, UnderstandingPlan] = {}

        for expected_mod, q in modality_queries:
            assert compiler.classify_modality(q.query_text) == expected_mod
            plan = compiler.compile_plan(session, q, cas=cas, persist_synthesis=True)
            assert plan.primary_modality == expected_mod
            compiled_by_modality[expected_mod] = plan

            # Confirm SynthesisArtifact and LineageNode + LineageEdges were persisted
            syn_row = session.get(SynthesisArtifact, plan.plan_id)
            assert syn_row is not None
            syn_node = session.scalar(
                select(LineageNode).where(
                    LineageNode.node_kind == "SYNTHESIS",
                    LineageNode.object_id == plan.plan_id,
                )
            )
            assert syn_node is not None
            in_edges = session.scalars(
                select(LineageEdge).where(LineageEdge.downstream_node_id == syn_node.id)
            ).all()
            assert len(in_edges) >= 1

            # Resolve at SCHOLARLY depth and verify 100% {{metric:...}} interpolation
            resolved = resolve_understanding_plan(
                session,
                plan,
                cas=cas,
                requested_depth=DisclosureDepth.SCHOLARLY,
                allow_synthetic=False,
            )
            assert resolved.freshness_banner.status == FreshnessStatus.FRESH
            assert resolved.freshness_banner.warning_active is False
            assert len(resolved.visible_narrative_segments) >= 2
            for seg in resolved.visible_narrative_segments:
                assert "{{metric:" not in seg.rendered_text
                assert len(seg.resolved_metrics) >= 1

        # Verify progressive disclosure depth monotonicity on CHRONOLOGICAL plan
        chrono_plan = compiled_by_modality[QueryModality.CHRONOLOGICAL]
        r_sum = resolve_understanding_plan(
            session, chrono_plan, cas=cas, requested_depth=DisclosureDepth.SUMMARY, allow_synthetic=False
        )
        r_ctx = resolve_understanding_plan(
            session, chrono_plan, cas=cas, requested_depth=DisclosureDepth.CONTEXTUAL, allow_synthetic=False
        )
        r_sch = resolve_understanding_plan(
            session, chrono_plan, cas=cas, requested_depth=DisclosureDepth.SCHOLARLY, allow_synthetic=False
        )
        r_raw = resolve_understanding_plan(
            session, chrono_plan, cas=cas, requested_depth=DisclosureDepth.RAW_EVIDENCE, allow_synthetic=False
        )

        assert (
            len(r_sum.visible_narrative_segments)
            < len(r_ctx.visible_narrative_segments)
            < len(r_sch.visible_narrative_segments)
            == len(r_raw.visible_narrative_segments)
        )
        assert len(r_sum.visible_view_blocks) < len(r_sch.visible_view_blocks)
        assert len(r_sum.visible_interactions) == 0  # target scholarly block hidden at summary!
        assert len(r_sch.visible_interactions) == 1  # unlocked once scholarly target is visible!
        assert len(r_sch.raw_evidence_witnesses) == 0
        assert len(r_raw.raw_evidence_witnesses) == 3  # consular, statute, inquest; excludes sacred!
        witness_quotes = {w.exact_quote for w in r_raw.raw_evidence_witnesses}
        assert "28 miners killed on September 2, 1885" in witness_quotes
        assert "Restricted ceremonial passage" not in witness_quotes

        # Verify DuckDB/PyArrow Parquet slice + Manski sensitivity parameter filtering
        stat_plan = compiled_by_modality[QueryModality.STATISTICAL_CAUSAL]
        stat_res = resolve_understanding_plan(
            session, stat_plan, cas=cas, requested_depth=DisclosureDepth.SCHOLARLY, allow_synthetic=False
        )
        assert "underlying_dataset_panel" in stat_res.resolved_data_slices
        pq_slice = stat_res.resolved_data_slices["underlying_dataset_panel"]
        assert pq_slice.row_count == 3
        assert pq_slice.rows[1]["year"] == 1885

        fc_plan = compiled_by_modality[QueryModality.FORECAST_OR_ABSTENTION]
        assert fc_plan.epistemic_headline_badge == EpistemicBadge.METHODOLOGICAL_ABSTENTION
        # At SUMMARY depth: only AbstentionDiagnosticBlock is shown; Manski bounds block unlocks at CONTEXTUAL
        fc_sum = resolve_understanding_plan(
            session, fc_plan, cas=cas, requested_depth=DisclosureDepth.SUMMARY, allow_synthetic=False
        )
        assert len(fc_sum.visible_view_blocks) == 1
        assert fc_sum.visible_view_blocks[0].block_type == "abstention_diagnostic"

        fc_ctx_filtered = resolve_understanding_plan(
            session,
            fc_plan,
            cas=cas,
            requested_depth=DisclosureDepth.CONTEXTUAL,
            parameter_bindings={"sel_gamma": 0.8},
            allow_synthetic=False,
        )
        assert len(fc_ctx_filtered.visible_view_blocks) == 2
        manski_slice = fc_ctx_filtered.resolved_data_slices["manski_bounds_fallback"]
        assert manski_slice.row_count == 1
        assert manski_slice.rows[0]["bound_upper_per_100k"] == pytest.approx(60.25)

        # Verify STALE_DEPENDENCY live banner propagation!
        ds_node = register_lineage_node(
            session,
            node_kind="DATASET",
            object_id=fx["ds_real"].id,
            ark_id=fx["ds_real"].ark_id,
            content_sha256=fx["ds_real"].parquet_sha256,
        )
        affected_ids = propagate_stale_dependency(
            session,
            trigger_node_id=ds_node.id,
            reason_code="DENOMINATOR_REVISION",
            reason_detail="1880 Census county boundary crosswalk updated to v1.1",
            new_status="STALE_DEPENDENCY",
        )
        assert stat_plan.plan_id in affected_ids

        stale_res = resolve_understanding_plan(
            session, stat_plan, cas=cas, requested_depth=DisclosureDepth.SUMMARY, allow_synthetic=False
        )
        assert stale_res.freshness_banner.status == FreshnessStatus.STALE_DEPENDENCY
        assert stale_res.freshness_banner.warning_active is True
        assert fx["ds_real"].ark_id in stale_res.freshness_banner.stale_upstream_arks
        assert stale_res.plan.lineage_manifest.overall_freshness == FreshnessStatus.STALE_DEPENDENCY
        assert "1880 Census county boundary crosswalk" in (
            stale_res.freshness_banner.banner_message or ""
        )


# ---------------------------------------------------------------------------
# 4. END-TO-END 30-YEAR "PET ROCK" ARCHIVAL EDITION EXPORT & BIT-LEVEL VERIFIER
# ---------------------------------------------------------------------------


def test_archival_edition_export_and_bit_level_verifier_excludes_synthetic_tombstoned_and_sacred(
    tmp_path: Path,
) -> None:
    engine = build_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    init_fts5_if_sqlite(engine)
    SessionLocal = build_session_factory(engine)
    cas = ContentAddressedStore(tmp_path / "cas")
    edition_dir = tmp_path / "sonderance-edition-2026.12"

    with SessionLocal() as session:
        fx = _seed_comprehensive_corpus(session, cas)
        compiler = DeterministicUnderstandingCompiler(
            settings=Settings(env="development", llm_provider="none", allow_synthetic_records=False)
        )
        compiler.compile_plan(
            session,
            UnderstandingQuery(
                query_text="Timeline of Rock Springs Massacre",
                focal_entity_id=fx["ent_event"].id,
            ),
            cas=cas,
        )
        session.commit()

        manifest = export_archival_edition(
            session,
            cas,
            edition_dir,
            edition_tag="2026.12",
            title="Sonderance 2026.12 Pet Rock Preservation Edition",
        )

    # 1. Verify expected edition artifacts & counts (strictly public, non-synthetic, non-tombstoned)
    assert manifest.exported_source_count == 3  # consular, inquest, statute (floor!); excludes sacred, tombstoned, synthetic
    assert manifest.exported_entity_count == 2  # event + statute; excludes living person + synthetic
    assert manifest.exported_assertion_count == 2  # corroborated + competing; excludes draft, tombstoned, sacred, synthetic
    assert manifest.exported_dataset_count == 1  # real panel only; excludes synthetic ABM dataset
    assert manifest.exported_run_count == 1
    assert manifest.exported_forecast_count == 1
    assert manifest.exported_snapshot_count == 1

    # Single-file SQLite 3 check: zero -wal or -shm sidecar files!
    assert (edition_dir / "archive.sqlite").is_file()
    assert not (edition_dir / "archive.sqlite-wal").exists()
    assert not (edition_dir / "archive.sqlite-shm").exists()
    assert (edition_dir / "knowledge_graph.jsonld").is_file()
    assert (edition_dir / "ro-crate-metadata.json").is_file()
    assert (edition_dir / "MANIFEST.sha256").is_file()
    parquet_files = list((edition_dir / "datasets").glob("*.parquet"))
    assert len(parquet_files) == 1

    # 2. Run 100% bit-level + zero-leakage verification
    report = verify_archival_edition(edition_dir, raise_on_error=True)
    assert report.is_valid is True
    assert report.errors == ()
    assert report.exported_assertion_count == 2
    assert report.exported_dataset_count == 1

    # 3. Inspect `archive.sqlite` directly for FTS5 searchability & excluded record absence
    conn = sqlite3.connect(edition_dir / "archive.sqlite")
    try:
        fts_hits = conn.execute(
            "SELECT ark_id FROM fts_knowledge_index WHERE fts_knowledge_index MATCH 'miners'"
        ).fetchall()
        assert len(fts_hits) >= 1

        exported_asrt_arks = {
            r[0] for r in conn.execute("SELECT ark_id FROM assertions").fetchall()
        }
        assert fx["asrt_corroborated"].ark_id in exported_asrt_arks
        assert fx["asrt_competing"].ark_id in exported_asrt_arks
        assert fx["asrt_draft"].ark_id not in exported_asrt_arks
        assert fx["asrt_tombstoned"].ark_id not in exported_asrt_arks
        assert fx["asrt_sacred"].ark_id not in exported_asrt_arks
        assert fx["asrt_synthetic"].ark_id not in exported_asrt_arks

        exported_src_arks = {
            r[0] for r in conn.execute("SELECT ark_id FROM source_artifacts").fetchall()
        }
        assert fx["src_statute"].ark_id in exported_src_arks  # Public Accountability Floor!
        assert fx["src_sacred"].ark_id not in exported_src_arks
        assert fx["src_tombstoned"].ark_id not in exported_src_arks
        assert fx["src_synthetic"].ark_id not in exported_src_arks
    finally:
        conn.close()

    # 4. Inspect RO-Crate 1.2 & LOUD JSON-LD 1.1 compliance
    crate = json.loads((edition_dir / "ro-crate-metadata.json").read_text(encoding="utf-8"))
    assert crate["@context"] == RO_CRATE_1_2_CONTEXT

    jsonld = json.loads((edition_dir / "knowledge_graph.jsonld").read_text(encoding="utf-8"))
    assert "https://www.w3.org/ns/anno.jsonld" in jsonld["@context"]
    # Verify SKOS-XL reparative mapping: slur placed in skos:hiddenLabel, never skos:prefLabel/altLabel
    skos_nodes = [
        n for n in jsonld["@graph"] if isinstance(n.get("@type"), list) and "skos:Concept" in n["@type"]
    ]
    assert len(skos_nodes) == 1
    assert "[historical-exonym-redacted-from-ui]" in skos_nodes[0]["skos:hiddenLabel"]
    assert "[historical-exonym-redacted-from-ui]" not in skos_nodes[0].get("skos:altLabel", [])

    # 5. Tamper detection: single-byte corruption inside knowledge_graph.jsonld MUST fail verification!
    jsonld_path = edition_dir / "knowledge_graph.jsonld"
    orig_bytes = jsonld_path.read_bytes()
    tampered_bytes = orig_bytes[:-2] + b" \n"
    jsonld_path.write_bytes(tampered_bytes)

    with pytest.raises(ArchivalIntegrityError, match="SHA-256 bit-level mismatch"):
        verify_archival_edition(edition_dir, raise_on_error=True)

    non_raising = verify_archival_edition(edition_dir, raise_on_error=False)
    assert non_raising.is_valid is False
    assert any("SHA-256 bit-level mismatch" in e for e in non_raising.errors)

    # Restore original bytes and verify clean again, then test rogue unmanifested file detection
    jsonld_path.write_bytes(orig_bytes)
    assert verify_archival_edition(edition_dir).is_valid is True

    rogue_file = edition_dir / "datasets" / "rogue_injected.parquet"
    rogue_file.write_bytes(b"untrusted")
    with pytest.raises(ArchivalIntegrityError, match="Unmanifested file"):
        verify_archival_edition(edition_dir, raise_on_error=True)
    rogue_file.unlink()
    assert verify_archival_edition(edition_dir).is_valid is True


def test_understanding_plan_v1_wire_contract_json_roundtrip_and_post_tombstone_plan_rejection(
    tmp_path: Path,
) -> None:
    # 1. Validate canonical UnderstandingPlan v1 Worked Example JSON wire shape directly
    worked_example_json = {
        "contract_version": "sonderance.understanding_plan.v1",
        "plan_id": "0193a4f0-7c21-7000-8a10-91b2c3d4e5f6",
        "edition_tag": "2027.01",
        "generated_at": "2026-12-07T05:30:00Z",
        "planner_mode": "deterministic_template_compiler",
        "primary_modality": "forecast_or_abstention",
        "active_disclosure_depth": "scholarly",
        "epistemic_headline_badge": "methodological_abstention",
        "layout_intent": "abstention_and_partial_bounds_brief",
        "lineage_manifest": {
            "merkle_lineage_sha256": "8f4e2b9a1c3d5e7f0a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6e7f8a9b0c1d2e3f",
            "overall_freshness": "FRESH",
            "stale_upstream_triggers": [],
            "revalidation_job_id": None,
        },
        "data_bindings": [
            {
                "binding_id": "manski_reporting_bounds_2015_2026",
                "source_kind": "analytical_run_table",
                "target_artifact_id": "0193a4e2-1100-7000-9b00-001122334455",
                "expected_content_sha256": "3a7bd3e2360a3d29eea436fcfb7e44c735d117c42d1c1835420b6b9942dd4f1b",
                "projected_fields": [
                    "year",
                    "recorded_rate_per_100k",
                    "bound_lower_per_100k",
                    "bound_upper_per_100k",
                    "gamma_min_reporting_prob",
                ],
                "filters": [
                    {
                        "field_name": "gamma_min_reporting_prob",
                        "op": "eq",
                        "bound_param_key": "sel_gamma",
                    }
                ],
                "spatial_crosswalk_id": None,
            }
        ],
        "narrative_runs": [
            {
                "segment_id": "seg_abstention_lead",
                "min_disclosure_depth": "summary",
                "template_text": "Coverage shifted across {{metric:agency_coverage_shift}} of precincts.",
                "assertion_ids": ["0193a4d0-2200-7000-8000-aabbccddeeff"],
                "evidence_span_ids": [],
                "metric_tokens": [
                    {
                        "token_key": "agency_coverage_shift",
                        "analytical_run_id": "0193a4e2-1100-7000-9b00-001122334455",
                        "metric_name": "pct_precinct_reporting_regime_shift",
                    }
                ],
                "epistemic_status": "methodological_abstention",
            }
        ],
        "view_blocks": [
            {
                "block_type": "abstention_diagnostic",
                "block_id": "blk_gate1_refusal",
                "min_disclosure_depth": "summary",
                "failed_gate": "GATE_1_UNIDENTIFIED_REPORTING_DYNAMICS",
                "requested_target_description": "2027-2032 County X Forecast",
                "formal_obstruction_summary": {
                    "segment_id": "seg_gate1_math",
                    "min_disclosure_depth": "contextual",
                    "template_text": "Observed NIBRS counts confound reporting reform with incidence.",
                    "assertion_ids": ["0193a4d0-2200-7000-8000-aabbccddeeff"],
                    "evidence_span_ids": [],
                    "metric_tokens": [],
                    "epistemic_status": "methodological_abstention",
                },
                "fallback_bounds_block_id": "blk_manski_historical_bounds",
                "unlock_requirements": ["Independent MSE capture-recapture list"],
            },
            {
                "block_type": "grammar_visual",
                "block_id": "blk_manski_historical_bounds",
                "min_disclosure_depth": "contextual",
                "modality": "forecast_or_abstention",
                "title_semantic": "Historical Partial-Identification Incidence Bounds",
                "data_binding_id": "manski_reporting_bounds_2015_2026",
                "mark_intent": "manski_bounds_bracket",
                "encodings": {
                    "x": {"field": "year", "semantic_type": "temporal_instant"},
                    "y_lower": {
                        "field": "bound_lower_per_100k",
                        "semantic_type": "quantitative_rate_per_capita",
                    },
                    "y_upper": {
                        "field": "bound_upper_per_100k",
                        "semantic_type": "quantitative_rate_per_capita",
                    },
                },
                "uncertainty_semantics": "partial_identification_manski_bounds",
                "forbid_central_point_line": True,
                "sensitivity_parameter_field": "gamma_min_reporting_prob",
                "emits_selection_ids": ["sel_gamma"],
            },
        ],
        "interactions": [
            {
                "selection_id": "sel_gamma",
                "trigger_kind": "sensitivity_slider",
                "source_block_id": "blk_manski_historical_bounds",
                "target_block_ids": ["blk_manski_historical_bounds"],
                "bound_field": "gamma_min_reporting_prob",
            }
        ],
    }
    parsed = UnderstandingPlan.model_validate(worked_example_json)
    assert parsed.contract_version == "sonderance.understanding_plan.v1"
    assert len(parsed.view_blocks) == 2

    # 2. Verify post-compilation assertion tombstone invalidates compiled plan on subsequent resolve
    engine = build_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    init_fts5_if_sqlite(engine)
    SessionLocal = build_session_factory(engine)
    cas = ContentAddressedStore(tmp_path / "cas")

    with SessionLocal() as session:
        fx = _seed_comprehensive_corpus(session, cas)
        compiler = DeterministicUnderstandingCompiler(
            settings=Settings(env="development", llm_provider="none", allow_synthetic_records=False)
        )
        dispute_plan = compiler.compile_plan(
            session,
            UnderstandingQuery(
                query_text="Dispute between consular memorial vs coroner inquest",
                competing_assertion_ids=(fx["asrt_corroborated"].id, fx["asrt_competing"].id),
            ),
            cas=cas,
        )
        assert resolve_understanding_plan(session, dispute_plan, cas=cas).plan.plan_id == dispute_plan.plan_id

        # Execute post-publication tombstone on one of the competing assertions
        execute_assertion_tombstone(
            session,
            assertion_id=fx["asrt_competing"].id,
            reason_code=TombstoneReasonCode.LEGAL_COMPLIANCE_REMOVAL,
            public_tombstone_note="Court-ordered redaction.",
        )

        # Subsequent resolution MUST reject the invalidated plan!
        with pytest.raises(PlanVerificationError, match="TOMBSTONED_REDACTED"):
            resolve_understanding_plan(session, dispute_plan, cas=cas)

