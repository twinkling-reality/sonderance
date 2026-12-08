"""End-to-end integration tests for production API security, RBAC, ORCID web OAuth,
sliding-window rate limiting, Prometheus observability, deep readiness probes,
and the `sonderance-backup` CLI."""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx
from fastapi.testclient import TestClient

from sonderance.api.app import create_app
from sonderance.api.observability import PROMETHEUS_CONTENT_TYPE
from sonderance.api.security import SESSION_COOKIE_NAME
from sonderance.community.attestation import (
    generate_ed25519_keypair_hex,
    register_steward_identity,
    revoke_steward_identity,
)
from sonderance.config import Settings
from sonderance.ingestion import load_foundational_public_domain_corpus
from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.db import Base, build_engine, build_session_factory, init_fts5_if_sqlite

_TEST_SIGNING_SECRET = "sonderance-integration-test-signing-secret-2026-0123456789"
_TEST_ADMIN_TOKEN = "sond_admin_integration_token_alpha_99"
_TEST_STEWARD_TOKEN = "sond_steward_integration_token_beta_42"
_VALID_ORCID_1 = "0000-0002-1825-0097"
_VALID_ORCID_2 = "0000-0001-5109-3700"


def _prod_settings(
    tmp_path: Path,
    *,
    auth_mode: str = "enforced",
    rate_limit_enabled: bool = True,
    rate_limit_read_rpm: int = 300,
    rate_limit_write_rpm: int = 60,
    rate_limit_understand_rpm: int = 60,
    max_request_body_bytes: int = 5_242_880,
    orcid_client_id: str | None = None,
    orcid_client_secret: str | None = None,
    orcid_redirect_uri: str | None = None,
    metrics_enabled: bool = True,
) -> Settings:
    db_path = tmp_path / "prod_api.sqlite"
    cas_dir = tmp_path / "cas"
    cas_dir.mkdir(parents=True, exist_ok=True)
    return Settings(
        env="production",
        database_url=f"sqlite:///{db_path}",
        cas_dir=cas_dir,
        public_base_url="https://archive.sonderance.org",
        allow_synthetic_records=False,
        auth_mode=auth_mode,  # type: ignore[arg-type]
        admin_api_tokens=(_TEST_ADMIN_TOKEN,),
        steward_api_tokens=(_TEST_STEWARD_TOKEN,),
        session_signing_secret=_TEST_SIGNING_SECRET,
        orcid_client_id=orcid_client_id,
        orcid_client_secret=orcid_client_secret,
        orcid_redirect_uri=orcid_redirect_uri,
        rate_limit_enabled=rate_limit_enabled,
        rate_limit_read_rpm=rate_limit_read_rpm,
        rate_limit_write_rpm=rate_limit_write_rpm,
        rate_limit_understand_rpm=rate_limit_understand_rpm,
        max_request_body_bytes=max_request_body_bytes,
        metrics_enabled=metrics_enabled,
    )


def _seed_curated(app_settings: Settings) -> dict[str, str]:
    engine = build_engine(app_settings.database_url)
    Base.metadata.create_all(engine)
    init_fts5_if_sqlite(engine)
    session_factory = build_session_factory(engine)
    cas = ContentAddressedStore(app_settings.cas_dir)
    with session_factory() as session:
        manifest = load_foundational_public_domain_corpus(session, cas)
        first_assertion = next(iter(manifest.assertions_by_key.values()))
        first_entity = next(iter(manifest.entities_by_key.values()))
        result = {
            "assertion_id": str(first_assertion.id),
            "assertion_ark": first_assertion.ark_id,
            "entity_id": str(first_entity.id),
        }
        session.commit()
    engine.dispose()
    return result


