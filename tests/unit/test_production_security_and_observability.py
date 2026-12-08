"""Comprehensive deterministic unit tests for production security & observability:
- `Settings` production safety invariants and effective defaults
- Fail-closed RBAC route classification matrix (`PUBLIC_READER` < `STEWARD` < `ADMIN`)
- Constant-time API tokens, HMAC-SHA256 signed stateless sessions, and ORCID Web OAuth flow
- `ProductionSecurityMiddleware` (enforced, read_only, open_local, 413 body cap, 429 rate limits,
  X-Forwarded-For anti-spoofing, and hardened HTTP security headers / HSTS)
- `MetricsRegistry` Prometheus exposition 0.0.4 rendering and path cardinality normalization
- `ObservabilityMiddleware` correlation IDs and secret-redacted structured JSON access logging
- `run_deep_readiness_check` for healthy DB/CAS, Alembic revision tracking, and broken CAS/DB.
"""

from __future__ import annotations

import json
import logging
import shutil
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi import FastAPI, Request
from fastapi.responses import PlainTextResponse
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from sonderance.api.observability import (
    PROMETHEUS_CONTENT_TYPE,
    MetricsRegistry,
    ObservabilityMiddleware,
    normalize_path_label,
    run_deep_readiness_check,
)
from sonderance.api.security import (
    SESSION_COOKIE_NAME,
    AccessRole,
    AuthenticatedPrincipal,
    InMemoryRateLimiter,
    ProductionSecurityMiddleware,
    authenticate_bearer_token,
    build_orcid_authorize_url,
    classify_route_required_role,
    exchange_orcid_callback_code,
    mint_oauth_state_token,
    mint_signed_session_token,
    role_satisfies,
    verify_oauth_state_token,
    verify_signed_session_token,
)
from sonderance.community.attestation import (
    StewardAttestationMode,
    generate_ed25519_keypair_hex,
    register_steward_identity,
    revoke_steward_identity,
)
from sonderance.config import Settings
from sonderance.kernel.cas import ContentAddressedStore
from sonderance.kernel.db import Base, build_engine, build_session_factory

STRONG_SECRET = "sonderance-test-signing-secret-0123456789abcdef"
ADMIN_TOKEN = "adm-secret-token-998877665544"
STEWARD_TOKEN = "stw-secret-token-112233445566"


def _make_session() -> Session:
    engine = build_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    return build_session_factory(engine)()


def _build_test_app(
    settings: Settings,
    *,
    rate_limiter: InMemoryRateLimiter | None = None,
    metrics: MetricsRegistry | None = None,
    access_logger: logging.Logger | None = None,
) -> FastAPI:
    app = FastAPI()
    reg = metrics if metrics is not None else MetricsRegistry()

    # Inner middleware: security; outer middleware: observability (added second -> runs first)
    app.add_middleware(
        ProductionSecurityMiddleware,
        settings=settings,
        rate_limiter=rate_limiter,
        metrics=reg,
    )
    app.add_middleware(
        ObservabilityMiddleware,
        settings=settings,
        metrics=reg,
        logger=access_logger,
    )

    @app.get("/api/v1/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/v1/ready")
    def ready() -> dict[str, str]:
        return {"status": "ready"}

    @app.get("/api/v1/sources")
    def list_sources(request: Request) -> dict[str, Any]:
        principal: AuthenticatedPrincipal = request.state.principal
        return {"ok": True, "principal": principal.to_dict()}

    @app.get("/api/v1/sources/{source_id}")
    def get_source(source_id: str) -> dict[str, str]:
        return {"source_id": source_id}

    @app.post("/api/v1/understand")
    async def understand(request: Request) -> dict[str, Any]:
        payload = await request.json()
        return {"query": payload.get("query"), "role": request.state.principal.role.value}

    @app.post("/api/v1/sources")
    async def create_source(request: Request) -> dict[str, Any]:
        payload = await request.json()
        return {
            "created": True,
            "title": payload.get("title"),
            "actor_id": request.state.principal.actor_id,
            "role": request.state.principal.role.value,
        }

    @app.post("/api/v1/snapshots")
    async def create_snapshot(request: Request) -> dict[str, Any]:
        body = await request.body()
        return {
            "snapshot": True,
            "bytes": len(body),
            "actor_id": request.state.principal.actor_id,
            "role": request.state.principal.role.value,
        }

    @app.get("/api/v1/metrics")
    def metrics_endpoint() -> PlainTextResponse:
        return PlainTextResponse(reg.render_prometheus_text(), media_type=PROMETHEUS_CONTENT_TYPE)

    return app


# ===========================================================================
# 1. Settings Production Guard & Backward-Compatible Defaults
# ===========================================================================


