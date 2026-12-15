"""Typed, environment-driven configuration for Sonderance."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings with strict production safety invariants."""

    model_config = SettingsConfigDict(
        env_prefix="SONDERANCE_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    env: Literal["development", "testing", "staging", "production"] = "development"
    database_url: str = "sqlite:///./var/sonderance.sqlite"
    cas_dir: Path = Field(default=Path("./var/cas"))
    ark_naan: str = "99999"
    ark_shoulder: str = "sond"
    edition_tag: str = "2026.12"

    # Public persistent base URL used for FAIR Signposting Link headers and ARK landing sheets
    public_base_url: str = "https://sonderance.org"

    # Anti-contamination safety switch: strictly forbidden in production
    allow_synthetic_records: bool = True

    # Governance cryptographic attestation gate (Ed25519 / ORCID steward signatures)
    require_steward_attestation: bool = False
    orcid_api_base_url: str = "https://pub.orcid.org/v3.0"
    orcid_oauth_authorize_url: str = "https://orcid.org/oauth/authorize"
    orcid_oauth_token_url: str = "https://orcid.org/oauth/token"
    orcid_client_id: str | None = None
    orcid_client_secret: str | None = None
    orcid_redirect_uri: str | None = None

    # Production auth, RBAC, signed stateless sessions, rate limiting & transport hardening
    auth_mode: Literal["auto", "open_local", "enforced", "read_only"] = "auto"
    admin_api_tokens: tuple[str, ...] = ()
    steward_api_tokens: tuple[str, ...] = ()
    session_signing_secret: str | None = None
    session_ttl_seconds: int = 86_400
    rate_limit_enabled: bool = True
    rate_limit_read_rpm: int = 240
    rate_limit_write_rpm: int = 30
    rate_limit_understand_rpm: int = 60
    trusted_proxy_hops: int = 0
    enable_hsts: bool = False
    structured_json_logs: bool = False
    max_request_body_bytes: int = 10_485_760
    metrics_enabled: bool = True

    # Read path works deterministically with 'none'; optional Ring 2 adapters remain behind KernelPlanVerifier & DRAFT_QUARANTINE
    llm_provider: str = "none"
    llm_api_base_url: str = "https://api.openai.com/v1"
    llm_api_key: str | None = None
    llm_model_name: str = "gpt-4o-2024-08-06"
    anthropic_api_base_url: str = "https://api.anthropic.com/v1"
    anthropic_api_key: str | None = None
    anthropic_model_name: str = "claude-3-5-sonnet-20241022"
    llm_timeout_seconds: float = 30.0
    llm_fallback_to_deterministic: bool = True

    # Rate limits for outbound archival adapters (requests per minute)
    loc_max_rpm: int = 15
    wikidata_max_rpm: int = 30
    nara_max_rpm: int = 10
    courtlistener_max_rpm: int = 4
    census_max_rpm: int = 20
    fbi_cde_max_rpm: int = 15
    http_timeout_seconds: float = 15.0
    cors_origins: tuple[str, ...] = (
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:4173",
        "http://127.0.0.1:4173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    )
    user_agent: str = (
        "SonderancePublicResearchPlatform/0.1 "
        "(https://github.com/twinkling-reality/sonderance; research-integrity)"
    )

    @property
    def effective_auth_mode(self) -> Literal["open_local", "enforced", "read_only"]:
        """Resolve 'auto' auth mode to fail-closed 'enforced' in staging/production."""
        if self.auth_mode != "auto":
            return self.auth_mode
        if self.env in {"staging", "production"}:
            return "enforced"
        return "open_local"

    @property
    def effective_enable_hsts(self) -> bool:
        """Enable HSTS when explicitly configured or serving HTTPS in production."""
        return self.enable_hsts or (
            self.env == "production" and self.public_base_url.lower().startswith("https://")
        )

    @property
    def effective_structured_json_logs(self) -> bool:
        """Enable structured JSON access logging when requested or in staging/production."""
        return self.structured_json_logs or self.env in {"staging", "production"}

    def resolve_llm_provider_and_key(self) -> tuple[str, str | None]:
        """Safely resolve effective LLM provider and API key without logging secret values.

        Default `SONDERANCE_LLM_PROVIDER=none` stays 100% deterministic offline with zero keys.
        Explicit providers (`openai_compatible`, `anthropic`) check `SONDERANCE_*` first and then
        standard `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` env vars. `auto` selects an available
        configured provider or gracefully falls back to `none`.
        """
        import os

        raw_provider = self.llm_provider.strip().lower()
        if raw_provider == "none":
            return "none", None

        openai_key = (self.llm_api_key or os.environ.get("OPENAI_API_KEY") or "").strip() or None
        anthropic_key = (
            self.anthropic_api_key or os.environ.get("ANTHROPIC_API_KEY") or ""
        ).strip() or None

        if raw_provider in {"openai_compatible", "openai"}:
            return "openai_compatible", openai_key
        if raw_provider == "anthropic":
            return "anthropic", anthropic_key
        if raw_provider == "auto":
            if anthropic_key:
                return "anthropic", anthropic_key
            if openai_key:
                return "openai_compatible", openai_key
            return "none", None
        return raw_provider, None

    @model_validator(mode="after")
    def enforce_production_safety_invariants(self) -> Settings:
        if self.env == "production" and self.allow_synthetic_records:
            raise ValueError(
                "SONDERANCE_ALLOW_SYNTHETIC_RECORDS cannot be enabled when SONDERANCE_ENV=production."
            )
        if self.env == "production" and self.auth_mode == "open_local":
            raise ValueError(
                "SONDERANCE_AUTH_MODE='open_local' is forbidden when SONDERANCE_ENV=production."
            )
        if self.session_signing_secret is not None and (
            len(self.session_signing_secret) < 32
            or len(self.session_signing_secret.strip()) < 32
        ):
            raise ValueError(
                "SONDERANCE_SESSION_SIGNING_SECRET must be at least 32 characters when provided."
            )
        if self.session_ttl_seconds < 60:
            raise ValueError("SONDERANCE_SESSION_TTL_SECONDS must be >= 60.")
        if self.trusted_proxy_hops < 0:
            raise ValueError("SONDERANCE_TRUSTED_PROXY_HOPS must be >= 0.")
        if self.max_request_body_bytes < 1024:
            raise ValueError("SONDERANCE_MAX_REQUEST_BODY_BYTES must be >= 1024.")
        if self.rate_limit_read_rpm < 1:
            raise ValueError("SONDERANCE_RATE_LIMIT_READ_RPM must be >= 1.")
        if self.rate_limit_write_rpm < 1:
            raise ValueError("SONDERANCE_RATE_LIMIT_WRITE_RPM must be >= 1.")
        if self.rate_limit_understand_rpm < 1:
            raise ValueError("SONDERANCE_RATE_LIMIT_UNDERSTAND_RPM must be >= 1.")
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached runtime settings."""
    return Settings()
