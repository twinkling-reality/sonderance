"""Dual-target SQLAlchemy 2.0 database engine (PostgreSQL 16/17 + SQLite 3.45+ parity)."""

from __future__ import annotations

import contextlib
from collections.abc import Generator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import JSON, DateTime, Engine, TypeDecorator, create_engine, event, inspect, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import StaticPool


class Base(DeclarativeBase):
    """Canonical SQLAlchemy 2.0 declarative base."""


class _SqliteUTCDateTime(TypeDecorator[datetime]):
    """Ensure SQLite DateTime columns round-trip as UTC-aware `datetime` matching PostgreSQL."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, _dialect: Any) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is not None:
            return value.astimezone(UTC).replace(tzinfo=None)
        return value

    def process_result_value(self, value: datetime | None, _dialect: Any) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)


# Portable JSON column: native binary JSONB on PostgreSQL, JSON on SQLite 3.45+
PortableJSON = JSON().with_variant(JSONB(), "postgresql")

# Portable UTC DateTime: native TIMESTAMPTZ on PostgreSQL, UTC-aware DateTime on SQLite 3.45+
PortableDateTime = DateTime(timezone=True).with_variant(_SqliteUTCDateTime(), "sqlite")

POSTGRES_SEARCH_INDEX_SPECS: tuple[tuple[str, str, str], ...] = (
    (
        "ix_assertion_rev_summary_trgm",
        "assertion_revisions",
        "CREATE INDEX IF NOT EXISTS ix_assertion_rev_summary_trgm "
        "ON assertion_revisions USING gin (summary_statement gin_trgm_ops)",
    ),
    (
        "ix_assertion_rev_summary_fts",
        "assertion_revisions",
        "CREATE INDEX IF NOT EXISTS ix_assertion_rev_summary_fts "
        "ON assertion_revisions USING gin (to_tsvector('english', summary_statement))",
    ),
    (
        "ix_evidence_spans_quote_trgm",
        "evidence_spans",
        "CREATE INDEX IF NOT EXISTS ix_evidence_spans_quote_trgm "
        "ON evidence_spans USING gin (exact_quote gin_trgm_ops)",
    ),
    (
        "ix_evidence_spans_quote_fts",
        "evidence_spans",
        "CREATE INDEX IF NOT EXISTS ix_evidence_spans_quote_fts "
        "ON evidence_spans USING gin (to_tsvector('english', exact_quote))",
    ),
    (
        "ix_entities_label_trgm",
        "entities",
        "CREATE INDEX IF NOT EXISTS ix_entities_label_trgm "
        "ON entities USING gin (canonical_label gin_trgm_ops)",
    ),
    (
        "ix_entities_label_fts",
        "entities",
        "CREATE INDEX IF NOT EXISTS ix_entities_label_fts "
        "ON entities USING gin (to_tsvector('english', canonical_label))",
    ),
    (
        "ix_entity_aliases_variant_trgm",
        "entity_aliases",
        "CREATE INDEX IF NOT EXISTS ix_entity_aliases_variant_trgm "
        "ON entity_aliases USING gin (name_variant gin_trgm_ops)",
    ),
    (
        "ix_entity_aliases_variant_fts",
        "entity_aliases",
        "CREATE INDEX IF NOT EXISTS ix_entity_aliases_variant_fts "
        "ON entity_aliases USING gin (to_tsvector('english', name_variant))",
    ),
)


def _configure_sqlite_connection(dbapi_connection: Any, _connection_record: Any) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys = ON")
    cursor.execute("PRAGMA synchronous = NORMAL")
    cursor.execute("PRAGMA busy_timeout = 5000")
    with contextlib.suppress(Exception):
        cursor.execute("PRAGMA journal_mode = WAL")
    cursor.close()


def build_engine(database_url: str, *, echo: bool = False) -> Engine:
    """Create a configured SQLAlchemy Engine supporting both SQLite and PostgreSQL."""
    if database_url.startswith("sqlite:///") and database_url != "sqlite:///:memory:":
        file_part = database_url.removeprefix("sqlite:///")
        Path(file_part).parent.mkdir(parents=True, exist_ok=True)

    connect_args: dict[str, Any] = {}
    engine_kwargs: dict[str, Any] = {"echo": echo, "future": True}

    if database_url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
        if database_url in ("sqlite://", "sqlite:///:memory:"):
            engine_kwargs["poolclass"] = StaticPool

    engine = create_engine(database_url, connect_args=connect_args, **engine_kwargs)

    if database_url.startswith("sqlite"):
        event.listen(engine, "connect", _configure_sqlite_connection)

    return engine


def init_fts5_if_sqlite(engine: Engine) -> None:
    """Initialize SQLite FTS5 lexical search index over EvidenceSpan and AssertionRevision."""
    if engine.dialect.name != "sqlite":
        return
    with engine.begin() as conn:
        conn.execute(
            text(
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
        )


def init_postgres_search_if_postgresql(engine: Engine) -> None:
    """Enable pg_trgm and provision GIN trigram + English FTS indexes on PostgreSQL."""
    if engine.dialect.name != "postgresql":
        return
    with engine.begin() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
        existing_tables = set(inspect(conn).get_table_names())
        for _idx_name, table_name, ddl in POSTGRES_SEARCH_INDEX_SPECS:
            if table_name in existing_tables:
                conn.execute(text(ddl))


def build_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Return a configured SQLAlchemy sessionmaker."""
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def session_scope(session_factory: sessionmaker[Session]) -> Generator[Session, None, None]:
    """Yield a managed transactional session."""
    session = session_factory()
    try:
        yield session
    finally:
        session.close()