def test_settings_production_guards_and_effective_properties() -> None:
    dev = Settings()
    assert dev.env == "development"
    assert dev.auth_mode == "auto"
    assert dev.effective_auth_mode == "open_local"
    assert dev.effective_enable_hsts is False
    assert dev.effective_structured_json_logs is False
    assert dev.allow_synthetic_records is True
    assert dev.max_request_body_bytes == 10_485_760
    assert dev.metrics_enabled is True

    staging = Settings(env="staging")
    assert staging.effective_auth_mode == "enforced"
    assert staging.effective_structured_json_logs is True
    assert staging.effective_enable_hsts is False

    prod = Settings(env="production", allow_synthetic_records=False)
    assert prod.effective_auth_mode == "enforced"
    assert prod.effective_enable_hsts is True
    assert prod.effective_structured_json_logs is True

    prod_http = Settings(
        env="production",
        allow_synthetic_records=False,
        public_base_url="http://internal.sonderance.local",
    )
    assert prod_http.effective_enable_hsts is False

    prod_ro = Settings(
        env="production",
        allow_synthetic_records=False,
        auth_mode="read_only",
    )
    assert prod_ro.effective_auth_mode == "read_only"

    # Production hard-blocks synthetic records AND open_local auth mode
    with pytest.raises(ValueError, match="SONDERANCE_ALLOW_SYNTHETIC_RECORDS"):
        Settings(env="production", allow_synthetic_records=True)

    with pytest.raises(ValueError, match="open_local"):
        Settings(env="production", allow_synthetic_records=False, auth_mode="open_local")

    # Reject short or whitespace-only signing secret
    with pytest.raises(ValueError, match="32 characters"):
        Settings(session_signing_secret="too-short-secret")

    with pytest.raises(ValueError, match="32 characters"):
        Settings(session_signing_secret=" " * 40)

    valid_secret_settings = Settings(session_signing_secret=STRONG_SECRET)
    assert valid_secret_settings.session_signing_secret == STRONG_SECRET

    # Numeric floor invariants
    with pytest.raises(ValueError, match="SESSION_TTL_SECONDS"):
        Settings(session_ttl_seconds=59)
    with pytest.raises(ValueError, match="TRUSTED_PROXY_HOPS"):
        Settings(trusted_proxy_hops=-1)
    with pytest.raises(ValueError, match="MAX_REQUEST_BODY_BYTES"):
        Settings(max_request_body_bytes=512)
    with pytest.raises(ValueError, match="RATE_LIMIT_READ_RPM"):
        Settings(rate_limit_read_rpm=0)
    with pytest.raises(ValueError, match="RATE_LIMIT_WRITE_RPM"):
        Settings(rate_limit_write_rpm=0)
    with pytest.raises(ValueError, match="RATE_LIMIT_UNDERSTAND_RPM"):
        Settings(rate_limit_understand_rpm=0)


# ===========================================================================
# 2. Route Classification Matrix & Role Ordering
# ===========================================================================


def test_role_ordering_and_route_classification_matrix() -> None:
    assert role_satisfies(AccessRole.ADMIN, AccessRole.ADMIN) is True
    assert role_satisfies(AccessRole.ADMIN, AccessRole.STEWARD) is True
    assert role_satisfies(AccessRole.ADMIN, AccessRole.PUBLIC_READER) is True
    assert role_satisfies(AccessRole.STEWARD, AccessRole.ADMIN) is False
    assert role_satisfies(AccessRole.STEWARD, AccessRole.STEWARD) is True
    assert role_satisfies(AccessRole.STEWARD, AccessRole.PUBLIC_READER) is True
    assert role_satisfies(AccessRole.PUBLIC_READER, AccessRole.STEWARD) is False
    assert role_satisfies(AccessRole.PUBLIC_READER, AccessRole.PUBLIC_READER) is True

    sample_id = str(uuid.uuid4())

    public_routes = [
        ("GET", "/api/v1/health"),
        ("GET", "/api/v1/ready"),
        ("GET", "/api/v1/auth/me"),
        ("GET", "/api/v1/auth/orcid/login"),
        ("GET", "/api/v1/auth/orcid/callback"),
        ("GET", "/ark:/99999/sond/ent-0001"),
        ("GET", "/api/v1/sources"),
        ("GET", f"/api/v1/sources/{sample_id}"),
        ("GET", "/api/v1/search"),
        ("GET", "/api/v1/edition/summary"),
        ("HEAD", "/api/v1/sources"),
        ("OPTIONS", "/api/v1/metrics"),
        ("POST", "/api/v1/understand"),
        ("POST", "/api/v1/connections/discover"),
    ]
    for method, path in public_routes:
        assert classify_route_required_role(method, path) == AccessRole.PUBLIC_READER, (
            f"Expected PUBLIC_READER for {method} {path}"
        )

    steward_routes = [
        ("POST", "/api/v1/sources"),
        ("POST", f"/api/v1/sources/{sample_id}/extract"),
        ("POST", f"/api/v1/sources/{sample_id}/extract-multimodal"),
        ("POST", "/api/v1/entities"),
        ("POST", "/api/v1/entities/resolve"),
        ("POST", "/api/v1/cases/profiles"),
        ("POST", "/api/v1/community/contributions"),
        ("POST", f"/api/v1/community/contributions/{sample_id}/reviews"),
        ("POST", "/api/v1/community/r3-cases"),
        ("POST", "/api/v1/connections/publish"),
        ("POST", "/api/v1/research-tasks/prioritize"),
        ("POST", "/api/v1/dynamics/datasets"),
        ("POST", "/api/v1/dynamics/runs"),
        ("POST", "/api/v1/dynamics/forecasts"),
        ("POST", f"/api/v1/dynamics/forecasts/{sample_id}/score"),
        ("POST", "/api/v1/dynamics/crosswalks"),
        ("POST", f"/api/v1/dynamics/crosswalks/{sample_id}/harmonize"),
        ("POST", "/api/v1/jobs"),
    ]
    for method, path in steward_routes:
        assert classify_route_required_role(method, path) == AccessRole.STEWARD, (
            f"Expected STEWARD for {method} {path}"
        )

    admin_routes = [
        ("GET", "/api/v1/metrics"),
        ("GET", "/api/v1/metrics/"),
        ("GET", "//api/v1/metrics"),
        ("HEAD", "/api/v1/metrics"),
        ("POST", "/api/v1/sources/seed-curated"),
        ("POST", f"/api/v1/sources/{sample_id}/tombstone"),
        ("POST", f"/api/v1/assertions/{sample_id}/publish"),
        ("POST", f"/api/v1/assertions/{sample_id}/revise"),
        ("POST", f"/api/v1/assertions/{sample_id}/tombstone"),
        ("POST", "/api/v1/ingestion/manifests/execute"),
        ("POST", "/api/v1/snapshots"),
        ("POST", f"/api/v1/community/contributions/{sample_id}/adjudicate"),
        ("POST", "/api/v1/community/stewardship-policies"),
        ("POST", "/api/v1/community/stewards"),
        ("POST", "/api/v1/community/stewards/steward.alice/revoke"),
        ("POST", "/api/v1/dynamics/materialize-catalog-analyses"),
        ("POST", "/api/v1/connections/materialize-catalog-hypotheses"),
        ("POST", f"/api/v1/jobs/{sample_id}/cancel"),
    ]
    for method, path in admin_routes:
        assert classify_route_required_role(method, path) == AccessRole.ADMIN, (
            f"Expected ADMIN for {method} {path}"
        )

    # Fail-closed default for unrecognized mutating routes and HTTP verbs
    fail_closed_routes = [
        ("POST", "/api/v1/unknown-admin-action"),
        ("POST", f"/api/v1/sources/{sample_id}/extra/extract"),
        ("DELETE", f"/api/v1/sources/{sample_id}"),
        ("PUT", f"/api/v1/entities/{sample_id}"),
        ("PATCH", f"/api/v1/assertions/{sample_id}"),
    ]
    for method, path in fail_closed_routes:
        assert classify_route_required_role(method, path) == AccessRole.ADMIN, (
            f"Expected fail-closed ADMIN for {method} {path}"
        )


