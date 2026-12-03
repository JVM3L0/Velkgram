"""Alembic environment: online only, on the engine handed in by `upgrade_head`."""

from alembic import context

config = context.config
engine = config.attributes.get("engine")
if engine is None:
    raise RuntimeError("run migrations through velkgram.shared.migrate.upgrade_head")

with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=None)
    with context.begin_transaction():
        context.run_migrations()
