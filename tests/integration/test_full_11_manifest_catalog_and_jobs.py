"""End-to-end tests for the 11-manifest full-catalog offline pipeline, idempotency, and durable jobs."""

from __future__ import annotations

import uuid
from pathlib import Path

from fastapi.testclient import TestClient

from sonderance.api.app import create_app
from sonderance.config import Settings
from sonderance.ingestion import (
    collect_catalog_table_counts,
    list_bundled_manifests,
    seed_full_catalog,
)
from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.citations import TombstoneReasonCode, execute_assertion_tombstone
from sonderance.kernel.db import Base, build_engine, build_session_factory, init_fts5_if_sqlite
from sonderance.kernel.epistemic import PublicationState
from sonderance.kernel.models import Assertion, PublicationSnapshot
from sonderance.worker import DurableJobWorker


def test_full_11_manifest_catalog_pipeline_is_strictly_idempotent_and_merkle_verified(
    tmp_path: Path,
) -> None:
    bundled = list_bundled_manifests()
    expected_manifest_count = len(bundled)
    assert expected_manifest_count == 14

    db_path = tmp_path / "full_catalog.db"
    cas_dir = tmp_path / "cas"
    settings = Settings(
        env="testing",
        database_url=f"sqlite:///{db_path}",
        cas_dir=cas_dir,
        allow_synthetic_records=False,
    )
    engine = build_engine(settings.database_url)
    Base.metadata.create_all(engine)
    init_fts5_if_sqlite(engine)
    session_factory = build_session_factory(engine)
    cas = ContentAddressedStore(cas_dir)

    with session_factory() as session:
        rep1 = seed_full_catalog(session, cas, settings=settings)
        session.commit()
        counts_after_first = collect_catalog_table_counts(session)

        assert rep1.curated_seeded is True
        assert rep1.manifests_executed_count == expected_manifest_count
        assert rep1.manifest_items_quarantined == 0
        assert rep1.snapshot_merkle_verified is True
        assert rep1.snapshot_ark_id is not None
        assert counts_after_first["entities"] >= 60
        assert counts_after_first["assertions"] >= 80
        assert counts_after_first["datasets"] >= 10
        assert counts_after_first["analytical_runs"] >= 10
        assert counts_after_first["hypotheses"] >= 5

        # Second execution MUST create zero duplicates across every single table
        rep2 = seed_full_catalog(session, cas, settings=settings)
        session.commit()
        counts_after_second = collect_catalog_table_counts(session)

        assert rep2.manifests_executed_count == expected_manifest_count
        assert rep2.manifest_items_ingested == 0
        assert rep2.analytical_runs_created_count == 0
        assert rep2.forecasts_created_count == 0
        assert rep2.hypotheses_created_count == 0
        assert rep2.snapshot_merkle_verified is True
        assert rep2.snapshot_ark_id == rep1.snapshot_ark_id
        assert rep2.snapshot_merkle_root_sha256 == rep1.snapshot_merkle_root_sha256
        assert counts_after_second == counts_after_first

        # Verify salted Merkle snapshot survives downstream assertion tombstoning intact
        from sqlalchemy import select

        asrt = session.scalar(
            select(Assertion)
            .where(
                Assertion.publication_state == PublicationState.PUBLISHED.value,
                Assertion.tombstoned_at.is_(None),
            )
            .limit(1)
        )
        assert asrt is not None
        execute_assertion_tombstone(
            session,
            assertion_id=asrt.id,
            reason_code=TombstoneReasonCode.LIVING_PERSON_PRIVACY_REDACTION,
            public_tombstone_note="Post-snapshot Merkle integrity verification test",
        )
        session.commit()

        snap = session.scalar(
            select(PublicationSnapshot).where(PublicationSnapshot.ark_id == rep1.snapshot_ark_id)
        )
        assert snap is not None
        from sonderance.kernel.citations import compute_merkle_root_and_proofs

        commitments = [
            str(item.get("salted_commitment_hex") or item["commitment_hex"])
            for item in snap.leaf_commitments_json
        ]
        recomputed, _ = compute_merkle_root_and_proofs(commitments)
        assert recomputed == snap.merkle_root_sha256


