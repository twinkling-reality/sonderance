"""End-to-end API, DurableJobWorker, and CLI integration tests covering:
1. FAIR Signposting (RFC 8574 / RFC 9264), Zotero Highwire/COinS HTML folios, ORCID author links,
   and content-negotiated `/ark:/{naan}/{shoulder}/{ark_tail}` resolution (including `HEAD`,
   `403` Two-Lattice/trauma gates, and `410 Gone` COAR Tombstones).
2. Declarative Batch Corpus Ingestion (`/api/v1/ingestion/manifests*`, `sonderance-ingest` CLI,
   and `DurableJobWorker` `ingest_batch_manifest`), Spatial Crosswalk registration & mass-conserving
   harmonization (`/api/v1/dynamics/crosswalks*` and `harmonize_spatial_crosswalk`), and
   `UnderstandingPlan` `DataBindingRef.spatial_crosswalk_id` verification & projection.
3. ORCID ISO/IEC 7064 validation, Ed25519 cryptographic `StewardAttestationEnvelope` enforcement
   (`require_steward_attestation=True`), nonce-replay & key-revocation rejection, and SHA-256
   hash-chained `GovernanceAuditEvent` verification (`/api/v1/community/stewards*` and
   `/api/v1/community/audit-chain*`).
"""

from __future__ import annotations

import json
import sys
import uuid
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from sonderance.api.app import create_app
from sonderance.cli import run_ingest
from sonderance.community import (
    ContributionType,
    GovernanceAttestationAction,
    ReviewDecision,
    compute_contribution_payload_sha256,
    compute_quorum_adjudication_payload_sha256,
    compute_review_payload_sha256,
    generate_ed25519_keypair_hex,
    sign_steward_attestation,
)
from sonderance.config import Settings, get_settings
from sonderance.kernel.models import Assertion, SpatialCrosswalk, StatisticalDataset
from sonderance.understanding import (
    DeterministicUnderstandingCompiler,
    PlanVerificationError,
    resolve_understanding_plan,
    verify_understanding_plan,
)
from sonderance.worker import DurableJobWorker


def _build_test_settings(
    tmp_path: Path,
    *,
    require_steward_attestation: bool = False,
) -> Settings:
    return Settings(
        env="testing",
        database_url=f"sqlite:///{tmp_path / 'api_integration.sqlite'}",
        cas_dir=tmp_path / "cas",
        public_base_url="https://archive.sonderance.org",
        allow_synthetic_records=True,
        require_steward_attestation=require_steward_attestation,
    )


