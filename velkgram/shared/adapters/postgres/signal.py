"""ChangeSignal that polls `state_versions` on Postgres."""

from sqlalchemy import Engine

from velkgram.shared.adapters.postgres.versions import read_versions


class PostgresChangeSignal:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine
        # Seeded now: the starting state is not a change (startup reloads everything itself).
        self._seen: dict[str, int] = self._read()

    def _read(self) -> dict[str, int]:
        with self._engine.connect() as conn:
            return read_versions(conn)

    async def changed(self) -> dict[str, int]:
        current = self._read()
        diff = {n: v for n, v in current.items() if self._seen.get(n) != v}
        self._seen = current
        return diff
