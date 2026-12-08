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
    orcid_oauth_token_url: str = "https://orcid.org/oauth/token"
    orcid_client_id: str | None = None
    orcid_client_secret: str | None = None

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

    @model_validator(mode="after")
    def enforce_production_synthetic_ban(self) -> Settings:
        if self.env == "production" and self.allow_synthetic_records:
            raise ValueError(
                "SONDERANCE_ALLOW_SYNTHETIC_RECORDS cannot be enabled when SONDERANCE_ENV=production."
            )
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached runtime settings."""
    return Settings()
