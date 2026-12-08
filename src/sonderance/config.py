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

    # Anti-contamination safety switch: strictly forbidden in production
    allow_synthetic_records: bool = True

    # Read path works deterministically with 'none'
    llm_provider: str = "none"

    # Rate limits for outbound archival adapters (requests per minute)
    loc_max_rpm: int = 15
    wikidata_max_rpm: int = 30
    http_timeout_seconds: float = 15.0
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
