"""End-to-End Vertical Slice 1: Source -> Extract -> Entity Resolution -> Candidate Assertion ->
Conflict & Wire-Echo Detection -> Review -> Publish -> Public API & UnderstandingPlan ->
Citation -> Versioned Revision (`v1` -> `v2`) & Lineage Stale Propagation.
"""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from sonderance.api import create_app
from sonderance.config import Settings


def test_vertical_slice_1_historical_knowledge_lifecycle(tmp_path: Path) -> None:
    settings = Settings(
        env="testing",
        database_url=f"sqlite:///{tmp_path / 'slice1.sqlite'}",
        cas_dir=tmp_path / "cas",
        allow_synthetic_records=True,
    )
    app = create_app(settings)
    client = TestClient(app)

    # 0. Health check confirms zero-LLM read-path guarantee
    health = client.get("/api/v1/health")
    assert health.status_code == 200
    assert health.json()["zero_llm_read_path"] is True

    # 1 & 2. Register primary archival sources & preserve provenance in CAS
    wire_resp = client.post(
        "/api/v1/sources",
        json={
            "uri": "https://www.loc.gov/item/rsm-1885-wire-dispatch/",
            "title": "Initial Territorial Wire Dispatch on Rock Springs (Sept 3, 1885)",
            "source_type": "NEWSPAPER",
            "holding_institution": "Library of Congress Chronicling America",
            "reported_edtf": "1885-09-03",
            "raw_text": (
                "ROCK SPRINGS, WYO., Sept. 3, 1885. Following the attack on Chinatown on "
                "September 2, 1885, 15 Chinese miners were killed according to early counts."
            ),
        },
    )
    assert wire_resp.status_code == 201
    wire_src = wire_resp.json()

    reprint_resp = client.post(
        "/api/v1/sources",
        json={
            "uri": "https://www.loc.gov/item/rsm-1885-regional-reprint/",
            "title": "Regional Daily Syndicated Reprint (Sept 4, 1885)",
            "source_type": "NEWSPAPER",
            "reported_edtf": "1885-09-04",
            "provenance_chain_root_id": wire_src["id"],
            "raw_text": (
                "ROCK SPRINGS, WYO. Following the attack on Chinatown on "
                "September 2, 1885, 15 Chinese miners were killed according to early counts."
            ),
        },
    )
    assert reprint_resp.status_code == 201
    reprint_src = reprint_resp.json()

    memorial_resp = client.post(
        "/api/v1/sources",
        json={
            "uri": "https://www.loc.gov/item/rsm-1885-chinese-legation-memorial/",
            "title": "Chinese Legation Consular Investigation Memorial (Nov 18, 1885)",
            "source_type": "GOVERNMENT_REPORT",
            "holding_institution": "US Congressional Serial Set / State Dept Papers",
            "reported_edtf": "1885-11-18",
            "raw_text": (
                "Consular investigation at Sweetwater County determined that on September 2, 1885, "
                "28 Chinese miners were killed and 15 Chinese miners were wounded during the massacre."
            ),
        },
    )
    assert memorial_resp.status_code == 201
    memorial_src = memorial_resp.json()

    # 3 & 4. Propose and resolve historical entities (including Exclusion-era transliteration + CANNOT_LINK)
    ev_resp = client.post(
        "/api/v1/entities",
        json={
            "entity_type": "HISTORICAL_EVENT",
            "canonical_label": "Rock Springs Massacre (1885)",
            "description": "Anti-Chinese racial massacre in Sweetwater County, Wyoming Territory.",
            "wikidata_qid": "Q1059463",
        },
    )
    assert ev_resp.status_code == 201
    event_ent = ev_resp.json()

    p1 = client.post(
        "/api/v1/entities",
        json={
            "entity_type": "PERSON",
            "canonical_label": "Leo Sun",
            "description": "Surviving miner witness listed in 1885 consular schedule.",
            "aliases": [
                {
                    "name_variant": "Sun Leo",
                    "language_code": "zh-Latn",
                    "alias_kind": "SURNAME_FIRST",
                    "valid_edtf": "1885-09",
                }
            ],
        },
    ).json()
    p2 = client.post(
        "/api/v1/entities",
        json={
            "entity_type": "PERSON",
            "canonical_label": "Sun Leo",
            "description": "Witness signatory on consular petition.",
            "aliases": [
                {
                    "name_variant": "Sun Leo",
                    "language_code": "zh-Latn",
                    "alias_kind": "ATTESTED_PRIMARY",
                    "valid_edtf": "1885-11",
                }
            ],
        },
    ).json()
    p_homonym = client.post(
        "/api/v1/entities",
        json={
            "entity_type": "PERSON",
            "canonical_label": "Leo Sun",
            "description": "Unrelated 1950 California merchant homonym.",
            "aliases": [
                {
                    "name_variant": "Leo Sun",
                    "language_code": "en",
                    "alias_kind": "HOMONYM_MENTION",
                    "valid_edtf": "1950",
                }
            ],
        },
    ).json()

    er_out = client.post(
        "/api/v1/entities/resolve",
        json={
            "entity_ids": [p1["id"], p2["id"], p_homonym["id"]],
            "cannot_link_pairs": [[p1["id"], p_homonym["id"]]],
            "match_threshold": 0.70,
        },
    )
    assert er_out.status_code == 200
    p1_detail = client.get(f"/api/v1/entities/{p1['id']}").json()
    p2_detail = client.get(f"/api/v1/entities/{p2['id']}").json()
    ph_detail = client.get(f"/api/v1/entities/{p_homonym['id']}").json()
    assert p1_detail["persona_cluster_id"] == p2_detail["persona_cluster_id"]
    assert p1_detail["persona_cluster_id"] != ph_detail["persona_cluster_id"]

    # 5, 6, 7. Extract structured candidate spans & assertions + detect wire echo & contradiction
    ext1 = client.post(
        f"/api/v1/sources/{wire_src['id']}/extract",
        json={"subject_entity_id": event_ent["id"], "default_valid_edtf": "1885-09-02"},
    )
    assert ext1.status_code == 200
    asrt_wire_id = ext1.json()["candidate_assertions"][0]["assertion_id"]

    ext2 = client.post(
        f"/api/v1/sources/{reprint_src['id']}/extract",
        json={"subject_entity_id": event_ent["id"], "default_valid_edtf": "1885-09-02"},
    )
    assert ext2.status_code == 200
    rel_types_2 = {r["epistemic_relation_type"] for r in ext2.json()["detected_epistemic_relations"]}
    assert "WIRE_OR_DERIVATIVE_REPRINT" in rel_types_2

    ext3 = client.post(
        f"/api/v1/sources/{memorial_src['id']}/extract",
        json={"subject_entity_id": event_ent["id"], "default_valid_edtf": "1885-09-02"},
    )
    assert ext3.status_code == 200
    rel_types_3 = {r["epistemic_relation_type"] for r in ext3.json()["detected_epistemic_relations"]}
    assert "GENUINE_FACTUAL_CONTRADICTION" in rel_types_3
    cand_28 = next(
        a
        for a in ext3.json()["candidate_assertions"]
        if a["object_value"].get("count") == 28
    )
    asrt_28_id = cand_28["assertion_id"]

    # Quarantined candidates MUST NOT appear on the public PUBLISHED assertions list yet!
    pub_before = client.get("/api/v1/assertions").json()
    assert pub_before["count"] == 0
    _ = asrt_wire_id

    # 8 & 9. Review workflow: self-review is blocked; independent historian review publishes v1
    self_pub = client.post(
        f"/api/v1/assertions/{asrt_28_id}/publish",
        json={"reviewer_id": "structured_archival_extractor_v1"},
    )
    assert self_pub.status_code == 403
    assert self_pub.json()["error"]["code"] == "SELF_REVIEW_FORBIDDEN"

    pub_ok = client.post(
        f"/api/v1/assertions/{asrt_28_id}/publish",
        json={
            "reviewer_id": "prof_m_chen_orcid_0000_0002",
            "evidentiary_status": "PRIMARY_CONTEMPORANEOUS",
            "review_rationale": "Verified verbatim against 1885 Chinese Legation consular investigation schedule.",
        },
    )
    assert pub_ok.status_code == 200
    assert pub_ok.json()["publication_state"] == "PUBLISHED"
    assert pub_ok.json()["transition_path"] == ["DRAFT_QUARANTINE", "IN_REVIEW", "PUBLISHED"]

    # 10. Retrieve via Public Knowledge API, Hybrid Search, and UnderstandingPlan v1
    v1_get = client.get(f"/api/v1/assertions/{asrt_28_id}")
    assert v1_get.status_code == 200
    etag_v1 = v1_get.headers["ETag"]
    v1_data = v1_get.json()
    assert v1_data["version_number"] == 1
    assert len(v1_data["evidence_links"]) == 1

    search_res = client.get(
        "/api/v1/search",
        params={"q": "28 Chinese miners", "temporal_edtf": "1885", "allen_mode": "OVERLAPS"},
    )
    assert search_res.status_code == 200
    assert search_res.json()["total_hits"] >= 1

    uplan_resp = client.post(
        "/api/v1/understand",
        json={
            "query_text": "Chronology of the 1885 Rock Springs Massacre",
            "modality_hint": "chronological",
            "disclosure_depth": "raw_evidence",
            "focal_entity_id": event_ent["id"],
        },
    )
    assert uplan_resp.status_code == 200
    uplan_v1 = uplan_resp.json()
    assert uplan_v1["freshness_banner"]["status"] == "FRESH"
    assert len(uplan_v1["raw_evidence_witnesses"]) >= 1

    # 11. Produce academic & machine-readable citation representations
    cite_resp = client.get("/api/v1/citations", params={"ark": v1_data["revision_ark_id"]})
    assert cite_resp.status_code == 200
    cite_bundle = cite_resp.json()
    assert cite_bundle["status"] == "ACTIVE"
    assert "csl_json" in cite_bundle
    assert "@misc{" in cite_bundle["bibtex"]
    assert cite_bundle["loud_jsonld"]["type"] == "prov:Entity"

    # 12. Revise assertion (`v1` -> `v2`) & verify version-pinned retrieval + downstream STALE_DEPENDENCY!
    rev_resp = client.post(
        f"/api/v1/assertions/{asrt_28_id}/revise",
        json={
            "updated_summary_statement": (
                "Consular memorial and 1887 US Congressional Diplomatic Indemnity Act (24 Stat. 411) "
                "documented at least 28 Chinese miners killed and $147,748.74 in destroyed property."
            ),
            "revised_by": "prof_m_chen_orcid_0000_0002",
            "reviewed_by": "dr_r_patel_archivist",
            "change_rationale": "Added corroborating 1887 Congressional Indemnity citation context.",
            "epistemic_effective_edtf": "1887-02-24",
        },
    )
    assert rev_resp.status_code == 200
    assert rev_resp.json()["version_number"] == 2
    # Previously compiled UnderstandingPlan SynthesisArtifact is automatically marked STALE_DEPENDENCY!
    assert len(rev_resp.json()["stale_downstream_object_ids"]) >= 1

    # Latest endpoint returns v2; version-pinned endpoint `/versions/1` still returns immutable v1!
    latest_get = client.get(f"/api/v1/assertions/{asrt_28_id}")
    pinned_v1_get = client.get(f"/api/v1/assertions/{asrt_28_id}/versions/1")
    assert latest_get.json()["version_number"] == 2
    assert pinned_v1_get.json()["version_number"] == 1
    assert pinned_v1_get.headers["ETag"] == etag_v1
    assert latest_get.headers["ETag"] != etag_v1
    assert "24 Stat. 411" in latest_get.json()["summary_statement"]
    assert "24 Stat. 411" not in pinned_v1_get.json()["summary_statement"]