def test_production_enforced_rbac_headers_readiness_and_prometheus_metrics(tmp_path: Path) -> None:
    cfg = _prod_settings(tmp_path)
    seeded = _seed_curated(cfg)
    app = create_app(cfg)

    with TestClient(app) as client:
        # 1. Public reads + /api/v1/ready + /api/v1/understand succeed with zero auth
        r_health = client.get("/api/v1/health")
        assert r_health.status_code == 200
        assert r_health.json()["auth_mode"] == "enforced"
        assert r_health.headers["X-Content-Type-Options"] == "nosniff"
        assert r_health.headers["X-Frame-Options"] == "DENY"
        assert r_health.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
        assert "Strict-Transport-Security" in r_health.headers
        assert "Content-Security-Policy" in r_health.headers
        assert len(r_health.headers["X-Request-ID"]) >= 8

        r_ready = client.get("/api/v1/ready")
        assert r_ready.status_code == 200
        ready_body = r_ready.json()
        assert ready_body["ready"] is True
        assert ready_body["checks"]["database"]["ok"] is True
        assert ready_body["checks"]["cas"]["writable"] is True

        r_summary = client.get("/api/v1/edition/summary")
        assert r_summary.status_code == 200

        r_ark = client.get(f"/{seeded['assertion_ark']}", headers={"Accept": "application/json"})
        assert r_ark.status_code == 200

        r_understand = client.post(
            "/api/v1/understand",
            json={"query_text": "Chronological timeline of Rock Springs", "disclosure_depth": "summary"},
        )
        assert r_understand.status_code == 200

        r_me_anon = client.get("/api/v1/auth/me")
        assert r_me_anon.status_code == 200
        assert r_me_anon.json()["role"] == "PUBLIC_READER"
        assert r_me_anon.json()["auth_method"] == "anonymous"

        # 2. Unauthenticated mutations & /api/v1/metrics fail closed with 401
        for method, path, payload in (
            ("GET", "/api/v1/metrics", None),
            (
                "POST",
                "/api/v1/community/contributions",
                {
                    "contribution_type": "CORRECTION_REQUEST",
                    "contributor_id": "unauth_user",
                    "payload": {"note": "should fail closed"},
                },
            ),
            (
                "POST",
                "/api/v1/ingestion/manifests/execute",
                {"bundled_manifest": "all", "dry_run": True},
            ),
            (
                "POST",
                f"/api/v1/assertions/{seeded['assertion_id']}/tombstone",
                {"reason_code": "LEGAL_COMPLIANCE_REMOVAL", "rationale": "unauth test"},
            ),
        ):
            resp = client.request(method, path, json=payload)
            assert resp.status_code == 401, f"Expected 401 for {method} {path}, got {resp.status_code}"
            assert resp.json()["error"]["code"] == "AUTHENTICATION_REQUIRED"
            assert resp.headers.get("WWW-Authenticate") == 'Bearer realm="sonderance"'
            assert "X-Request-ID" in resp.headers

        # 3. STEWARD token succeeds on steward routes, fails 403 on ADMIN routes
        steward_headers = {"Authorization": f"Bearer {_TEST_STEWARD_TOKEN}"}
        r_me_st = client.get("/api/v1/auth/me", headers=steward_headers)
        assert r_me_st.status_code == 200
        assert r_me_st.json()["role"] == "STEWARD"

        r_contrib = client.post(
            "/api/v1/community/contributions",
            headers=steward_headers,
            json={
                "contribution_type": "CORRECTION_REQUEST",
                "contributor_id": "verified_steward_1",
                "payload": {"detail": "Verify Rock Springs folio page number"},
            },
        )
        assert r_contrib.status_code == 201

        r_metrics_st = client.get("/api/v1/metrics", headers=steward_headers)
        assert r_metrics_st.status_code == 403
        assert r_metrics_st.json()["error"]["code"] == "INSUFFICIENT_ROLE"

        r_manifest_st = client.post(
            "/api/v1/ingestion/manifests/execute",
            headers=steward_headers,
            json={"bundled_manifest": "all", "dry_run": True},
        )
        assert r_manifest_st.status_code == 403
        assert r_manifest_st.json()["error"]["code"] == "INSUFFICIENT_ROLE"

        # 4. ADMIN token succeeds on /api/v1/metrics and ADMIN mutations
        admin_headers = {"Authorization": f"Bearer {_TEST_ADMIN_TOKEN}"}
        _, pub_hex = generate_ed25519_keypair_hex()
        r_reg_st = client.post(
            "/api/v1/community/stewards",
            headers=admin_headers,
            json={
                "actor_id": "steward_via_admin_api",
                "display_label": "Admin-Registered Steward",
                "ed25519_public_key_hex": pub_hex,
                "orcid_id": _VALID_ORCID_1,
                "roles": ["SCHOLAR_REVIEWER"],
            },
        )
        assert r_reg_st.status_code == 201

        r_metrics = client.get("/api/v1/metrics", headers=admin_headers)
        assert r_metrics.status_code == 200
        assert r_metrics.headers["content-type"].startswith(PROMETHEUS_CONTENT_TYPE.split(";")[0])
        body = r_metrics.text
        assert "sonderance_http_requests_total" in body
        assert "sonderance_http_request_duration_seconds_bucket" in body
        assert "sonderance_auth_rejections_total" in body
        assert 'reason="AUTHENTICATION_REQUIRED"' in body
        assert 'reason="INSUFFICIENT_ROLE"' in body
        assert "/ark:/{ark}" in body


