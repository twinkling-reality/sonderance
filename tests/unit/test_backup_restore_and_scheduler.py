"""Unit & end-to-end tests for Cryptographically Verified Database + CAS Backup/Restore
(`src/sonderance/ops/backup.py`) and Recurring Maintenance Scheduler + New Built-In Handlers
(`src/sonderance/worker.py`).
"""

from __future__ import annotations

import gzip
import io
import json
import sqlite3
import tarfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select

from sonderance.config import Settings, get_settings
from sonderance.dynamics.specs import register_statistical_dataset
from sonderance.ingestion import load_foundational_public_domain_corpus
from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.db import (
    Base,
    build_engine,
    build_session_factory,
    init_fts5_if_sqlite,
)
from sonderance.kernel.jobs import (
    claim_next_job,
    complete_job,
    enqueue_job,
    fail_job,
)
from sonderance.kernel.models import DurableJob, Entity, SourceArtifact
from sonderance.ops import (
    BACKUP_MANIFEST_FILENAME,
    BackupIntegrityError,
    BackupManifest,
    create_verified_backup,
    restore_verified_backup,
    verify_backup_bundle,
)
from sonderance.ops.backup import (
    _compute_manifest_payload_sha256,
    _sha256_file,
    _strip_sqlalchemy_driver_for_libpq,
)
from sonderance.worker import (
    BUILTIN_JOB_TYPES,
    DEFAULT_MAINTENANCE_SCHEDULES,
    DurableJobWorker,
    RecurringJobSchedule,
    enqueue_due_scheduled_jobs,
    run_worker_cli,
)


def _rewrite_manifest_with_valid_self_hash(backup_dir: Path, updates: dict[str, Any]) -> None:
    """Test helper: update manifest fields AND recompute `manifest_payload_sha256` to test
    defense-in-depth archive checks (e.g., tar-slip / symlink / pg_dump_custom rejection)."""
    manifest_path = backup_dir / BACKUP_MANIFEST_FILENAME
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    data.update(updates)
    data["manifest_payload_sha256"] = _compute_manifest_payload_sha256(data)
    manifest_path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# 1. VERIFIED SQLITE WAL + CAS BACKUP, TAMPER DETECTION, TAR-SLIP & RESTORE
# ---------------------------------------------------------------------------


