"""Unit & end-to-end tests for `DurableJobWorker` (`src/sonderance/worker.py`) and the
30-Year Offline Static Archival Edition Reader (`src/sonderance/understanding/static_viewer.py`
and `src/sonderance/understanding/archival_export.py`).
"""

from __future__ import annotations

import json
import shutil
import signal
import subprocess
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from sonderance.config import Settings, get_settings
from sonderance.dynamics.specs import register_statistical_dataset
from sonderance.ingestion import persist_source_artifact
from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.citations import (
    TombstoneReasonCode,
    execute_assertion_tombstone,
    execute_source_tombstone,
)
from sonderance.kernel.db import (
    Base,
    build_engine,
    build_session_factory,
    init_fts5_if_sqlite,
)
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
    RiskTier,
    SpatialPrecision,
)
from sonderance.kernel.ids import (
    SYNTHETIC_CANARY_TOKEN,
    ArkObjectKind,
    canonical_json_bytes,
    canonical_sha256,
    generate_record_salt,
    mint_ark,
    new_uuid7,
    salted_envelope_commitment,
    sha256_bytes,
    synthetic_uuid,
)
from sonderance.kernel.jobs import enqueue_job, request_job_cancellation
from sonderance.kernel.models import (
    AnalyticalRun,
    Assertion,
    AssertionEvidenceLink,
    AssertionRevision,
    CommunityStewardshipPolicy,
    DurableJob,
    Entity,
    EntityAlias,
    EvidenceSpan,
    ForecastRegistration,
    Place,
    PlaceLocation,
    ResearchTask,
    SkosConcept,
    SourceArtifact,
    StatisticalDataset,
)
from sonderance.understanding.archival_export import (
    RO_CRATE_1_2_CONTEXT,
    ArchivalIntegrityError,
    export_archival_edition,
    verify_archival_edition,
)
from sonderance.understanding.static_viewer import STATIC_VIEWER_REQUIRED_FILES
from sonderance.worker import (
    BUILTIN_JOB_TYPES,
    DurableJobWorker,
    JobExecutionContext,
    run_worker_cli,
)


def _recompute_manifest(edition_dir: Path) -> None:
    """Helper used exclusively in negative security tests to isolate content checks from SHA checks."""
    manifest_path = edition_dir / "MANIFEST.sha256"
    all_files = sorted(
        (p for p in edition_dir.rglob("*") if p.is_file() and p != manifest_path),
        key=lambda p: p.relative_to(edition_dir).as_posix(),
    )
    lines = [
        f"{sha256_bytes(fp.read_bytes())}  {fp.relative_to(edition_dir).as_posix()}"
        for fp in all_files
    ]
    manifest_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# 1. DURABLE JOB WORKER: ALL 5 BUILT-IN HANDLERS + PROHIBITED ESTIMAND GUARD
# ---------------------------------------------------------------------------


