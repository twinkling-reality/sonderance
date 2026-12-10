"""Dual-dialect (SQLite & PostgreSQL 16) integration tests for Sprint 1D:
- Production ORCID OAuth 2.0 PKCE (S256) + HttpOnly state/verifier cookie validation
- Graceful dev steward session mode (`POST /api/v1/auth/dev-session`) with fail-closed enforcement
- Live steward revocation invalidating active session cookies immediately
- Ed25519 cryptographic audit-chain verification, steward issuance/revocation, R2 2-reviewer quorum
  + `SELF_REVIEW_FORBIDDEN`, and pre-registered forecast proper scoring rules
- Cryptographically verified database + CAS backup & restore round-trip on BOTH SQLite and live
  PostgreSQL 16 (`pg_dump --format=custom` -> `pg_restore` + SHA-256 manifest & row-count verification).
"""

from __future__ import annotations

import base64
import hashlib
import math
import os
import shutil
import uuid
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from sonderance.api.app import create_app
from sonderance.api.security import OAUTH_PKCE_COOKIE_NAME, SESSION_COOKIE_NAME
from sonderance.community.attestation import (
    GovernanceAttestationAction,
    generate_ed25519_keypair_hex,
    sign_steward_attestation,
)
from sonderance.community.workflows import (
    ContributionType,
    ReviewDecision,
    compute_contribution_payload_sha256,
    compute_quorum_adjudication_payload_sha256,
    compute_review_payload_sha256,
)
from sonderance.config import Settings
from sonderance.ingestion import load_foundational_public_domain_corpus
from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.db import Base, build_engine, build_session_factory
from sonderance.ops.backup import (
    BackupIntegrityError,
    create_verified_backup,
    restore_verified_backup,
    restore_verified_postgresql_backup,
    verify_backup_bundle,
)

DEFAULT_TEST_POSTGRES_URL = (
    "postgresql+psycopg://sonderance:sonderance@127.0.0.1:5432/sonderance_test"
)
_ADMIN_TOKEN = "sond-admin-parity-token-1234567890"
_STEWARD_TOKEN = "sond-steward-parity-token-1234567890"
_SIGNING_SECRET = "sond-parity-signing-secret-0123456789abcdef"
_ORCID_STEWARD = "0000-0002-1825-0097"
_ORCID_REVIEWER_2 = "0000-0001-5109-3700"


def _get_postgres_url() -> str:
    return os.environ.get("SONDERANCE_TEST_POSTGRES_URL", DEFAULT_TEST_POSTGRES_URL).strip()


def _postgres_is_reachable() -> bool:
    pg_url = _get_postgres_url()
    if not pg_url:
        return False
    eng = create_engine(pg_url, pool_pre_ping=True)
    try:
        with eng.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False
    finally:
        eng.dispose()


@contextmanager
def _temp_postgres_database(prefix: str) -> Generator[str, None, None]:
    """Create and drop an isolated temporary PostgreSQL database for full lifecycle/restore parity."""
    base_url = make_url(_get_postgres_url())
    db_name = f"{prefix}_{uuid.uuid4().hex[:10]}"
    admin_url = base_url.set(database=base_url.database or "postgres")
    admin_engine = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    try:
        with admin_engine.connect() as conn:
            conn.execute(text(f'CREATE DATABASE "{db_name}"'))
        target_url = base_url.set(database=db_name).render_as_string(hide_password=False)
        yield target_url
    finally:
        with admin_engine.connect() as conn:
            conn.execute(
                text(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname = :db AND pid <> pg_backend_pid()"
                ),
                {"db": db_name},
            )
            conn.execute(text(f'DROP DATABASE IF EXISTS "{db_name}"'))
        admin_engine.dispose()


