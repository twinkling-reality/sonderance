"""Dual-target SQLAlchemy 2.0 database engine (PostgreSQL 16/17 + SQLite 3.45+ parity)."""

from __future__ import annotations

import contextlib
from collections.abc import Generator
from pathlib import Path
from typing import Any

from sqlalchemy import JSON, Engine, create_engine, event, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import StaticPool


class Base(DeclarativeBase):
    """Canonical SQLAlchemy 2.0 declarative base."""


# Portable JSON column: native binary JSONB on PostgreSQL, JSON on SQLite 3.45+
PortableJSON = JSON().with_variant(JSONB(), "postgresql")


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
