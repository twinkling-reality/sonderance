"""Production security primitives for Sonderance FastAPI v1:
- Fail-closed Route RBAC (`PUBLIC_READER` < `STEWARD` < `ADMIN`)
- Constant-time static API token authentication & HMAC-SHA256 stateless signed sessions
- ORCID Web OAuth 2.0 authorize URL & callback exchange reusing `OrcidOAuthVerifier`
- Thread-safe sliding-window per-client-IP rate limiter with proxy-hop anti-spoofing
- Request payload size cap (HTTP 413) & hardened HTTP security headers middleware.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import math
import re
import secrets
import threading
import time
from collections import deque
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Literal, Protocol, TypeGuard
from urllib.parse import urlencode

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import ClientDisconnect, Request
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp

from sonderance.community.attestation import OrcidOAuthVerifier
from sonderance.config import Settings
from sonderance.kernel.models import StewardIdentity

SESSION_COOKIE_NAME = "sonderance_session"
SESSION_TOKEN_TYPE = "sonderance_session_v1"
OAUTH_STATE_TOKEN_TYPE = "sonderance_orcid_oauth_state_v1"

DEFAULT_CONTENT_SECURITY_POLICY = (
    "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
)

RATE_LIMIT_EXEMPT_PATHS: frozenset[str] = frozenset(
    {
        "/api/v1/health",
        "/api/v1/ready",
    }
)

RateLimitBucket = Literal["read", "understand", "write"]


class SecurityMetricsHook(Protocol):
    """Minimal metrics hook satisfied by `MetricsRegistry` without circular imports."""

    def record_auth_rejection(self, status_code: int, reason: str) -> None: ...

    def record_rate_limit_rejection(self, bucket: str) -> None: ...


# ===========================================================================
# 1. Roles, Principals & Fail-Closed Route Classification
# ===========================================================================


class AccessRole(StrEnum):
    """Ordered RBAC access tiers for public readers, verified stewards, and operators."""

    PUBLIC_READER = "PUBLIC_READER"
    STEWARD = "STEWARD"
    ADMIN = "ADMIN"


ROLE_ORDER: dict[AccessRole, int] = {
    AccessRole.PUBLIC_READER: 0,
    AccessRole.STEWARD: 1,
    AccessRole.ADMIN: 2,
}


def role_satisfies(actual: AccessRole, required: AccessRole) -> bool:
    """Return True if `actual` meets or exceeds the `required` RBAC tier."""
    return ROLE_ORDER[actual] >= ROLE_ORDER[required]


@dataclass(frozen=True, slots=True)
class AuthenticatedPrincipal:
    """Verified caller identity attached to `request.state.principal`."""

    actor_id: str
    role: AccessRole
    auth_method: str
    orcid_id: str | None = None
    token_expires_at_epoch: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "actor_id": self.actor_id,
            "role": self.role.value,
            "auth_method": self.auth_method,
            "orcid_id": self.orcid_id,
            "token_expires_at_epoch": self.token_expires_at_epoch,
        }


_MULTI_SLASH_RE = re.compile(r"/+")

_PUBLIC_POST_EXACT: frozenset[str] = frozenset(
    {
        "/api/v1/understand",
        "/api/v1/connections/discover",
        "/api/v1/auth/logout",
        "/api/v1/auth/dev-session",
    }
)

_UNDERSTAND_POST_EXACT: frozenset[str] = frozenset(
    {
        "/api/v1/understand",
        "/api/v1/connections/discover",
    }
)

_ADMIN_POST_EXACT: frozenset[str] = frozenset(
    {
        "/api/v1/sources/seed-curated",
        "/api/v1/ingestion/manifests/execute",
        "/api/v1/ingestion/seed-full-catalog",
        "/api/v1/snapshots",
        "/api/v1/community/stewardship-policies",
        "/api/v1/community/stewards",
        "/api/v1/dynamics/materialize-catalog-analyses",
        "/api/v1/connections/materialize-catalog-hypotheses",
    }
)

_ADMIN_POST_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"^/api/v1/sources/[^/]+/tombstone$"),
    re.compile(r"^/api/v1/assertions/[^/]+/publish$"),
    re.compile(r"^/api/v1/assertions/[^/]+/revise$"),
    re.compile(r"^/api/v1/assertions/[^/]+/tombstone$"),
    re.compile(r"^/api/v1/community/contributions/[^/]+/adjudicate$"),
    re.compile(r"^/api/v1/community/stewards/[^/]+/revoke$"),
    re.compile(r"^/api/v1/jobs/[^/]+/cancel$"),
)

_STEWARD_POST_EXACT: frozenset[str] = frozenset(
    {
        "/api/v1/sources",
        "/api/v1/entities",
        "/api/v1/entities/resolve",
        "/api/v1/cases/profiles",
        "/api/v1/community/contributions",
        "/api/v1/community/r3-cases",
        "/api/v1/connections/publish",
        "/api/v1/research-tasks/prioritize",
        "/api/v1/dynamics/datasets",
        "/api/v1/dynamics/runs",
        "/api/v1/dynamics/forecasts",
        "/api/v1/dynamics/crosswalks",
        "/api/v1/jobs",
    }
)

_STEWARD_POST_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"^/api/v1/sources/[^/]+/extract$"),
    re.compile(r"^/api/v1/sources/[^/]+/extract-multimodal$"),
    re.compile(r"^/api/v1/community/contributions/[^/]+/reviews$"),
    re.compile(r"^/api/v1/dynamics/forecasts/[^/]+/score$"),
    re.compile(r"^/api/v1/dynamics/crosswalks/[^/]+/harmonize$"),
)


def _normalize_route_path(path: str) -> str:
    cleaned = _MULTI_SLASH_RE.sub("/", path.strip() or "/")
    if not cleaned.startswith("/"):
        cleaned = f"/{cleaned}"
    return cleaned.rstrip("/") or "/"


def classify_route_required_role(method: str, path: str) -> AccessRole:
    """Classify the minimum `AccessRole` required for an HTTP `(method, path)` pair.

    Fail-closed default: any unrecognized mutating route requires `AccessRole.ADMIN`.
    Operational metrics (`GET`/`HEAD /api/v1/metrics`) also require `AccessRole.ADMIN`.
    """
    norm_method = method.strip().upper()
    norm_path = _normalize_route_path(path)

    if norm_method == "OPTIONS":
        return AccessRole.PUBLIC_READER

    if norm_method in {"GET", "HEAD"}:
        if norm_path == "/api/v1/metrics" or norm_path.startswith("/api/v1/metrics/"):
            return AccessRole.ADMIN
        return AccessRole.PUBLIC_READER

    if norm_method == "POST":
        if norm_path in _PUBLIC_POST_EXACT:
            return AccessRole.PUBLIC_READER
        if norm_path in _ADMIN_POST_EXACT or any(
            pat.match(norm_path) for pat in _ADMIN_POST_PATTERNS
        ):
            return AccessRole.ADMIN
        if norm_path in _STEWARD_POST_EXACT or any(
            pat.match(norm_path) for pat in _STEWARD_POST_PATTERNS
        ):
            return AccessRole.STEWARD
        return AccessRole.ADMIN

    # Fail-closed for PUT, PATCH, DELETE, and any other HTTP method
    return AccessRole.ADMIN


def classify_rate_limit_bucket(method: str, path: str) -> RateLimitBucket:
    """Classify an HTTP request into the `read`, `understand`, or `write` rate-limit bucket."""
    norm_method = method.strip().upper()
    norm_path = _normalize_route_path(path)
    if norm_method in {"GET", "HEAD", "OPTIONS"}:
        return "read"
    if norm_method == "POST" and norm_path in _UNDERSTAND_POST_EXACT:
        return "understand"
    return "write"


# ===========================================================================
# 2. Stateless HMAC-SHA256 Signed Session & OAuth State Tokens
# ===========================================================================


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(encoded: str) -> bytes:
    if not encoded or not encoded.isascii():
        raise ValueError("Token segment must be non-empty ASCII.")
    padding = "=" * (-len(encoded) % 4)
    return base64.urlsafe_b64decode(encoded + padding)


def _sign_hmac_payload(payload: Mapping[str, Any], *, secret: str, domain: str) -> str:
    if not secret:
        raise ValueError("Signing secret must be non-empty.")
    payload_bytes = json.dumps(
        dict(payload),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    payload_b64 = _b64url_encode(payload_bytes)
    signing_input = f"{domain}:{payload_b64}".encode("ascii")
    sig_bytes = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    sig_b64 = _b64url_encode(sig_bytes)
    return f"{payload_b64}.{sig_b64}"


def _verify_hmac_payload(
    token: str,
    *,
    secret: str,
    expected_domain: str,
) -> dict[str, Any] | None:
    if not token or not secret:
        return None
    parts = token.strip().split(".")
    if len(parts) != 2:
        return None
    payload_b64, sig_b64 = parts
    if not payload_b64 or not sig_b64 or not payload_b64.isascii() or not sig_b64.isascii():
        return None

    signing_input = f"{expected_domain}:{payload_b64}".encode("ascii")
    expected_sig_bytes = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    expected_sig_b64 = _b64url_encode(expected_sig_bytes)
    if not hmac.compare_digest(sig_b64, expected_sig_b64):
        return None

    try:
        decoded = _b64url_decode(payload_b64)
        payload = json.loads(decoded.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None

    if not isinstance(payload, dict):
        return None
    if payload.get("typ") != expected_domain:
        return None
    return payload


def _is_strict_int(value: Any) -> TypeGuard[int]:
    return isinstance(value, int) and not isinstance(value, bool)


def mint_signed_session_token(
    principal: AuthenticatedPrincipal,
    *,
    secret: str,
    ttl_seconds: int = 86_400,
    now_epoch: int | None = None,
) -> str:
    """Mint a stateless HMAC-SHA256 signed session token (`sonderance_session_v1`)."""
    if not secret:
        raise ValueError("Session signing secret must be non-empty.")
    if ttl_seconds <= 0:
        raise ValueError("ttl_seconds must be positive.")
    issued_at = int(time.time()) if now_epoch is None else int(now_epoch)
    expires_at = issued_at + int(ttl_seconds)
    payload: dict[str, Any] = {
        "typ": SESSION_TOKEN_TYPE,
        "sub": principal.actor_id,
        "role": principal.role.value,
        "auth_method": principal.auth_method,
        "orcid_id": principal.orcid_id,
        "iat": issued_at,
        "exp": expires_at,
        "jti": secrets.token_hex(16),
    }
    return _sign_hmac_payload(payload, secret=secret, domain=SESSION_TOKEN_TYPE)


def verify_signed_session_token(
    token: str,
    *,
    secret: str,
    now_epoch: int | None = None,
) -> AuthenticatedPrincipal | None:
    """Verify a signed session token in constant time and validate `typ` and `exp`."""
    payload = _verify_hmac_payload(token, secret=secret, expected_domain=SESSION_TOKEN_TYPE)
    if payload is None:
        return None

    exp = payload.get("exp")
    iat = payload.get("iat")
    if not _is_strict_int(exp):
        return None
    if iat is not None and (not _is_strict_int(iat) or iat > exp):
        return None

    now = int(time.time()) if now_epoch is None else int(now_epoch)
    if now >= exp:
        return None

    sub = payload.get("sub")
    raw_role = payload.get("role")
    auth_method = payload.get("auth_method")
    orcid_id = payload.get("orcid_id")

    if not isinstance(sub, str) or not sub.strip():
        return None
    if not isinstance(raw_role, str):
        return None
    try:
        role = AccessRole(raw_role)
    except ValueError:
        return None
    if not isinstance(auth_method, str) or not auth_method.strip():
        return None
    if orcid_id is not None and not isinstance(orcid_id, str):
        return None

    return AuthenticatedPrincipal(
        actor_id=sub,
        role=role,
        auth_method=auth_method,
        orcid_id=orcid_id,
        token_expires_at_epoch=exp,
    )


def mint_oauth_state_token(
    *,
    secret: str,
    ttl_seconds: int = 600,
    now_epoch: int | None = None,
) -> str:
    """Mint a short-lived HMAC-SHA256 signed OAuth CSRF state token."""
    if not secret:
        raise ValueError("OAuth state signing secret must be non-empty.")
    if ttl_seconds <= 0:
        raise ValueError("ttl_seconds must be positive.")
    issued_at = int(time.time()) if now_epoch is None else int(now_epoch)
    payload: dict[str, Any] = {
        "typ": OAUTH_STATE_TOKEN_TYPE,
        "iat": issued_at,
        "exp": issued_at + int(ttl_seconds),
        "nonce": secrets.token_urlsafe(24),
    }
    return _sign_hmac_payload(payload, secret=secret, domain=OAUTH_STATE_TOKEN_TYPE)


def verify_oauth_state_token(
    state: str,
    *,
    secret: str,
    now_epoch: int | None = None,
) -> bool:
    """Verify an HMAC-signed OAuth CSRF state token in constant time."""
    payload = _verify_hmac_payload(state, secret=secret, expected_domain=OAUTH_STATE_TOKEN_TYPE)
    if payload is None:
        return False

    exp = payload.get("exp")
    iat = payload.get("iat")
    nonce = payload.get("nonce")
    if not _is_strict_int(exp):
        return False
    if iat is not None and (not _is_strict_int(iat) or iat > exp):
        return False
    if not isinstance(nonce, str) or not nonce.strip():
        return False

    now = int(time.time()) if now_epoch is None else int(now_epoch)
    return now < exp


def authenticate_bearer_token(
    token: str,
    settings: Settings,
    *,
    now_epoch: int | None = None,
) -> AuthenticatedPrincipal | None:
    """Authenticate a Bearer token against admin API tokens, steward API tokens, or signed sessions."""
    clean_token = token.strip()
    if not clean_token:
        return None

    matched_admin: str | None = None
    for admin_tok in settings.admin_api_tokens:
        clean_admin = admin_tok.strip()
        if clean_admin and hmac.compare_digest(clean_token, clean_admin):
            matched_admin = clean_admin
    if matched_admin is not None:
        token_fp = hashlib.sha256(matched_admin.encode("utf-8")).hexdigest()[:12]
        return AuthenticatedPrincipal(
            actor_id=f"token:admin:{token_fp}",
            role=AccessRole.ADMIN,
            auth_method="bearer_api_token",
        )

    matched_steward: str | None = None
    for steward_tok in settings.steward_api_tokens:
        clean_steward = steward_tok.strip()
        if clean_steward and hmac.compare_digest(clean_token, clean_steward):
            matched_steward = clean_steward
    if matched_steward is not None:
        token_fp = hashlib.sha256(matched_steward.encode("utf-8")).hexdigest()[:12]
        return AuthenticatedPrincipal(
            actor_id=f"token:steward:{token_fp}",
            role=AccessRole.STEWARD,
            auth_method="bearer_api_token",
        )

    if settings.session_signing_secret:
        return verify_signed_session_token(
            clean_token,
            secret=settings.session_signing_secret,
            now_epoch=now_epoch,
        )

    return None


def extract_request_principal(
    request: Request,
    settings: Settings,
    *,
    now_epoch: int | None = None,
    fallback_dev_secret: str | None = None,
) -> AuthenticatedPrincipal | None:
    """Extract an authenticated principal from `Authorization: Bearer` or `sonderance_session` cookie."""
    auth_header = request.headers.get("authorization")
    if auth_header is not None and auth_header.strip():
        parts = auth_header.strip().split(None, 1)
        if len(parts) == 2 and parts[0].lower() == "bearer":
            return authenticate_bearer_token(parts[1], settings, now_epoch=now_epoch)
        return None

    cookie_token = request.cookies.get(SESSION_COOKIE_NAME)
    signing_secret = (settings.session_signing_secret or "").strip()
    if (
        not signing_secret
        and fallback_dev_secret
        and settings.env in {"development", "testing"}
        and settings.effective_auth_mode == "open_local"
    ):
        signing_secret = fallback_dev_secret
    if cookie_token and signing_secret:
        return verify_signed_session_token(
            cookie_token,
            secret=signing_secret,
            now_epoch=now_epoch,
        )

    return None


# ===========================================================================
# 3. ORCID Web OAuth 2.0 Authorize & Callback Session Flow (with PKCE S256)
# ===========================================================================

OAUTH_PKCE_COOKIE_NAME = "sonderance_oauth_pkce"
_OAUTH_PKCE_DOMAIN = b"sonderance_oauth_pkce_v1"


def generate_pkce_s256_pair() -> tuple[str, str]:
    """Generate RFC 7636 PKCE (code_verifier, S256 code_challenge) pair."""
    verifier = secrets.token_urlsafe(48)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = _b64url_encode(digest)
    return verifier, challenge


def mint_oauth_pkce_cookie_token(
    *,
    state: str,
    code_verifier: str,
    secret: str,
    ttl_seconds: int = 600,
    now_epoch: int | None = None,
) -> str:
    """Mint a signed HttpOnly cookie binding the browser's OAuth CSRF state and PKCE verifier."""
    if not secret:
        raise ValueError("session_signing_secret must be configured to mint PKCE cookie tokens.")
    now = int(time.time()) if now_epoch is None else int(now_epoch)
    payload = {
        "v": 1,
        "state": state,
        "code_verifier": code_verifier,
        "iat": now,
        "exp": now + max(60, int(ttl_seconds)),
    }
    payload_bytes = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    payload_b64 = _b64url_encode(payload_bytes)
    sig = hmac.new(
        secret.encode("utf-8"),
        _OAUTH_PKCE_DOMAIN + b"\x00" + payload_b64.encode("ascii"),
        hashlib.sha256,
    ).digest()
    return f"{payload_b64}.{_b64url_encode(sig)}"