def _run_full_auth_governance_and_scoring_lifecycle(
    database_url: str,
    cas_dir: Path,
) -> None:
    """Execute complete ORCID PKCE, revocation, Ed25519 audit-chain, R2 quorum, and forecast scoring flow."""
    cfg = Settings(
        env="production",
        database_url=database_url,
        cas_dir=cas_dir,
        allow_synthetic_records=False,
        auth_mode="enforced",
        require_steward_attestation=True,
        admin_api_tokens=(_ADMIN_TOKEN,),
        steward_api_tokens=(_STEWARD_TOKEN,),
        session_signing_secret=_SIGNING_SECRET,
        public_base_url="https://archive.sonderance.org",
        orcid_client_id="APP-SONDERANCE-PARITY",
        orcid_client_secret="orcid-parity-secret",
        orcid_redirect_uri="https://archive.sonderance.org/api/v1/auth/orcid/callback",
        rate_limit_enabled=False,
    )

    captured_token_requests: list[dict[str, str]] = []

    def _mock_orcid(request: httpx.Request) -> httpx.Response:
        parsed_form = {k: v[0] for k, v in parse_qs(request.content.decode("utf-8")).items()}
        captured_token_requests.append(parsed_form)
        code = parsed_form.get("code", "")
        if code == "pkce-valid-code":
            return httpx.Response(
                200,
                json={"orcid": _ORCID_STEWARD, "name": "Steward One", "access_token": "tok-pkce"},
            )
        if code == "bad-orcid-checksum-code":
            return httpx.Response(
                200,
                json={"orcid": "0000-0002-1825-0099", "name": "Bad Checksum", "access_token": "x"},
            )
        return httpx.Response(400, json={"error": "invalid_grant"})

    admin_headers = {"Authorization": f"Bearer {_ADMIN_TOKEN}"}
    steward_headers = {"Authorization": f"Bearer {_STEWARD_TOKEN}"}

    priv1, pub1 = generate_ed25519_keypair_hex()
    priv2, pub2 = generate_ed25519_keypair_hex()
    priv3, pub3 = generate_ed25519_keypair_hex()

    mock_http = httpx.Client(transport=httpx.MockTransport(_mock_orcid))
    try:
        app = create_app(cfg, orcid_http_client=mock_http)
        with TestClient(app, base_url="https://archive.sonderance.org") as client:
            # 1. Fail-closed dev-session in enforced/production mode
            r_dev_blocked = client.post("/api/v1/auth/dev-session")
            assert r_dev_blocked.status_code == 403
            assert r_dev_blocked.json()["error"]["code"] == "DEV_SESSION_DISABLED"

            r_me_anon = client.get("/api/v1/auth/me")
            assert r_me_anon.status_code == 200
            assert r_me_anon.json()["dev_steward_session_available"] is False
            assert r_me_anon.json()["orcid_oauth_configured"] is True

            # 2. Register three Ed25519-backed stewards (contributor + 2 independent reviewers)
            for actor_id, label, pub_hex, orcid_id in [
                ("steward_contrib", "Contributor Steward", pub1, _ORCID_STEWARD),
                ("steward_rev_a", "Reviewer A", pub2, _ORCID_REVIEWER_2),
                ("steward_rev_b", "Reviewer B", pub3, None),
            ]:
                r_reg = client.post(
                    "/api/v1/community/stewards",
                    headers=admin_headers,
                    json={
                        "actor_id": actor_id,
                        "display_label": label,
                        "ed25519_public_key_hex": pub_hex,
                        "attestation_mode": (
                            "ORCID_VERIFIED" if orcid_id else "PSEUDONYMOUS_STEWARD_KEY"
                        ),
                        "orcid_id": orcid_id,
                        "orcid_verified": bool(orcid_id),
                        "roles": ["ORAL_HISTORY", "COMMUNITY_STEWARD"],
                    },
                )
                assert r_reg.status_code == 201, r_reg.text

            r_stewards = client.get("/api/v1/community/stewards")
            assert r_stewards.status_code == 200
            assert r_stewards.json()["count"] >= 3

            # 3. ORCID OAuth 2.0 PKCE S256 login + cookie-bound state & verifier exchange
            r_login = client.get("/api/v1/auth/orcid/login")
            assert r_login.status_code == 200
            login_json = r_login.json()
            assert login_json["pkce_method"] == "S256"
            qs = parse_qs(urlparse(login_json["authorize_url"]).query)
            assert qs["code_challenge_method"] == ["S256"]
            assert len(qs["code_challenge"][0]) >= 40
            assert OAUTH_PKCE_COOKIE_NAME in r_login.headers.get("set-cookie", "")
            state = login_json["state"]

            # Invalid ORCID checksum returned by provider fails closed with 401
            r_bad_orcid = client.get(
                "/api/v1/auth/orcid/callback",
                params={"code": "bad-orcid-checksum-code", "state": state},
            )
            assert r_bad_orcid.status_code == 401
            assert r_bad_orcid.json()["error"]["code"] == "ORCID_EXCHANGE_FAILED"

            # Fresh login for valid PKCE round-trip
            r_login2 = client.get("/api/v1/auth/orcid/login")
            assert r_login2.status_code == 200
            state2 = r_login2.json()["state"]
            expected_challenge = parse_qs(urlparse(r_login2.json()["authorize_url"]).query)[
                "code_challenge"
            ][0]

            r_cb = client.get(
                "/api/v1/auth/orcid/callback",
                params={"code": "pkce-valid-code", "state": state2},
            )
            assert r_cb.status_code == 200, r_cb.text
            assert r_cb.json()["principal"]["actor_id"] == "steward_contrib"
            assert r_cb.json()["principal"]["role"] == "STEWARD"
            assert SESSION_COOKIE_NAME in r_cb.headers.get("set-cookie", "")

            # Confirm code_verifier sent to ORCID matches S256 code_challenge from authorize URL
            last_form = captured_token_requests[-1]
            assert "code_verifier" in last_form
            computed_challenge = hashlib.sha256(
                last_form["code_verifier"].encode("ascii")
            ).digest()
            assert (
                base64.urlsafe_b64encode(computed_challenge).rstrip(b"=").decode("ascii")
                == expected_challenge
            )

            # Session cookie works on /api/v1/auth/me
            r_me_signed = client.get("/api/v1/auth/me")
            assert r_me_signed.status_code == 200
            assert r_me_signed.json()["actor_id"] == "steward_contrib"
            assert r_me_signed.json()["auth_method"] == "orcid_oauth_session"

            # 4. ADMIN-only job_type guard rejects STEWARD token
            r_job_denied = client.post(
                "/api/v1/jobs",
                headers=steward_headers,
                json={"job_type": "seed_full_catalog", "payload": {}},
            )
            assert r_job_denied.status_code == 403
            assert r_job_denied.json()["error"]["code"] == "INSUFFICIENT_ROLE"

            # 5. R2 High-Risk Contribution -> SELF_REVIEW_FORBIDDEN -> 1 approval fails quorum -> 2 approvals pass
            contrib_payload: dict[str, Any] = {
                "note": "Primary-source archival correction for parity verification",
                "target_citation": "Cong. Rec. 1886, 49th Cong.",
            }
            contrib_sha = compute_contribution_payload_sha256(
                contribution_type=ContributionType.TESTIMONY_SUBMISSION,
                contributor_id="steward_contrib",
                payload=contrib_payload,
            )
            att_sub = sign_steward_attestation(
                private_key_hex=priv1,
                actor_id="steward_contrib",
                action=GovernanceAttestationAction.SUBMIT_CONTRIBUTION.value,
                target_identifier="new_contribution",
                payload_sha256=contrib_sha,
            )
            r_sub = client.post(
                "/api/v1/community/contributions",
                json={
                    "contribution_type": "TESTIMONY_SUBMISSION",
                    "contributor_id": "steward_contrib",
                    "risk_tier": "R2_SENSITIVE_TRAUMA_OR_CULTURAL",
                    "payload": contrib_payload,
                    "attestation": att_sub.model_dump(mode="json"),
                },
            )
            assert r_sub.status_code == 201, r_sub.text
            contrib_id = uuid.UUID(r_sub.json()["id"])
            contrib_ark = r_sub.json()["ark_id"]

            # Self-review strictly forbidden (403 SELF_REVIEW_FORBIDDEN)
            self_rationale = "Attempting self review must fail."
            self_rev_sha = compute_review_payload_sha256(
                contribution_id=contrib_id,
                reviewer_id="steward_contrib",
                decision=ReviewDecision.APPROVE,
                evidentiary_rationale=self_rationale,
            )
            att_self = sign_steward_attestation(
                private_key_hex=priv1,
                actor_id="steward_contrib",
                action=GovernanceAttestationAction.SUBMIT_REVIEW.value,
                target_identifier=contrib_ark,
                payload_sha256=self_rev_sha,
            )
            r_self = client.post(
                f"/api/v1/community/contributions/{contrib_id}/reviews",
                json={
                    "reviewer_id": "steward_contrib",
                    "decision": "APPROVE",
                    "evidentiary_rationale": self_rationale,
                    "reviewer_expertise_tags": ["ORAL_HISTORY"],
                    "attestation": att_self.model_dump(mode="json"),
                },
            )
            assert r_self.status_code == 403
            assert r_self.json()["error"]["code"] == "SELF_REVIEW_FORBIDDEN"

            # First independent approval
            rev_a_rationale = "Verified directly against archival source folio."
            rev_a_sha = compute_review_payload_sha256(
                contribution_id=contrib_id,
                reviewer_id="steward_rev_a",
                decision=ReviewDecision.APPROVE,
                evidentiary_rationale=rev_a_rationale,
            )
            att_rev_a = sign_steward_attestation(
                private_key_hex=priv2,
                actor_id="steward_rev_a",
                action=GovernanceAttestationAction.SUBMIT_REVIEW.value,
                target_identifier=contrib_ark,
                payload_sha256=rev_a_sha,
            )
            r_rev_a = client.post(
                f"/api/v1/community/contributions/{contrib_id}/reviews",
                headers=steward_headers,
                json={
                    "reviewer_id": "steward_rev_a",
                    "decision": "APPROVE",
                    "evidentiary_rationale": rev_a_rationale,
                    "reviewer_expertise_tags": ["ORAL_HISTORY", "COMMUNITY_STEWARD"],
                    "attestation": att_rev_a.model_dump(mode="json"),
                },
            )
            assert r_rev_a.status_code == 201, r_rev_a.text

            # Adjudication with only 1 approval on R2 must fail with 409 REVIEW_QUORUM_NOT_MET
            quorum_sha = compute_quorum_adjudication_payload_sha256(contribution_id=contrib_id)
            att_adj_early = sign_steward_attestation(
                private_key_hex=priv3,
                actor_id="steward_rev_b",
                action=GovernanceAttestationAction.ADJUDICATE_QUORUM.value,
                target_identifier=contrib_ark,
                payload_sha256=quorum_sha,
            )
            r_adj_early = client.post(
                f"/api/v1/community/contributions/{contrib_id}/adjudicate",
                headers=admin_headers,
                json={"attestation": att_adj_early.model_dump(mode="json")},
            )
            assert r_adj_early.status_code == 409
            assert r_adj_early.json()["error"]["code"] == "REVIEW_QUORUM_NOT_MET"

            # Second independent approval satisfies R2 2-reviewer quorum
            rev_b_rationale = "Second independent scholar verification completed."
            rev_b_sha = compute_review_payload_sha256(
                contribution_id=contrib_id,
                reviewer_id="steward_rev_b",
                decision=ReviewDecision.APPROVE,
                evidentiary_rationale=rev_b_rationale,
            )
            att_rev_b = sign_steward_attestation(
                private_key_hex=priv3,
                actor_id="steward_rev_b",
                action=GovernanceAttestationAction.SUBMIT_REVIEW.value,
                target_identifier=contrib_ark,
                payload_sha256=rev_b_sha,
            )
            r_rev_b = client.post(
                f"/api/v1/community/contributions/{contrib_id}/reviews",
                headers=steward_headers,
                json={
                    "reviewer_id": "steward_rev_b",
                    "decision": "APPROVE",
                    "evidentiary_rationale": rev_b_rationale,
                    "reviewer_expertise_tags": ["ORAL_HISTORY", "COMMUNITY_STEWARD"],
                    "attestation": att_rev_b.model_dump(mode="json"),
                },
            )
            assert r_rev_b.status_code == 201, r_rev_b.text

            att_adj_ok = sign_steward_attestation(
                private_key_hex=priv3,
                actor_id="steward_rev_b",
                action=GovernanceAttestationAction.ADJUDICATE_QUORUM.value,
                target_identifier=contrib_ark,
                payload_sha256=quorum_sha,
            )
            r_adj_ok = client.post(
                f"/api/v1/community/contributions/{contrib_id}/adjudicate",
                headers=admin_headers,
                json={"attestation": att_adj_ok.model_dump(mode="json")},
            )
            assert r_adj_ok.status_code == 200, r_adj_ok.text
            adj_data = r_adj_ok.json()
            assert adj_data["status"] == "INCORPORATED"
            assert adj_data["required_approvals"] == 2
            assert adj_data["qualified_approval_count"] == 2

            # 6. Verify Ed25519 hash-chained governance audit log
            r_chain = client.get("/api/v1/community/audit-chain")
            assert r_chain.status_code == 200
            assert r_chain.json()["count"] >= 4
            r_verify = client.get("/api/v1/community/audit-chain/verify")
            assert r_verify.status_code == 200
            verify_data = r_verify.json()
            assert verify_data["is_valid"] is True
            assert verify_data["checked_event_count"] >= 4
            assert verify_data["head_event_sha256"]

            # 7. Revoke steward_contrib and prove existing active ORCID session cookie is immediately invalidated
            r_revoke = client.post(
                "/api/v1/community/stewards/steward_contrib/revoke",
                headers=admin_headers,
                json={"reason": "Key compromise parity drill", "revoked_by": "admin_op"},
            )
            assert r_revoke.status_code == 200
            assert r_revoke.json()["revoked"] is True

            r_me_post_revoke = client.get("/api/v1/auth/me")
            assert r_me_post_revoke.status_code == 200
            assert r_me_post_revoke.json()["auth_method"] == "anonymous"
            assert r_me_post_revoke.json()["role"] == "PUBLIC_READER"

            # 8. Pre-registered forecast creation & proper scoring rule evaluation (/score)
            rng = np.random.default_rng(314)
            t_idx = np.arange(36, dtype=np.float64)
            lam_series = np.exp(4.1 + 0.022 * t_idx + 0.35 * np.sin(2.0 * math.pi * t_idx / 4.0))
            clean_counts = rng.poisson(lam_series).astype(np.float64)
            stable_rows = [
                {
                    "period": int(i),
                    "count": float(clean_counts[i]),
                    "coverage": 0.96,
                }
                for i in range(len(clean_counts))
            ]
            r_ds = client.post(
                "/api/v1/dynamics/datasets",
                headers=steward_headers,
                json={
                    "slug": "parity-audited-quarterly-panel",
                    "version": "2026.1",
                    "title": "Audited Parity Forecast Panel",
                    "unit_of_analysis": "national-quarter",
                    "universe_definition": "Household population age >= 12 (2016-2024)",
                    "denominator_methodology": "CPS household benchmark",
                    "temporal_coverage_edtf": "2016/2024",
                    "geographic_scope": "United States",
                    "source_modality": "PROBABILITY_SURVEY",
                    "missingness_regime": "MAR",
                    "rows": stable_rows,
                },
            )
            assert r_ds.status_code == 201, r_ds.text
            ds_id = r_ds.json()["id"]

            r_fc = client.post(
                "/api/v1/dynamics/forecasts",
                headers=steward_headers,
                json={
                    "dataset_id": ds_id,
                    "target_quantity": "quarterly_survey_victimizations",
                    "geographic_scope": "United States",
                    "training_period": "2016-Q1/2024-Q4",
                    "horizon_periods": 3,
                    "value_col": "count",
                    "time_col": "period",
                    "coverage_col": "coverage",
                    "ascertainment_audited": True,
                    "seasonal_period": 4,
                    "model_family": "damped_poisson_state",
                },
            )
            assert r_fc.status_code == 201, r_fc.text
            fc_data = r_fc.json()
            assert fc_data["eligibility_gate_passed"] is True, fc_data
            fc_id = fc_data["id"]

            r_score = client.post(
                f"/api/v1/dynamics/forecasts/{fc_id}/score",
                headers=steward_headers,
                json={"realized_values": [128.0, 180.0, 145.0]},
            )
            assert r_score.status_code == 200, r_score.text
            realized_eval = r_score.json()["realized_evaluation"]
            assert realized_eval is not None
            assert realized_eval["status"] == "SCORED_CALIBRATED_FORECAST"
            assert "mean_crps" in realized_eval
            assert "mean_winkler_80" in realized_eval
            assert "mean_winkler_95" in realized_eval

            r_fc_list = client.get(f"/api/v1/dynamics/forecasts?dataset_id={ds_id}")
            assert r_fc_list.status_code == 200
            assert (
                r_fc_list.json()["items"][0]["realized_evaluation"]["status"]
                == "SCORED_CALIBRATED_FORECAST"
            )
    finally:
        mock_http.close()


