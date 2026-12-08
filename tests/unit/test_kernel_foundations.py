"""Unit & property-based tests for Ring 0 Immutable Epistemic Kernel."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.citations import (
    MerkleProofStep,
    TombstoneReasonCode,
    create_publication_snapshot,
    execute_assertion_tombstone,
    generate_citation_bundle,
    verify_merkle_inclusion,
)
from sonderance.kernel.db import Base, build_engine, build_session_factory, init_fts5_if_sqlite
from sonderance.kernel.edtf import (
    AllenRelation,
    SetSemantics,
    definitely_before,
    definitely_during,
    evaluate_allen_relations,
    parse_edtf,
    possibly_overlaps_or_cooccurs,
)
from sonderance.kernel.epistemic import (
    CorroborationProfile,
    EpistemicStateVector,
    EvidentiaryStatus,
    ExtractionCalibration,
    ExtractionOriginMode,
    HumanReviewStatus,
    Polarity,
    PublicationState,
    RiskTier,
)
from sonderance.kernel.ids import (
    ArkObjectKind,
    SyntheticLeakageError,
    assert_synthetic_allowed,
    canonical_sha256,
    generate_record_salt,
    mint_ark,
    new_uuid7,
    salted_envelope_commitment,
    synthetic_uuid,
)
from sonderance.kernel.lineage import (
    add_lineage_dependency,
    count_independent_provenance_chains,
    register_lineage_node,
)
from sonderance.kernel.models import (
    AnalyticalRun,
    Assertion,
    AssertionRevision,
    CommunityStewardshipPolicy,
    Entity,
    EvidenceSpan,
    SourceArtifact,
    StatisticalDataset,
)
from sonderance.kernel.stewardship import evaluate_two_lattice_stewardship


def test_edtf_interval_vs_one_of_set_and_allen_algebra() -> None:
    exact_rock_springs = parse_edtf("1885-09-02")
    assert exact_rock_springs.min_start == exact_rock_springs.max_end
    assert exact_rock_springs.guaranteed_core_days() == 1

    approx_tulsa = parse_edtf("1921-05~")
    assert approx_tulsa.is_approximate is True
    assert definitely_before(exact_rock_springs, approx_tulsa)

    # Continuous WWII camp interval vs EDTF Level 2 One-of-a-Set
    camp_continuous = parse_edtf("1942-02/1945-09")
    one_of_set = parse_edtf("[1942-02..1945-09]")
    assert camp_continuous.set_semantics == SetSemantics.CONTINUOUS_INTERVAL
    assert one_of_set.set_semantics == SetSemantics.ONE_OF_SET
    assert camp_continuous.max_start < camp_continuous.min_end
    assert one_of_set.max_start > one_of_set.min_end
    assert camp_continuous.guaranteed_core_days() > 1000
    assert one_of_set.guaranteed_core_days() == 0

    hearing_1943 = parse_edtf("1943-06-15")
    assert definitely_during(hearing_1943, camp_continuous) is True
    assert definitely_during(hearing_1943, one_of_set) is False
    assert possibly_overlaps_or_cooccurs(hearing_1943, one_of_set) is True

    rels = evaluate_allen_relations(exact_rock_springs, camp_continuous)
    assert AllenRelation.BEFORE in rels["DEFINITE"]


def test_5d_epistemic_vector_invariants() -> None:
    # Anti-Seshat NA!=0 invariant: DOCUMENTED_ABSENCE_OF_EVIDENCE requires search scope
    with pytest.raises(ValidationError):
        EpistemicStateVector(
            polarity=Polarity.DOCUMENTED_ABSENCE_OF_EVIDENCE,
            evidentiary_status=EvidentiaryStatus.PRIMARY_CONTEMPORANEOUS,
        )

    valid_absence = EpistemicStateVector(
        polarity=Polarity.DOCUMENTED_ABSENCE_OF_EVIDENCE,
        evidentiary_status=EvidentiaryStatus.PRIMARY_CONTEMPORANEOUS,
        corroboration_profile=CorroborationProfile(
            absence_of_evidence_scope="Sweetwater County Grand Jury Docket Oct 1885 (100% extant pages audited)"
        ),
    )
    assert valid_absence.polarity == Polarity.DOCUMENTED_ABSENCE_OF_EVIDENCE

    # Anti-wire-echo invariant: CORROBORATED_MULTI_SOURCE requires >=2 independent chains
    with pytest.raises(ValidationError):
        EpistemicStateVector(
            evidentiary_status=EvidentiaryStatus.CORROBORATED_MULTI_SOURCE,
            corroboration_profile=CorroborationProfile(
                supporting_evidence_span_count=15,
                independent_provenance_chain_count=1,
            ),
        )

    # Machine candidate cannot claim verified status or historical consensus
    with pytest.raises(ValidationError):
        EpistemicStateVector(
            evidentiary_status=EvidentiaryStatus.HISTORICAL_CONSENSUS,
            extraction_calibration=ExtractionCalibration(
                origin_mode=ExtractionOriginMode.UNVERIFIED_MACHINE_CANDIDATE,
                human_review_status=HumanReviewStatus.UNREVIEWED,
            ),
        )


def test_synthetic_isolation_guards() -> None:
    syn_id = synthetic_uuid("fixture-alpha")
    with pytest.raises(SyntheticLeakageError):
        assert_synthetic_allowed(
            is_synthetic=True,
            uri="SYNTHETIC://fixture/alpha",
            record_id=syn_id,
            allow_synthetic=False,  # production mode blocks
        )
    with pytest.raises(SyntheticLeakageError):
        assert_synthetic_allowed(
            is_synthetic=True,
            uri="https://www.loc.gov/item/real-looking",
            record_id=syn_id,
            allow_synthetic=True,
        )


def test_merkle_snapshot_tombstone_and_lineage_invalidation(tmp_path: Path) -> None:
    engine = build_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    init_fts5_if_sqlite(engine)
    SessionLocal = build_session_factory(engine)
    cas = ContentAddressedStore(tmp_path / "cas")

    with SessionLocal() as session:
        # Test wire-service genealogical deduplication
        root_wire = SourceArtifact(
            ark_id=mint_ark(ArkObjectKind.SOURCE, "ap-wire-1"),
            uri="https://www.loc.gov/item/ap-root-1",
            title="Associated Press Dispatch",
            source_type="NEWSPAPER",
            content_sha256="a" * 64,
        )
        session.add(root_wire)
        session.flush()

        reprint_a = SourceArtifact(
            ark_id=mint_ark(ArkObjectKind.SOURCE, "reprint-a"),
            uri="https://www.loc.gov/item/reprint-a",
            title="Regional Reprint A",
            source_type="NEWSPAPER",
            provenance_chain_root_id=root_wire.id,
            content_sha256="b" * 64,
        )
        reprint_b = SourceArtifact(
            ark_id=mint_ark(ArkObjectKind.SOURCE, "reprint-b"),
            uri="https://www.loc.gov/item/reprint-b",
            title="Regional Reprint B",
            source_type="NEWSPAPER",
            provenance_chain_root_id=root_wire.id,
            content_sha256="c" * 64,
        )
        session.add_all([reprint_a, reprint_b])
        session.flush()

        sp_a = EvidenceSpan(
            ark_id=mint_ark(ArkObjectKind.SPAN, "sp-a"),
            source_id=reprint_a.id,
            exact_quote="Dispatch text A",
            span_sha256="1" * 64,
        )
        sp_b = EvidenceSpan(
            ark_id=mint_ark(ArkObjectKind.SPAN, "sp-b"),
            source_id=reprint_b.id,
            exact_quote="Dispatch text B",
            span_sha256="2" * 64,
        )
        session.add_all([sp_a, sp_b])
        session.flush()

        # Two reprints of the same wire dispatch yield 1 independent provenance chain!
        assert count_independent_provenance_chains(session, [sp_a.id, sp_b.id]) == 1

        # Create entity & two published assertions
        ent = Entity(
            ark_id=mint_ark(ArkObjectKind.ENTITY, "event-1"),
            entity_type="HISTORICAL_EVENT",
            canonical_label="Rock Springs Massacre (1885)",
        )
        session.add(ent)
        session.flush()

        created_assertions: list[tuple[Assertion, dict[str, str]]] = []
        for idx in (1, 2):
            a_id = new_uuid7()
            salt = generate_record_salt()
            bounds = parse_edtf("1885-09-02")
            vec = EpistemicStateVector(
                evidentiary_status=EvidentiaryStatus.PRIMARY_CONTEMPORANEOUS
            )
            payload = {"idx": str(idx), "statement": f"Verified claim {idx}"}
            digest = canonical_sha256(payload)
            commit = salted_envelope_commitment(salt, payload)

            asrt = Assertion(
                id=a_id,
                ark_id=mint_ark(ArkObjectKind.ASSERTION, a_id),
                subject_entity_id=ent.id,
                predicate=f"claim_{idx}",
                publication_state=PublicationState.PUBLISHED.value,
                record_salt_hex=salt,
            )
            session.add(asrt)
            session.flush()

            rev = AssertionRevision(
                ark_id=mint_ark(ArkObjectKind.ASSERTION, a_id, version=1),
                assertion_id=asrt.id,
                version_number=1,
                summary_statement=payload["statement"],
                valid_edtf="1885-09-02",
                valid_min_start=bounds.min_start,
                valid_max_start=bounds.max_start,
                valid_min_end=bounds.min_end,
                valid_max_end=bounds.max_end,
                valid_precision=bounds.precision.value,
                valid_set_semantics=bounds.set_semantics.value,
                epistemic_vector_json=vec.model_dump(mode="json"),
                created_by="historian_1",
                change_rationale="Initial verified entry",
                canonical_sha256=digest,
                salted_commitment_hex=commit,
            )
            session.add(rev)
            session.flush()
            asrt.current_revision_id = rev.id
            created_assertions.append((asrt, payload))

        # Snapshot both assertions
        snap = create_publication_snapshot(
            session,
            edition_tag="2026.12",
            title="Test Edition",
            assertion_ids=[created_assertions[0][0].id, created_assertions[1][0].id],
            responsible_contributors=["Dr. Lin"],
        )

        # Register downstream analytical run depending on assertion 1
        pq_sha, pq_rel, pq_schema = cas.put_parquet_rows([{"year": 1885, "count": 28}])
        ds = StatisticalDataset(
            ark_id=mint_ark(ArkObjectKind.DATASET, "ds-1"),
            slug="wyoming-1885",
            version="1.0.0",
            title="Wyoming Historical Panel",
            unit_of_analysis="county-year",
            universe_definition="Territorial counties",
            denominator_methodology="1880/1890 Census linear interpolation",
            temporal_coverage_edtf="1880/1890",
            geographic_scope="Wyoming Territory",
            source_modality="ARCHIVAL_EXTRACTION",
            license_uri="https://creativecommons.org/publicdomain/zero/1.0/",
            parquet_sha256=pq_sha,
            parquet_cas_relpath=pq_rel,
            row_count=1,
            schema_json=pq_schema,
        )
        session.add(ds)
        session.flush()

        run = AnalyticalRun(
            ark_id=mint_ark(ArkObjectKind.ANALYTICAL_RUN, "run-1"),
            dataset_id=ds.id,
            research_question="Baseline rate check",
            method_family="DESCRIPTIVE_EB_SHRINKAGE",
            spec_ast_json={"op": "eb_shrinkage"},
            spec_sha256="f" * 64,
            code_version="0.1.0",
            estimates_json={"rate": 28.0},
            uncertainty_json={"ci_95": [19.0, 39.0]},
            canonical_sha256="e" * 64,
        )
        session.add(run)
        session.flush()

        n_asrt1 = register_lineage_node(
            session,
            node_kind="ASSERTION",
            object_id=created_assertions[0][0].id,
            ark_id=created_assertions[0][0].ark_id,
            content_sha256="1" * 64,
        )
        n_run = register_lineage_node(
            session,
            node_kind="ANALYTICAL_RUN",
            object_id=run.id,
            ark_id=run.ark_id,
            content_sha256="e" * 64,
        )
        add_lineage_dependency(
            session,
            upstream_node_id=n_asrt1.id,
            downstream_node_id=n_run.id,
            derivation_role="CONTEXT_CONSTRAINT",
        )

        # Now execute tombstone on assertion 1!
        tomb = execute_assertion_tombstone(
            session,
            assertion_id=created_assertions[0][0].id,
            reason_code=TombstoneReasonCode.CONSENT_WITHDRAWN,
            public_tombstone_note="Survivor descendant requested redaction of private testimony.",
        )
        assert tomb["salt_shredded"] is True
        assert tomb["invalidated_downstream_count"] == 1
        assert run.freshness_status == "INVALIDATED_RETRACTED"

        # Citation on tombstoned assertion returns COAR Tombstone
        cite_tomb = generate_citation_bundle(session, ark_id=created_assertions[0][0].ark_id)
        assert cite_tomb["status"] == "TOMBSTONED_REDACTED"
        assert cite_tomb["coar_tombstone"]["type"] == "Tombstone"

        # AND assertion 2 STILL cryptographically verifies against the original published Merkle root!
        asrt2, payload2 = created_assertions[1]
        leaf2 = next(
            lf for lf in snap.leaf_commitments_json if lf["assertion_id"] == str(asrt2.id)
        )
        proof_steps = [
            MerkleProofStep(sibling_hash=p["sibling_hash"], position=p["position"])
            for p in leaf2["merkle_proof"]
        ]
        assert verify_merkle_inclusion(
            record_salt_hex=asrt2.record_salt_hex or "",
            canonical_payload=payload2,
            proof=proof_steps,
            expected_root_hex=snap.merkle_root_sha256,
        )

        # Two-Lattice Stewardship check: Public Accountability Floor prevents hiding a STATUTE
        session.add(
            CommunityStewardshipPolicy(
                community_slug="restricted-group",
                community_name="Restricted Group",
                access_level="EMBARGOED_OR_SACRED",
                required_attribution_notice="Steward notice A",
            )
        )
        session.flush()
        dec_statute = evaluate_two_lattice_stewardship(
            session,
            stewardship_communities=["restricted-group"],
            risk_tier=RiskTier.R0_PUBLIC_ARCHIVAL.value,
            source_type="STATUTE",
            caller_communities=set(),
        )
        assert dec_statute.public_accountability_floor_applied is True
        assert dec_statute.allowed_for_caller is True