def verify_oauth_pkce_cookie_token(
    token: str,
    *,
    secret: str,
    now_epoch: int | None = None,
) -> tuple[str, str] | None:
    """Verify a signed PKCE cookie token and return `(state, code_verifier)` or None."""
    if not token or not secret or "." not in token:
        return None
    parts = token.split(".")
    if len(parts) != 2:
        return None
    payload_b64, sig_b64 = parts
    expected_sig = hmac.new(
        secret.encode("utf-8"),
        _OAUTH_PKCE_DOMAIN + b"\x00" + payload_b64.encode("ascii"),
        hashlib.sha256,
    ).digest()
    try:
        provided_sig = _b64url_decode(sig_b64)
    except ValueError:
        return None
    if not hmac.compare_digest(expected_sig, provided_sig):
        return None
    try:
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(payload, dict) or payload.get("v") != 1:
        return None
    now = int(time.time()) if now_epoch is None else int(now_epoch)
    exp = payload.get("exp")
    if not isinstance(exp, int) or now > exp:
        return None
    state = payload.get("state")
    verifier = payload.get("code_verifier")
    if not isinstance(state, str) or not isinstance(verifier, str) or not state or not verifier:
        return None
    return state, verifier


def build_orcid_authorize_url_with_pkce(
    settings: Settings,
    *,
    now_epoch: int | None = None,
) -> tuple[str, str, str]:
    """Construct an ORCID OAuth 2.0 PKCE (S256) authorization URL, signed CSRF state, and verifier."""
    client_id = (settings.orcid_client_id or "").strip()
    redirect_uri = (settings.orcid_redirect_uri or "").strip()
    signing_secret = (settings.session_signing_secret or "").strip()

    if not client_id:
        raise ValueError("SONDERANCE_ORCID_CLIENT_ID must be configured for ORCID OAuth login.")
    if not redirect_uri:
        raise ValueError("SONDERANCE_ORCID_REDIRECT_URI must be configured for ORCID OAuth login.")
    if not signing_secret:
        raise ValueError(
            "SONDERANCE_SESSION_SIGNING_SECRET must be configured for ORCID OAuth login."
        )

    state = mint_oauth_state_token(secret=signing_secret, now_epoch=now_epoch)
    code_verifier, code_challenge = generate_pkce_s256_pair()
    query = urlencode(
        {
            "client_id": client_id,
            "response_type": "code",
            "scope": "/authenticate",
            "redirect_uri": redirect_uri,
            "state": state,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
        }
    )
    base_url = settings.orcid_oauth_authorize_url.strip()
    separator = "&" if "?" in base_url else "?"
    return f"{base_url}{separator}{query}", state, code_verifier


