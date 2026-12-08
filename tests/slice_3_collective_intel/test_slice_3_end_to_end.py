"""End-to-End Vertical Slice 3: Knowledge Gap Detection -> EPIG Research Task Prioritization ->
Community Contribution Submission -> Independent Multi-Reviewer Adjudication ->
Plural Scholarly Disagreement & Cross-Community Stewardship -> 30-Year Pet-Rock Archival Export.
"""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from sonderance.api import create_app
from sonderance.config import Settings
from sonderance.understanding import export_archival_edition, verify_archival_edition


def test_vertical_slice_3_collective_intelligence_and_archival_export(tmp_path: Path) -> None:
    settings = Settings(
        env="testing",
        database_url=f"sqlite:///{tmp_path / 'slice3.sqlite'}",
        cas_dir=tmp_path / "cas",
        allow_synthetic_records=True,
    )
    app = create_app(settings)
    client = TestClient(app)

    # 1. Seed foundational Public Domain corpus via API
    seed_resp = client.post("/api/v1/sources/seed-curated")
    assert seed_resp.status_code == 200
    assert seed_resp.json()["sources_loaded"] >= 6
    assert seed_resp.json()["assertions_loaded"] >= 4

    # 2. Scan for unresolved knowledge gaps & prioritize ResearchTasks via EPIG + Burt structural holes
    prio_resp = client.post("/api/v1/research-tasks/prioritize")
    assert prio_resp.status_code == 200
    tasks = prio_resp.json()["tasks"]
    assert len(tasks) >= 1
    top_task = tasks[0]
    assert top_task["status"] == "OPEN"
    assert top_task["priority_score"] > 0.0

    # 3. Submit a community contribution addressing the top open ResearchTask
    entities = client.get("/api/v1/entities").json()["items"]
    target_entity_id = entities[0]["id"]

    contrib_resp = client.post(
        "/api/v1/community/contributions",
        json={
            "contribution_type": "HISTORICAL_CONTEXTUALIZATION",
            "contributor_id": "community_archivist_delta_01",
            "contributor_affiliation": "Mississippi Delta Historical Heritage Collective",
            "research_task_id": top_task["id"],
            "risk_tier": "R2_SENSITIVE_TRAUMA_OR_CULTURAL",
            "payload": {
                "community_slug": "mississippi-delta-chinese-black-solidarity",
                "target_entity_id": target_entity_id,
                "perspective_title": "Interconnected School Segregation & Community Store Histories",
                "contextual_narrative": (
                    "Oral and archival records document overlapping Black and Chinese American "
                    "experiences under Jim Crow school segregation statutes following Gong Lum v. Rice (1927)."
                ),
                "citing_assertion_ids": [],
            },
        },
    )
    assert contrib_resp.status_code == 201
    contrib = contrib_resp.json()
    assert contrib["risk_tier"] == "R2_SENSITIVE_TRAUMA_OR_CULTURAL"

    # 4. Verify self-review is forbidden (403) and single R2 review fails quorum (409)!
    self_rev = client.post(
        f"/api/v1/community/contributions/{contrib['id']}/reviews",
        json={
            "reviewer_id": "community_archivist_delta_01",
            "decision": "APPROVE",
            "evidentiary_rationale": "Self approval attempt.",
        },
    )
    assert self_rev.status_code == 403
    assert self_rev.json()["error"]["code"] == "SELF_REVIEW_FORBIDDEN"

    rev1 = client.post(
        f"/api/v1/community/contributions/{contrib['id']}/reviews",
        json={
            "reviewer_id": "dr_e_jackson_southern_history",
            "decision": "APPROVE",
            "evidentiary_rationale": "Primary Supreme Court record (275 U.S. 78) & Delta archival context verified.",
            "reviewer_expertise_tags": ["CIVIL_RIGHTS_HISTORY", "LEGAL_HISTORY"],
        },
    )
    assert rev1.status_code == 201

    premature_adj = client.post(
        f"/api/v1/community/contributions/{contrib['id']}/adjudicate",
        json={},
    )
    assert premature_adj.status_code == 409
    assert premature_adj.json()["error"]["code"] == "REVIEW_QUORUM_NOT_MET"

    # Second independent reviewer satisfies R2 quorum!
    rev2 = client.post(
        f"/api/v1/community/contributions/{contrib['id']}/reviews",
        json={
            "reviewer_id": "prof_l_wong_asian_american_studies",
            "decision": "APPROVE",
            "evidentiary_rationale": "Cross-community historical framing accurate and non-erasing.",
            "reviewer_expertise_tags": ["ASIAN_AMERICAN_HISTORY", "COMMUNITY_ARCHIVES"],
        },
    )
    assert rev2.status_code == 201

    # 5. Adjudicate & incorporate -> Linked ResearchTask resolves and Lattice-B narrative attaches!
    adj_ok = client.post(
        f"/api/v1/community/contributions/{contrib['id']}/adjudicate",
        json={},
    )
    assert adj_ok.status_code == 200
    assert adj_ok.json()["status"] == "INCORPORATED"
    assert adj_ok.json()["qualified_approval_count"] == 2

    resolved_tasks = client.get("/api/v1/research-tasks", params={"status": "RESOLVED"}).json()
    assert any(t["id"] == top_task["id"] for t in resolved_tasks["tasks"])

    ent_after = client.get(f"/api/v1/entities/{target_entity_id}").json()
    assert any(
        n["community_slug"] == "mississippi-delta-chinese-black-solidarity"
        for n in ent_after["community_narratives"]
    )

    # 6. Export 30-Year "Pet Rock" Archival Edition and verify bit-level cryptographic integrity!
    container = app.state.container
    edition_out = tmp_path / "archival_edition_2026_12"
    with container.session_factory() as session:
        export_manifest = export_archival_edition(
            session,
            container.cas,
            edition_out,
            edition_tag="2026.12",
        )
    report = verify_archival_edition(edition_out)
    assert report.is_valid is True
    assert export_manifest.edition_tag == "2026.12"
    assert (edition_out / "archive.sqlite").exists()
    assert (edition_out / "knowledge_graph.jsonld").exists()
    assert (edition_out / "ro-crate-metadata.json").exists()
    assert (edition_out / "MANIFEST.sha256").exists()