def test_worker_executes_all_five_builtin_handlers_end_to_end(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'worker_e2e.sqlite'}"
    cas_dir = tmp_path / "cas"
    settings = Settings(
        env="testing",
        database_url=db_url,
        cas_dir=cas_dir,
        allow_synthetic_records=False,
        edition_tag="2026.12",
    )
    engine = build_engine(db_url)
    Base.metadata.create_all(engine)
    init_fts5_if_sqlite(engine)
    session_factory = build_session_factory(engine)
    cas = ContentAddressedStore(cas_dir)

    worker = DurableJobWorker(
        session_factory,
        cas,
        settings=settings,
        worker_id="worker-unit-e2e",
        lease_seconds=180,
    )
    assert set(BUILTIN_JOB_TYPES).issubset(set(worker.registered_job_types))

    try:
        # 1. Built-in handler: "seed_curated_corpus"
        with session_factory() as s:
            j_seed = enqueue_job(
                s,
                job_type="seed_curated_corpus",
                payload={},
                dedup_key="seed-corpus-1",
            )
            seed_job_id = j_seed.id
            s.commit()

        done_seed = worker.run_once()
        assert done_seed is not None and done_seed.id == seed_job_id
        assert done_seed.status == "COMPLETED"
        assert done_seed.progress_pct == 100.0
        assert done_seed.lease_expires_at is None
        assert done_seed.locked_by is None
        assert done_seed.result_json is not None
        assert done_seed.result_json["sources_count"] >= 3
        assert done_seed.result_json["assertions_count"] >= 3

        # 2. Built-in handler: "extract_source_candidates"
        with session_factory() as s:
            src_tacoma = persist_source_artifact(
                s,
                cas,
                uri="https://www.loc.gov/item/tacoma-chronicle-1885-11-04/",
                title="Tacoma Ledger Dispatch (Nov 4, 1885)",
                source_type="NEWSPAPER",
                reported_edtf="1885-11-04",
                raw_text=(
                    "On November 3, 1885, 2 Chinese persons were injured during the forced "
                    "expulsion from Tacoma."
                ),
            )
            j_ext = enqueue_job(
                s,
                job_type="extract_source_candidates",
                payload={
                    "source_id": str(src_tacoma.id),
                    "default_subject_label": "1885 Tacoma Expulsion",
                    "default_valid_edtf": "1885-11-03",
                },
            )
            ext_job_id = j_ext.id
            s.commit()

        done_ext = worker.run_once()
        assert done_ext is not None and done_ext.id == ext_job_id
        assert done_ext.status == "COMPLETED"
        assert done_ext.result_json is not None
        assert done_ext.result_json["created_assertion_count"] >= 1
        with session_factory() as s:
            for aid_str in done_ext.result_json["assertion_ids"]:
                from uuid import UUID

                asrt_row = s.get(Assertion, UUID(aid_str))
                assert asrt_row is not None
                assert asrt_row.publication_state == PublicationState.DRAFT_QUARANTINE.value

        # 3. Built-in handler: "prioritize_research_tasks"
        with session_factory() as s:
            j_prio = enqueue_job(
                s,
                job_type="prioritize_research_tasks",
                payload={"persist": True},
            )
            prio_job_id = j_prio.id
            s.commit()

        done_prio = worker.run_once()
        assert done_prio is not None and done_prio.id == prio_job_id
        assert done_prio.status == "COMPLETED"
        assert done_prio.result_json is not None
        assert done_prio.result_json["task_count"] >= 1
        with session_factory() as s:
            assert s.query(ResearchTask).count() >= 1

        # 4. Built-in handler: "analytical_run" (valid EB run + prohibited estimand failure capture)
        with session_factory() as s:
            ds = register_statistical_dataset(
                s,
                cas,
                slug="county-historical-rates",
                version="1.0.0",
                title="County Historical Incident Panel",
                unit_of_analysis="county-year",
                universe_definition="Western territorial counties",
                denominator_methodology="Decennial Census",
                temporal_coverage_edtf="1880/1890",
                geographic_scope="Western Territories",
                source_modality="MULTI_ARCHIVE_COMPILATION",
                missingness_regime="MNAR",
                license_uri="https://creativecommons.org/publicdomain/zero/1.0/",
                rows=[
                    {"unit_id": "sweetwater", "count": 28, "population": 8500},
                    {"unit_id": "uinta", "count": 4, "population": 6200},
                    {"unit_id": "albany", "count": 1, "population": 9100},
                ],
            )
            j_run_ok = enqueue_job(
                s,
                job_type="analytical_run",
                payload={
                    "dataset_id": str(ds.id),
                    "research_question": "Empirical Bayes rate shrinkage across territorial counties",
                    "epistemic_rung": AnalyticalEpistemicRung.RUNG_1_DESCRIPTIVE_OBSERVED.value,
                    "unit_of_analysis": "county-year",
                    "target_inferential_level": "AGGREGATE_ECOLOGICAL",
                    "estimand_label": "shrunk_incident_rate_per_100k",
                    "method_config": {"method": "eb_shrinkage"},
                },
            )
            j_run_bad = enqueue_job(
                s,
                job_type="analytical_run",
                payload={
                    "dataset_id": str(ds.id),
                    "research_question": "Optimize predictive policing patrol allocation by neighborhood",
                    "epistemic_rung": AnalyticalEpistemicRung.RUNG_1_DESCRIPTIVE_OBSERVED.value,
                    "unit_of_analysis": "county-year",
                    "target_inferential_level": "AGGREGATE_ECOLOGICAL",
                    "estimand_label": "predictive_policing_patrol_allocation",
                    "method_config": {"method": "eb_shrinkage"},
                },
            )
            ok_run_job_id, bad_run_job_id = j_run_ok.id, j_run_bad.id
            s.commit()

        done_run_ok = worker.run_once()
        assert done_run_ok is not None and done_run_ok.id == ok_run_job_id
        assert done_run_ok.status == "COMPLETED"
        assert done_run_ok.result_json is not None
        assert done_run_ok.result_json["method_family"] == "EB_SHRINKAGE"

        done_run_bad = worker.run_once()
        assert done_run_bad is not None and done_run_bad.id == bad_run_job_id
        assert done_run_bad.status == "FAILED"
        assert done_run_bad.lease_expires_at is None
        assert done_run_bad.locked_by is None
        assert "ProhibitedEstimandError" in (done_run_bad.error_message or "")

        # 5. Built-in handler: "export_archival_edition"
        edition_out = tmp_path / "worker_exported_edition"
        with session_factory() as s:
            j_exp = enqueue_job(
                s,
                job_type="export_archival_edition",
                payload={
                    "edition_dir": str(edition_out),
                    "edition_tag": "2026.12",
                    "title": "Worker Exported Preservation Edition",
                },
            )
            exp_job_id = j_exp.id
            s.commit()

        done_exp = worker.run_once()
        assert done_exp is not None and done_exp.id == exp_job_id
        assert done_exp.status == "COMPLETED"
        assert done_exp.result_json is not None
        assert done_exp.result_json["is_valid"] is True
        for req_viewer_rel in STATIC_VIEWER_REQUIRED_FILES:
            assert (edition_out / req_viewer_rel).is_file()
    finally:
        engine.dispose()


# ---------------------------------------------------------------------------
# 2. CUSTOM HANDLERS, COOPERATIVE CANCELLATION, STALE RECOVERY & WORKER CLI
# ---------------------------------------------------------------------------