def test_api_jobs_background_manifest_ingestion_catalog_materialization_and_cancellation(
    tmp_path: Path,
) -> None:
    expected_manifest_count = len(list_bundled_manifests())
    assert expected_manifest_count == 14
    db_path = tmp_path / "jobs_catalog.db"
    cas_dir = tmp_path / "cas"
    settings = Settings(
        env="testing",
        database_url=f"sqlite:///{db_path}",
        cas_dir=cas_dir,
        allow_synthetic_records=False,
    )
    app = create_app(settings=settings)
    worker = DurableJobWorker(
        app.state.container.session_factory,
        app.state.container.cas,
        settings=settings,
    )

    with TestClient(app) as client:
        # 1. Verify GET /api/v1/ingestion/manifests lists all bundled offline manifests
        m_resp = client.get("/api/v1/ingestion/manifests")
        assert m_resp.status_code == 200
        manifests_data = m_resp.json()
        assert manifests_data["count"] == expected_manifest_count
        first_slug = manifests_data["items"][0]["manifest_slug"]

        # 2. Enqueue single manifest via POST /api/v1/jobs and execute via DurableJobWorker
        j1_resp = client.post(
            "/api/v1/jobs",
            json={
                "job_type": "ingest_batch_manifest",
                "payload": {"bundled_manifest": first_slug, "resume": True},
                "dedup_key": f"test-manifest-{first_slug}",
            },
        )
        assert j1_resp.status_code == 202
        j1_id = j1_resp.json()["id"]
        assert j1_resp.json()["status"] == "QUEUED"

        assert worker.run_once() is not None

        j1_status = client.get(f"/api/v1/jobs/{j1_id}")
        assert j1_status.status_code == 200
        j1_body = j1_status.json()
        assert j1_body["status"] == "COMPLETED"
        assert j1_body["result"]["manifest_slug"] == first_slug
        assert j1_body["result"]["quarantined_count"] == 0

        # 3. Enqueue full catalog materialization via POST /api/v1/jobs and execute
        j2_resp = client.post(
            "/api/v1/jobs",
            json={
                "job_type": "materialize_catalog_intelligence",
                "payload": {"execute_bundled_manifests": True, "allow_synthetic": False},
                "dedup_key": "test-full-materialize-1",
            },
        )
        assert j2_resp.status_code == 202
        j2_id = j2_resp.json()["id"]

        assert worker.run_once() is not None

        j2_body = client.get(f"/api/v1/jobs/{j2_id}").json()
        assert j2_body["status"] == "COMPLETED"
        assert j2_body["result"]["manifests_executed_count"] == expected_manifest_count
        assert j2_body["result"]["analytical_runs_total"] >= 7

        # 4. Enqueue another catalog job and cancel it via POST /api/v1/jobs/{job_id}/cancel
        j3_resp = client.post(
            "/api/v1/jobs",
            json={
                "job_type": "materialize_catalog_intelligence",
                "payload": {"execute_bundled_manifests": True},
                "dedup_key": f"test-cancel-{uuid.uuid4()}",
            },
        )
        assert j3_resp.status_code == 202
        j3_id = j3_resp.json()["id"]

        cancel_resp = client.post(f"/api/v1/jobs/{j3_id}/cancel")
        assert cancel_resp.status_code == 200
        assert cancel_resp.json()["cancel_requested"] is True
        assert cancel_resp.json()["status"] == "CANCELLED"

        # Worker must skip cancelled job cleanly
        assert worker.run_once() is None
        j3_final = client.get(f"/api/v1/jobs/{j3_id}").json()
        assert j3_final["status"] == "CANCELLED"

        # 5. GET /api/v1/jobs lists all 3 jobs
        jobs_list = client.get("/api/v1/jobs").json()
        assert jobs_list["count"] == 3

        # 6. Synchronous API seed-full-catalog endpoint is idempotent too
        s1 = client.post("/api/v1/ingestion/seed-full-catalog")
        assert s1.status_code == 200
        assert s1.json()["manifests_executed_count"] == expected_manifest_count
        assert s1.json()["snapshot_merkle_verified"] is True
        s2 = client.post("/api/v1/ingestion/seed-full-catalog")
        assert s2.status_code == 200
        assert s2.json()["table_counts"] == s1.json()["table_counts"]