# ===========================================================================
# 3. Signed HMAC-SHA256 Tokens & ORCID Web OAuth Callback Exchange
# ===========================================================================


def test_signed_session_and_oauth_state_tokens_round_trip_tamper_and_expiry() -> None:
    principal = AuthenticatedPrincipal(
        actor_id="steward.ada",
        role=AccessRole.STEWARD,
        auth_method="orcid_oauth_session",
        orcid_id="0000-0002-1825-0097",
    )
    t0 = 1_750_000_000
    token = mint_signed_session_token(
        principal,
        secret=STRONG_SECRET,
        ttl_seconds=3600,
        now_epoch=t0,
    )

    verified = verify_signed_session_token(token, secret=STRONG_SECRET, now_epoch=t0 + 3599)
    assert verified is not None
    assert verified.actor_id == "steward.ada"
    assert verified.role == AccessRole.STEWARD
    assert verified.auth_method == "orcid_oauth_session"
    assert verified.orcid_id == "0000-0002-1825-0097"
    assert verified.token_expires_at_epoch == t0 + 3600

    # Expired at boundary and after
    assert verify_signed_session_token(token, secret=STRONG_SECRET, now_epoch=t0 + 3600) is None
    assert verify_signed_session_token(token, secret=STRONG_SECRET, now_epoch=t0 + 9999) is None

    # Wrong secret & tampered payload/signature rejected
    assert (
        verify_signed_session_token(token, secret="different-" + STRONG_SECRET, now_epoch=t0 + 10)
        is None
    )
    payload_b64, sig_b64 = token.split(".")
    flipped_sig = ("A" if sig_b64[0] != "A" else "B") + sig_b64[1:]
    assert verify_signed_session_token(f"{payload_b64}.{flipped_sig}", secret=STRONG_SECRET, now_epoch=t0 + 10) is None
    flipped_payload = ("A" if payload_b64[0] != "A" else "B") + payload_b64[1:]
    assert verify_signed_session_token(f"{flipped_payload}.{sig_b64}", secret=STRONG_SECRET, now_epoch=t0 + 10) is None
    assert verify_signed_session_token("malformed-no-dot", secret=STRONG_SECRET, now_epoch=t0 + 10) is None

    # OAuth state token round-trip, expiry, and strict domain separation from session tokens
    state = mint_oauth_state_token(secret=STRONG_SECRET, ttl_seconds=600, now_epoch=t0)
    assert verify_oauth_state_token(state, secret=STRONG_SECRET, now_epoch=t0 + 599) is True
    assert verify_oauth_state_token(state, secret=STRONG_SECRET, now_epoch=t0 + 600) is False
    assert verify_oauth_state_token(state + "x", secret=STRONG_SECRET, now_epoch=t0 + 1) is False
    # Cross-domain token substitution MUST fail
    assert verify_signed_session_token(state, secret=STRONG_SECRET, now_epoch=t0 + 1) is None
    assert verify_oauth_state_token(token, secret=STRONG_SECRET, now_epoch=t0 + 1) is False

    # Bearer authentication supports static admin/steward tokens AND signed session tokens
    settings = Settings(
        admin_api_tokens=(ADMIN_TOKEN,),
        steward_api_tokens=(STEWARD_TOKEN,),
        session_signing_secret=STRONG_SECRET,
    )
    admin_p = authenticate_bearer_token(ADMIN_TOKEN, settings)
    assert admin_p is not None and admin_p.role == AccessRole.ADMIN
    assert ADMIN_TOKEN not in admin_p.actor_id

    steward_p = authenticate_bearer_token(STEWARD_TOKEN, settings)
    assert steward_p is not None and steward_p.role == AccessRole.STEWARD
    assert STEWARD_TOKEN not in steward_p.actor_id

    session_p = authenticate_bearer_token(token, settings, now_epoch=t0 + 10)
    assert session_p == verified
    assert authenticate_bearer_token("invalid-token", settings, now_epoch=t0 + 10) is None