def build_orcid_authorize_url(
    settings: Settings,
    *,
    now_epoch: int | None = None,
) -> tuple[str, str]:
    """Construct an ORCID OAuth 2.0 PKCE authorization redirect URL and signed CSRF state token."""
    url, state, _verifier = build_orcid_authorize_url_with_pkce(settings, now_epoch=now_epoch)
    return url, state


def exchange_orcid_callback_code(
    session: Session,
    settings: Settings,
    *,
    code: str,
    state: str,
    code_verifier: str | None = None,
    expected_state: str | None = None,
    http_client: httpx.Client | None = None,
    now_epoch: int | None = None,
) -> tuple[AuthenticatedPrincipal, str]:
    """Verify OAuth state + optional cookie-bound PKCE verifier, exchange ORCID code via
    `OrcidOAuthVerifier`, resolve steward RBAC, and mint a signed stateless session token.

    Unregistered ORCID holders are strictly scoped to `AccessRole.PUBLIC_READER` and never
    auto-escalated to write privileges. Revoked stewards are rejected with `PermissionError`.
    """
    signing_secret = (settings.session_signing_secret or "").strip()
    redirect_uri = (settings.orcid_redirect_uri or "").strip()
    if not signing_secret:
        raise ValueError(
            "SONDERANCE_SESSION_SIGNING_SECRET must be configured for ORCID OAuth sessions."
        )
    if not redirect_uri:
        raise ValueError(
            "SONDERANCE_ORCID_REDIRECT_URI must be configured for ORCID OAuth callback exchange."
        )

    if expected_state is not None and not hmac.compare_digest(expected_state, state):
        raise PermissionError("ORCID OAuth state mismatch against browser PKCE session cookie.")

    if not verify_oauth_state_token(state, secret=signing_secret, now_epoch=now_epoch):
        raise PermissionError("Invalid or expired ORCID OAuth state token.")

    verifier = OrcidOAuthVerifier(http_client=http_client, settings=settings)
    verified_profile = verifier.exchange_authorization_code(
        code=code,
        redirect_uri=redirect_uri,
        code_verifier=code_verifier,
    )

    steward = session.scalar(
        select(StewardIdentity).where(StewardIdentity.orcid_id == verified_profile.orcid_id)
    )
    if steward is not None:
        if steward.revoked_at is not None:
            raise PermissionError("Steward identity has been revoked.")
        normalized_roles = {str(r).strip().lower() for r in (steward.roles_json or [])}
        role = AccessRole.ADMIN if "admin" in normalized_roles else AccessRole.STEWARD
        actor_id = steward.actor_id
    else:
        role = AccessRole.PUBLIC_READER
        actor_id = f"orcid:{verified_profile.orcid_id}"

    issued_at = int(time.time()) if now_epoch is None else int(now_epoch)
    expires_at = issued_at + settings.session_ttl_seconds
    principal = AuthenticatedPrincipal(
        actor_id=actor_id,
        role=role,
        auth_method="orcid_oauth_session",
        orcid_id=verified_profile.orcid_id,
        token_expires_at_epoch=expires_at,
    )
    signed_token = mint_signed_session_token(
        principal,
        secret=signing_secret,
        ttl_seconds=settings.session_ttl_seconds,
        now_epoch=issued_at,
    )
    return principal, signed_token