def test_dev_steward_session_lifecycle_open_local(tmp_path: Path) -> None:
    """Dev steward session mode works cleanly in open_local dev/test mode without ORCID credentials."""
    cfg = Settings(
        env="testing",
        database_url=f"sqlite:///{tmp_path / 'dev_sess.sqlite'}",
        cas_dir=tmp_path / "cas",
        auth_mode="open_local",
        rate_limit_enabled=False,
    )
    app = create_app(cfg)
    with TestClient(app) as client:
        r_me0 = client.get("/api/v1/auth/me")
        assert r_me0.status_code == 200
        assert r_me0.json()["dev_steward_session_available"] is True
        assert r_me0.json()["orcid_oauth_configured"] is False

        r_start = client.post(
            "/api/v1/auth/dev-session",
            params={"actor_id": "historian_local", "role": "STEWARD"},
        )
        assert r_start.status_code == 200
        assert r_start.json()["principal"]["actor_id"] == "historian_local"
        assert r_start.json()["principal"]["role"] == "STEWARD"
        assert r_start.json()["principal"]["auth_method"] == "dev_steward_session"

        r_me1 = client.get("/api/v1/auth/me")
        assert r_me1.status_code == 200
        assert r_me1.json()["actor_id"] == "historian_local"
        assert r_me1.json()["auth_method"] == "dev_steward_session"

        r_out = client.post("/api/v1/auth/logout")
        assert r_out.status_code == 200
        r_me2 = client.get("/api/v1/auth/me")
        assert r_me2.json()["auth_method"] == "open_local"