def test_orcid_oauth_authorize_url_and_callback_role_mapping() -> None:
    # Missing configuration raises clear ValueError
    with pytest.raises(ValueError, match="ORCID_CLIENT_ID"):
        build_orcid_authorize_url(
            Settings(
                orcid_redirect_uri="https://sonderance.org/api/v1/auth/orcid/callback",
                session_signing_secret=STRONG_SECRET,
            )
        )
    with pytest.raises(ValueError, match="ORCID_REDIRECT_URI"):
        build_orcid_authorize_url(
            Settings(
                orcid_client_id="APP-1234",
                session_signing_secret=STRONG_SECRET,
            )
        )
    with pytest.raises(ValueError, match="SESSION_SIGNING_SECRET"):
        build_orcid_authorize_url(
            Settings(
                orcid_client_id="APP-1234",
                orcid_redirect_uri="https://sonderance.org/api/v1/auth/orcid/callback",
            )
        )

    t0 = 1_750_000_000
    settings = Settings(
        orcid_client_id="APP-SONDERANCE-TEST",
        orcid_client_secret="orcid-client-secret-test",
        orcid_redirect_uri="https://sonderance.org/api/v1/auth/orcid/callback",
        session_signing_secret=STRONG_SECRET,
        session_ttl_seconds=7200,
    )

    auth_url, state = build_orcid_authorize_url(settings, now_epoch=t0)
    parsed = urlparse(auth_url)
    params = parse_qs(parsed.query)
    assert parsed.scheme == "https"
    assert parsed.netloc == "orcid.org"
    assert params["client_id"] == ["APP-SONDERANCE-TEST"]
    assert params["response_type"] == ["code"]
    assert params["scope"] == ["/authenticate"]
    assert params["redirect_uri"] == ["https://sonderance.org/api/v1/auth/orcid/callback"]
    assert params["state"] == [state]
    assert verify_oauth_state_token(state, secret=STRONG_SECRET, now_epoch=t0 + 5) is True

    session = _make_session()
    _, pub_steward = generate_ed25519_keypair_hex()
    _, pub_admin = generate_ed25519_keypair_hex()
    _, pub_revoked = generate_ed25519_keypair_hex()

    orcid_steward = "0000-0002-1825-0097"
    orcid_admin = "0000-0002-1694-233X"
    orcid_revoked = "0000-0001-5109-3700"
    orcid_unregistered = "0000-0003-1415-9269"

    register_steward_identity(
        session,
        actor_id="steward.historian",
        display_label="Dr. Historian",
        ed25519_public_key_hex=pub_steward,
        attestation_mode=StewardAttestationMode.ORCID_VERIFIED.value,
        orcid_id=orcid_steward,
        orcid_verified=True,
        roles=("reviewer", "contributor"),
    )
    register_steward_identity(
        session,
        actor_id="steward.operator",
        display_label="Lead Archivist",
        ed25519_public_key_hex=pub_admin,
        attestation_mode=StewardAttestationMode.ORCID_VERIFIED.value,
        orcid_id=orcid_admin,
        orcid_verified=True,
        roles=("reviewer", "Admin"),
    )
    register_steward_identity(
        session,
        actor_id="steward.revoked",
        display_label="Former Steward",
        ed25519_public_key_hex=pub_revoked,
        attestation_mode=StewardAttestationMode.ORCID_VERIFIED.value,
        orcid_id=orcid_revoked,
        orcid_verified=True,
        roles=("reviewer",),
    )
    revoke_steward_identity(
        session,
        actor_id="steward.revoked",
        reason="Key rotation / departure",
        revoked_by="steward.operator",
    )
    session.flush()

    code_to_orcid = {
        "code-steward": orcid_steward,
        "code-admin": orcid_admin,
        "code-revoked": orcid_revoked,
        "code-unregistered": orcid_unregistered,
    }
    observed_calls: list[str] = []

    def _mock_orcid_handler(request: httpx.Request) -> httpx.Response:
        observed_calls.append(str(request.url))
        form = parse_qs(request.content.decode("utf-8"))
        code = form["code"][0]
        return httpx.Response(
            200,
            json={
                "orcid": code_to_orcid[code],
                "access_token": f"raw-orcid-token-for-{code}",
                "name": "Scholar Name",
                "scope": "/authenticate",
            },
        )

    mock_client = httpx.Client(transport=httpx.MockTransport(_mock_orcid_handler))
    try:
        # 1. Active non-admin steward -> STEWARD
        p_stw, tok_stw = exchange_orcid_callback_code(
            session,
            settings,
            code="code-steward",
            state=state,
            http_client=mock_client,
            now_epoch=t0 + 10,
        )
        assert p_stw.role == AccessRole.STEWARD
        assert p_stw.actor_id == "steward.historian"
        assert p_stw.orcid_id == orcid_steward
        assert verify_signed_session_token(tok_stw, secret=STRONG_SECRET, now_epoch=t0 + 20) == p_stw

        # 2. Active admin steward -> ADMIN
        p_adm, tok_adm = exchange_orcid_callback_code(
            session,
            settings,
            code="code-admin",
            state=state,
            http_client=mock_client,
            now_epoch=t0 + 10,
        )
        assert p_adm.role == AccessRole.ADMIN
        assert p_adm.actor_id == "steward.operator"
        assert p_adm.orcid_id == orcid_admin
        assert verify_signed_session_token(tok_adm, secret=STRONG_SECRET, now_epoch=t0 + 20) == p_adm

        # 3. Revoked steward -> PermissionError
        with pytest.raises(PermissionError, match="revoked"):
            exchange_orcid_callback_code(
                session,
                settings,
                code="code-revoked",
                state=state,
                http_client=mock_client,
                now_epoch=t0 + 10,
            )

        # 4. Unregistered ORCID -> PUBLIC_READER (never auto-escalates)
        p_pub, tok_pub = exchange_orcid_callback_code(
            session,
            settings,
            code="code-unregistered",
            state=state,
            http_client=mock_client,
            now_epoch=t0 + 10,
        )
        assert p_pub.role == AccessRole.PUBLIC_READER
        assert p_pub.actor_id == f"orcid:{orcid_unregistered}"
        assert p_pub.orcid_id == orcid_unregistered
        assert verify_signed_session_token(tok_pub, secret=STRONG_SECRET, now_epoch=t0 + 20) == p_pub

        # 5. Invalid or expired state rejected BEFORE any outbound HTTP call
        calls_before = len(observed_calls)
        with pytest.raises(PermissionError, match="state"):
            exchange_orcid_callback_code(
                session,
                settings,
                code="code-steward",
                state="forged.state",
                http_client=mock_client,
                now_epoch=t0 + 10,
            )
        with pytest.raises(PermissionError, match="state"):
            exchange_orcid_callback_code(
                session,
                settings,
                code="code-steward",
                state=state,
                http_client=mock_client,
                now_epoch=t0 + 601,
            )
        assert len(observed_calls) == calls_before
    finally:
        mock_client.close()
        session.close()


# ===========================================================================
# 4. ProductionSecurityMiddleware Enforcement Modes, Body Cap, Rate Limit & Headers
# ===========================================================================


