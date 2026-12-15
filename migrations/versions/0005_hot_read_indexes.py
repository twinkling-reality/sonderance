"""Add hot-read composite and foreign-key indexes across core knowledge and job tables.

Revision ID: 0005_hot_read_indexes
Revises: 0004_case_taxonomy_and_completeness
Create Date: 2026-12-09
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "0005_hot_read_indexes"
down_revision: str | None = "0004_case_taxonomy_and_completeness"
branch_labels: tuple[str, ...] | None = None
depends_on: tuple[str, ...] | None = None

_INDEX_SPECS: tuple[tuple[str, str, list[str]], ...] = (
    ("ix_source_artifacts_tombstoned_at", "source_artifacts", ["tombstoned_at"]),
    ("ix_entities_tombstoned_at", "entities", ["tombstoned_at"]),
    (
        "ix_assertions_pub_state_tombstone_subject",
        "assertions",
        ["publication_state", "tombstoned_at", "subject_entity_id"],
    ),
    ("ix_assertions_current_revision_id", "assertions", ["current_revision_id"]),
    (
        "ix_connection_hypotheses_from_to",
        "connection_hypotheses",
        ["from_entity_id", "to_entity_id"],
    ),
    ("ix_connection_hypotheses_status", "connection_hypotheses", ["status"]),
    ("ix_research_tasks_target_entity", "research_tasks", ["target_entity_id"]),
    ("ix_research_tasks_target_assertion", "research_tasks", ["target_assertion_id"]),
    ("ix_durable_jobs_status_created", "durable_jobs", ["status", "created_at"]),
    ("ix_durable_jobs_type_status", "durable_jobs", ["job_type", "status"]),
)


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    for idx_name, table_name, columns in _INDEX_SPECS:
        existing = {idx["name"] for idx in inspector.get_indexes(table_name)}
        if idx_name not in existing:
            op.create_index(idx_name, table_name, columns, unique=False)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    for idx_name, table_name, _columns in reversed(_INDEX_SPECS):
        existing = {idx["name"] for idx in inspector.get_indexes(table_name)}
        if idx_name in existing:
            op.drop_index(idx_name, table_name=table_name)
