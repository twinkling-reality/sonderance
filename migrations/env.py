"""Alembic migration environment hooked to sonderance.config and sonderance.kernel.models."""

from __future__ import annotations

import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import Connection, text

from sonderance.config import Settings
from sonderance.kernel import models as _models  # noqa: F401
from sonderance.kernel.db import Base, build_engine

config = context.config
if config.config_file_name is not None and config.attributes.get("configure_logger", True):
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata
_DEFAULT_INI_SQLITE_URL = "sqlite:///./var/sonderance.sqlite"


def get_url() -> str:
    attr_url = config.attributes.get("sqlalchemy.url")
    if isinstance(attr_url, str) and attr_url.strip():
        return attr_url.strip()

    env_url = os.environ.get("SONDERANCE_DATABASE_URL", "").strip()
    if env_url:
        return env_url

    url_override = config.get_main_option("sqlalchemy.url")
    if url_override and url_override != _DEFAULT_INI_SQLITE_URL:
        return url_override

    return Settings().database_url


def _run_migrations_on_connection(connection: Connection) -> None:
    is_sqlite = connection.dialect.name == "sqlite"
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        render_as_batch=is_sqlite,
    )
    with context.begin_transaction():
        if connection.dialect.name == "postgresql":
            connection.execute(
                text(
                    "CREATE TABLE IF NOT EXISTS alembic_version ("
                    "version_num VARCHAR(128) NOT NULL "
                    "CONSTRAINT alembic_version_pkc PRIMARY KEY)"
                )
            )
            connection.execute(
                text("ALTER TABLE alembic_version ALTER COLUMN version_num TYPE VARCHAR(128)")
            )
        context.run_migrations()


def run_migrations_offline() -> None:
    url = get_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=url.startswith("sqlite"),
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    injected_conn = config.attributes.get("connection")
    if isinstance(injected_conn, Connection):
        _run_migrations_on_connection(injected_conn)
        return

    url = get_url()
    connectable = build_engine(url)
    try:
        with connectable.connect() as connection:
            _run_migrations_on_connection(connection)
            connection.commit()
    finally:
        connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