def test_worker_custom_handlers_cancellation_drain_signal_stop_and_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_url = f"sqlite:///{tmp_path / 'worker_lifecycle.sqlite'}"
    cas_dir = tmp_path / "cas_lifecycle"
    settings = Settings(
        env="testing",
        database_url=db_url,
        cas_dir=cas_dir,
        allow_synthetic_records=True,
    )
    engine = build_engine(db_url)
    Base.metadata.create_all(engine)
    init_fts5_if_sqlite(engine)
    session_factory = build_session_factory(engine)
    cas = ContentAddressedStore(cas_dir)

    worker = DurableJobWorker(
        session_factory,
        cas,
        settings=settings,
        worker_id="worker-lifecycle",
        lease_seconds=120,
    )

    try:
        # A. Custom handler with progress & lease renewal
        progress_trace: list[tuple[float, str | None]] = []

        def _custom_digest_handler(ctx: JobExecutionContext) -> dict[str, Any]:
            p1 = ctx.report_progress(35.0, "Computing digest stage 1")
            progress_trace.append((p1.progress_pct, p1.progress_message))
            ctx.renew_lease()
            p2 = ctx.report_progress(80.0, "Computing digest stage 2")
            progress_trace.append((p2.progress_pct, p2.progress_message))
            return {"doubled": int(ctx["value"]) * 2}

        worker.register_handler("custom_digest", _custom_digest_handler)

        with session_factory() as s:
            j_custom = enqueue_job(s, job_type="custom_digest", payload={"value": 21})
            custom_id = j_custom.id
            s.commit()

        done_custom = worker.run_once()
        assert done_custom is not None and done_custom.id == custom_id
        assert done_custom.status == "COMPLETED"
        assert done_custom.result_json == {"doubled": 42}
        assert progress_trace == [
            (35.0, "Computing digest stage 1"),
            (80.0, "Computing digest stage 2"),
        ]

        # B. Cooperative cancellation mid-execution rolls back uncommitted domain writes!
        def _cancellable_handler(ctx: JobExecutionContext) -> dict[str, Any]:
            # Simulate external API caller committing cancellation while handler is computing
            with session_factory() as ext_s:
                request_job_cancellation(ext_s, job_id=ctx.job_id)
                ext_s.commit()

            # Stage an uncommitted Entity row inside ctx.session before next cooperative check
            ctx.session.add(
                Entity(
                    ark_id=mint_ark(ArkObjectKind.ENTITY, "should-rollback-on-cancel"),
                    entity_type="HISTORICAL_EVENT",
                    canonical_label="Uncommitted Entity Rolled Back On Cancel",
                )
            )
            ctx.session.flush()

            # Next cooperative check / progress update detects cancel_requested and aborts!
            ctx.report_progress(50.0, "Should abort before committing")
            return {"unreachable": True}

        worker.register_handler("cancellable_task", _cancellable_handler)

        with session_factory() as s:
            j_cancel = enqueue_job(s, job_type="cancellable_task", payload={})
            cancel_id = j_cancel.id
            s.commit()

        done_cancel = worker.run_once()
        assert done_cancel is not None and done_cancel.id == cancel_id
        assert done_cancel.status == "CANCELLED"
        assert done_cancel.lease_expires_at is None
        assert done_cancel.locked_by is None

        # Confirm partial Entity insert inside ctx.session was rolled back cleanly!
        with session_factory() as s:
            leaked_ent = (
                s.query(Entity)
                .filter(Entity.canonical_label == "Uncommitted Entity Rolled Back On Cancel")
                .first()
            )
            assert leaked_ent is None

        # C. Unknown job_type fails gracefully via fail_job + drain_queue drains multiple jobs
        with session_factory() as s:
            j_unknown = enqueue_job(s, job_type="nonexistent_handler_xyz", payload={})
            enqueue_job(s, job_type="custom_digest", payload={"value": 5})
            enqueue_job(s, job_type="custom_digest", payload={"value": 9})
            unknown_id = j_unknown.id
            s.commit()

        drained = worker.drain_queue(max_jobs=10)
        assert drained == 3
        with session_factory() as s:
            unk_row = s.get(DurableJob, unknown_id)
            assert unk_row is not None
            assert unk_row.status == "FAILED"
            assert "UnhandledJobTypeError" in (unk_row.error_message or "")

        # D. Stale-lease recovery by worker when previous worker crashed mid-run
        with session_factory() as s:
            abandoned = DurableJob(
                job_type="custom_digest",
                payload_json={"value": 50},
                status="RUNNING",
                attempts=1,
                max_attempts=3,
                locked_by="crashed-worker-old",
                lease_expires_at=datetime.now(UTC) - timedelta(seconds=45),
            )
            s.add(abandoned)
            s.commit()
            abandoned_id = abandoned.id

        recovered = worker.run_once()
        assert recovered is not None and recovered.id == abandoned_id
        assert recovered.status == "COMPLETED"
        assert recovered.attempts == 2
        assert recovered.result_json == {"doubled": 100}

        # E. run_forever graceful stop via SIGINT signal in main thread
        with session_factory() as s:
            enqueue_job(s, job_type="custom_digest", payload={"value": 7})
            s.commit()

        def _send_sigint_soon() -> None:
            time.sleep(0.06)
            signal.raise_signal(signal.SIGINT)

        stopper = threading.Thread(target=_send_sigint_soon, daemon=True)
        stopper.start()
        forever_processed = worker.run_forever(
            poll_interval_seconds=0.5, install_signal_handlers=True
        )
        stopper.join(timeout=2.0)
        assert forever_processed == 1
        assert worker.stop_requested is True

        # F. run_worker_cli (--once and --drain)
        monkeypatch.setenv("SONDERANCE_DATABASE_URL", db_url)
        monkeypatch.setenv("SONDERANCE_CAS_DIR", str(cas_dir))
        get_settings.cache_clear()
        try:
            with session_factory() as s:
                enqueue_job(s, job_type="prioritize_research_tasks", payload={"persist": False})
                s.commit()
            rc_once = run_worker_cli(["--once", "--worker-id", "cli-test-worker"])
            assert rc_once == 0
            rc_drain = run_worker_cli(["--drain", "--max-jobs", "5"])
            assert rc_drain == 0
        finally:
            get_settings.cache_clear()
    finally:
        engine.dispose()