def set_oauth_pkce_cookie(
    response: Response,
    *,
    state: str,
    code_verifier: str,
    settings: Settings,
) -> None:
    """Attach a short-lived HttpOnly cookie binding OAuth CSRF state and PKCE verifier."""
    signing_secret = (settings.session_signing_secret or "").strip()
    if not signing_secret:
        return
    token = mint_oauth_pkce_cookie_token(
        state=state,
        code_verifier=code_verifier,
        secret=signing_secret,
    )
    secure_cookie = settings.effective_enable_hsts or settings.public_base_url.lower().startswith(
        "https://"
    )
    response.set_cookie(
        key=OAUTH_PKCE_COOKIE_NAME,
        value=token,
        max_age=600,
        path="/api/v1/auth/orcid",
        httponly=True,
        samesite="lax",
        secure=secure_cookie,
    )


def clear_oauth_pkce_cookie(response: Response, settings: Settings) -> None:
    """Clear the temporary PKCE/state cookie after ORCID callback processing."""
    secure_cookie = settings.effective_enable_hsts or settings.public_base_url.lower().startswith(
        "https://"
    )
    response.delete_cookie(
        key=OAUTH_PKCE_COOKIE_NAME,
        path="/api/v1/auth/orcid",
        httponly=True,
        samesite="lax",
        secure=secure_cookie,
    )