def test_ark_resolver_fair_signposting_zotero_tombstone_and_stewardship_http(
    tmp_path: Path,
) -> None:
    settings = _build_test_settings(tmp_path)
    app = create_app(settings=settings)
    client = TestClient(app)

    # Seed curated corpus
    seed_res = client.post("/api/v1/sources/seed-curated")
    assert seed_res.status_code == 200
    assert seed_res.json()["assertions_loaded"] >= 5

    # Register an ORCID-verified steward and create a v2 revision authored by that steward
    _, pub_hex = generate_ed25519_keypair_hex()
    steward_res = client.post(
        "/api/v1/community/stewards",
        json={
            "actor_id": "dr_evelyn_chen",
            "display_label": "Dr. Evelyn Chen",
            "ed25519_public_key_hex": pub_hex,
            "attestation_mode": "ORCID_VERIFIED",
            "orcid_id": "0000-0002-1825-0097",
            "orcid_verified": True,
            "communities": ["chinese_american_archival_stewards"],
            "roles": ["ARCHIVAL_EDITOR"],
            "affiliation_institution": "Public Historiography Institute",
        },
    )
    assert steward_res.status_code == 201
    assert steward_res.json()["orcid_id"] == "0000-0002-1825-0097"

    assertions_list = client.get("/api/v1/assertions?limit=5").json()["items"]
    assert len(assertions_list) >= 2
    target_assertion = assertions_list[0]
    assertion_id = target_assertion["id"]

    rev_res = client.post(
        f"/api/v1/assertions/{assertion_id}/revise",
        json={
            "updated_summary_statement": (
                target_assertion["summary_statement"]
                + " [Corroborated against diplomatic schedule folio.]"
            ),
            "revised_by": "dr_evelyn_chen",
            "reviewed_by": "senior_archivist_b",
            "change_rationale": "Added diplomatic schedule folio cross-reference.",
        },
    )
    assert rev_res.status_code == 200
    rev_ark = rev_res.json()["revision_ark_id"]

    # 1. JSON citation bundle endpoint includes RIS, COinS, ORCID URI, and FAIR Signposting Link header
    cit_res = client.get("/api/v1/citations", params={"ark": rev_ark})
    assert cit_res.status_code == 200
    cit_json = cit_res.json()
    assert "TY  - " in cit_json["ris"]
    assert "ER  -" in cit_json["ris"]
    assert "ctx_ver=Z39.88-2004" in cit_json["coins_context_object"]
    assert "https://orcid.org/0000-0002-1825-0097" in cit_json["orcid_author_uris"]
    assert 'rel="cite-as"' in cit_res.headers["link"]
    assert '<https://orcid.org/0000-0002-1825-0097>; rel="author"' in cit_res.headers["link"]

    # 2. Content-negotiated /ark:/... HTML folio for Zotero / browser readers
    html_res = client.get(
        f"/{rev_ark}",
        headers={"Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.1"},
    )
    assert html_res.status_code == 200
    assert html_res.headers["content-type"].startswith("text/html")
    assert 'rel="cite-as"' in html_res.headers["link"]
    assert "Accept" in html_res.headers["vary"]
    assert '<meta name="citation_title"' in html_res.text
    assert '<meta name="citation_author"' in html_res.text
    assert '<meta name="citation_public_url" content="https://archive.sonderance.org/ark:/' in html_res.text
    assert 'class="Z3988"' in html_res.text
    assert "https://orcid.org/0000-0002-1825-0097" in html_res.text

    # 3. HEAD request preserves headers & status with empty payload
    head_res = client.head(
        f"/{rev_ark}",
        headers={"Accept": "application/vnd.citationstyles.csl+json"},
    )
    assert head_res.status_code == 200
    assert head_res.content == b""
    assert 'rel="cite-as"' in head_res.headers["link"]

    # 4. Content negotiation for CSL-JSON, BibTeX, RIS, JSON-LD, and RFC 9264 linkset+json
    csl_res = client.get(
        f"/{rev_ark}",
        headers={"Accept": "application/vnd.citationstyles.csl+json"},
    )
    assert csl_res.status_code == 200
    assert csl_res.json()["id"] == rev_ark

    bib_res = client.get(f"/{rev_ark}", params={"format": "bibtex"})
    assert bib_res.status_code == 200
    assert bib_res.headers["content-type"].startswith("application/x-bibtex")
    assert "@misc{" in bib_res.text

    ris_res = client.get(
        f"/{rev_ark}",
        headers={"Accept": "application/x-research-info-systems"},
    )
    assert ris_res.status_code == 200
    assert "TY  - " in ris_res.text

    linkset_res = client.get(
        f"/{rev_ark}",
        headers={"Accept": "application/linkset+json"},
    )
    assert linkset_res.status_code == 200
    linkset_payload = linkset_res.json()
    assert "linkset" in linkset_payload
    assert len(linkset_payload["linkset"]) >= 1

    # 5. Opt-in R2 trauma gate enforcement on /ark:/...
    r2_src_res = client.post(
        "/api/v1/sources",
        json={
            "uri": "https://www.loc.gov/item/r2-massacre-testimony-1885/",
            "title": "Primary Eyewitness Violence Affidavit (1885)",
            "source_type": "ORAL_HISTORY",
            "raw_text": "Sworn deposition describing violent expulsion from the mining camp.",
            "reported_edtf": "1885-09-10",
            "risk_tier": "R2_SENSITIVE_TRAUMA_OR_CULTURAL",
        },
    )
    assert r2_src_res.status_code == 201
    r2_src_id = r2_src_res.json()["id"]
    r2_src_ark = r2_src_res.json()["ark_id"]

    blocked_r2 = client.get(
        f"/{r2_src_ark}",
        headers={
            "Accept": "text/html",
            "X-Acknowledge-Trauma-Gate": "false",
        },
    )
    assert blocked_r2.status_code == 403
    assert blocked_r2.json()["error"]["code"] == "TRAUMA_CONTENT_GATE_REQUIRED"

    allowed_r2 = client.get(
        f"/{r2_src_ark}",
        headers={
            "Accept": "text/html",
            "X-Acknowledge-Trauma-Gate": "true",
        },
    )
    assert allowed_r2.status_code == 200
    assert "Primary Eyewitness Violence Affidavit (1885)" in allowed_r2.text

    # 6. Source & Assertion Tombstones -> 410 Gone COAR Tombstone with zero raw text leaked
    tomb_src = client.post(
        f"/api/v1/sources/{r2_src_id}/tombstone",
        json={
            "reason_code": "CONSENT_WITHDRAWN",
            "public_tombstone_note": "Withdrawn at family request; cryptographic tombstone retained.",
        },
    )
    assert tomb_src.status_code == 200
    assert tomb_src.json()["tombstoned"] is True

    gone_json = client.get(f"/{r2_src_ark}", headers={"Accept": "application/ld+json"})
    assert gone_json.status_code == 410
    assert gone_json.json()["status"] == "TOMBSTONED_REDACTED"
    assert "violent expulsion" not in gone_json.text

    gone_html = client.get(f"/{r2_src_ark}", headers={"Accept": "text/html"})
    assert gone_html.status_code == 410
    assert "410" in gone_html.text or "Tombstoned" in gone_html.text
    assert "violent expulsion" not in gone_html.text


