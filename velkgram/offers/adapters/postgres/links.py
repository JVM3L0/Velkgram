"""Postgres link repository. Every write is its own short transaction."""

from datetime import UTC, datetime

from sqlalchemy import ColumnElement, Engine, Row, and_, exists, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert

from velkgram.offers.adapters.postgres.tables import link_enrich_state as les
from velkgram.offers.adapters.postgres.tables import offers
from velkgram.offers.adapters.postgres.tables import product_links as pl
from velkgram.offers.domain.urls import host_of
from velkgram.offers.ports.links import EnrichHeartbeat, LinkRow


def _to_row(r: Row) -> LinkRow:
    return LinkRow(
        id=int(r.id),
        url=r.url,
        host=r.host,
        offer_posted_at=r.offer_posted_at,
        created_at=r.created_at,
        final_url=r.final_url,
        final_host=r.final_host,
        store=r.store,
        product_id=r.product_id,
        title=r.title,
        image_url=r.image_url,
        page_price_cents=r.page_price_cents,
        kind=r.kind,
        status=r.status,
        attempts=int(r.attempts),
        blocks=int(r.blocks),
        next_try_at=r.next_try_at,
        fetched_at=r.fetched_at,
    )


def _due(now: datetime) -> ColumnElement[bool]:
    return or_(
        and_(pl.c.status == "pending", or_(pl.c.next_try_at.is_(None), pl.c.next_try_at <= now)),
        and_(pl.c.status == "blocked", pl.c.next_try_at <= now, pl.c.blocks < 2),
    )


def _live() -> ColumnElement[bool]:
    return exists(
        select(1).where(offers.c.main_link == pl.c.url, offers.c.deleted.is_(False)).correlate(pl)
    )


def _not_paused(hosts: frozenset[str]) -> list[ColumnElement[bool]]:
    if not hosts:
        return []
    paused = sorted(hosts)
    return [
        pl.c.host.not_in(paused),
        or_(pl.c.final_host.is_(None), pl.c.final_host.not_in(paused)),
    ]


class PostgresLinkRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def discover(self, limit: int = 50) -> int:
        newest = func.max(offers.c.posted_at).label("newest")
        known = exists(select(1).where(pl.c.url == offers.c.main_link)).correlate(offers)
        scan = (
            select(offers.c.main_link.label("url"), newest)
            .where(offers.c.main_link.is_not(None), offers.c.deleted.is_(False), ~known)
            .group_by(offers.c.main_link)
            .order_by(newest.desc())
            .limit(limit)
        )
        with self._engine.begin() as conn:
            found = conn.execute(scan).all()
            if not found:
                return 0
            now = datetime.now(UTC)
            stmt = (
                insert(pl)
                .values(
                    [
                        {
                            "url": str(r.url),
                            "host": host_of(str(r.url)),
                            "offer_posted_at": r.newest,
                            "created_at": now,
                        }
                        for r in found
                    ]
                )
                .on_conflict_do_nothing()
                .returning(pl.c.id)
            )
            return len(conn.execute(stmt).all())

    def next_due(self, now: datetime, paused_hosts: frozenset[str]) -> LinkRow | None:
        stmt = (
            select(pl)
            .where(_due(now), _live(), *_not_paused(paused_hosts))
            .order_by(pl.c.offer_posted_at.desc(), pl.c.id)
            .limit(1)
        )
        with self._engine.connect() as conn:
            row = conn.execute(stmt).first()
        return _to_row(row) if row is not None else None

    def earliest_next_try(self, now: datetime, paused_hosts: frozenset[str]) -> datetime | None:
        stmt = select(func.min(func.coalesce(pl.c.next_try_at, now))).where(
            or_(pl.c.status == "pending", and_(pl.c.status == "blocked", pl.c.blocks < 2)),
            _live(),
            *_not_paused(paused_hosts),
        )
        with self._engine.connect() as conn:
            return conn.execute(stmt).scalar_one()

    def known_product(self, store: str, product_id: str) -> tuple[str | None, str | None] | None:
        stmt = (
            select(pl.c.title, pl.c.image_url)
            .where(
                pl.c.store == store,
                pl.c.product_id == product_id,
                pl.c.status == "done",
                pl.c.title.is_not(None),
            )
            .order_by(pl.c.id)
            .limit(1)
        )
        with self._engine.connect() as conn:
            row = conn.execute(stmt).first()
        return (row.title, row.image_url) if row is not None else None

    def save(self, row: LinkRow, *, fix_store: bool) -> int:
        final_host = host_of(row.final_url) if row.final_url else None
        stmt = (
            update(pl)
            .where(pl.c.url == row.url)
            .values(
                final_url=row.final_url,
                final_host=final_host,
                store=row.store,
                product_id=row.product_id,
                title=row.title,
                image_url=row.image_url,
                page_price_cents=row.page_price_cents,
                kind=row.kind,
                status=row.status,
                attempts=row.attempts,
                blocks=row.blocks,
                next_try_at=row.next_try_at,
                fetched_at=row.fetched_at,
            )
        )
        with self._engine.begin() as conn:
            conn.execute(stmt)
            if not (fix_store and row.store):
                return 0
            # updated_at stays put: the feed's "N novas" must not count a store fix as new.
            fix = (
                update(offers)
                .where(offers.c.main_link == row.url, offers.c.store.is_(None))
                .values(store=row.store)
            )
            return conn.execute(fix).rowcount

    def write_heartbeat(self, now: datetime) -> None:
        with self._engine.begin() as conn:
            counts = {
                str(r[0]): int(r[1])
                for r in conn.execute(select(pl.c.status, func.count()).group_by(pl.c.status))
            }
            ins = insert(les).values(
                id=1,
                last_run_at=now,
                pending=counts.get("pending", 0),
                done=counts.get("done", 0),
                failed=counts.get("failed", 0),
                blocked=counts.get("blocked", 0),
            )
            conn.execute(
                ins.on_conflict_do_update(
                    index_elements=[les.c.id],
                    set_={
                        name: ins.excluded[name]
                        for name in ("last_run_at", "pending", "done", "failed", "blocked")
                    },
                )
            )

    def heartbeat(self) -> EnrichHeartbeat | None:
        with self._engine.connect() as conn:
            row = conn.execute(select(les).where(les.c.id == 1)).first()
        if row is None or row.last_run_at is None:
            return None
        return EnrichHeartbeat(
            row.last_run_at, int(row.pending), int(row.done), int(row.failed), int(row.blocked)
        )