def test_read_only_mode_blocks_even_admin_writes_while_serving_reads(tmp_path: Path) -> None:
    cfg = _prod_settings(tmp_path, auth_mode="read_only")
    _seed_curated(cfg)
    app = create_app(cfg)

    with TestClient(app) as client:
        assert client.get("/api/v1/edition/summary").status_code == 200
        assert (
            client.post(
                "/api/v1/understand",
                json={"query_text": "Rock Springs", "disclosure_depth": "summary"},
            ).status_code
            == 200
        )

        admin_headers = {"Authorization": f"Bearer {_TEST_ADMIN_TOKEN}"}
        r_write = client.post(
            "/api/v1/community/contributions",
            headers=admin_headers,
            json={
                "contribution_type": "CORRECTION_REQUEST",
                "contributor_id": "admin_actor",
                "payload": {"note": "blocked in read_only"},
            },
        )
        assert r_write.status_code == 403
        assert r_write.json()["error"]["code"] == "READ_ONLY_MODE"

        r_metrics = client.get("/api/v1/metrics", headers=admin_headers)
        assert r_metrics.status_code == 403
        assert r_metrics.json()["error"]["code"] == "READ_ONLY_MODE"


def test_orcid_oauth_login_callback_session_cookie_and_revocation(tmp_path: Path) -> None:
    # Unconfigured ORCID login returns 503
    unconfigured_cfg = _prod_settings(tmp_path / "unconfigured")
    with TestClient(create_app(unconfigured_cfg)) as uncfg_client:
        r_503 = uncfg_client.get("/api/v1/auth/orcid/login")
        assert r_503.status_code == 503
        assert r_503.json()["error"]["code"] == "ORCID_OAUTH_NOT_CONFIGURED"

    cfg = _prod_settings(
        tmp_path / "orcid_app",
        orcid_client_id="APP-TEST-SONDERANCE",
        orcid_client_secret="orcid-test-client-secret",
        orcid_redirect_uri="https://archive.sonderance.org/api/v1/auth/orcid/callback",
    )
    _seed_curated(cfg)

    # Register an active steward with _VALID_ORCID_1 and a revoked steward with _VALID_ORCID_2
    engine = build_engine(cfg.database_url)
    session_factory = build_session_factory(engine)
    _, pub1 = generate_ed25519_keypair_hex()
    _, pub2 = generate_ed25519_keypair_hex()
    with session_factory() as session:
        register_steward_identity(
            session,
            actor_id="hist_steward_orcid",
            display_label="Dr. Lin Steward",
            ed25519_public_key_hex=pub1,
            orcid_id=_VALID_ORCID_1,
            roles=["SCHOLAR_REVIEWER"],
        )
        register_steward_identity(
            session,
            actor_id="revoked_steward_orcid",
            display_label="Revoked Steward",
            ed25519_public_key_hex=pub2,
            orcid_id=_VALID_ORCID_2,
            roles=["SCHOLAR_REVIEWER"],
        )
        revoke_steward_identity(
            session,
            actor_id="revoked_steward_orcid",
            revoked_by="governance_admin",
            reason="Test key rotation revocation",
        )
        session.commit()
    engine.dispose()

    def _mock_orcid_handler(request: httpx.Request) -> httpx.Response:
        body_text = request.content.decode("utf-8")
        if "code=valid-steward-code" in body_text:
            return httpx.Response(
                200,
                json={"orcid": _VALID_ORCID_1, "name": "Dr. Lin Steward", "access_token": "tok1"},
            )
        if "code=revoked-steward-code" in body_text:
            return httpx.Response(
                200,
                json={"orcid": _VALID_ORCID_2, "name": "Revoked Steward", "access_token": "tok2"},
            )
        if "code=unregistered-orcid-code" in body_text:
            return httpx.Response(
                200,
                json={
                    "orcid": "0000-0002-9079-593X",
                    "name": "Public Reader",
                    "access_token": "tok3",
                },
            )
        return httpx.Response(400, json={"error": "invalid_grant"})

    mock_http = httpx.Client(transport=httpx.MockTransport(_mock_orcid_handler))
    try:
        app = create_app(cfg, orcid_http_client=mock_http)
        with TestClient(app, base_url="https://archive.sonderance.org") as client:
            r_login = client.get("/api/v1/auth/orcid/login")
            assert r_login.status_code == 200
            login_body = r_login.json()
            parsed = urlparse(login_body["authorize_url"])
            qs = parse_qs(parsed.query)
            assert qs["client_id"] == ["APP-TEST-SONDERANCE"]
            assert qs["scope"] == ["/authenticate"]
            state = login_body["state"]

            # Tampered state fails closed with 403
            r_bad_state = client.get(
                "/api/v1/auth/orcid/callback",
                params={"code": "valid-steward-code", "state": f"{state}tampered"},
            )
            assert r_bad_state.status_code == 403
            assert r_bad_state.json()["error"]["code"] == "ORCID_AUTH_DENIED"

            # Revoked steward fails closed with 403
            r_revoked = client.get(
                "/api/v1/auth/orcid/callback",
                params={"code": "revoked-steward-code", "state": state},
            )
            assert r_revoked.status_code == 403
            assert r_revoked.json()["error"]["code"] == "ORCID_AUTH_DENIED"

            # Unregistered ORCID gets PUBLIC_READER only (never auto-escalated to write)
            r_unreg = client.get(
                "/api/v1/auth/orcid/callback",
                params={"code": "unregistered-orcid-code", "state": state},
            )
            assert r_unreg.status_code == 200
            unreg_data = r_unreg.json()
            assert unreg_data["principal"]["role"] == "PUBLIC_READER"
            r_unreg_write = client.post(
                "/api/v1/community/contributions",
                headers={"Authorization": f"Bearer {unreg_data['session_token']}"},
                json={
                    "contribution_type": "CORRECTION_REQUEST",
                    "contributor_id": "reader_orcid",
                    "payload": {"note": "must not be allowed"},
                },
            )
            assert r_unreg_write.status_code == 403

            # Active registered steward gets STEWARD session + HttpOnly/Secure/SameSite=Lax cookie
            r_ok = client.get(
                "/api/v1/auth/orcid/callback",
                params={"code": "valid-steward-code", "state": state},
            )
            assert r_ok.status_code == 200
            ok_data = r_ok.json()
            assert ok_data["authenticated"] is True
            assert ok_data["principal"]["actor_id"] == "hist_steward_orcid"
            assert ok_data["principal"]["role"] == "STEWARD"
            assert ok_data["principal"]["orcid_id"] == _VALID_ORCID_1
            set_cookie = r_ok.headers.get("set-cookie", "").lower()
            assert SESSION_COOKIE_NAME in set_cookie
            assert "httponly" in set_cookie
            assert "samesite=lax" in set_cookie
            assert "secure" in set_cookie

            # Cookie authenticates /api/v1/auth/me and steward write routes automatically
            r_me = client.get("/api/v1/auth/me")
            assert r_me.status_code == 200
            assert r_me.json()["actor_id"] == "hist_steward_orcid"
            assert r_me.json()["role"] == "STEWARD"

            r_contrib = client.post(
                "/api/v1/community/contributions",
                json={
                    "contribution_type": "CORRECTION_REQUEST",
                    "contributor_id": "hist_steward_orcid",
                    "payload": {"note": "Session cookie authenticated contribution"},
                },
            )
            assert r_contrib.status_code == 201

            # Logout clears the session cookie
            r_logout = client.post("/api/v1/auth/logout")
            assert r_logout.status_code == 200
            assert r_logout.json()["logged_out"] is True
            r_me_after = client.get("/api/v1/auth/me")
            assert r_me_after.json()["auth_method"] == "anonymous"
    finally:
        mock_http.close()


