"""Add CaseClassificationProfile table for multi-factor mathematical case taxonomy & completeness algebra.

Revision ID: 0004_case_taxonomy_and_completeness
Revises: 0003_steward_attestations_and_crosswalks
Create Date: 2026-12-08
"""

from __future__ import annotations

from typing import cast

import sqlalchemy as sa
from alembic import op

from sonderance.kernel.models import CaseClassificationProfile

revision: str = "0004_case_taxonomy_and_completeness"
down_revision: str | None = "0003_steward_attestations_and_crosswalks"
branch_labels: tuple[str, ...] | None = None
depends_on: tuple[str, ...] | None = None

_ORDERED_MODELS = (CaseClassificationProfile,)


def upgrade() -> None:
    bind = op.get_bind()
    for model_cls in _ORDERED_MODELS:
        cast(sa.Table, model_cls.__table__).create(bind=bind, checkfirst=True)


def downgrade() -> None:
    bind = op.get_bind()
    for model_cls in reversed(_ORDERED_MODELS):
        cast(sa.Table, model_cls.__table__).drop(bind=bind, checkfirst=True)