def test_batch_manifest_api_spatial_crosswalk_harmonization_and_understanding_plan(
    tmp_path: Path,
) -> None:
    settings = _build_test_settings(tmp_path)
    app = create_app(settings=settings)
    client = TestClient(app)

    # 1. List bundled manifests
    list_res = client.get("/api/v1/ingestion/manifests")
    assert list_res.status_code == 200
    manifests = list_res.json()["items"]
    slugs = {m["manifest_slug"] for m in manifests}
    assert {
        "exclusion-and-red-summer-press-1871-1921",
        "civil-rights-appellate-and-treaty-landmarks",
        "historical-county-and-treaty-crosswalks-1870-2024",
    }.issubset(slugs)

    # 2. Dry-run leaves database untouched; real execution persists crosswalks; repeat is idempotent
    dry_res = client.post(
        "/api/v1/ingestion/manifests/execute",
        json={
            "bundled_manifest": "historical_county_and_treaty_crosswalks_1870_2024",
            "dry_run": True,
        },
    )
    assert dry_res.status_code == 200
    assert dry_res.json()["dry_run"] is True
    assert client.get("/api/v1/dynamics/crosswalks").json()["count"] == 0

    exec_res = client.post(
        "/api/v1/ingestion/manifests/execute",
        json={
            "bundled_manifest": "historical_county_and_treaty_crosswalks_1870_2024",
            "dry_run": False,
        },
    )
    assert exec_res.status_code == 200
    assert exec_res.json()["ingested_count"] >= 3
    assert exec_res.json()["quarantined_count"] == 0

    idem_res = client.post(
        "/api/v1/ingestion/manifests/execute",
        json={
            "bundled_manifest": "historical_county_and_treaty_crosswalks_1870_2024",
            "resume": True,
        },
    )
    assert idem_res.status_code == 200
    assert idem_res.json()["ingested_count"] == 0
    assert idem_res.json()["skipped_idempotent_count"] == idem_res.json()["total_items"]

    # 3. Locate CT 1990-to-2022 county -> planning-region crosswalk & verify ARK citation resolution
    xw_items = client.get("/api/v1/dynamics/crosswalks").json()["items"]
    ct_xw = next(
        x for x in xw_items if "ct" in x["slug"] and "planning" in x["slug"]
    )
    ct_xw_id = ct_xw["id"]
    ct_xw_ark = ct_xw["ark_id"]

    xw_ark_res = client.get(f"/{ct_xw_ark}", params={"format": "csl"})
    assert xw_ark_res.status_code == 200
    assert xw_ark_res.json()["type"] == "dataset"

    # 4. Register legacy 8-county Connecticut dataset & harmonize to 9 planning regions
    ct_legacy_rows = [
        {"county_fips": "09001", "year": 2020, "population": 957419, "incident_count": 42, "rate_per_100k": 4.3868},
        {"county_fips": "09003", "year": 2020, "population": 899498, "incident_count": 38, "rate_per_100k": 4.2246},
        {"county_fips": "09005", "year": 2020, "population": 185186, "incident_count": 6, "rate_per_100k": 3.2400},
        {"county_fips": "09007", "year": 2020, "population": 164245, "incident_count": 5, "rate_per_100k": 3.0442},
        {"county_fips": "09009", "year": 2020, "population": 864835, "incident_count": 36, "rate_per_100k": 4.1626},
        {"county_fips": "09011", "year": 2020, "population": 268555, "incident_count": 10, "rate_per_100k": 3.7236},
        {"county_fips": "09013", "year": 2020, "population": 149788, "incident_count": 4, "rate_per_100k": 2.6704},
        {"county_fips": "09015", "year": 2020, "population": 116418, "incident_count": 3, "rate_per_100k": 2.5769},
    ]
    ds_res = client.post(
        "/api/v1/dynamics/datasets",
        json={
            "slug": "ct-legacy-county-panel-2020",
            "version": "1.0.0",
            "title": "Connecticut Legacy 8-County Panel (2020)",
            "unit_of_analysis": "county-year",
            "universe_definition": "8 historical Connecticut counties",
            "denominator_methodology": "2020 Decennial Census county population",
            "temporal_coverage_edtf": "2020",
            "geographic_scope": "US-CT",
            "source_modality": "CENSUS_HARMONIZED_PANEL",
            "missingness_regime": "MAR",
            "rows": ct_legacy_rows,
        },
    )
    assert ds_res.status_code == 201
    legacy_ds_id = ds_res.json()["id"]

    harm_res = client.post(
        f"/api/v1/dynamics/crosswalks/{ct_xw_id}/harmonize",
        json={
            "dataset_id": legacy_ds_id,
            "unit_col": "county_fips",
            "time_col": "year",
            "extensive_count_cols": ["incident_count"],
            "intensive_rate_cols": ["rate_per_100k"],
            "population_col": "population",
            "output_slug": "ct-harmonized-planning-regions-2020",
            "output_version": "1.0.0",
        },
    )
    assert harm_res.status_code == 201
    harm_json = harm_res.json()
    assert harm_json["source_units_matched"] == 8
    assert harm_json["target_row_count"] == 9
    assert harm_json["mass_conservation_deltas"]["population"] < 1e-3
    assert harm_json["mass_conservation_deltas"]["incident_count"] < 1e-4

    # 5. Verify UnderstandingPlan DataBindingRef.spatial_crosswalk_id projection & zero-trust verification
    eb_run_res = client.post(
        "/api/v1/dynamics/runs",
        json={
            "dataset_id": legacy_ds_id,
            "research_question": "Empirical Bayes small-area shrinkage across legacy CT counties",
            "estimand_label": "EB shrunk county rate per 100k",
            "method_config": {
                "method": "eb_shrinkage",
                "count_col": "incident_count",
                "population_col": "population",
                "unit_col": "county_fips",
            },
        },
    )
    assert eb_run_res.status_code == 201

    container = app.state.container
    with container.session_factory() as session:
        ds_obj = session.get(StatisticalDataset, uuid.UUID(legacy_ds_id))
        xw_obj = session.get(SpatialCrosswalk, uuid.UUID(ct_xw_id))
        assert ds_obj is not None and xw_obj is not None

        from sonderance.understanding import DisclosureDepth, QueryModality, UnderstandingQuery

        compiler = DeterministicUnderstandingCompiler(settings=settings)
        plan = compiler.compile_plan(
            session,
            UnderstandingQuery(
                query_text="Analyze Connecticut 2020 county rates across planning regions",
                modality_hint=QueryModality.STATISTICAL_CAUSAL,
                focal_dataset_id=ds_obj.id,
            ),
            cas=container.cas,
        )
        ds_binding_idx = next(
            idx
            for idx, b in enumerate(plan.data_bindings)
            if b.source_kind == "statistical_dataset_version"
            and b.target_artifact_id == ds_obj.id
        )
        bound_with_xwalk = plan.data_bindings[ds_binding_idx].model_copy(
            update={"spatial_crosswalk_id": xw_obj.id}
        )
        updated_bindings = list(plan.data_bindings)
        updated_bindings[ds_binding_idx] = bound_with_xwalk
        plan_with_xwalk = plan.model_copy(update={"data_bindings": tuple(updated_bindings)})

        verified_plan = verify_understanding_plan(session, plan_with_xwalk, cas=container.cas)
        resolved = resolve_understanding_plan(
            session,
            verified_plan,
            cas=container.cas,
            requested_depth=DisclosureDepth.SCHOLARLY,
        )
        projected_slice = resolved.resolved_data_slices[bound_with_xwalk.binding_id]
        assert len(projected_slice.rows) >= 9
        assert all(r.get("crosswalk_ark_id") == xw_obj.ark_id for r in projected_slice.rows)
        assert any(str(r.get("target_unit_code", "")).startswith("091") for r in projected_slice.rows)

        # Forged unknown spatial_crosswalk_id is rejected by KernelPlanVerifier
        forged_binding = bound_with_xwalk.model_copy(update={"spatial_crosswalk_id": uuid.uuid4()})
        forged_list = list(plan.data_bindings)
        forged_list[ds_binding_idx] = forged_binding
        forged_plan = plan.model_copy(update={"data_bindings": tuple(forged_list)})
        with pytest.raises(PlanVerificationError):
            verify_understanding_plan(session, forged_plan, cas=container.cas)

    # 6. Policy gates: sub-municipal crosswalk -> 422 PROHIBITED_ESTIMAND; RECAP docket -> 403
    bad_xwalk_res = client.post(
        "/api/v1/dynamics/crosswalks",
        json={
            "crosswalk": {
                "slug": "illegal-submunicipal-parcel-bridge",
                "version": "1.0.0",
                "title": "Prohibited Sub-Municipal Parcel Crosswalk",
                "source_geography_regime": "US_COUNTY_2020",
                "target_geography_regime": "CENSUS_BLOCK_PARCEL_2020",
                "valid_edtf": "2020",
                "weighting_method": "POPULATION_WEIGHTED",
                "methodology_note": "Attempted sub-municipal targeting.",
                "source_uri": "https://www.census.gov/geographies/reference-files.html",
                "license_uri": "https://creativecommons.org/publicdomain/zero/1.0/",
                "weights": [
                    {
                        "source_unit_code": "06037",
                        "source_unit_label": "Los Angeles County",
                        "target_unit_code": "BLK-01",
                        "target_unit_label": "Block 01",
                        "allocation_weight": 1.0,
                    }
                ],
            }
        },
    )
    assert bad_xwalk_res.status_code == 422
    assert bad_xwalk_res.json()["error"]["code"] == "PROHIBITED_ESTIMAND"

    recap_manifest_res = client.post(
        "/api/v1/ingestion/manifests/execute",
        json={
            "manifest": {
                "manifest_slug": "blocked_recap_trial_manifest",
                "manifest_version": "1.0.0",
                "title": "Blocked Trial Docket Manifest",
                "description": "Tests CourtListener RECAP trial docket privacy rejection.",
                "sources": [
                    {
                        "key": "recap_trial_filing",
                        "uri": "https://www.courtlistener.com/docket/998877/united-states-v-private-citizen/",
                        "title": "District Court Trial Motion",
                        "source_type": "COURT_RECORD",
                        "holding_institution": "CourtListener RECAP Archive",
                        "raw_text": "Unverified trial motion text.",
                        "reported_edtf": "2021-04-10",
                        "metadata": {"source": "R", "record_type": "recap_document"},
                    }
                ],
            }
        },
    )
    assert recap_manifest_res.status_code == 403
    assert recap_manifest_res.json()["error"]["code"] == "COURTLISTENER_PRIVACY_FILTER_BLOCKED"

    malformed_manifest_res = client.post(
        "/api/v1/ingestion/manifests/execute",
        json={"manifest": {"manifest_slug": "incomplete_manifest"}},
    )
    assert malformed_manifest_res.status_code == 422
    assert malformed_manifest_res.json()["error"]["code"] == "BATCH_MANIFEST_INVALID"


