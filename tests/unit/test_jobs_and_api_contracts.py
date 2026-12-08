"""Unit & API contract tests for Durable Job Orchestration, Graph Subgraphs, Falsifiable Connections,
Snapshots, and Archival CLI Export.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from sonderance.api import create_app
from sonderance.cli import run_eval, run_export
from sonderance.config import Settings
from sonderance.kernel.jobs import (
    claim_next_job,
    complete_job,
    enqueue_job,
    fail_job,
    request_job_cancellation,
    update_job_progress,
)


def test_durable_job_queue_lifecycle_and_api_contracts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_url = f"sqlite:///{tmp_path / 'jobs_api.sqlite'}"
    cas_dir = tmp_path / "cas"
    settings = Settings(
        env="testing",
        database_url=db_url,
        cas_dir=cas_dir,
        allow_synthetic_records=True,
    )
    app = create_app(settings)
    client = TestClient(app)

    # 1. Durable Job Queue via API + Worker functions (dedup, progress, complete, fail, cancel)
    j1 = client.post(
        "/api/v1/jobs",
        json={"job_type": "INGEST_ARCHIVE", "payload": {"batch": 1}, "dedup_key": "batch-1"},
    )
    assert j1.status_code == 202
    j1_dup = client.post(
        "/api/v1/jobs",
        json={"job_type": "INGEST_ARCHIVE", "payload": {"batch": 1}, "dedup_key": "batch-1"},
    )
    assert j1_dup.json()["id"] == j1.json()["id"]

    j2 = client.post(
        "/api/v1/jobs",
        json={"job_type": "INGEST_ARCHIVE", "payload": {"batch": 2}, "dedup_key": "batch-2"},
    )
    j3 = client.post(
        "/api/v1/jobs",
        json={"job_type": "INGEST_ARCHIVE", "payload": {"batch": 3}, "dedup_key": "batch-3"},
    )
    # Cancel j3 while QUEUED via API
    c3 = client.post(f"/api/v1/jobs/{j3.json()['id']}/cancel")
    assert c3.status_code == 200
    assert c3.json()["status"] == "CANCELLED"

    container = app.state.container
    with container.session_factory() as session:
        claimed1 = claim_next_job(session, job_types=["INGEST_ARCHIVE"])
        assert claimed1 is not None and str(claimed1.id) == j1.json()["id"]
        update_job_progress(session, job_id=claimed1.id, progress_pct=55.0, message="Halfway")
        complete_job(session, job_id=claimed1.id, result={"ingested": 12})

        claimed2 = claim_next_job(session, job_types=["INGEST_ARCHIVE"])
        assert claimed2 is not None and str(claimed2.id) == j2.json()["id"]
        fail_job(session, job_id=claimed2.id, error_message="Simulated transient timeout")
        # Re-enqueue failed dedup_key -> resets to QUEUED
        requeued = enqueue_job(
            session, job_type="INGEST_ARCHIVE", payload={"batch": 2}, dedup_key="batch-2"
        )
        assert requeued.status == "QUEUED"
        request_job_cancellation(session, job_id=requeued.id)
        session.commit()

    j1_status = client.get(f"/api/v1/jobs/{j1.json()['id']}").json()
    assert j1_status["status"] == "COMPLETED"
    assert j1_status["result"] == {"ingested": 12}

    # 2. Seed curated corpus, explore subgraph, discover/publish connection, and mint Merkle snapshot!
    client.post("/api/v1/sources/seed-curated")
    ents = client.get("/api/v1/entities").json()["items"]
    assert len(ents) >= 3

    sub = client.get(f"/api/v1/graph/subgraph/{ents[0]['id']}", params={"max_hops": 3})
    assert sub.status_code == 200
    assert len(sub.json()["nodes"]) >= 1

    disc = client.post("/api/v1/connections/discover")
    assert disc.status_code == 200

    assertions = client.get("/api/v1/assertions").json()["items"]
    assert len(assertions) >= 2

    # Publishing connection with <3 divergences MUST fail with 422 CONNECTION_EPISTEMIC_VIOLATION
    bad_conn = client.post(
        "/api/v1/connections/publish",
        json={
            "connection_class": "INSTITUTIONAL_OR_LEGAL_LINEAGE",
            "from_entity_id": ents[0]["id"],
            "to_entity_id": ents[1]["id"],
            "title": "Test Institutional Link",
            "proposed_mechanism": "Statutory continuity across federal civil rights provisions.",
            "supporting_assertion_ids": [assertions[0]["id"]],
            "structural_divergences": ["Only one difference provided"],
            "falsification_criteria": "Disproved if legislative record shows independent drafting.",
            "required_assumptions": ["Primary docket completeness"],
        },
    )
    assert bad_conn.status_code == 422
    assert bad_conn.json()["error"]["code"] == "CONNECTION_EPISTEMIC_VIOLATION"

    good_conn = client.post(
        "/api/v1/connections/publish",
        json={
            "connection_class": "INSTITUTIONAL_OR_LEGAL_LINEAGE",
            "from_entity_id": ents[0]["id"],
            "to_entity_id": ents[1]["id"],
            "title": "Verified Legal Lineage Dossier",
            "proposed_mechanism": "Statutory and judicial citation chain documented in record.",
            "supporting_assertion_ids": [assertions[0]["id"]],
            "structural_divergences": [
                "Territorial vs State appellate jurisdiction",
                "19th-century diplomatic indemnity vs 20th-century judicial vacatur",
                "Distinct statutory enforcement mechanisms",
            ],
            "falsification_criteria": "Refuted if primary opinion text omits precedent reference.",
            "required_assumptions": ["Authentic US Reports text"],
        },
    )
    assert good_conn.status_code == 201
    assert good_conn.json()["status"] == "PUBLISHED_HYPOTHESIS"

    snap = client.post(
        "/api/v1/snapshots",
        json={
            "edition_tag": "2026.12",
            "title": "API Snapshot Verification",
            "assertion_ids": [assertions[0]["id"], assertions[1]["id"]],
            "responsible_contributors": ["Curatorial Test Steward"],
        },
    )
    assert snap.status_code == 201
    snap_verify = client.get(f"/api/v1/snapshots/{snap.json()['id']}/verify")
    assert snap_verify.status_code == 200
    assert snap_verify.json()["verified"] is True
    assert snap_verify.json()["leaf_count"] == 2
    snap_cite = client.get("/api/v1/citations", params={"ark": snap.json()["ark_id"]})
    assert snap_cite.status_code == 200

    # 2b. Compile persisted UnderstandingPlan, revise a cited assertion, and verify live STALE_DEPENDENCY banner
    u_plan = client.post(
        "/api/v1/understand",
        json={
            "query_text": "Trace verified historical lineage and primary witnesses",
            "modality_hint": "relational",
            "disclosure_depth": "contextual",
            "focal_entity_id": ents[0]["id"],
        },
    )
    assert u_plan.status_code == 200
    plan_id = u_plan.json()["plan"]["plan_id"]
    cited_ids = [
        aid
        for run in u_plan.json()["plan"]["narrative_runs"]
        for aid in run.get("assertion_ids", [])
    ]
    assert len(cited_ids) >= 1
    cited_asrt = next(a for a in assertions if a["id"] == cited_ids[0])
    rev_resp = client.post(
        f"/api/v1/assertions/{cited_ids[0]}/revise",
        json={
            "updated_summary_statement": cited_asrt["summary_statement"],
            "revised_by": "lineage_audit_steward",
            "reviewed_by": "editorial_board",
            "change_rationale": "Archival collation check for lineage staleness test",
        },
    )
    assert rev_resp.status_code == 200
    stale_plan = client.get(f"/api/v1/understand/{plan_id}", params={"depth": "contextual"})
    assert stale_plan.status_code == 200
    assert stale_plan.json()["freshness_banner"]["status"] == "STALE_DEPENDENCY"
    assert stale_plan.json()["freshness_banner"]["warning_active"] is True

    # 3. Verify CLI export & eval entrypoints
    monkeypatch.setenv("SONDERANCE_DATABASE_URL", db_url)
    monkeypatch.setenv("SONDERANCE_CAS_DIR", str(cas_dir))
    from sonderance.config import get_settings as _gs

    _gs.cache_clear()
    out_dir = tmp_path / "cli_edition"
    monkeypatch.setattr(
        sys, "argv", ["sonderance-export", "--output-dir", str(out_dir), "--edition-tag", "2026.12"]
    )
    run_export()
    assert (out_dir / "MANIFEST.sha256").exists()
    run_eval()
    _gs.cache_clear()