def set_session_cookie(response: Response, token: str, settings: Settings) -> None:
    """Attach an HttpOnly, SameSite=Lax signed session cookie to an HTTP response."""
    secure_cookie = settings.effective_enable_hsts or (
        settings.effective_auth_mode != "open_local"
        and settings.public_base_url.lower().startswith("https://")
    )
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=settings.session_ttl_seconds,
        path="/",
        httponly=True,
        samesite="lax",
        secure=secure_cookie,
    )


def clear_session_cookie(response: Response, settings: Settings) -> None:
    """Clear the signed session cookie on logout."""
    secure_cookie = settings.effective_enable_hsts or (
        settings.effective_auth_mode != "open_local"
        and settings.public_base_url.lower().startswith("https://")
    )
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        httponly=True,
        samesite="lax",
        secure=secure_cookie,
    )


# ===========================================================================
# 4. Thread-Safe Sliding-Window Per-Client IP Rate Limiter
# ===========================================================================


@dataclass(frozen=True, slots=True)
class RateLimitDecision:
    """Outcome of a single sliding-window rate-limit check."""

    allowed: bool
    limit: int
    remaining: int
    reset_epoch: int
    retry_after_seconds: int


def resolve_client_ip(request: Request, *, trusted_proxy_hops: int) -> str:
    """Resolve client IP safely without trusting spoofable `X-Forwarded-For` hops.

    When `trusted_proxy_hops == 0`, `X-Forwarded-For` is ignored completely.
    When `trusted_proxy_hops > 0`, extracts the right-most untrusted hop from the
    combined `X-Forwarded-For` chain (`xff_parts[-trusted_proxy_hops]`).
    """
    peer_ip = request.client.host.strip() if request.client and request.client.host else "unknown"
    if trusted_proxy_hops <= 0:
        return peer_ip

    xff_headers = request.headers.getlist("x-forwarded-for")
    if not xff_headers:
        return peer_ip

    chain: list[str] = []
    for raw_header in xff_headers:
        for segment in raw_header.split(","):
            cleaned = segment.strip()
            if cleaned:
                chain.append(cleaned)

    if not chain:
        return peer_ip

    target_index = max(0, len(chain) - trusted_proxy_hops)
    return chain[target_index]