def test_verified_backup_wal_cas_roundtrip_and_tamper_detection(tmp_path: Path) -> None:
    src_db_path = tmp_path / "source.sqlite"
    db_url = f"sqlite:///{src_db_path}"
    cas_dir = tmp_path / "cas"

    engine = build_engine(db_url)
    Base.metadata.create_all(engine)
    init_fts5_if_sqlite(engine)
    session_factory = build_session_factory(engine)
    cas = ContentAddressedStore(cas_dir)

    try:
        # Populate SQLite (in WAL mode) + raw CAS blobs + Parquet CAS frames
        with session_factory() as session:
            load_foundational_public_domain_corpus(session, cas)
            ds = register_statistical_dataset(
                session,
                cas,
                slug="backup-test-panel",
                version="1.0.0",
                title="Backup Verification County Panel",
                unit_of_analysis="county-year",
                universe_definition="Test counties",
                denominator_methodology="Decennial Census",
                temporal_coverage_edtf="1880/1890",
                geographic_scope="United States",
                source_modality="CENSUS_DENOMINATOR",
                missingness_regime="MAR",
                license_uri="https://creativecommons.org/publicdomain/zero/1.0/",
                rows=[
                    {"unit_id": "36061", "count": 12, "population": 100_000},
                    {"unit_id": "36047", "count": 9, "population": 95_000},
                ],
            )
            parquet_sha = ds.parquet_sha256
            extra_blob_sha, _ = cas.put_bytes(b"Primary archival witness payload for backup test\n")
            session.commit()

            expected_sources = session.query(SourceArtifact).count()
            expected_entities = session.query(Entity).count()

        # Verify WAL mode is active on the live SQLite engine
        with sqlite3.connect(str(src_db_path)) as raw_conn:
            journal_mode = str(raw_conn.execute("PRAGMA journal_mode").fetchone()[0]).lower()
            assert journal_mode == "wal"

        # 1A. Create verified backup while live WAL engine is open
        backup_dir = tmp_path / "backup_v1"
        manifest = create_verified_backup(
            database_url=db_url,
            cas_dir=cas_dir,
            output_dir=backup_dir,
            edition_tag="2026.12",
        )
        assert isinstance(manifest, BackupManifest)
        assert manifest.schema_version == "sonderance.backup.v1"
        assert manifest.database_dialect == "sqlite"
        assert manifest.dump_format == "sqlite_online_backup"
        assert manifest.edition_tag == "2026.12"
        assert manifest.cas_blob_count >= 2
        assert manifest.table_row_counts["source_artifacts"] == expected_sources
        assert manifest.table_row_counts["entities"] == expected_entities

        # Refuses to overwrite non-empty backup directory
        with pytest.raises(FileExistsError):
            create_verified_backup(
                database_url=db_url,
                cas_dir=cas_dir,
                output_dir=backup_dir,
                edition_tag="2026.12",
            )

        # 1B. Cryptographic verification passes cleanly
        report = verify_backup_bundle(backup_dir)
        assert report.is_valid is True
        assert report.verified_files == 3
        assert report.verified_cas_blobs == manifest.cas_blob_count
        assert report.errors == ()

        # 1C. Full atomic restore round-trip to clean destination
        restored_db = tmp_path / "restored" / "restored.sqlite"
        restored_cas = tmp_path / "restored" / "cas"
        restore_report = restore_verified_backup(
            backup_dir,
            target_sqlite_path=restored_db,
            target_cas_dir=restored_cas,
            overwrite=False,
        )
        assert restore_report.restored_database_path == str(restored_db)
        assert restore_report.restored_cas_dir == str(restored_cas)
        assert restore_report.restored_cas_blobs == manifest.cas_blob_count
        assert restore_report.verified_table_row_counts == manifest.table_row_counts

        # Verify restored SQLite DB and CAS content byte-for-byte
        restored_engine = build_engine(f"sqlite:///{restored_db}")
        try:
            restored_sf = build_session_factory(restored_engine)
            with restored_sf() as rs:
                assert rs.query(SourceArtifact).count() == expected_sources
                assert rs.query(Entity).count() == expected_entities
        finally:
            restored_engine.dispose()

        restored_store = ContentAddressedStore(restored_cas)
        assert (
            restored_store.get_bytes(extra_blob_sha)
            == b"Primary archival witness payload for backup test\n"
        )
        restored_table = restored_store.read_parquet_table(parquet_sha)
        assert restored_table.num_rows == 2

        # Refuses to overwrite existing SQLite target unless overwrite=True
        with pytest.raises(FileExistsError):
            restore_verified_backup(
                backup_dir,
                target_sqlite_path=restored_db,
                target_cas_dir=restored_cas,
                overwrite=False,
            )

        # overwrite=True succeeds cleanly (and sweeps stale -wal/-shm sidecars safely)
        Path(f"{restored_db}-wal").write_bytes(b"stale-wal-garbage")
        overwrite_report = restore_verified_backup(
            backup_dir,
            target_sqlite_path=restored_db,
            target_cas_dir=restored_cas,
            overwrite=True,
        )
        assert overwrite_report.verified_table_row_counts == manifest.table_row_counts
        assert not Path(f"{restored_db}-wal").exists()

        # 1D. Manifest tampering detection (without updating manifest_payload_sha256)
        tampered_manifest_dir = tmp_path / "tampered_manifest"
        tampered_manifest_dir.mkdir()
        for f in backup_dir.iterdir():
            (tampered_manifest_dir / f.name).write_bytes(f.read_bytes())
        m_data = json.loads(
            (tampered_manifest_dir / BACKUP_MANIFEST_FILENAME).read_text(encoding="utf-8")
        )
        m_data["edition_tag"] = "2099.99-forged"
        (tampered_manifest_dir / BACKUP_MANIFEST_FILENAME).write_text(
            json.dumps(m_data, indent=2), encoding="utf-8"
        )
        bad_manifest_report = verify_backup_bundle(tampered_manifest_dir)
        assert bad_manifest_report.is_valid is False
        assert any("Manifest payload SHA-256 mismatch" in e for e in bad_manifest_report.errors)

        # 1E. 1-byte database dump tamper detection
        tampered_db_dir = tmp_path / "tampered_db"
        tampered_db_dir.mkdir()
        for f in backup_dir.iterdir():
            (tampered_db_dir / f.name).write_bytes(f.read_bytes())
        db_dump_file = tampered_db_dir / manifest.database_dump_filename
        db_bytes = bytearray(db_dump_file.read_bytes())
        db_bytes[len(db_bytes) // 2] ^= 0x01
        db_dump_file.write_bytes(bytes(db_bytes))

        bad_db_report = verify_backup_bundle(tampered_db_dir)
        assert bad_db_report.is_valid is False
        assert any("Database dump SHA-256 mismatch" in e for e in bad_db_report.errors)
        with pytest.raises(BackupIntegrityError):
            restore_verified_backup(
                tampered_db_dir,
                target_sqlite_path=tmp_path / "should_not_exist_db.sqlite",
                target_cas_dir=tmp_path / "should_not_exist_cas",
            )
        assert not (tmp_path / "should_not_exist_db.sqlite").exists()

        # 1F. 1-byte CAS tar tamper detection
        tampered_cas_dir = tmp_path / "tampered_cas"
        tampered_cas_dir.mkdir()
        for f in backup_dir.iterdir():
            (tampered_cas_dir / f.name).write_bytes(f.read_bytes())
        cas_tar_file = tampered_cas_dir / manifest.cas_archive_filename
        tar_bytes = bytearray(cas_tar_file.read_bytes())
        tar_bytes[-1] ^= 0x01
        cas_tar_file.write_bytes(bytes(tar_bytes))

        bad_cas_report = verify_backup_bundle(tampered_cas_dir)
        assert bad_cas_report.is_valid is False
        assert any("CAS archive SHA-256 mismatch" in e for e in bad_cas_report.errors)
        with pytest.raises(BackupIntegrityError):
            restore_verified_backup(
                tampered_cas_dir,
                target_sqlite_path=tmp_path / "should_not_exist_cas_db.sqlite",
                target_cas_dir=tmp_path / "should_not_exist_cas_dir",
            )

        # 1G. Tar-slip traversal & symlink rejection (even with recomputed manifest hashes!)
        tarslip_dir = tmp_path / "tarslip_bundle"
        tarslip_dir.mkdir()
        for f in backup_dir.iterdir():
            (tarslip_dir / f.name).write_bytes(f.read_bytes())

        malicious_tar_path = tarslip_dir / manifest.cas_archive_filename
        evil_payload = b"escaped outside cas root"
        with (
            malicious_tar_path.open("wb") as raw_fp,
            gzip.GzipFile(filename="", mode="wb", fileobj=raw_fp, mtime=0) as gz_fp,
            tarfile.open(fileobj=gz_fp, mode="w", format=tarfile.PAX_FORMAT) as tar,
        ):
            evil_info = tarfile.TarInfo(name="../evil_escape.txt")
            evil_info.size = len(evil_payload)
            tar.addfile(evil_info, io.BytesIO(evil_payload))

            sym_info = tarfile.TarInfo(name="blobs/evil_symlink")
            sym_info.type = tarfile.SYMTYPE
            sym_info.linkname = "/etc/passwd"
            tar.addfile(sym_info)

        _rewrite_manifest_with_valid_self_hash(
            tarslip_dir,
            {
                "cas_archive_sha256": _sha256_file(malicious_tar_path),
                "cas_blob_count": 0,
                "cas_blob_sha256s": {},
            },
        )
        tarslip_report = verify_backup_bundle(tarslip_dir)
        assert tarslip_report.is_valid is False
        assert any("Tar-slip path traversal rejected" in e for e in tarslip_report.errors)
        assert any("symlink/hardlink forbidden" in e for e in tarslip_report.errors)
        with pytest.raises(BackupIntegrityError):
            restore_verified_backup(
                tarslip_dir,
                target_sqlite_path=tmp_path / "tarslip_restored.sqlite",
                target_cas_dir=tmp_path / "tarslip_restored_cas",
            )
        assert not (tmp_path / "evil_escape.txt").exists()

        # 1H. PostgreSQL custom dump format rejected cleanly on SQLite restore with pg_restore hint
        pg_bundle_dir = tmp_path / "pg_bundle"
        pg_bundle_dir.mkdir()
        for f in backup_dir.iterdir():
            (pg_bundle_dir / f.name).write_bytes(f.read_bytes())
        _rewrite_manifest_with_valid_self_hash(
            pg_bundle_dir,
            {
                "database_dialect": "postgresql",
                "dump_format": "pg_dump_custom",
            },
        )
        with pytest.raises(BackupIntegrityError, match="pg_restore"):
            restore_verified_backup(
                pg_bundle_dir,
                target_sqlite_path=tmp_path / "pg_into_sqlite.sqlite",
                target_cas_dir=tmp_path / "pg_into_sqlite_cas",
            )

        # Verify SQLAlchemy driver stripping for libpq URLs
        assert (
            _strip_sqlalchemy_driver_for_libpq(
                "postgresql+psycopg://user:secret@db.internal:5432/sonderance?sslmode=require"
            )
            == "postgresql://user:secret@db.internal:5432/sonderance?sslmode=require"
        )
    finally:
        engine.dispose()


# ---------------------------------------------------------------------------
# 2. BUILT-IN WORKER HANDLERS: materialize_catalog_intelligence & run_verified_backup
# ---------------------------------------------------------------------------


def test_worker_builtin_catalog_intelligence_and_verified_backup_handlers(tmp_path: Path) -> None:
    db_path = tmp_path / "worker_ops.sqlite"
    db_url = f"sqlite:///{db_path}"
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
        worker_id="worker-ops-e2e",
        lease_seconds=300,
    )
    assert "materialize_catalog_intelligence" in BUILTIN_JOB_TYPES
    assert "run_verified_backup" in BUILTIN_JOB_TYPES
    assert set(BUILTIN_JOB_TYPES).issubset(set(worker.registered_job_types))

    explicit_backup_dir = tmp_path / "explicit_worker_backup"

    try:
        with session_factory() as session:
            j_mat = enqueue_job(
                session,
                job_type="materialize_catalog_intelligence",
                payload={"execute_bundled_manifests": True, "allow_synthetic": False},
            )
            j_bkp_explicit = enqueue_job(
                session,
                job_type="run_verified_backup",
                payload={
                    "output_dir": str(explicit_backup_dir),
                    "edition_tag": "2026.12-nightly",
                },
            )
            j_bkp_default = enqueue_job(
                session,
                job_type="run_verified_backup",
                payload={},
            )
            mat_id, bkp_explicit_id, bkp_default_id = (
                j_mat.id,
                j_bkp_explicit.id,
                j_bkp_default.id,
            )
            session.commit()

        processed = worker.drain_queue(max_jobs=10)
        assert processed == 3

        with session_factory() as session:
            mat_job = session.get(DurableJob, mat_id)
            assert mat_job is not None
            assert mat_job.status == "COMPLETED", mat_job.error_message
            assert mat_job.progress_pct == 100.0
            assert mat_job.result_json is not None
            assert mat_job.result_json["manifests_executed_count"] >= 1
            assert mat_job.result_json["manifest_items_ingested"] > 0
            assert mat_job.result_json["analytical_runs_total"] >= 1
            assert mat_job.result_json["hypotheses_total"] >= 1
            assert mat_job.result_json["fts_indexed_count"] > 0

            bkp_job = session.get(DurableJob, bkp_explicit_id)
            assert bkp_job is not None
            assert bkp_job.status == "COMPLETED", bkp_job.error_message
            assert bkp_job.result_json is not None
            assert bkp_job.result_json["verified"] is True
            assert bkp_job.result_json["backup_dir"] == str(explicit_backup_dir)
            assert bkp_job.result_json["edition_tag"] == "2026.12-nightly"
            assert bkp_job.result_json["cas_blob_count"] > 0
            assert len(bkp_job.result_json["database_dump_sha256"]) == 64
            assert len(bkp_job.result_json["cas_archive_sha256"]) == 64

            verify_res = verify_backup_bundle(explicit_backup_dir)
            assert verify_res.is_valid is True

            default_bkp_job = session.get(DurableJob, bkp_default_id)
            assert default_bkp_job is not None
            assert default_bkp_job.status == "COMPLETED", default_bkp_job.error_message
            assert default_bkp_job.result_json is not None
            assert default_bkp_job.result_json["verified"] is True
            default_backup_path = Path(default_bkp_job.result_json["backup_dir"])
            assert default_backup_path.parent == cas_dir.parent / "backups"
            assert verify_backup_bundle(default_backup_path).is_valid is True
    finally:
        engine.dispose()