def test_middleware_enforced_mode_rbac_and_cookie_auth() -> None:
    metrics = MetricsRegistry()
    settings = Settings(
        env="testing",
        auth_mode="enforced",
        admin_api_tokens=(ADMIN_TOKEN,),
        steward_api_tokens=(STEWARD_TOKEN,),
        session_signing_secret=STRONG_SECRET,
        rate_limit_enabled=False,
    )
    app = _build_test_app(settings, metrics=metrics)
    client = TestClient(app)

    # Public GET + POST /api/v1/understand succeed without auth
    res_get = client.get("/api/v1/sources")
    assert res_get.status_code == 200
    assert res_get.json()["principal"]["role"] == "PUBLIC_READER"

    res_understand = client.post("/api/v1/understand", json={"query": "Manzanar 1943"})
    assert res_understand.status_code == 200
    assert res_understand.json() == {"query": "Manzanar 1943", "role": "PUBLIC_READER"}

    # Unauthenticated STEWARD and ADMIN routes -> 401 AUTHENTICATION_REQUIRED
    res_401_write = client.post("/api/v1/sources", json={"title": "Doc"})
    assert res_401_write.status_code == 401
    assert res_401_write.json()["error"]["code"] == "AUTHENTICATION_REQUIRED"
    assert "Bearer" in res_401_write.headers.get("WWW-Authenticate", "")

    res_401_metrics = client.get("/api/v1/metrics")
    assert res_401_metrics.status_code == 401
    assert res_401_metrics.json()["error"]["code"] == "AUTHENTICATION_REQUIRED"

    # STEWARD calling STEWARD route -> 200; calling ADMIN route -> 403 INSUFFICIENT_ROLE
    res_stw_ok = client.post(
        "/api/v1/sources",
        json={"title": "Archival Ledger"},
        headers={"Authorization": f"Bearer {STEWARD_TOKEN}"},
    )
    assert res_stw_ok.status_code == 200
    assert res_stw_ok.json()["title"] == "Archival Ledger"
    assert res_stw_ok.json()["role"] == "STEWARD"

    res_stw_admin_403 = client.post(
        "/api/v1/snapshots",
        json={"note": "release"},
        headers={"Authorization": f"Bearer {STEWARD_TOKEN}"},
    )
    assert res_stw_admin_403.status_code == 403
    assert res_stw_admin_403.json()["error"]["code"] == "INSUFFICIENT_ROLE"

    res_stw_metrics_403 = client.get(
        "/api/v1/metrics",
        headers={"Authorization": f"Bearer {STEWARD_TOKEN}"},
    )
    assert res_stw_metrics_403.status_code == 403
    assert res_stw_metrics_403.json()["error"]["code"] == "INSUFFICIENT_ROLE"

    # Signed HttpOnly cookie for unregistered ORCID PUBLIC_READER -> 403 INSUFFICIENT_ROLE (not 401!)
    orcid_reader_cookie = mint_signed_session_token(
        AuthenticatedPrincipal(
            actor_id="orcid:0000-0003-1415-9269",
            role=AccessRole.PUBLIC_READER,
            auth_method="orcid_oauth_session",
            orcid_id="0000-0003-1415-9269",
        ),
        secret=STRONG_SECRET,
    )
    res_orcid_reader_403 = client.post(
        "/api/v1/sources",
        json={"title": "Unauthorized write"},
        headers={"Cookie": f"{SESSION_COOKIE_NAME}={orcid_reader_cookie}"},
    )
    assert res_orcid_reader_403.status_code == 403
    assert res_orcid_reader_403.json()["error"]["code"] == "INSUFFICIENT_ROLE"

    # Signed HttpOnly cookie for STEWARD -> 200 on STEWARD route
    steward_cookie = mint_signed_session_token(
        AuthenticatedPrincipal(
            actor_id="steward.cookie",
            role=AccessRole.STEWARD,
            auth_method="orcid_oauth_session",
            orcid_id="0000-0002-1825-0097",
        ),
        secret=STRONG_SECRET,
    )
    res_cookie_ok = client.post(
        "/api/v1/sources",
        json={"title": "Cookie Auth Doc"},
        headers={"Cookie": f"{SESSION_COOKIE_NAME}={steward_cookie}"},
    )
    assert res_cookie_ok.status_code == 200
    assert res_cookie_ok.json()["actor_id"] == "steward.cookie"

    # ADMIN calling ADMIN routes -> 200
    res_adm_snap = client.post(
        "/api/v1/snapshots",
        json={"edition": "2026.12"},
        headers={"Authorization": f"Bearer {ADMIN_TOKEN}"},
    )
    assert res_adm_snap.status_code == 200
    assert res_adm_snap.json()["role"] == "ADMIN"

    res_adm_metrics = client.get(
        "/api/v1/metrics",
        headers={"Authorization": f"Bearer {ADMIN_TOKEN}"},
    )
    assert res_adm_metrics.status_code == 200
    assert 'sonderance_auth_rejections_total{reason="AUTHENTICATION_REQUIRED",status="401"}' not in res_adm_metrics.text
    assert 'sonderance_auth_rejections_total{status="401",reason="AUTHENTICATION_REQUIRED"} 2' in res_adm_metrics.text
    assert 'sonderance_auth_rejections_total{status="403",reason="INSUFFICIENT_ROLE"} 3' in res_adm_metrics.text