def test_auth_governance_scoring_and_backup_roundtrip_sqlite(tmp_path: Path) -> None:
    """Verify full auth/governance/scoring lifecycle AND SQLite backup->verify->restore round-trip."""
    db_path = tmp_path / "source.sqlite"
    db_url = f"sqlite:///{db_path}"
    cas_dir = tmp_path / "source_cas"
    _run_full_auth_governance_and_scoring_lifecycle(db_url, cas_dir)

    # Create transient probe file inside CAS to verify backup ignores ephemeral probes
    (cas_dir / ".ready_probe_ignore").write_bytes(b"transient")

    backup_dir = tmp_path / "sqlite_backup"
    manifest = create_verified_backup(
        database_url=db_url,
        cas_dir=cas_dir,
        output_dir=backup_dir,
        edition_tag="2026.12-parity",
    )
    assert manifest.database_dialect == "sqlite"
    assert manifest.dump_format == "sqlite_online_backup"
    assert manifest.table_row_counts["steward_identities"] >= 3
    assert manifest.table_row_counts["governance_audit_events"] >= 4
    assert manifest.table_row_counts["forecast_registrations"] >= 1
    assert not any(".ready_probe_" in k for k in manifest.cas_blob_sha256s)

    verification = verify_backup_bundle(backup_dir)
    assert verification.is_valid is True

    restored_db = tmp_path / "restored.sqlite"
    restored_cas = tmp_path / "restored_cas"
    restore_report = restore_verified_backup(
        backup_dir,
        target_sqlite_path=restored_db,
        target_cas_dir=restored_cas,
    )
    assert restore_report.verified_table_row_counts == manifest.table_row_counts
    assert restore_report.restored_cas_blobs == manifest.cas_blob_count