# ---------------------------------------------------------------------------
# 3. IDEMPOTENT MULTI-REPLICA RECURRING MAINTENANCE SCHEDULER
# ---------------------------------------------------------------------------


def test_recurring_maintenance_scheduler_idempotency_and_worker_integration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "scheduler.sqlite"
    db_url = f"sqlite:///{db_path}"
    cas_dir = tmp_path / "cas_sched"

    engine = build_engine(db_url)
    Base.metadata.create_all(engine)
    init_fts5_if_sqlite(engine)
    session_factory = build_session_factory(engine)
    cas = ContentAddressedStore(cas_dir)

    # Confirm default maintenance schedules cover daily intelligence, prioritization, and backup
    default_job_types = {s.job_type for s in DEFAULT_MAINTENANCE_SCHEDULES}
    assert {
        "materialize_catalog_intelligence",
        "prioritize_research_tasks",
        "run_verified_backup",
    }.issubset(default_job_types)
    assert all(s.interval_seconds == 86_400 for s in DEFAULT_MAINTENANCE_SCHEDULES)

    t0 = datetime(2026, 12, 1, 12, 0, 0, tzinfo=UTC)
    schedules = (
        RecurringJobSchedule(
            name="hourly_priority_scan",
            job_type="prioritize_research_tasks",
            interval_seconds=3600,
            payload={"persist": False},
            enabled=True,
        ),
        RecurringJobSchedule(
            name="disabled_backup",
            job_type="run_verified_backup",
            interval_seconds=3600,
            payload={},
            enabled=False,
        ),
    )

    try:
        with session_factory() as session:
            # 3A. First evaluation enqueues only enabled due jobs once
            first = enqueue_due_scheduled_jobs(session, schedules, now=t0)
            session.commit()
            assert len(first) == 1
            job1 = first[0]
            assert job1.job_type == "prioritize_research_tasks"
            assert job1.status == "QUEUED"
            assert job1.payload_json == {
                "_schedule_name": "hourly_priority_scan",
                "persist": False,
            }

            # 3B. Does NOT duplicate while job is QUEUED
            dup_queued = enqueue_due_scheduled_jobs(
                session, schedules, now=t0 + timedelta(seconds=30)
            )
            assert dup_queued == []

            # 3C. Does NOT duplicate while job is RUNNING
            claimed = claim_next_job(
                session,
                job_types=["prioritize_research_tasks"],
                worker_id="sched-replica-1",
                lease_seconds=120,
            )
            assert claimed is not None and claimed.id == job1.id
            session.commit()

            dup_running = enqueue_due_scheduled_jobs(
                session, schedules, now=t0 + timedelta(minutes=10)
            )
            assert dup_running == []

            # 3D. Complete job at t0 + 10m -> does NOT re-enqueue within interval_seconds (3600s)
            complete_job(session, job_id=job1.id, result={"task_count": 0})
            completed_at = t0 + timedelta(minutes=10)
            job1.updated_at = completed_at
            session.commit()

            within_window = enqueue_due_scheduled_jobs(
                session, schedules, now=completed_at + timedelta(seconds=3599)
            )
            assert within_window == []

            # 3E. Enqueues again cleanly once interval_seconds elapses
            after_interval = enqueue_due_scheduled_jobs(
                session, schedules, now=completed_at + timedelta(seconds=3600)
            )
            session.commit()
            assert len(after_interval) == 1
            job2 = after_interval[0]
            assert job2.id != job1.id
            assert job2.status == "QUEUED"
            assert job2.payload_json["_schedule_name"] == "hourly_priority_scan"

            # 3F. Failed job also respects cooldown interval before re-enqueueing
            claimed2 = claim_next_job(
                session,
                job_types=["prioritize_research_tasks"],
                worker_id="sched-replica-2",
                lease_seconds=120,
            )
            assert claimed2 is not None and claimed2.id == job2.id
            fail_job(session, job_id=job2.id, error_message="Transient error")
            failed_at = completed_at + timedelta(seconds=3610)
            job2.updated_at = failed_at
            session.commit()

            after_fail_too_soon = enqueue_due_scheduled_jobs(
                session, schedules, now=failed_at + timedelta(seconds=600)
            )
            assert after_fail_too_soon == []

            after_fail_elapsed = enqueue_due_scheduled_jobs(
                session, schedules, now=failed_at + timedelta(seconds=3601)
            )
            session.commit()
            assert len(after_fail_elapsed) == 1
            assert after_fail_elapsed[0].id not in {job1.id, job2.id}

        # 3G. Worker with schedules automatically enqueues & executes due schedule on run_once()
        # and does not duplicate on immediate second run_once()
        worker_runs: list[dict[str, Any]] = []
        custom_sched = RecurringJobSchedule(
            name="periodic_custom_ping",
            job_type="custom_maintenance_ping",
            interval_seconds=3600,
            payload={"ping": "pong"},
            enabled=True,
        )
        worker = DurableJobWorker(
            session_factory,
            cas,
            settings=Settings(
                env="testing",
                database_url=db_url,
                cas_dir=cas_dir,
                allow_synthetic_records=True,
            ),
            worker_id="scheduled-worker",
            job_types=["custom_maintenance_ping"],
            schedules=[custom_sched],
        )
        def _handle_custom_ping(ctx: Any) -> dict[str, Any]:
            worker_runs.append(dict(ctx.payload))
            return {"ok": True}

        worker.register_handler("custom_maintenance_ping", _handle_custom_ping)

        ran_first = worker.run_once()
        assert ran_first is not None
        assert ran_first.status == "COMPLETED"
        assert len(worker_runs) == 1
        assert worker_runs[0] == {"_schedule_name": "periodic_custom_ping", "ping": "pong"}

        # Immediate second tick sees completed job within interval -> nothing due!
        ran_second = worker.run_once()
        assert ran_second is None
        assert len(worker_runs) == 1

        # 3H. CLI --enable-scheduler flag smoke test
        cli_db_url = f"sqlite:///{tmp_path / 'cli_sched.sqlite'}"
        cli_cas_dir = tmp_path / "cli_cas"
        monkeypatch.setenv("SONDERANCE_DATABASE_URL", cli_db_url)
        monkeypatch.setenv("SONDERANCE_CAS_DIR", str(cli_cas_dir))
        get_settings.cache_clear()
        try:
            rc = run_worker_cli(
                [
                    "--once",
                    "--enable-scheduler",
                    "--job-types",
                    "prioritize_research_tasks",
                    "--worker-id",
                    "cli-sched-worker",
                ]
            )
            assert rc == 0
            cli_engine = build_engine(cli_db_url)
            try:
                cli_sf = build_session_factory(cli_engine)
                with cli_sf() as cs:
                    all_jobs = list(cs.scalars(select(DurableJob)).all())
                    assert len(all_jobs) == len(DEFAULT_MAINTENANCE_SCHEDULES)
                    prio_jobs = [j for j in all_jobs if j.job_type == "prioritize_research_tasks"]
                    assert len(prio_jobs) == 1
                    assert prio_jobs[0].status == "COMPLETED"
            finally:
                cli_engine.dispose()
        finally:
            get_settings.cache_clear()
    finally:
        engine.dispose()