# ---------------------------------------------------------------------------
# 3. 30-YEAR OFFLINE STATIC EDITION READER, MANSKI SVG & INTEGRITY VERIFIER
# ---------------------------------------------------------------------------


def test_static_edition_viewer_bundle_manski_no_central_line_and_tamper_guards(
    tmp_path: Path,
) -> None:
    engine = build_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    init_fts5_if_sqlite(engine)
    session_factory = build_session_factory(engine)
    cas = ContentAddressedStore(tmp_path / "cas")
    edition_dir = tmp_path / "edition-2026.12-viewer"

    with session_factory() as session:
        # Stewardship policies: 1 public attribution, 1 sacred embargo
        session.add_all(
            [
                CommunityStewardshipPolicy(
                    community_slug="descendant-memorial-council",
                    community_name="Descendant Memorial Council",
                    access_level="ATTRIBUTION_AND_WARNING_REQUIRED",
                    required_attribution_notice="Cite with community historical context.",
                ),
                CommunityStewardshipPolicy(
                    community_slug="sacred-embargo-vault",
                    community_name="Sacred Embargo Vault",
                    access_level="EMBARGOED_OR_SACRED",
                    forbid_generative_training=True,
                ),
            ]
        )

        # SKOS-XL controlled vocabulary with hidden derogatory historical slur
        session.add(
            SkosConcept(
                ark_id=mint_ark(ArkObjectKind.VOCAB, "chinese-coal-miners"),
                scheme_code="HISTORICAL_GROUPS",
                concept_slug="chinese-coal-miners-1885",
                pref_label_en="19th-Century Chinese Coal Miners",
                scope_note="Reparative controlled descriptor.",
                labels_xl_json=[
                    {"literal_form": "Chinese Laborers", "lexical_role": "HISTORICAL_ADMIN"},
                    {
                        "literal_form": "SENSITIVE_SLUR_TOKEN_MUST_NOT_APPEAR_IN_VIEWER",
                        "lexical_role": "DEROGATORY_HISTORICAL_SLUR",
                    },
                ],
            )
        )

        place = Place(
            ark_id=mint_ark(ArkObjectKind.PLACE, "rock-springs-wy"),
            canonical_name="Rock Springs, Sweetwater County (Wyoming Territory)",
        )
        session.add(place)
        session.flush()
        session.add(
            PlaceLocation(
                place_id=place.id,
                spatial_precision=SpatialPrecision.NEIGHBORHOOD_WARD_OR_CAMP_SECTOR.value,
                uncertainty_radius_meters=400.0,
                latitude=41.5875,
                longitude=-109.2029,
                valid_edtf="1875/1890",
            )
        )

        # Public primary witness + Sacred source + Tombstoned source + Synthetic source
        diplomatic_bytes = (
            b" Qing Legation Note: Verified depositions attest that 28 miners were killed on "
            b"September 2, 1885 in Sweetwater County."
        )
        dip_sha, dip_rel = cas.put_bytes(diplomatic_bytes)
        src_public = SourceArtifact(
            ark_id=mint_ark(ArkObjectKind.SOURCE, "qing-note-1885"),
            uri="https://catalog.archives.gov/id/qing-note-1885",
            title="Qing Legation Diplomatic Memorial (Nov 1885)",
            source_type="DIPLOMATIC_DISPATCH",
            holding_institution="US National Archives (NARA)",
            stewardship_communities_json=["descendant-memorial-council"],
            reported_edtf="1885-11-18",
            content_sha256=dip_sha,
            cas_relpath=dip_rel,
            raw_text=diplomatic_bytes.decode("utf-8"),
        )
        src_sacred = SourceArtifact(
            ark_id=mint_ark(ArkObjectKind.SOURCE, "sacred-oral-restricted"),
            uri="https://vault.example/sacred-oral",
            title="Sacred Restricted Ceremonial Recording",
            source_type="ORAL_HISTORY",
            tk_bc_labels_json=["TK SS"],
            stewardship_communities_json=["sacred-embargo-vault"],
            risk_tier=RiskTier.R2_SENSITIVE_TRAUMA_OR_CULTURAL.value,
            content_sha256="c" * 64,
            raw_text="SACRED_RESTRICTED_TEXT_MUST_NOT_LEAK",
        )
        tomb_bytes = b"Withdrawn family letter."
        tomb_sha, tomb_rel = cas.put_bytes(tomb_bytes)
        src_tomb = SourceArtifact(
            ark_id=mint_ark(ArkObjectKind.SOURCE, "withdrawn-letter"),
            uri="https://vault.example/withdrawn-letter",
            title="Withdrawn Donor Letter",
            source_type="MANUSCRIPT_LETTER",
            content_sha256=tomb_sha,
            cas_relpath=tomb_rel,
            raw_text=tomb_bytes.decode("utf-8"),
        )
        syn_sid = synthetic_uuid("viewer-syn-src")
        src_syn = SourceArtifact(
            id=syn_sid,
            ark_id=mint_ark(ArkObjectKind.SOURCE, syn_sid),
            uri="SYNTHETIC://fixtures/viewer-leak-check",
            title="Synthetic Fixture Source",
            source_type="NEWSPAPER",
            content_sha256="d" * 64,
            is_synthetic=True,
        )
        session.add_all([src_public, src_sacred, src_tomb, src_syn])
        session.flush()
        execute_source_tombstone(
            session,
            cas,
            source_id=src_tomb.id,
            reason_code=TombstoneReasonCode.CONSENT_WITHDRAWN,
            public_tombstone_note="Withdrawn by family.",
        )

        quote_text = "28 miners were killed on September 2, 1885"
        q_start = diplomatic_bytes.decode("utf-8").index(quote_text)
        q_end = q_start + len(quote_text)
        sp_public = EvidenceSpan(
            ark_id=mint_ark(ArkObjectKind.SPAN, "sp-qing-1885"),
            source_id=src_public.id,
            exact_quote=quote_text,
            char_start=q_start,
            char_end=q_end,
            iiif_canvas_uri="https://iiif.archives.gov/qing-1885/canvas/p1",
            iiif_xywh="120,240,600,140",
            span_sha256=canonical_sha256({"quote": quote_text}),
        )
        session.add(sp_public)

        ent_event = Entity(
            ark_id=mint_ark(ArkObjectKind.ENTITY, "rock-springs-1885"),
            entity_type="HISTORICAL_EVENT",
            canonical_label="Rock Springs Massacre (1885)",
            wikidata_qid="Q2032009",
            stewardship_communities_json=["descendant-memorial-council"],
        )
        ent_living = Entity(
            ark_id=mint_ark(ArkObjectKind.ENTITY, "living-private-person"),
            entity_type="PERSON",
            canonical_label="LIVING_PRIVATE_WITNESS_DO_NOT_EXPORT",
            is_living_person=True,
            risk_tier=RiskTier.R3_LIVING_PERSON_OR_ACTIVE_LEGAL.value,
        )
        session.add_all([ent_event, ent_living])
        session.flush()
        session.add(
            EntityAlias(
                entity_id=ent_event.id,
                name_variant="1885 Rock Springs Anti-Chinese Expulsion",
                language_code="en",
            )
        )

        # Published corroborated assertion + Tombstoned assertion
        bounds = parse_edtf("1885-09-02")
        vec = EpistemicStateVector(
            comprehension_mode=ComprehensionMode.EVALUATED_HISTORICAL_ASSERTION,
            polarity=Polarity.AFFIRMED,
            evidentiary_status=EvidentiaryStatus.PRIMARY_CONTEMPORANEOUS,
            corroboration_profile=CorroborationProfile(
                supporting_evidence_span_count=1,
                independent_provenance_chain_count=1,
            ),
        )
        asrt_id = new_uuid7()
        salt = generate_record_salt()
        asrt_payload = {"summary": "At least 28 Chinese coal miners were killed on Sept 2, 1885."}
        asrt_pub = Assertion(
            id=asrt_id,
            ark_id=mint_ark(ArkObjectKind.ASSERTION, asrt_id),
            subject_entity_id=ent_event.id,
            place_id=place.id,
            predicate="fatalities_documented",
            publication_state=PublicationState.PUBLISHED.value,
            stewardship_communities_json=["descendant-memorial-council"],
            record_salt_hex=salt,
        )
        session.add(asrt_pub)
        session.flush()
        rev_pub = AssertionRevision(
            ark_id=mint_ark(ArkObjectKind.ASSERTION, asrt_id, version=1),
            assertion_id=asrt_id,
            version_number=1,
            summary_statement=asrt_payload["summary"],
            valid_edtf="1885-09-02",
            valid_min_start=bounds.min_start,
            valid_max_start=bounds.max_start,
            valid_min_end=bounds.min_end,
            valid_max_end=bounds.max_end,
            valid_precision=bounds.precision.value,
            valid_set_semantics=bounds.set_semantics.value,
            comprehension_mode=vec.comprehension_mode.value,
            polarity=vec.polarity.value,
            evidentiary_status=vec.evidentiary_status.value,
            epistemic_vector_json=vec.model_dump(mode="json"),
            created_by="historian_alpha",
            change_rationale="Primary consular deposition",
            canonical_sha256=canonical_sha256(asrt_payload),
            salted_commitment_hex=salted_envelope_commitment(salt, asrt_payload),
        )
        session.add(rev_pub)
        session.flush()
        asrt_pub.current_revision_id = rev_pub.id
        session.add(
            AssertionEvidenceLink(
                assertion_revision_id=rev_pub.id,
                evidence_span_id=sp_public.id,
                stance=EvidenceStance.SUPPORTS.value,
            )
        )

        tomb_aid = new_uuid7()
        asrt_tomb = Assertion(
            id=tomb_aid,
            ark_id=mint_ark(ArkObjectKind.ASSERTION, tomb_aid),
            subject_entity_id=ent_event.id,
            predicate="redacted_claim",
            publication_state=PublicationState.PUBLISHED.value,
            record_salt_hex=generate_record_salt(),
        )
        session.add(asrt_tomb)
        session.flush()
        rev_tomb = AssertionRevision(
            ark_id=mint_ark(ArkObjectKind.ASSERTION, tomb_aid, version=1),
            assertion_id=tomb_aid,
            version_number=1,
            summary_statement="TOMBSTONED_PRIVATE_STATEMENT",
            valid_edtf="1885-09-02",
            valid_min_start=bounds.min_start,
            valid_max_start=bounds.max_start,
            valid_min_end=bounds.min_end,
            valid_max_end=bounds.max_end,
            valid_precision=bounds.precision.value,
            valid_set_semantics=bounds.set_semantics.value,
            epistemic_vector_json=vec.model_dump(mode="json"),
            created_by="historian_alpha",
            change_rationale="Initial",
            canonical_sha256="1" * 64,
            salted_commitment_hex="2" * 64,
        )
        session.add(rev_tomb)
        session.flush()
        asrt_tomb.current_revision_id = rev_tomb.id
        execute_assertion_tombstone(
            session,
            assertion_id=tomb_aid,
            reason_code=TombstoneReasonCode.CONSENT_WITHDRAWN,
            public_tombstone_note="Redacted on request.",
        )

        # StatisticalDataset + Manski Partial-ID AnalyticalRun + EB Shrinkage Run + Forecast Abstention
        pq_rows = [
            {"year": 1880, "count": 4, "population": 6000, "completeness": 0.60},
            {"year": 1885, "count": 28, "population": 8500, "completeness": 0.70},
            {"year": 1890, "count": 6, "population": 7800, "completeness": 0.80},
        ]
        pq_sha, pq_rel, pq_schema = cas.put_parquet_rows(pq_rows)
        ds = StatisticalDataset(
            ark_id=mint_ark(ArkObjectKind.DATASET, "wyoming-coal-panel"),
            slug="wyoming-coal-panel",
            version="1.0.0",
            title="Wyoming Coal Settlement Panel (1880-1890)",
            unit_of_analysis="territory-quinquennium",
            universe_definition="Territorial coal settlements",
            denominator_methodology="US Decennial Census",
            temporal_coverage_edtf="1880/1890",
            geographic_scope="Wyoming Territory",
            source_modality="MULTI_ARCHIVE_COMPILATION",
            missingness_regime="MNAR",
            license_uri="https://creativecommons.org/licenses/by/4.0/",
            parquet_sha256=pq_sha,
            parquet_cas_relpath=pq_rel,
            row_count=len(pq_rows),
            schema_json=pq_schema,
        )
        session.add(ds)
        session.flush()

        manski_run = AnalyticalRun(
            ark_id=mint_ark(ArkObjectKind.ANALYTICAL_RUN, "manski-bounds-run-1"),
            dataset_id=ds.id,
            research_question="Nonparametric Manski bounds on under-recorded 1880-1890 violence rates",
            method_family="MANSKI_PARTIAL_ID_BOUNDS",
            epistemic_rung=AnalyticalEpistemicRung.RUNG_4_IDENTIFIED_OR_BOUNDED_CAUSAL.value,
            spec_ast_json={"method": "manski_bounds"},
            spec_sha256=canonical_sha256({"method": "manski_bounds"}),
            code_version="0.1.0",
            estimates_json={
                "bounds": [
                    {"year": 1880, "lower_bound": 66.7, "upper_bound": 111.1},
                    {"year": 1885, "lower_bound": 329.4, "upper_bound": 470.6},
                ]
            },
            uncertainty_json={"uncertainty_semantics": "PARTIAL_IDENTIFICATION_MANSKI_BOUNDS"},
            canonical_sha256=canonical_sha256({"run": "manski-1"}),
        )
        eb_run = AnalyticalRun(
            ark_id=mint_ark(ArkObjectKind.ANALYTICAL_RUN, "eb-shrinkage-run-1"),
            dataset_id=ds.id,
            research_question="Empirical Bayes rate shrinkage across settlement periods",
            method_family="EB_RATE_SHRINKAGE",
            epistemic_rung=AnalyticalEpistemicRung.RUNG_1_DESCRIPTIVE_OBSERVED.value,
            spec_ast_json={"method": "eb_shrinkage"},
            spec_sha256=canonical_sha256({"method": "eb_shrinkage"}),
            code_version="0.1.0",
            estimates_json={
                "global_reference_rate": 168.0,
                "units": [
                    {
                        "unit_id": "1880",
                        "crude_rate": 66.7,
                        "shrunk_posterior_mean_rate": 89.2,
                        "credible_lower": 41.0,
                        "credible_upper": 148.5,
                    },
                    {
                        "unit_id": "1885",
                        "crude_rate": 329.4,
                        "shrunk_posterior_mean_rate": 298.1,
                        "credible_lower": 210.4,
                        "credible_upper": 395.0,
                    },
                ],
            },
            uncertainty_json={"uncertainty_semantics": "BAYESIAN_CREDIBLE_DISTRIBUTION"},
            canonical_sha256=canonical_sha256({"run": "eb-1"}),
        )
        fc_abstain = ForecastRegistration(
            ark_id=mint_ark(ArkObjectKind.FORECAST, "fcst-wyoming-abstain"),
            dataset_id=ds.id,
            target_quantity="County Bias Incident Rate Forecast",
            geographic_scope="Sweetwater County",
            training_period="1880/1890",
            horizon_periods=5,
            eligibility_gate_passed=False,
            failed_gate_code="GATE_1_UNIDENTIFIED_REPORTING_DYNAMICS",
            abstention_rationale="Reporting propensity unidentifiable without dual-system survey.",
            model_spec_json={"gate": "v1"},
            manski_bounds_fallback_json=[
                {
                    "year": 1885,
                    "gamma_min_reporting_prob": 0.5,
                    "bound_lower_per_100k": 329.4,
                    "bound_upper_per_100k": 658.8,
                },
                {
                    "year": 1885,
                    "gamma_min_reporting_prob": 0.8,
                    "bound_lower_per_100k": 329.4,
                    "bound_upper_per_100k": 411.75,
                },
            ],
            preregistration_sha256=canonical_sha256({"fc": "abstain-1"}),
        )
        session.add_all([manski_run, eb_run, fc_abstain])
        session.commit()

        manifest = export_archival_edition(
            session,
            cas,
            edition_dir,
            edition_tag="2026.12",
            title="Sonderance 2026.12 Offline Static Viewer Test Edition",
        )

    # 1. Verify all 4 static viewer files exist and are verified in MANIFEST.sha256 & RO-Crate 1.2
    for rel_file in STATIC_VIEWER_REQUIRED_FILES:
        assert (edition_dir / rel_file).is_file()
        assert rel_file in manifest.file_digests
        assert manifest.file_digests[rel_file] == sha256_bytes((edition_dir / rel_file).read_bytes())

    report = verify_archival_edition(edition_dir, raise_on_error=True)
    assert report.is_valid is True

    rocrate = json.loads((edition_dir / "ro-crate-metadata.json").read_text(encoding="utf-8"))
    assert rocrate["@context"] == RO_CRATE_1_2_CONTEXT
    by_id = {item["@id"]: item for item in rocrate["@graph"] if isinstance(item, dict) and "@id" in item}
    root_parts = {p["@id"] for p in by_id["./"]["hasPart"]}
    for rel_file in STATIC_VIEWER_REQUIRED_FILES:
        assert rel_file in root_parts
        assert rel_file in by_id
        assert by_id[rel_file]["sha256"] == manifest.file_digests[rel_file]

    # 2. Verify strict 30-year offline longevity (zero external CDN/font/script requests)
    index_html = (edition_dir / "index.html").read_text(encoding="utf-8")
    styles_css = (edition_dir / "viewer/styles.css").read_text(encoding="utf-8")
    assert "Content-Security-Policy" in index_html
    assert 'href="viewer/styles.css"' in index_html
    assert 'src="viewer/edition_data.js"' in index_html
    assert 'src="viewer/app.js"' in index_html
    assert "https://cdn." not in index_html and "https://fonts." not in index_html
    assert "http://" not in styles_css and "https://" not in styles_css

    # 3. Verify RFC 8785 JCS canonicalization and zero sensitive/synthetic/slur leakage in edition_data.js
    raw_ed_js = (edition_dir / "viewer/edition_data.js").read_text(encoding="utf-8")
    assert raw_ed_js.startswith("window.__SONDERANCE_ARCHIVAL_EDITION__ = ")
    assert raw_ed_js.endswith(";\n")
    assert SYNTHETIC_CANARY_TOKEN not in raw_ed_js
    assert "SYNTHETIC://" not in raw_ed_js
    assert "SACRED_RESTRICTED_TEXT_MUST_NOT_LEAK" not in raw_ed_js
    assert "LIVING_PRIVATE_WITNESS_DO_NOT_EXPORT" not in raw_ed_js
    assert "TOMBSTONED_PRIVATE_STATEMENT" not in raw_ed_js
    assert "SENSITIVE_SLUR_TOKEN_MUST_NOT_APPEAR_IN_VIEWER" not in raw_ed_js

    json_slice = raw_ed_js.removeprefix("window.__SONDERANCE_ARCHIVAL_EDITION__ = ").removesuffix(";\n")
    edition_payload = json.loads(json_slice)
    # Confirm deterministic JCS canonical serialization byte-for-byte
    assert json_slice.encode("utf-8") == canonical_json_bytes(edition_payload)

    assert len(edition_payload["assertions"]) == 1
    assert edition_payload["assertions"][0]["valid_edtf"] == "1885-09-02"
    assert edition_payload["assertions"][0]["evidentiary_status"] == "PRIMARY_CONTEMPORANEOUS"
    assert "@misc{" in edition_payload["assertions"][0]["citations"]["bibtex"]

    assert len(edition_payload["evidence_spans"]) == 1
    sp_item = edition_payload["evidence_spans"][0]
    assert sp_item["exact_quote"] == "28 miners were killed on September 2, 1885"
    assert sp_item["iiif_region"] == {"x": 120, "y": 240, "w": 600, "h": 140}
    assert "Qing Legation Note" in (sp_item["prefix_context"] or "")
    assert "Sweetwater County" in (sp_item["suffix_context"] or "")
    assert sp_item["citations"]["csl_json"]["id"] == sp_item["ark_id"]

    assert len(edition_payload["datasets"]) == 1
    assert len(edition_payload["datasets"][0]["sample_rows"]) == 3
    assert len(edition_payload["snapshots"]) == 1
    assert len(edition_payload["snapshots"][0]["merkle_root_sha256"]) == 64

    manski_runs = [r for r in edition_payload["analytical_runs"] if r["forbid_central_point_line"]]
    assert len(manski_runs) == 1
    assert manski_runs[0]["chart_spec"]["forbid_central_point_line"] is True
    assert edition_payload["forecasts"][0]["forbid_central_point_line"] is True

    # 4. Syntax-check and execute viewer/edition_data.js + viewer/app.js in Node.js (if available)
    node_bin = shutil.which("node")
    if node_bin is not None:
        subprocess.run([node_bin, "--check", str(edition_dir / "viewer/edition_data.js")], check=True)
        subprocess.run([node_bin, "--check", str(edition_dir / "viewer/app.js")], check=True)

        # Verify viewer/app.js Manski SVG renderer enforces data-forbid-central-line="true" and zero midpoint marks
        app_js_text = (edition_dir / "viewer/app.js").read_text(encoding="utf-8")
        assert 'data-forbid-central-line="true"' in app_js_text
        node_eval = subprocess.run(
            [
                node_bin,
                "-e",
                """
                const fs = require("fs");
                global.window = { location: { protocol: "file:" } };
                const elements = {};
                const makeEl = (id) => ({
                  id,
                  innerHTML: "",
                  textContent: "",
                  value: "ALL",
                  classList: { toggle() {}, add() {}, remove() {} },
                  setAttribute() {},
                  removeAttribute() {},
                  addEventListener() {},
                  querySelectorAll() { return []; },
                });
                [
                  "edition-title", "edition-tag-badge", "edition-counters", "entity-filter",
                  "search-status-line", "knowledge-results", "witness-list", "witness-detail-pane",
                  "forecasts-container", "runs-container", "datasets-container",
                  "manifest-digests-table-wrap", "merkle-snapshots-list",
                  "file-drop-zone", "integrity-file-input",
                  "search-input", "kind-filter", "epistemic-filter", "witness-filter-input"
                ].forEach((id) => { elements[id] = makeEl(id); });
                global.document = {
                  readyState: "complete",
                  getElementById: (id) => elements[id] || null,
                  querySelectorAll: () => [],
                  addEventListener() {},
                };
                eval(fs.readFileSync(process.argv[1], "utf8"));
                eval(fs.readFileSync(process.argv[2], "utf8"));

                const fcHtml = elements["forecasts-container"].innerHTML;
                const runsHtml = elements["runs-container"].innerHTML;
                const witnessHtml = elements["witness-detail-pane"].innerHTML;
                const knowledgeHtml = elements["knowledge-results"].innerHTML;
                console.log(JSON.stringify({
                  hasManskiForbidAttr: fcHtml.includes('data-forbid-central-line="true"') && runsHtml.includes('data-forbid-central-line="true"'),
                  manskiHasZeroCircleOrPolyline: !fcHtml.includes("<circle") && !fcHtml.includes("<polyline"),
                  hasIiifSvg: witnessHtml.includes("xywh=120,240,600,140") && witnessHtml.includes("<svg"),
                  hasBibtexReceipt: witnessHtml.includes("@misc{"),
                  hasKnowledgeAssertion: knowledgeHtml.includes("Rock Springs Massacre (1885)"),
                }));
                """,
                str(edition_dir / "viewer/edition_data.js"),
                str(edition_dir / "viewer/app.js"),
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        dom_audit = json.loads(node_eval.stdout.strip())
        assert dom_audit["hasManskiForbidAttr"] is True
        assert dom_audit["manskiHasZeroCircleOrPolyline"] is True
        assert dom_audit["hasIiifSvg"] is True
        assert dom_audit["hasBibtexReceipt"] is True
        assert dom_audit["hasKnowledgeAssertion"] is True

    # 5. Negative Tamper & Security Guardrails inside verify_archival_edition
    app_js_path = edition_dir / "viewer/app.js"
    orig_app_js = app_js_path.read_bytes()
    app_js_path.write_bytes(orig_app_js + b"\n// tampered byte\n")
    with pytest.raises(ArchivalIntegrityError, match="SHA-256 bit-level mismatch"):
        verify_archival_edition(edition_dir, raise_on_error=True)
    app_js_path.write_bytes(orig_app_js)
    assert verify_archival_edition(edition_dir).is_valid is True

    # Injecting SYNTHETIC_CANARY_TOKEN into edition_data.js MUST fail even if MANIFEST/RO-Crate were forged
    ed_js_path = edition_dir / "viewer/edition_data.js"
    orig_ed_js = ed_js_path.read_bytes()
    orig_manifest = (edition_dir / "MANIFEST.sha256").read_bytes()
    ed_js_path.write_text(
        raw_ed_js.replace("Rock Springs", f"Rock Springs {SYNTHETIC_CANARY_TOKEN}"),
        encoding="utf-8",
    )
    _recompute_manifest(edition_dir)
    with pytest.raises(ArchivalIntegrityError, match="Synthetic canary token"):
        verify_archival_edition(edition_dir, raise_on_error=True)
    ed_js_path.write_bytes(orig_ed_js)
    (edition_dir / "MANIFEST.sha256").write_bytes(orig_manifest)
    assert verify_archival_edition(edition_dir).is_valid is True

    # Injecting an external CDN link into index.html MUST fail offline longevity check
    idx_path = edition_dir / "index.html"
    orig_idx = idx_path.read_bytes()
    idx_path.write_text(
        index_html.replace("</head>", '<script src="https://cdn.jsdelivr.net/npm/foo"></script></head>'),
        encoding="utf-8",
    )
    _recompute_manifest(edition_dir)
    with pytest.raises(ArchivalIntegrityError, match="External network/CDN dependency forbidden"):
        verify_archival_edition(edition_dir, raise_on_error=True)
    idx_path.write_bytes(orig_idx)
    (edition_dir / "MANIFEST.sha256").write_bytes(orig_manifest)
    assert verify_archival_edition(edition_dir).is_valid is True