class InMemoryRateLimiter:
    """Thread-safe 60-second sliding-window rate limiter keyed by `(client_ip, bucket)`."""

    def __init__(
        self,
        *,
        window_seconds: float = 60.0,
        max_tracked_keys: int = 10_000,
    ) -> None:
        if window_seconds <= 0:
            raise ValueError("window_seconds must be positive.")
        self._window_seconds = float(window_seconds)
        self._max_tracked_keys = max(1, int(max_tracked_keys))
        self._lock = threading.Lock()
        self._buckets: dict[tuple[str, str], deque[float]] = {}

    def check(
        self,
        client_ip: str,
        bucket: RateLimitBucket,
        limit_rpm: int,
        now: float | None = None,
    ) -> RateLimitDecision:
        """Evaluate and record a request timestamp within the sliding window."""
        effective_limit = max(1, int(limit_rpm))
        ts = time.time() if now is None else float(now)
        cutoff = ts - self._window_seconds
        key = (client_ip, bucket)

        with self._lock:
            if len(self._buckets) >= self._max_tracked_keys and key not in self._buckets:
                self._prune_expired_locked(cutoff)

            hits = self._buckets.get(key)
            if hits is None:
                hits = deque()
                self._buckets[key] = hits

            while hits and hits[0] <= cutoff:
                hits.popleft()

            if len(hits) >= effective_limit:
                reset_at = hits[0] + self._window_seconds
                retry_after = max(1, math.ceil(reset_at - ts))
                return RateLimitDecision(
                    allowed=False,
                    limit=effective_limit,
                    remaining=0,
                    reset_epoch=math.ceil(reset_at),
                    retry_after_seconds=retry_after,
                )

            hits.append(ts)
            remaining = max(0, effective_limit - len(hits))
            reset_epoch = math.ceil(hits[0] + self._window_seconds)
            return RateLimitDecision(
                allowed=True,
                limit=effective_limit,
                remaining=remaining,
                reset_epoch=reset_epoch,
                retry_after_seconds=0,
            )

    def _prune_expired_locked(self, cutoff: float) -> None:
        stale_keys: list[tuple[str, str]] = []
        for k, hits in self._buckets.items():
            while hits and hits[0] <= cutoff:
                hits.popleft()
            if not hits:
                stale_keys.append(k)
        for k in stale_keys:
            del self._buckets[k]

    def reset(self) -> None:
        """Clear all tracked rate-limit buckets."""
        with self._lock:
            self._buckets.clear()


