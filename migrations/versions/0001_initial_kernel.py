"""Initial Sonderance Ring 0 Kernel schema.

Revision ID: 0001_initial_kernel
Revises: None
Create Date: 2026-12-07
"""

from __future__ import annotations

from alembic import op

from sonderance.kernel import models as _models  # noqa: F401
from sonderance.kernel.db import Base, init_fts5_if_sqlite

revision: str = "0001_initial_kernel"
down_revision: str | None = None
branch_labels: tuple[str, ...] | None = None
depends_on: tuple[str, ...] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)
    if bind.dialect.name == "sqlite":
        op.execute(
            """
            CREATE VIRTUAL TABLE IF NOT EXISTS fts_knowledge_index USING fts5(
                doc_kind,
                object_id UNINDEXED,
                ark_id UNINDEXED,
                title_or_predicate,
                body_text
            )
            """
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        op.execute("DROP TABLE IF EXISTS fts_knowledge_index")
    Base.metadata.drop_all(bind=bind)
    _ = init_fts5_if_sqlite