def test_cryptographic_steward_attestation_and_audit_chain_http_endpoints(
    tmp_path: Path,
) -> None:
    settings = _build_test_settings(tmp_path, require_steward_attestation=True)
    app = create_app(settings=settings)
    client = TestClient(app)

    # 1. Invalid ORCID ISO 7064 checksum is rejected with 422 ORCID_VALIDATION_ERROR
    _, bad_pub = generate_ed25519_keypair_hex()
    bad_orcid_res = client.post(
        "/api/v1/community/stewards",
        json={
            "actor_id": "bad_orcid_scholar",
            "display_label": "Invalid Checksum",
            "ed25519_public_key_hex": bad_pub,
            "attestation_mode": "ORCID_VERIFIED",
            "orcid_id": "0000-0002-1825-0098",  # valid check digit is 7, not 8
        },
    )
    assert bad_orcid_res.status_code == 422
    assert bad_orcid_res.json()["error"]["code"] == "ORCID_VALIDATION_ERROR"

    # 2. Unattested contribution is rejected with 403 STEWARD_ATTESTATION_FAILED when required
    unattested_res = client.post(
        "/api/v1/community/contributions",
        json={
            "contribution_type": "TESTIMONY_SUBMISSION",
            "contributor_id": "unregistered_user",
            "payload": {"note": "Unsigned testimony metadata"},
        },
    )
    assert unattested_res.status_code == 403
    assert unattested_res.json()["error"]["code"] == "STEWARD_ATTESTATION_FAILED"

    # 3. Register 3 independent Ed25519 stewards (1 contributor + 2 R2 quorum reviewers)
    contrib_priv, contrib_pub = generate_ed25519_keypair_hex()
    rev1_priv, rev1_pub = generate_ed25519_keypair_hex()
    rev2_priv, rev2_pub = generate_ed25519_keypair_hex()

    for actor_id, label, pub_k, orcid in (
        ("steward_contrib", "Contributor Steward", contrib_pub, "0000-0002-1825-0097"),
        ("steward_rev_1", "Reviewer One", rev1_pub, "0000-0002-1694-233X"),
        ("steward_rev_2", "Reviewer Two", rev2_pub, None),
    ):
        r = client.post(
            "/api/v1/community/stewards",
            json={
                "actor_id": actor_id,
                "display_label": label,
                "ed25519_public_key_hex": pub_k,
                "attestation_mode": "ORCID_VERIFIED" if orcid else "PSEUDONYMOUS_STEWARD_KEY",
                "orcid_id": orcid,
                "orcid_verified": bool(orcid),
                "roles": ["ORAL_HISTORY", "COMMUNITY_STEWARD"],
            },
        )
        assert r.status_code == 201

    # 4. Submit Ed25519-signed R2 contribution & verify replay nonce rejection
    payload_body: dict[str, Any] = {"note": "Densho-referenced family oral history metadata"}
    contrib_sha = compute_contribution_payload_sha256(
        contribution_type=ContributionType.TESTIMONY_SUBMISSION,
        contributor_id="steward_contrib",
        payload=payload_body,
    )
    contrib_env = sign_steward_attestation(
        private_key_hex=contrib_priv,
        actor_id="steward_contrib",
        action=GovernanceAttestationAction.SUBMIT_CONTRIBUTION.value,
        target_identifier="new_contribution",
        payload_sha256=contrib_sha,
    )
    c_res = client.post(
        "/api/v1/community/contributions",
        json={
            "contribution_type": "TESTIMONY_SUBMISSION",
            "contributor_id": "steward_contrib",
            "risk_tier": "R2_SENSITIVE_TRAUMA_OR_CULTURAL",
            "payload": payload_body,
            "attestation": contrib_env.model_dump(mode="json"),
        },
    )
    assert c_res.status_code == 201
    contrib_id = uuid.UUID(c_res.json()["id"])
    contrib_ark = c_res.json()["ark_id"]

    # Replaying the exact same signed envelope nonce must be rejected with 403
    replay_res = client.post(
        "/api/v1/community/contributions",
        json={
            "contribution_type": "TESTIMONY_SUBMISSION",
            "contributor_id": "steward_contrib",
            "risk_tier": "R2_SENSITIVE_TRAUMA_OR_CULTURAL",
            "payload": payload_body,
            "attestation": contrib_env.model_dump(mode="json"),
        },
    )
    assert replay_res.status_code == 403
    assert replay_res.json()["error"]["code"] == "STEWARD_ATTESTATION_FAILED"

    # 5. Two independent signed reviews + signed quorum adjudication
    for reviewer_id, priv_hex in (("steward_rev_1", rev1_priv), ("steward_rev_2", rev2_priv)):
        rationale = f"Verified provenance and consent compliance ({reviewer_id})."
        rev_sha = compute_review_payload_sha256(
            contribution_id=contrib_id,
            reviewer_id=reviewer_id,
            decision=ReviewDecision.APPROVE,
            evidentiary_rationale=rationale,
        )
        rev_env = sign_steward_attestation(
            private_key_hex=priv_hex,
            actor_id=reviewer_id,
            action=GovernanceAttestationAction.SUBMIT_REVIEW.value,
            target_identifier=contrib_ark,
            payload_sha256=rev_sha,
        )
        rv_res = client.post(
            f"/api/v1/community/contributions/{contrib_id}/reviews",
            json={
                "reviewer_id": reviewer_id,
                "decision": "APPROVE",
                "evidentiary_rationale": rationale,
                "reviewer_expertise_tags": ["ORAL_HISTORY", "COMMUNITY_STEWARD"],
                "attestation": rev_env.model_dump(mode="json"),
            },
        )
        assert rv_res.status_code == 201

    quorum_sha = compute_quorum_adjudication_payload_sha256(contribution_id=contrib_id)
    quorum_env = sign_steward_attestation(
        private_key_hex=rev1_priv,
        actor_id="steward_rev_1",
        action=GovernanceAttestationAction.ADJUDICATE_QUORUM.value,
        target_identifier=contrib_ark,
        payload_sha256=quorum_sha,
    )
    adj_res = client.post(
        f"/api/v1/community/contributions/{contrib_id}/adjudicate",
        json={"attestation": quorum_env.model_dump(mode="json")},
    )
    assert adj_res.status_code == 200
    assert adj_res.json()["status"] == "INCORPORATED"

    # 6. Revoke steward_contrib and confirm revoked key can no longer sign contributions
    revoke_res = client.post(
        "/api/v1/community/stewards/steward_contrib/revoke",
        json={
            "reason": "Key rotation completed by steward.",
            "revoked_by": "steward_rev_1",
        },
    )
    assert revoke_res.status_code == 200
    assert revoke_res.json()["revoked"] is True

    post_revoke_env = sign_steward_attestation(
        private_key_hex=contrib_priv,
        actor_id="steward_contrib",
        action=GovernanceAttestationAction.SUBMIT_CONTRIBUTION.value,
        target_identifier="new_contribution_after_revoke",
        payload_sha256=contrib_sha,
    )
    revoked_submit = client.post(
        "/api/v1/community/contributions",
        json={
            "contribution_type": "TESTIMONY_SUBMISSION",
            "contributor_id": "steward_contrib",
            "payload": payload_body,
            "attestation": post_revoke_env.model_dump(mode="json"),
        },
    )
    assert revoked_submit.status_code == 403
    assert revoked_submit.json()["error"]["code"] == "STEWARD_ATTESTATION_FAILED"

    # 7. Audit chain listing & cryptographic hash-chain verification
    chain_list = client.get("/api/v1/community/audit-chain").json()
    assert chain_list["count"] == 8  # 3 registrations + 1 contrib + 2 reviews + 1 quorum + 1 revoke
    assert [it["sequence_number"] for it in chain_list["items"]] == list(range(1, 9))

    verify_res = client.get("/api/v1/community/audit-chain/verify")
    assert verify_res.status_code == 200
    v_json = verify_res.json()
    assert v_json["is_valid"] is True
    assert v_json["checked_event_count"] == 8
    assert v_json["first_broken_sequence"] is None