# ===========================================================================
# 5. Hardened Security Headers & ProductionSecurityMiddleware
# ===========================================================================


def apply_security_headers(response: Response, settings: Settings) -> None:
    """Inject hardened HTTP security headers onto every response."""
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers.setdefault("Content-Security-Policy", DEFAULT_CONTENT_SECURITY_POLICY)
    if settings.effective_enable_hsts:
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"


def _apply_rate_limit_headers(response: Response, decision: RateLimitDecision) -> None:
    response.headers["X-RateLimit-Limit"] = str(decision.limit)
    response.headers["X-RateLimit-Remaining"] = str(decision.remaining)
    response.headers["X-RateLimit-Reset"] = str(decision.reset_epoch)
    if not decision.allowed:
        response.headers["Retry-After"] = str(decision.retry_after_seconds)


def _error_json(status_code: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "code": code,
                "message": message,
            }
        },
    )


class ProductionSecurityMiddleware(BaseHTTPMiddleware):
    """Unified Starlette/FastAPI production security middleware enforcing:
    1. Max request body size (`413 PAYLOAD_TOO_LARGE`)
    2. Principal extraction (`Authorization: Bearer` or `sonderance_session` cookie)
    3. Sliding-window per-client-IP rate limiting (`429 RATE_LIMIT_EXCEEDED`)
    4. Mode & RBAC enforcement (`open_local`, `read_only`, `enforced`)
    5. Hardened HTTP security headers on every response.
    """

    def __init__(
        self,
        app: ASGIApp,
        *,
        settings: Settings,
        rate_limiter: InMemoryRateLimiter | None = None,
        metrics: SecurityMetricsHook | None = None,
    ) -> None:
        super().__init__(app)
        self._settings = settings
        self._rate_limiter = rate_limiter if rate_limiter is not None else InMemoryRateLimiter()
        self._metrics = metrics

    def _bucket_limit(self, bucket: RateLimitBucket) -> int:
        if bucket == "understand":
            return self._settings.rate_limit_understand_rpm
        if bucket == "write":
            return self._settings.rate_limit_write_rpm
        return self._settings.rate_limit_read_rpm

    def _finalize(
        self,
        response: Response,
        *,
        rate_decision: RateLimitDecision | None = None,
    ) -> Response:
        if rate_decision is not None:
            _apply_rate_limit_headers(response, rate_decision)
        apply_security_headers(response, self._settings)
        return response

    async def _enforce_body_size_limit(self, request: Request) -> JSONResponse | None:
        max_bytes = self._settings.max_request_body_bytes
        raw_content_length = request.headers.get("content-length")
        declared_length: int | None = None
        if raw_content_length is not None and raw_content_length.strip():
            try:
                declared_length = int(raw_content_length.strip())
            except ValueError:
                return _error_json(
                    400,
                    "INVALID_CONTENT_LENGTH",
                    "Content-Length header must be a valid non-negative integer.",
                )
            if declared_length < 0:
                return _error_json(
                    400,
                    "INVALID_CONTENT_LENGTH",
                    "Content-Length header must be a valid non-negative integer.",
                )
            if declared_length > max_bytes:
                return _error_json(
                    413,
                    "PAYLOAD_TOO_LARGE",
                    f"Request body exceeds maximum allowed size of {max_bytes} bytes.",
                )

        method = request.method.upper()
        has_transfer_encoding = "transfer-encoding" in request.headers
        should_read_stream = (
            method not in {"GET", "HEAD", "OPTIONS"}
            or has_transfer_encoding
            or (declared_length is not None and declared_length > 0)
        )
        if not should_read_stream:
            return None

        chunks: list[bytes] = []
        total_bytes = 0
        try:
            async for chunk in request.stream():
                if not chunk:
                    continue
                total_bytes += len(chunk)
                if total_bytes > max_bytes:
                    return _error_json(
                        413,
                        "PAYLOAD_TOO_LARGE",
                        f"Request body exceeds maximum allowed size of {max_bytes} bytes.",
                    )
                chunks.append(chunk)
        except ClientDisconnect:
            return _error_json(
                400,
                "CLIENT_DISCONNECTED",
                "Client disconnected before request body completed.",
            )

        request._body = b"".join(chunks)
        return None

    async def dispatch(
        self,
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        client_ip = resolve_client_ip(
            request,
            trusted_proxy_hops=self._settings.trusted_proxy_hops,
        )
        request.state.client_ip = client_ip

        effective_mode = self._settings.effective_auth_mode
        container = getattr(request.app.state, "container", None)
        fallback_dev_secret = (
            getattr(container, "dev_ephemeral_session_secret", None)
            if (
                container is not None
                and effective_mode == "open_local"
                and self._settings.env in {"development", "testing"}
            )
            else None
        )
        extracted = extract_request_principal(
            request,
            self._settings,
            fallback_dev_secret=fallback_dev_secret,
        )
        if (
            extracted is not None
            and extracted.auth_method == "orcid_oauth_session"
            and extracted.orcid_id
            and container is not None
            and hasattr(container, "session_factory")
        ):
            with container.session_factory() as rev_session:
                steward_row = rev_session.scalar(
                    select(StewardIdentity).where(
                        StewardIdentity.orcid_id == extracted.orcid_id
                    )
                )
                if steward_row is not None and steward_row.revoked_at is not None:
                    extracted = None
        if extracted is not None:
            principal = extracted
        elif effective_mode == "open_local":
            principal = AuthenticatedPrincipal(
                actor_id="local_dev",
                role=AccessRole.ADMIN,
                auth_method="open_local",
            )
        else:
            principal = AuthenticatedPrincipal(
                actor_id="anonymous",
                role=AccessRole.PUBLIC_READER,
                auth_method="anonymous",
            )
        request.state.principal = principal

        # 1. Request body size cap (Content-Length + streaming guard)
        body_limit_response = await self._enforce_body_size_limit(request)
        if body_limit_response is not None:
            return self._finalize(body_limit_response)

        norm_path = _normalize_route_path(request.url.path)

        # 2. Sliding-window rate limiter (health/ready probes exempt)
        rate_decision: RateLimitDecision | None = None
        if self._settings.rate_limit_enabled and norm_path not in RATE_LIMIT_EXEMPT_PATHS:
            bucket = classify_rate_limit_bucket(request.method, norm_path)
            limit_rpm = self._bucket_limit(bucket)
            rate_decision = self._rate_limiter.check(client_ip, bucket, limit_rpm)
            if not rate_decision.allowed:
                if self._metrics is not None:
                    self._metrics.record_rate_limit_rejection(bucket)
                resp = _error_json(
                    429,
                    "RATE_LIMIT_EXCEEDED",
                    f"Rate limit exceeded for '{bucket}' bucket ({limit_rpm} requests/min).",
                )
                return self._finalize(resp, rate_decision=rate_decision)

        # 3. Auth mode & RBAC enforcement
        required_role = classify_route_required_role(request.method, norm_path)
        if effective_mode == "read_only":
            if required_role != AccessRole.PUBLIC_READER:
                if self._metrics is not None:
                    self._metrics.record_auth_rejection(403, "READ_ONLY_MODE")
                resp = _error_json(
                    403,
                    "READ_ONLY_MODE",
                    "Server is running in read_only mode; write and operator routes are disabled.",
                )
                return self._finalize(resp, rate_decision=rate_decision)
        elif effective_mode == "enforced" and not role_satisfies(principal.role, required_role):
            if principal.auth_method == "anonymous":
                if self._metrics is not None:
                    self._metrics.record_auth_rejection(401, "AUTHENTICATION_REQUIRED")
                resp = _error_json(
                    401,
                    "AUTHENTICATION_REQUIRED",
                    f"Authentication required for {request.method.upper()} {norm_path} "
                    f"(requires role {required_role.value}).",
                )
                resp.headers["WWW-Authenticate"] = 'Bearer realm="sonderance"'
                return self._finalize(resp, rate_decision=rate_decision)

            if self._metrics is not None:
                self._metrics.record_auth_rejection(403, "INSUFFICIENT_ROLE")
            resp = _error_json(
                403,
                "INSUFFICIENT_ROLE",
                f"Role {principal.role.value} is insufficient for "
                f"{request.method.upper()} {norm_path} (requires {required_role.value}).",
            )
            return self._finalize(resp, rate_decision=rate_decision)

        response = await call_next(request)
        return self._finalize(response, rate_decision=rate_decision)


__all__ = [
    "DEFAULT_CONTENT_SECURITY_POLICY",
    "OAUTH_PKCE_COOKIE_NAME",
    "OAUTH_STATE_TOKEN_TYPE",
    "RATE_LIMIT_EXEMPT_PATHS",
    "ROLE_ORDER",
    "SESSION_COOKIE_NAME",
    "SESSION_TOKEN_TYPE",
    "AccessRole",
    "AuthenticatedPrincipal",
    "InMemoryRateLimiter",
    "ProductionSecurityMiddleware",
    "RateLimitBucket",
    "RateLimitDecision",
    "SecurityMetricsHook",
    "apply_security_headers",
    "authenticate_bearer_token",
    "build_orcid_authorize_url",
    "build_orcid_authorize_url_with_pkce",
    "classify_rate_limit_bucket",
    "classify_route_required_role",
    "clear_oauth_pkce_cookie",
    "clear_session_cookie",
    "exchange_orcid_callback_code",
    "extract_request_principal",
    "generate_pkce_s256_pair",
    "mint_oauth_pkce_cookie_token",
    "mint_oauth_state_token",
    "mint_signed_session_token",
    "resolve_client_ip",
    "role_satisfies",
    "set_oauth_pkce_cookie",
    "set_session_cookie",
    "verify_oauth_pkce_cookie_token",
    "verify_oauth_state_token",
    "verify_signed_session_token",
]
