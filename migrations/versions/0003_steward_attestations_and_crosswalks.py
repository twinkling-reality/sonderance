"""Add spatial crosswalks, Ed25519/ORCID steward identities, hash-chained governance audit events,
and batch ingestion checkpoints.

Revision ID: 0003_steward_attestations_and_crosswalks
Revises: 0002_postgres_search_and_job_leases
Create Date: 2026-12-08
"""

from __future__ import annotations

from alembic import op

from sonderance.kernel.models import (
    BatchIngestionCheckpoint,
    GovernanceAuditEvent,
    SpatialCrosswalk,
    SpatialCrosswalkWeight,
    StewardIdentity,
)

revision: str = "0003_steward_attestations_and_crosswalks"
down_revision: str | None = "0002_postgres_search_and_job_leases"
branch_labels: tuple[str, ...] | None = None
depends_on: tuple[str, ...] | None = None

_ORDERED_MODELS = (
    SpatialCrosswalk,
    SpatialCrosswalkWeight,
    StewardIdentity,
    GovernanceAuditEvent,
    BatchIngestionCheckpoint,
)


def upgrade() -> None:
    bind = op.get_bind()
    for model_cls in _ORDERED_MODELS:
        model_cls.__table__.create(bind=bind, checkfirst=True)


def downgrade() -> None:
    bind = op.get_bind()
    for model_cls in reversed(_ORDERED_MODELS):
        model_cls.__table__.drop(bind=bind, checkfirst=True)