def test_middleware_read_only_and_open_local_modes() -> None:
    # read_only mode blocks writes and admin endpoints EVEN WITH valid admin token
    ro_settings = Settings(
        env="testing",
        auth_mode="read_only",
        admin_api_tokens=(ADMIN_TOKEN,),
        rate_limit_enabled=False,
    )
    ro_client = TestClient(_build_test_app(ro_settings))

    assert ro_client.get("/api/v1/sources").status_code == 200
    assert ro_client.post("/api/v1/understand", json={"query": "test"}).status_code == 200

    res_ro_write = ro_client.post(
        "/api/v1/sources",
        json={"title": "Blocked"},
        headers={"Authorization": f"Bearer {ADMIN_TOKEN}"},
    )
    assert res_ro_write.status_code == 403
    assert res_ro_write.json()["error"]["code"] == "READ_ONLY_MODE"

    res_ro_admin = ro_client.post(
        "/api/v1/snapshots",
        json={},
        headers={"Authorization": f"Bearer {ADMIN_TOKEN}"},
    )
    assert res_ro_admin.status_code == 403
    assert res_ro_admin.json()["error"]["code"] == "READ_ONLY_MODE"

    res_ro_metrics = ro_client.get(
        "/api/v1/metrics",
        headers={"Authorization": f"Bearer {ADMIN_TOKEN}"},
    )
    assert res_ro_metrics.status_code == 403
    assert res_ro_metrics.json()["error"]["code"] == "READ_ONLY_MODE"

    # open_local mode allows unauthenticated local writes and still honors Bearer tokens if provided
    open_settings = Settings(
        env="development",
        auth_mode="open_local",
        admin_api_tokens=(ADMIN_TOKEN,),
        rate_limit_enabled=False,
    )
    open_client = TestClient(_build_test_app(open_settings))

    res_open_unauth = open_client.post("/api/v1/snapshots", json={"local": True})
    assert res_open_unauth.status_code == 200
    assert res_open_unauth.json()["actor_id"] == "local_dev"

    res_open_auth = open_client.post(
        "/api/v1/snapshots",
        json={"local": True},
        headers={"Authorization": f"Bearer {ADMIN_TOKEN}"},
    )
    assert res_open_auth.status_code == 200
    assert res_open_auth.json()["actor_id"].startswith("token:admin:")


def test_middleware_payload_size_cap_and_security_headers_including_hsts() -> None:
    # Default dev settings -> HSTS absent
    settings_no_hsts = Settings(
        env="testing",
        auth_mode="open_local",
        max_request_body_bytes=1024,
        rate_limit_enabled=False,
        enable_hsts=False,
    )
    client_no_hsts = TestClient(_build_test_app(settings_no_hsts))

    ok_res = client_no_hsts.post("/api/v1/snapshots", content=b"a" * 1024)
    assert ok_res.status_code == 200
    assert ok_res.json()["bytes"] == 1024
    assert ok_res.headers["X-Content-Type-Options"] == "nosniff"
    assert ok_res.headers["X-Frame-Options"] == "DENY"
    assert ok_res.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert ok_res.headers["Permissions-Policy"] == "camera=(), microphone=(), geolocation=()"
    assert "default-src 'none'" in ok_res.headers["Content-Security-Policy"]
    assert "Strict-Transport-Security" not in ok_res.headers

    # Oversized payload with Content-Length -> 413 PAYLOAD_TOO_LARGE + security headers
    too_big_res = client_no_hsts.post("/api/v1/snapshots", content=b"b" * 1025)
    assert too_big_res.status_code == 413
    assert too_big_res.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"
    assert too_big_res.headers["X-Content-Type-Options"] == "nosniff"
    assert too_big_res.headers["X-Frame-Options"] == "DENY"

    # Oversized chunked payload (no Content-Length) -> 413 PAYLOAD_TOO_LARGE
    def _chunk_gen() -> Any:
        yield b"c" * 600
        yield b"c" * 600

    chunked_res = client_no_hsts.post("/api/v1/snapshots", content=_chunk_gen())
    assert chunked_res.status_code == 413
    assert chunked_res.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"

    # HSTS enabled in production HTTPS -> Strict-Transport-Security injected on every response
    settings_hsts = Settings(
        env="production",
        allow_synthetic_records=False,
        public_base_url="https://sonderance.org",
        rate_limit_enabled=False,
    )
    client_hsts = TestClient(_build_test_app(settings_hsts))
    res_hsts_200 = client_hsts.get("/api/v1/health")
    assert res_hsts_200.status_code == 200
    assert res_hsts_200.headers["Strict-Transport-Security"] == "max-age=31536000; includeSubDomains"

    res_hsts_401 = client_hsts.post("/api/v1/sources", json={"title": "blocked"})
    assert res_hsts_401.status_code == 401
    assert res_hsts_401.headers["Strict-Transport-Security"] == "max-age=31536000; includeSubDomains"


