from alembic import context
from sqlalchemy import create_engine

from low_and_slow_be.core.config import get_settings
from low_and_slow_be.core.logging import configure_logging
from low_and_slow_be.models import metadata as target_metadata

config = context.config

# The alembic CLI configures no logging, so its INFO lines ("Running upgrade ...") would be
# dropped. Tests pass their own connection and keep the logging pytest set up.
if config.attributes.get("connection") is None:
    configure_logging(get_settings())


def run_migrations_offline() -> None:
    context.configure(
        url=get_settings().database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connection = config.attributes.get("connection")
    if connection is not None:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()
        return

    engine = create_engine(get_settings().database_url)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