def test_durable_job_worker_and_sonderance_ingest_cli_end_to_end(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    settings = _build_test_settings(tmp_path)
    app = create_app(settings=settings)
    client = TestClient(app)

    # 1. Enqueue ingest_batch_manifest via /api/v1/jobs and execute via DurableJobWorker
    job_mf = client.post(
        "/api/v1/jobs",
        json={
            "job_type": "ingest_batch_manifest",
            "payload": {
                "bundled_manifest": "historical_county_and_treaty_crosswalks_1870_2024",
                "resume": True,
            },
        },
    )
    assert job_mf.status_code == 202
    job_mf_id = job_mf.json()["id"]

    worker = DurableJobWorker.from_settings(settings, auto_create_schema=False)
    processed = worker.drain_queue()
    assert processed == 1

    mf_status = client.get(f"/api/v1/jobs/{job_mf_id}").json()
    assert mf_status["status"] == "COMPLETED"
    assert mf_status["result"]["ingested_count"] >= 3

    # 2. Enqueue harmonize_spatial_crosswalk job and execute via DurableJobWorker
    xw_items = client.get("/api/v1/dynamics/crosswalks").json()["items"]
    ct_xw = next(x for x in xw_items if "ct" in x["slug"] and "planning" in x["slug"])
    ds_res = client.post(
        "/api/v1/dynamics/datasets",
        json={
            "slug": "worker-ct-counties-2020",
            "version": "1.0.0",
            "title": "Worker CT 8-County Panel",
            "unit_of_analysis": "county",
            "universe_definition": "8 CT counties",
            "denominator_methodology": "2020 Census",
            "temporal_coverage_edtf": "2020",
            "geographic_scope": "US-CT",
            "source_modality": "CENSUS_HARMONIZED_PANEL",
            "missingness_regime": "MAR",
            "rows": [
                {"county_fips": code, "population": 100_000, "incidents": 10}
                for code in ("09001", "09003", "09005", "09007", "09009", "09011", "09013", "09015")
            ],
        },
    )
    assert ds_res.status_code == 201

    job_harm = client.post(
        "/api/v1/jobs",
        json={
            "job_type": "harmonize_spatial_crosswalk",
            "payload": {
                "dataset_id": ds_res.json()["id"],
                "crosswalk_id": ct_xw["id"],
                "unit_col": "county_fips",
                "extensive_count_cols": ["incidents"],
                "population_col": "population",
                "output_slug": "worker-ct-planning-regions-2020",
            },
        },
    )
    assert job_harm.status_code == 202
    job_harm_id = job_harm.json()["id"]

    assert worker.drain_queue() == 1
    harm_status = client.get(f"/api/v1/jobs/{job_harm_id}").json()
    assert harm_status["status"] == "COMPLETED"
    assert harm_status["result"]["target_row_count"] == 9
    assert harm_status["result"]["mass_conservation_deltas"]["population"] < 1e-3

    # 3. Exercise `sonderance-ingest` CLI (--list-bundled and --bundled)
    cli_db = tmp_path / "cli_ingest.sqlite"
    cli_cas = tmp_path / "cli_cas"
    monkeypatch.setenv("SONDERANCE_DATABASE_URL", f"sqlite:///{cli_db}")
    monkeypatch.setenv("SONDERANCE_CAS_DIR", str(cli_cas))
    get_settings.cache_clear()
    try:
        monkeypatch.setattr(sys, "argv", ["sonderance-ingest", "--list-bundled"])
        run_ingest()
        listed_out = json.loads(capsys.readouterr().out)
        assert listed_out["count"] >= 3

        monkeypatch.setattr(
            sys,
            "argv",
            [
                "sonderance-ingest",
                "--bundled",
                "exclusion_and_red_summer_press_1871_1921",
            ],
        )
        run_ingest()
        exec_out = json.loads(capsys.readouterr().out)
        assert exec_out["count"] == 1
        assert exec_out["executed_manifests"][0]["ingested_count"] >= 10
    finally:
        get_settings.cache_clear()

    # Confirm assertions were persisted in cli_db
    cli_app = create_app(
        settings=Settings(
            env="testing",
            database_url=f"sqlite:///{cli_db}",
            cas_dir=cli_cas,
        ),
        auto_create_schema=False,
    )
    with cli_app.state.container.session_factory() as cli_session:
        persisted_assertions = cli_session.scalars(select(Assertion)).all()
        assert len(persisted_assertions) >= 4