def test_rate_limiter_sliding_window_concurrency_and_xff_anti_spoofing() -> None:
    limiter = InMemoryRateLimiter(window_seconds=60.0)
    t0 = 1000.0
    d1 = limiter.check("203.0.113.10", "read", 2, now=t0)
    d2 = limiter.check("203.0.113.10", "read", 2, now=t0 + 10.0)
    d3 = limiter.check("203.0.113.10", "read", 2, now=t0 + 20.0)
    assert d1.allowed is True and d1.remaining == 1
    assert d2.allowed is True and d2.remaining == 0
    assert d3.allowed is False and d3.remaining == 0 and d3.retry_after_seconds == 40

    # Once first timestamp slides out of the 60s window, request succeeds again
    d4 = limiter.check("203.0.113.10", "read", 2, now=t0 + 60.5)
    assert d4.allowed is True and d4.remaining == 0

    # Thread-safety check under parallel contention
    conc_limiter = InMemoryRateLimiter(window_seconds=60.0)
    barrier = threading.Barrier(8)

    def _worker(_idx: int) -> bool:
        barrier.wait()
        return conc_limiter.check("198.51.100.7", "write", 5, now=2000.0).allowed

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(_worker, range(8)))
    assert sum(results) == 5

    # Middleware anti-spoofing with trusted_proxy_hops=0: varying X-Forwarded-For MUST NOT bypass limit
    metrics_hop0 = MetricsRegistry()
    settings_hop0 = Settings(
        env="testing",
        auth_mode="open_local",
        rate_limit_enabled=True,
        rate_limit_read_rpm=2,
        trusted_proxy_hops=0,
    )
    client_hop0 = TestClient(
        _build_test_app(
            settings_hop0,
            rate_limiter=InMemoryRateLimiter(),
            metrics=metrics_hop0,
        )
    )
    r1 = client_hop0.get("/api/v1/sources", headers={"X-Forwarded-For": "1.1.1.1"})
    r2 = client_hop0.get("/api/v1/sources", headers={"X-Forwarded-For": "2.2.2.2"})
    r3 = client_hop0.get("/api/v1/sources", headers={"X-Forwarded-For": "3.3.3.3"})
    assert r1.status_code == 200 and r1.headers["X-RateLimit-Remaining"] == "1"
    assert r2.status_code == 200 and r2.headers["X-RateLimit-Remaining"] == "0"
    assert r3.status_code == 429
    assert r3.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"
    assert int(r3.headers["Retry-After"]) >= 1
    assert r3.headers["X-RateLimit-Limit"] == "2"
    assert r3.headers["X-RateLimit-Remaining"] == "0"
    assert 'sonderance_rate_limit_rejections_total{bucket="read"} 1' in metrics_hop0.render_prometheus_text()

    # Health and readiness probes remain exempt even after read bucket is exhausted
    assert client_hop0.get("/api/v1/health").status_code == 200
    assert client_hop0.get("/api/v1/ready").status_code == 200

    # With trusted_proxy_hops=1: right-most XFF hop identifies client; left-most spoofing still shares bucket
    settings_hop1 = Settings(
        env="testing",
        auth_mode="open_local",
        rate_limit_enabled=True,
        rate_limit_read_rpm=2,
        trusted_proxy_hops=1,
    )
    client_hop1 = TestClient(_build_test_app(settings_hop1, rate_limiter=InMemoryRateLimiter()))
    assert (
        client_hop1.get("/api/v1/sources", headers={"X-Forwarded-For": "10.0.0.1, 203.0.113.5"}).status_code
        == 200
    )
    assert (
        client_hop1.get("/api/v1/sources", headers={"X-Forwarded-For": "99.99.99.99, 203.0.113.5"}).status_code
        == 200
    )
    # 3rd request for same right-most client 203.0.113.5 hits 429 despite spoofed left IP
    assert (
        client_hop1.get("/api/v1/sources", headers={"X-Forwarded-For": "88.88.88.88, 203.0.113.5"}).status_code
        == 429
    )
    # Different real client IP (right-most hop 203.0.113.99) gets its own fresh bucket
    assert (
        client_hop1.get("/api/v1/sources", headers={"X-Forwarded-For": "88.88.88.88, 203.0.113.99"}).status_code
        == 200
    )


# ===========================================================================
# 5. Prometheus Metrics, Path Normalization, Structured JSON Logs & Deep Readiness
# ===========================================================================


def test_prometheus_metrics_rendering_and_path_cardinality_normalization() -> None:
    uid1 = "0193a8b2-1234-7abc-89ef-0123456789ab"
    uid2 = "0193a8b2-9999-7abc-89ef-fedcba987654"

    assert normalize_path_label(f"/api/v1/sources/{uid1}") == "/api/v1/sources/{id}"
    assert normalize_path_label(f"/api/v1/sources/{uid2}/extract") == "/api/v1/sources/{id}/extract"
    assert normalize_path_label("/api/v1/sources/{source_id}") == "/api/v1/sources/{id}"
    assert (
        normalize_path_label(f"/api/v1/assertions/{uid1}/versions/4")
        == "/api/v1/assertions/{id}/versions/{id}"
    )
    assert normalize_path_label("/ark:/99999/sond/ent-12345") == "/ark:/{ark}"
    assert normalize_path_label("/ark:/{naan}/{shoulder}/{ark_tail:path}") == "/ark:/{ark}"
    assert (
        normalize_path_label("/api/v1/community/stewards/steward.alice/revoke")
        == "/api/v1/community/stewards/{id}/revoke"
    )
    assert MetricsRegistry.normalize_path_label("/api/v1/health/") == "/api/v1/health"

    reg = MetricsRegistry(latency_buckets=(0.01, 0.1, 1.0))
    reg.record_request("GET", f"/api/v1/sources/{uid1}", 200, 0.008)
    reg.record_request("GET", f"/api/v1/sources/{uid2}", 200, 0.050)
    reg.record_request("GET", "/ark:/99999/sond/src-999", 200, 0.250)
    reg.record_auth_rejection(401, "AUTHENTICATION_REQUIRED")
    reg.record_rate_limit_rejection("write")

    text_out = reg.render_prometheus_text()
    assert text_out.endswith("\n")
    assert "# HELP sonderance_http_requests_total" in text_out
    assert "# TYPE sonderance_http_requests_total counter" in text_out
    assert "# TYPE sonderance_http_request_duration_seconds histogram" in text_out
    assert "# TYPE sonderance_auth_rejections_total counter" in text_out
    assert "# TYPE sonderance_rate_limit_rejections_total counter" in text_out

    # Both distinct UUIDs collapsed into one bounded series with count == 2
    assert 'sonderance_http_requests_total{method="GET",route="/api/v1/sources/{id}",status="200"} 2' in text_out
    assert 'sonderance_http_requests_total{method="GET",route="/ark:/{ark}",status="200"} 1' in text_out
    assert uid1 not in text_out and uid2 not in text_out

    # Cumulative histogram buckets for /api/v1/sources/{id} (0.008s and 0.050s)
    assert 'sonderance_http_request_duration_seconds_bucket{method="GET",route="/api/v1/sources/{id}",le="0.01"} 1' in text_out
    assert 'sonderance_http_request_duration_seconds_bucket{method="GET",route="/api/v1/sources/{id}",le="0.1"} 2' in text_out
    assert 'sonderance_http_request_duration_seconds_bucket{method="GET",route="/api/v1/sources/{id}",le="1.0"} 2' in text_out
    assert 'sonderance_http_request_duration_seconds_bucket{method="GET",route="/api/v1/sources/{id}",le="+Inf"} 2' in text_out
    assert 'sonderance_http_request_duration_seconds_sum{method="GET",route="/api/v1/sources/{id}"} 0.058000' in text_out
    assert 'sonderance_http_request_duration_seconds_count{method="GET",route="/api/v1/sources/{id}"} 2' in text_out
    assert 'sonderance_auth_rejections_total{status="401",reason="AUTHENTICATION_REQUIRED"} 1' in text_out
    assert 'sonderance_rate_limit_rejections_total{bucket="write"} 1' in text_out