# ---------------------------------------------------------------------------
# 4. CORRUPT CAS BLOB GUARD, CONTENT-ADDRESSED NAME CHECK & POSTGRES FALLBACK
# ---------------------------------------------------------------------------


def test_backup_corrupt_cas_blob_filename_mismatch_and_postgres_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import hashlib
    import subprocess

    from sonderance.ops import backup as backup_mod

    # 4A. Corrupted CAS blob caught immediately during create_verified_backup
    db_path = tmp_path / "corrupt_cas.sqlite"
    db_url = f"sqlite:///{db_path}"
    cas_dir = tmp_path / "cas_corrupt"
    engine = build_engine(db_url)
    Base.metadata.create_all(engine)
    session_factory = build_session_factory(engine)
    cas = ContentAddressedStore(cas_dir)
    try:
        with session_factory() as s:
            load_foundational_public_domain_corpus(s, cas)
            s.commit()

        blob_sha, rel_path = cas.put_bytes(b"authentic archival bytes")
        blob_file = cas_dir / rel_path
        blob_file.write_bytes(b"corrupted archival bytes")
        with pytest.raises(BackupIntegrityError, match="CAS blob integrity mismatch"):
            create_verified_backup(
                database_url=db_url,
                cas_dir=cas_dir,
                output_dir=tmp_path / "out_corrupt",
            )

        # Restore authentic bytes and create valid bundle
        blob_file.write_bytes(b"authentic archival bytes")
        valid_dir = tmp_path / "out_valid"
        manifest = create_verified_backup(
            database_url=db_url,
            cas_dir=cas_dir,
            output_dir=valid_dir,
        )
        assert verify_backup_bundle(valid_dir).is_valid is True

        # 4B. Content-addressed filename digest mismatch caught even with forged manifest hashes
        forged_dir = tmp_path / "forged_cas_name"
        forged_dir.mkdir()
        for f in valid_dir.iterdir():
            (forged_dir / f.name).write_bytes(f.read_bytes())

        forged_payload = b"wrong content for this 64-hex filename"
        forged_sha = hashlib.sha256(forged_payload).hexdigest()
        forged_tar = forged_dir / manifest.cas_archive_filename
        with (
            forged_tar.open("wb") as raw_fp,
            gzip.GzipFile(filename="", mode="wb", fileobj=raw_fp, mtime=0) as gz_fp,
            tarfile.open(fileobj=gz_fp, mode="w", format=tarfile.PAX_FORMAT) as tar,
        ):
            info = tarfile.TarInfo(name=rel_path)
            info.size = len(forged_payload)
            tar.addfile(info, io.BytesIO(forged_payload))

        _rewrite_manifest_with_valid_self_hash(
            forged_dir,
            {
                "cas_archive_sha256": _sha256_file(forged_tar),
                "cas_blob_count": 1,
                "cas_blob_sha256s": {rel_path: forged_sha},
            },
        )
        forged_report = verify_backup_bundle(forged_dir)
        assert forged_report.is_valid is False
        assert any("content-addressed filename mismatch" in e for e in forged_report.errors)
        assert blob_sha != forged_sha

        # 4C. PostgreSQL pg_dump_custom success + portable_json_snapshot fallback when pg_dump fails
        pg_url = "postgresql+psycopg://sonderance:secret@db.example:5432/sonderance"
        captured_cmds: list[list[str]] = []

        def _fake_create_engine(_url: str, **_kwargs: Any) -> Any:
            return build_engine(db_url)

        monkeypatch.setattr(backup_mod, "create_engine", _fake_create_engine)

        # Case 1: pg_dump succeeds -> pg_dump_custom with stripped libpq URL
        def _fake_pg_dump_ok(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
            captured_cmds.append(cmd)
            file_arg = next(arg for arg in cmd if arg.startswith("--file="))
            Path(file_arg.removeprefix("--file=")).write_bytes(b"PGDMP-custom-archive-bytes")
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

        monkeypatch.setattr(backup_mod.shutil, "which", lambda _name: "/usr/bin/pg_dump")
        monkeypatch.setattr(backup_mod.subprocess, "run", _fake_pg_dump_ok)

        pg_ok_dir = tmp_path / "pg_dump_ok"
        pg_ok_manifest = create_verified_backup(
            database_url=pg_url,
            cas_dir=cas_dir,
            output_dir=pg_ok_dir,
        )
        assert pg_ok_manifest.database_dialect == "postgresql"
        assert pg_ok_manifest.dump_format == "pg_dump_custom"
        assert pg_ok_manifest.database_dump_filename == "database.pgdump"
        assert captured_cmds[0][-1] == "postgresql://sonderance:secret@db.example:5432/sonderance"
        assert verify_backup_bundle(pg_ok_dir).is_valid is True

        # Case 2: pg_dump returns non-zero -> falls back cleanly to portable_json_snapshot
        def _fake_pg_dump_fail(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="pg_dump unavailable")

        monkeypatch.setattr(backup_mod.subprocess, "run", _fake_pg_dump_fail)
        pg_fallback_dir = tmp_path / "pg_dump_fallback"
        pg_fb_manifest = create_verified_backup(
            database_url=pg_url,
            cas_dir=cas_dir,
            output_dir=pg_fallback_dir,
        )
        assert pg_fb_manifest.database_dialect == "postgresql"
        assert pg_fb_manifest.dump_format == "portable_json_snapshot"
        assert pg_fb_manifest.database_dump_filename == "database_snapshot.jsonl.gz"
        assert pg_fb_manifest.table_row_counts["source_artifacts"] >= 3
        assert verify_backup_bundle(pg_fallback_dir).is_valid is True

        with gzip.open(pg_fallback_dir / "database_snapshot.jsonl.gz", "rt", encoding="utf-8") as fp:
            lines = [json.loads(line) for line in fp if line.strip()]
        assert len(lines) == sum(pg_fb_manifest.table_row_counts.values())

        # 4D. materialize_catalog_intelligence with execute_bundled_manifests=False skips manifests
        empty_db_url = f"sqlite:///{tmp_path / 'empty_mat.sqlite'}"
        empty_cas = tmp_path / "empty_cas"
        worker = DurableJobWorker.from_settings(
            Settings(
                env="testing",
                database_url=empty_db_url,
                cas_dir=empty_cas,
                allow_synthetic_records=False,
            ),
            worker_id="empty-mat-worker",
        )
        with worker._session_factory() as es:
            j = enqueue_job(
                es,
                job_type="materialize_catalog_intelligence",
                payload={"execute_bundled_manifests": False},
            )
            jid = j.id
            es.commit()
        done = worker.run_once()
        assert done is not None and done.id == jid
        assert done.status == "COMPLETED"
        assert done.result_json is not None
        assert done.result_json["manifests_executed_count"] == 0
        assert done.result_json["execute_bundled_manifests"] is False
    finally:
        engine.dispose()


def test_postgresql_restore_pg17_transaction_timeout_filtered_replay(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify PG17 pg_restore -> PG16 server transaction_timeout error cleanly replays via filtered psql."""
    import subprocess

    from sonderance.ops import backup as backup_mod
    from sonderance.ops.backup import restore_verified_postgresql_backup

    src_db_path = tmp_path / "pg_compat_src.sqlite"
    src_db_url = f"sqlite:///{src_db_path}"
    cas_dir = tmp_path / "pg_compat_cas"
    engine = build_engine(src_db_url)
    Base.metadata.create_all(engine)
    sf = build_session_factory(engine)
    cas = ContentAddressedStore(cas_dir)
    try:
        with sf() as session:
            load_foundational_public_domain_corpus(session, cas)
            session.commit()

        pg_url = "postgresql+psycopg://sonderance:secret@127.0.0.1:5432/sonderance_test"

        def _fake_create_engine(_url: str, **_kwargs: Any) -> Any:
            eng = build_engine(src_db_url)
            dialect_any: Any = eng.dialect
            orig_set_iso: Any = dialect_any.set_isolation_level

            def _compat_set_iso(dbapi_conn: Any, level: Any) -> None:
                if str(level).upper() == "REPEATABLE READ":
                    orig_set_iso(dbapi_conn, "SERIALIZABLE")
                    return
                orig_set_iso(dbapi_conn, level)

            dialect_any.set_isolation_level = _compat_set_iso
            dialect_any._assert_and_set_isolation_level = (
                lambda dbapi_conn, level: _compat_set_iso(dbapi_conn, level)
            )
            return eng

        monkeypatch.setattr(backup_mod, "create_engine", _fake_create_engine)
        monkeypatch.setattr(
            backup_mod, "_get_postgresql_server_major_version", lambda _eng: 16
        )
        monkeypatch.setattr(
            backup_mod,
            "_select_pg_binary",
            lambda tool, server_major_version=None: f"/usr/bin/{tool}",
        )

        # Create a valid pg_dump_custom bundle using mocked pg_dump
        def _fake_dump(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
            file_arg = next(arg for arg in cmd if arg.startswith("--file="))
            Path(file_arg.removeprefix("--file=")).write_bytes(b"PGDMP-pg17-mock")
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

        monkeypatch.setattr(backup_mod.subprocess, "run", _fake_dump)
        bundle_dir = tmp_path / "pg17_bundle"
        manifest = create_verified_backup(
            database_url=pg_url,
            cas_dir=cas_dir,
            output_dir=bundle_dir,
            edition_tag="2026.12-pg17-compat",
        )
        assert manifest.dump_format == "pg_dump_custom"

        # Now simulate restore:
        # 1) direct pg_restore --dbname fails with PG17 transaction_timeout on PG16
        # 2) pg_restore to stdout succeeds emitting SET transaction_timeout = 0;
        # 3) psql receives SQL with SET transaction_timeout stripped and succeeds
        replayed_sql: list[str] = []
        calls: list[list[str]] = []

        def _fake_restore_run(
            cmd: list[str], **kwargs: Any
        ) -> subprocess.CompletedProcess[str]:
            calls.append(cmd)
            if cmd[0].endswith("pg_restore") and any(a.startswith("--dbname=") for a in cmd):
                return subprocess.CompletedProcess(
                    cmd,
                    1,
                    stdout="",
                    stderr=(
                        "pg_restore: error: could not execute query: "
                        'ERROR:  unrecognized configuration parameter "transaction_timeout"\n'
                        "Command was: SET transaction_timeout = 0;\n"
                    ),
                )
            if cmd[0].endswith("pg_restore"):
                assert "--file=-" in cmd, f"PG17+ pg_restore requires --file=- for stdout SQL: {cmd}"
                return subprocess.CompletedProcess(
                    cmd,
                    0,
                    stdout=(
                        "SET statement_timeout = 0;\n"
                        "SET transaction_timeout = 0;\n"
                        "SELECT 1;\n"
                    ),
                    stderr="",
                )
            if cmd[0].endswith("psql"):
                replayed_sql.append(str(kwargs.get("input", "")))
                return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
            raise AssertionError(f"Unexpected subprocess command: {cmd}")

        monkeypatch.setattr(backup_mod.subprocess, "run", _fake_restore_run)

        restored_cas = tmp_path / "pg17_restored_cas"
        restore_report = restore_verified_postgresql_backup(
            bundle_dir,
            target_database_url=pg_url,
            target_cas_dir=restored_cas,
        )
        assert restore_report.restored_cas_blobs == manifest.cas_blob_count
        assert restore_report.verified_table_row_counts == manifest.table_row_counts
        assert len(calls) == 3
        assert len(replayed_sql) == 1
        assert "transaction_timeout" not in replayed_sql[0]
        assert "SET statement_timeout = 0;" in replayed_sql[0]
        assert "SELECT 1;" in replayed_sql[0]
    finally:
        engine.dispose()


