"""State versions on Postgres: the counters the change signal polls."""

from sqlalchemy import Connection
from sqlalchemy.dialects.postgresql import insert

from velkgram.shared.adapters.postgres.tables import state_versions


def bump_version(conn: Connection, name: str) -> int:
    """Increment and return the version of `name`. Call inside the caller's transaction."""
    stmt = insert(state_versions).values(name=name, version=1)
    stmt = stmt.on_conflict_do_update(
        index_elements=[state_versions.c.name],
        set_={"version": state_versions.c.version + 1},
    ).returning(state_versions.c.version)
    return int(conn.execute(stmt).scalar_one())


def read_versions(conn: Connection) -> dict[str, int]:
    rows = conn.execute(state_versions.select())
    return {str(r.name): int(r.version) for r in rows}
