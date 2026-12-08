"""Alembic migration environment hooked to sonderance.config and sonderance.kernel.models."""

from __future__ import annotations

from logging.config import fileConfig

from alembic import context

from sonderance.config import get_settings
from sonderance.kernel import models as _models  # noqa: F401
from sonderance.kernel.db import Base, build_engine

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def get_url() -> str:
    url_override = config.get_main_option("sqlalchemy.url")
    if url_override and url_override != "sqlite:///./var/sonderance.sqlite":
        return url_override
    return get_settings().database_url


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
    url = get_url()
    connectable = build_engine(url)
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            render_as_batch=url.startswith("sqlite"),
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
