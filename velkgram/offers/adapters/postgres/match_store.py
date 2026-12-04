"""Offer matches, the wish-level price reads and retro runs of the Postgres offer repository."""

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import (
    ColumnElement,
    Engine,
    Row,
    and_,
    case,
    delete,
    false,
    func,
    select,
)
from sqlalchemy.dialects.postgresql import insert as pg_insert

from velkgram.offers.adapters.postgres.tables import (
    offer_matches,
    offers,
    product_links,
    retro_runs,
)
from velkgram.offers.domain.dominant import dominant_from_counts
from velkgram.offers.domain.models import (
    MatchSource,
    OfferMatch,
    RetroRun,
    RetroStatus,
)

_MIN_INT = -(2**63)
_MATCH_CHUNK = 5000  # 7 parameters per row
_pl = product_links


def other_product(dominant: tuple[str, str]) -> ColumnElement[bool]:
    """A link whose product key differs from the dominant (store, product_id).

    Needs `product_links` joined; unkeyed links are never "other".
    """
    return and_(
        _pl.c.store.is_not(None),
        _pl.c.product_id.is_not(None),
        (_pl.c.store != dominant[0]) | (_pl.c.product_id != dominant[1]),
    )


def _to_run(row: Row) -> RetroRun:
    return RetroRun(
        wish_id=int(row.wish_id),
        fingerprint=str(row.fingerprint),
        status=RetroStatus(row.status),
        started_at=row.started_at,
        finished_at=row.finished_at,
        error=row.error,
    )


def _match_values(m: OfferMatch) -> dict[str, object]:
    return {
        "wish_id": m.wish_id,
        "channel_id": m.channel_id,
        "message_id": m.message_id,
        "price_cents": m.price_cents,
        "posted_at": m.posted_at,
        "source": MatchSource(m.source).value,
        "matched_at": m.matched_at,
    }


class OfferMatchStore:
    """Mixin of `PostgresOfferRepository`: uses the engine it provides."""

    _engine: Engine

    def add_match(self, m: OfferMatch) -> bool:
        stmt = (
            pg_insert(offer_matches)
            .values(**_match_values(m))
            .on_conflict_do_nothing()
            .returning(offer_matches.c.wish_id)
        )
        with self._engine.begin() as conn:
            return conn.execute(stmt).first() is not None

    def add_matches(self, ms: Sequence[OfferMatch]) -> int:
        if not ms:
            return 0
        added = 0
        with self._engine.begin() as conn:
            # Postgres allows 65,535 bind parameters per statement: stay well under it.
            for start in range(0, len(ms), _MATCH_CHUNK):
                stmt = (
                    pg_insert(offer_matches)
                    .values([_match_values(m) for m in ms[start : start + _MATCH_CHUNK]])
                    .on_conflict_do_nothing()
                    .returning(offer_matches.c.wish_id)
                )
                added += len(conn.execute(stmt).all())
        return added

    def delete_offer_matches(self, channel_id: int, message_id: int) -> int:
        stmt = delete(offer_matches).where(
            offer_matches.c.channel_id == channel_id, offer_matches.c.message_id == message_id
        )
        with self._engine.begin() as conn:
            return conn.execute(stmt).rowcount

    def delete_matches(self, wish_id: int, since: datetime | None) -> int:
        stmt = delete(offer_matches).where(offer_matches.c.wish_id == wish_id)
        if since is not None:
            stmt = stmt.where(offer_matches.c.posted_at >= since)
        with self._engine.begin() as conn:
            return conn.execute(stmt).rowcount

    def priced_points(
        self, wish_id: int, dominant: tuple[str, str] | None = None
    ) -> list[tuple[datetime, int | None]]:
        other = false() if dominant is None else other_product(dominant)
        price = case(
            (
                and_(func.coalesce(offers.c.comparable, True).is_(True), ~other),
                offer_matches.c.price_cents,
            ),
            else_=None,
        ).label("price_cents")
        m = offer_matches
        stmt = (
            select(m.c.posted_at, price)
            .select_from(
                m.outerjoin(
                    offers,
                    and_(
                        offers.c.channel_id == m.c.channel_id, offers.c.message_id == m.c.message_id
                    ),
                ).outerjoin(_pl, _pl.c.url == offers.c.main_link)
            )
            .where(m.c.wish_id == wish_id)
            .order_by(m.c.posted_at, m.c.channel_id, m.c.message_id)
        )
        with self._engine.connect() as conn:
            return [(r.posted_at, r.price_cents) for r in conn.execute(stmt)]

    def dominant_key(self, wish_id: int) -> tuple[str, str] | None:
        return self.dominant_keys([wish_id])[wish_id]

    def dominant_keys(self, wish_ids: Sequence[int]) -> dict[int, tuple[str, str] | None]:
        """Dominant (store, product_id) per wish, from one GROUP BY over their matches."""
        counts: dict[int, list[tuple[tuple[str, str], int]]] = {w: [] for w in wish_ids}
        if wish_ids:
            m = offer_matches
            stmt = (
                select(m.c.wish_id, _pl.c.store, _pl.c.product_id, func.count().label("n"))
                .select_from(
                    m.join(
                        offers,
                        and_(
                            offers.c.channel_id == m.c.channel_id,
                            offers.c.message_id == m.c.message_id,
                        ),
                    ).join(_pl, _pl.c.url == offers.c.main_link)
                )
                .where(
                    m.c.wish_id.in_(wish_ids),
                    m.c.price_cents.is_not(None),
                    offers.c.comparable.is_(True),
                    _pl.c.store.is_not(None),
                    _pl.c.product_id.is_not(None),
                )
                .group_by(m.c.wish_id, _pl.c.store, _pl.c.product_id)
            )
            with self._engine.connect() as conn:
                for r in conn.execute(stmt):
                    counts[int(r.wish_id)].append(((str(r.store), str(r.product_id)), int(r.n)))
        return {w: dominant_from_counts(c, sum(n for _, n in c)) for w, c in counts.items()}

    def get_retro_run(self, wish_id: int) -> RetroRun | None:
        with self._engine.connect() as conn:
            row = conn.execute(select(retro_runs).where(retro_runs.c.wish_id == wish_id)).first()
        return _to_run(row) if row is not None else None

    def save_retro_run(self, r: RetroRun) -> None:
        ins = pg_insert(retro_runs).values(
            wish_id=r.wish_id,
            fingerprint=r.fingerprint,
            status=RetroStatus(r.status).value,
            started_at=r.started_at,
            finished_at=r.finished_at,
            error=r.error,
        )
        stmt = ins.on_conflict_do_update(
            index_elements=[retro_runs.c.wish_id],
            set_={
                name: ins.excluded[name]
                for name in ("fingerprint", "status", "started_at", "finished_at", "error")
            },
        )
        with self._engine.begin() as conn:
            conn.execute(stmt)

    def list_retro_runs(self) -> list[RetroRun]:
        with self._engine.connect() as conn:
            return [
                _to_run(r) for r in conn.execute(select(retro_runs).order_by(retro_runs.c.wish_id))
            ]

    def delete_wish_data(self, wish_id: int) -> None:
        with self._engine.begin() as conn:
            conn.execute(delete(offer_matches).where(offer_matches.c.wish_id == wish_id))
            conn.execute(delete(retro_runs).where(retro_runs.c.wish_id == wish_id))

    def delete_retro_run(self, wish_id: int) -> None:
        with self._engine.begin() as conn:
            conn.execute(delete(retro_runs).where(retro_runs.c.wish_id == wish_id))
