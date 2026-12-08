"""Add DurableJob worker lease columns and PostgreSQL pg_trgm + English FTS GIN indexes.

Revision ID: 0002_postgres_search_and_job_leases
Revises: 0001_initial_kernel
Create Date: 2026-12-08
"""

from __future__ import annotations

from typing import Any

import sqlalchemy as sa
from alembic import op

from sonderance.kernel.db import POSTGRES_SEARCH_INDEX_SPECS

revision: str = "0002_postgres_search_and_job_leases"
down_revision: str | None = "0001_initial_kernel"
branch_labels: tuple[str, ...] | None = None
depends_on: tuple[str, ...] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_cols = {col["name"] for col in inspector.get_columns("durable_jobs")}

    missing_cols: list[sa.Column[Any]] = []
    if "max_attempts" not in existing_cols:
        missing_cols.append(
            sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="3")
        )
    if "locked_by" not in existing_cols:
        missing_cols.append(sa.Column("locked_by", sa.String(length=128), nullable=True))
    if "lease_expires_at" not in existing_cols:
        missing_cols.append(
            sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True)
        )

    if missing_cols:
        with op.batch_alter_table("durable_jobs") as batch_op:
            for col in missing_cols:
                batch_op.add_column(col)

    existing_indexes = {ix["name"] for ix in sa.inspect(bind).get_indexes("durable_jobs")}
    if "ix_durable_jobs_lease_expires_at" not in existing_indexes:
        op.create_index(
            "ix_durable_jobs_lease_expires_at",
            "durable_jobs",
            ["lease_expires_at"],
            unique=False,
        )

    if bind.dialect.name == "postgresql":
        op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
        for _idx_name, _table_name, ddl in POSTGRES_SEARCH_INDEX_SPECS:
            op.execute(ddl)


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for idx_name, _table_name, _ddl in reversed(POSTGRES_SEARCH_INDEX_SPECS):
            op.execute(f"DROP INDEX IF EXISTS {idx_name}")

    existing_indexes = {ix["name"] for ix in sa.inspect(bind).get_indexes("durable_jobs")}
    if "ix_durable_jobs_lease_expires_at" in existing_indexes:
        op.drop_index("ix_durable_jobs_lease_expires_at", table_name="durable_jobs")

    existing_cols = {col["name"] for col in sa.inspect(bind).get_columns("durable_jobs")}
    cols_to_drop = [
        col_name
        for col_name in ("lease_expires_at", "locked_by", "max_attempts")
        if col_name in existing_cols
    ]
    if cols_to_drop:
        with op.batch_alter_table("durable_jobs") as batch_op:
            for col_name in cols_to_drop:
                batch_op.drop_column(col_name)