def test_observability_middleware_request_id_and_secret_redacted_json_logs(
    caplog: pytest.LogCaptureFixture,
) -> None:
    access_logger = logging.getLogger("sonderance.access.test_redaction")
    settings = Settings(
        env="testing",
        auth_mode="enforced",
        admin_api_tokens=(ADMIN_TOKEN,),
        session_signing_secret=STRONG_SECRET,
        rate_limit_enabled=False,
    )
    app = _build_test_app(settings, access_logger=access_logger)
    client = TestClient(app)

    secret_query_val = "oauth-code-super-secret-777"
    secret_cookie_val = "cookie-secret-never-log-888"

    with caplog.at_level(logging.INFO, logger=access_logger.name):
        # 1. Valid client-supplied X-Request-ID is preserved
        res_valid = client.get(
            f"/api/v1/sources?code={secret_query_val}&token=also-secret",
            headers={
                "X-Request-ID": "req-corr-12345678",
                "Authorization": f"Bearer {ADMIN_TOKEN}",
                "Cookie": f"{SESSION_COOKIE_NAME}={secret_cookie_val}",
            },
        )
        assert res_valid.status_code == 200
        assert res_valid.headers["X-Request-ID"] == "req-corr-12345678"

        # 2. Invalid/unsafe X-Request-ID (too short or bad chars) is replaced with a fresh UUID hex
        res_invalid = client.get(
            "/api/v1/sources",
            headers={"X-Request-ID": "bad id!"},
        )
        assert res_invalid.status_code == 200
        assert res_invalid.headers["X-Request-ID"] != "bad id!"
        assert len(res_invalid.headers["X-Request-ID"]) == 32

    records = [r for r in caplog.records if r.name == access_logger.name]
    assert len(records) == 2

    first_raw = records[0].getMessage()
    # Secrets, headers, cookies, and query strings MUST NEVER appear in access logs
    assert ADMIN_TOKEN not in first_raw
    assert secret_query_val not in first_raw
    assert secret_cookie_val not in first_raw
    assert "Authorization" not in first_raw
    assert "Cookie" not in first_raw

    parsed = json.loads(first_raw)
    assert set(parsed.keys()) == {
        "timestamp",
        "request_id",
        "method",
        "path",
        "status_code",
        "duration_ms",
        "actor_role",
        "client_ip",
    }
    assert parsed["request_id"] == "req-corr-12345678"
    assert parsed["method"] == "GET"
    assert parsed["path"] == "/api/v1/sources"
    assert parsed["status_code"] == 200
    assert parsed["actor_role"] == "ADMIN"
    assert isinstance(parsed["duration_ms"], float)


def test_deep_readiness_check_healthy_alembic_and_broken_cas(tmp_path: Path) -> None:
    engine = build_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    cas_dir = tmp_path / "cas_ok"
    cas = ContentAddressedStore(cas_dir)

    # 1. Healthy DB without alembic_version + writable CAS
    ready, payload = run_deep_readiness_check(engine, cas)
    assert ready is True
    assert payload["status"] == "ready"
    assert payload["ready"] is True
    assert payload["checks"]["database"]["ok"] is True
    assert payload["checks"]["database"]["alembic_revision"] == "untracked_create_all"
    assert payload["checks"]["cas"]["ok"] is True
    assert payload["checks"]["cas"]["writable"] is True
    # Atomic probe file MUST be cleaned up
    assert list(cas_dir.glob(".ready_probe_*")) == []

    # 2. Healthy DB WITH alembic_version table populated
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(64) NOT NULL)"))
        conn.execute(text("INSERT INTO alembic_version (version_num) VALUES ('20261208_0001')"))

    ready_alembic, payload_alembic = run_deep_readiness_check(engine, cas)
    assert ready_alembic is True
    assert payload_alembic["checks"]["database"]["alembic_revision"] == "20261208_0001"

    # 3. Unhealthy broken CAS path (directory deleted out from under CAS)
    shutil.rmtree(cas_dir)
    ready_broken_cas, payload_broken_cas = run_deep_readiness_check(engine, cas)
    assert ready_broken_cas is False
    assert payload_broken_cas["status"] == "not_ready"
    assert payload_broken_cas["ready"] is False
    assert payload_broken_cas["checks"]["database"]["ok"] is True
    assert payload_broken_cas["checks"]["cas"]["ok"] is False
    assert payload_broken_cas["checks"]["cas"]["writable"] is False
    assert "error" in payload_broken_cas["checks"]["cas"]

    # 4. Unhealthy CAS path pointing to a regular file instead of directory
    file_path = tmp_path / "not_a_dir"
    file_path.write_text("oops", encoding="utf-8")
    cas.root_dir = file_path
    ready_file_cas, payload_file_cas = run_deep_readiness_check(engine, cas)
    assert ready_file_cas is False
    assert payload_file_cas["checks"]["cas"]["ok"] is False

    # 5. Unhealthy DB (engine pointing to a non-existent parent path in read-only mode)
    cas_ok2 = ContentAddressedStore(tmp_path / "cas_ok_2")
    broken_db_path = tmp_path / "missing_dir" / "does_not_exist.sqlite"
    from sqlalchemy import create_engine as sa_create_engine

    broken_engine = sa_create_engine(f"sqlite:///file:{broken_db_path}?mode=ro&uri=true")
    try:
        ready_bad_db, payload_bad_db = run_deep_readiness_check(broken_engine, cas_ok2)
        assert ready_bad_db is False
        assert payload_bad_db["checks"]["database"]["ok"] is False
        assert "error" in payload_bad_db["checks"]["database"]
        assert payload_bad_db["checks"]["cas"]["ok"] is True
    finally:
        broken_engine.dispose()