@pytest.mark.skipif(
    not _postgres_is_reachable(),
    reason="PostgreSQL 16 test instance is not reachable via SONDERANCE_TEST_POSTGRES_URL",
)
def test_auth_governance_scoring_and_backup_roundtrip_postgresql(tmp_path: Path) -> None:
    """Verify full auth/governance/scoring lifecycle AND live PostgreSQL 16 pg_dump/pg_restore round-trip."""
    src_cas = tmp_path / "pg_src_cas"
    backup_dir = tmp_path / "pg_backup"
    restored_cas = tmp_path / "pg_restored_cas"

    with (
        _temp_postgres_database("sond_par_src") as src_pg_url,
        _temp_postgres_database("sond_par_dst") as dst_pg_url,
    ):
        _run_full_auth_governance_and_scoring_lifecycle(src_pg_url, src_cas)

        # Also seed curated archival corpus so CAS has blobs + rich relational rows
        eng = build_engine(src_pg_url)
        try:
            Base.metadata.create_all(eng)
            sf = build_session_factory(eng)
            cas = ContentAddressedStore(src_cas)
            with sf() as s:
                load_foundational_public_domain_corpus(s, cas)
                s.commit()
        finally:
            eng.dispose()

        manifest = create_verified_backup(
            database_url=src_pg_url,
            cas_dir=src_cas,
            output_dir=backup_dir,
            edition_tag="2026.12-pg16-parity",
        )
        assert manifest.database_dialect == "postgresql"
        assert manifest.table_row_counts["steward_identities"] >= 3
        assert manifest.table_row_counts["governance_audit_events"] >= 4
        assert manifest.table_row_counts["source_artifacts"] >= 3
        assert manifest.cas_blob_count >= 1

        verification = verify_backup_bundle(backup_dir)
        assert verification.is_valid is True

        if manifest.dump_format == "pg_dump_custom" and shutil.which("pg_restore") is not None:
            restore_report = restore_verified_postgresql_backup(
                backup_dir,
                target_database_url=dst_pg_url,
                target_cas_dir=restored_cas,
            )
            assert restore_report.verified_table_row_counts == manifest.table_row_counts
            assert restore_report.restored_cas_blobs == manifest.cas_blob_count
            assert "***" in restore_report.restored_database_path

            # Tampered PostgreSQL dump fails closed before running pg_restore
            tampered_dump = backup_dir / manifest.database_dump_filename
            tampered_dump.write_bytes(tampered_dump.read_bytes() + b"corrupted")
            with pytest.raises(BackupIntegrityError):
                restore_verified_postgresql_backup(
                    backup_dir,
                    target_database_url=dst_pg_url,
                    target_cas_dir=tmp_path / "pg_tampered_cas",
                )