def test_rate_limiting_body_cap_and_degraded_readiness(tmp_path: Path) -> None:
    cfg = _prod_settings(
        tmp_path,
        rate_limit_enabled=True,
        rate_limit_read_rpm=3,
        max_request_body_bytes=2048,
    )
    app = create_app(cfg)

    with TestClient(app) as client:
        # 3 reads permitted, 4th returns 429 RATE_LIMIT_EXCEEDED with Retry-After
        for _ in range(3):
            assert client.get("/api/v1/auth/me").status_code == 200
        r_429 = client.get("/api/v1/auth/me")
        assert r_429.status_code == 429
        assert r_429.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"
        assert int(r_429.headers["Retry-After"]) >= 1

        # /api/v1/health and /api/v1/ready remain exempt from rate limits
        assert client.get("/api/v1/health").status_code == 200
        assert client.get("/api/v1/ready").status_code == 200

        # Oversized request body returns 413 PAYLOAD_TOO_LARGE
        r_413 = client.post(
            "/api/v1/understand",
            content=json.dumps({"query_text": "x" * 3000}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        assert r_413.status_code == 413
        assert r_413.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"

        # Removing CAS root directory degrades /api/v1/ready to 503
        shutil.rmtree(cfg.cas_dir)
        r_unready = client.get("/api/v1/ready")
        assert r_unready.status_code == 503
        assert r_unready.json()["ready"] is False
        assert r_unready.json()["checks"]["cas"]["ok"] is False


def test_sonderance_backup_cli_create_verify_tamper_and_restore(tmp_path: Path) -> None:
    src_db = tmp_path / "live.sqlite"
    src_cas = tmp_path / "live_cas"
    src_cas.mkdir(parents=True, exist_ok=True)
    cfg = Settings(
        env="testing",
        database_url=f"sqlite:///{src_db}",
        cas_dir=src_cas,
    )
    _seed_curated(cfg)

    backup_dir = tmp_path / "backup_bundle"
    restore_db = tmp_path / "restored.sqlite"
    restore_cas = tmp_path / "restored_cas"

    env = dict(os.environ)
    env["SONDERANCE_DATABASE_URL"] = f"sqlite:///{src_db}"
    env["SONDERANCE_CAS_DIR"] = str(src_cas)
    env["SONDERANCE_ENV"] = "testing"

    def _run_backup_cli(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                "-c",
                "from sonderance.cli import run_backup; run_backup()",
                *args,
            ],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    res_create = _run_backup_cli("create", "--output-dir", str(backup_dir), "--edition-tag", "2026.12")
    assert res_create.returncode == 0, res_create.stderr
    create_payload = json.loads(res_create.stdout)
    assert create_payload["verification"]["is_valid"] is True
    assert create_payload["manifest"]["cas_blob_count"] > 0

    res_verify = _run_backup_cli("verify", "--backup-dir", str(backup_dir))
    assert res_verify.returncode == 0, res_verify.stderr
    assert json.loads(res_verify.stdout)["is_valid"] is True

    res_restore = _run_backup_cli(
        "restore",
        "--backup-dir",
        str(backup_dir),
        "--target-sqlite",
        str(restore_db),
        "--target-cas",
        str(restore_cas),
    )
    assert res_restore.returncode == 0, res_restore.stderr
    restore_payload = json.loads(res_restore.stdout)
    assert restore_payload["restored"] is True
    assert restore_db.is_file()
    with sqlite3.connect(restore_db) as conn:
        assert conn.execute("SELECT COUNT(*) FROM assertions").fetchone()[0] > 0

    # Flip 1 byte in database.sqlite -> verify and restore must both exit non-zero
    db_dump = backup_dir / "database.sqlite"
    raw = bytearray(db_dump.read_bytes())
    raw[-1] ^= 0xFF
    db_dump.write_bytes(bytes(raw))

    res_tampered = _run_backup_cli("verify", "--backup-dir", str(backup_dir))
    assert res_tampered.returncode == 1
    assert json.loads(res_tampered.stdout)["is_valid"] is False
