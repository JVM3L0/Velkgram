"""Postgres offer repository. Datetimes are `timestamptz`."""

import json
from collections.abc import Iterator, Sequence
from dataclasses import replace
from datetime import datetime

from sqlalchemy import (
    Engine,
    Row,
    delete,
    func,
    literal,
    select,
    tuple_,
    update,
)
from sqlalchemy.dialects.postgresql import insert as pg_insert

from velkgram.offers.adapters.postgres.match_store import OfferMatchStore
from velkgram.offers.adapters.postgres.tables import (
    offer_codes,
    offers,
    product_links,
)
from velkgram.offers.domain.models import (
    CouponTier,
    Offer,
    OfferKind,
    OfferText,
)
from velkgram.offers.domain.product_match import model_codes
from velkgram.offers.domain.product_url import real_product_url
from velkgram.shared.adapters.postgres.types import CleanText, strip_nul

_MIN_INT = -(2**63)
_pl = product_links


# A btree entry cannot exceed about 2.7 KB, and `main_link` is indexed: a longer link would make
# the whole upsert fail. Such a link is not a product page worth following; it is stored as None.
MAX_INDEXED_LINK_BYTES = 2000


def index_safe_link(link: str | None) -> str | None:
    if link is None or len(link.encode()) > MAX_INDEXED_LINK_BYTES:
        return None
    return link


def encode_tiers(tiers: Sequence[CouponTier]) -> str | None:
    return (
        json.dumps([[t.discount, t.min_cents, t.cap_cents, list(t.codes)] for t in tiers])
        if tiers
        else None
    )


def decode_tiers(raw: str | None) -> tuple[CouponTier, ...]:
    if not raw:
        return ()
    return tuple(
        CouponTier(
            str(d), None if m is None else int(m), None if cap is None else int(cap), tuple(codes)
        )
        for d, m, cap, codes in json.loads(raw)
    )


def to_offer(row: Row) -> Offer:
    return Offer(
        channel_id=int(row.channel_id),
        message_id=int(row.message_id),
        posted_at=row.posted_at,
        title=str(row.title),
        price_cents=row.price_cents,
        store=row.store,
        main_link=row.main_link,
        has_photo=row.has_photo,
        text=row.text,
        norm_text=row.norm_text,
        origin_channel_id=row.origin_channel_id,
        origin_message_id=row.origin_message_id,
        sold_out=row.sold_out,
        deleted=row.deleted,
        updated_at=row.updated_at,
        comparable=row.comparable,
        kind=OfferKind(row.kind),
        coupons=tuple(row.coupons) if row.coupons else (),
        coupon_discount=row.coupon_discount,
        coupon_min_cents=row.coupon_min_cents,
        coupon_scope=row.coupon_scope,
        redeem_link=row.redeem_link,
        cart_link=row.cart_link,
        coupon_tiers=decode_tiers(row.coupon_tiers),
    )


OFFER_COLUMNS = (
    offers.c.channel_id,
    offers.c.message_id,
    offers.c.posted_at,
    offers.c.title,
    offers.c.price_cents,
    offers.c.store,
    offers.c.main_link,
    offers.c.has_photo,
    offers.c.text,
    offers.c.norm_text,
    offers.c.origin_channel_id,
    offers.c.origin_message_id,
    offers.c.sold_out,
    offers.c.deleted,
    offers.c.updated_at,
    offers.c.comparable,
    offers.c.kind,
    offers.c.coupons,
    offers.c.coupon_discount,
    offers.c.coupon_min_cents,
    offers.c.coupon_scope,
    offers.c.redeem_link,
    offers.c.cart_link,
    offers.c.coupon_tiers,
)


class PostgresOfferRepository(OfferMatchStore):
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def upsert(self, o: Offer) -> None:
        o = replace(o, main_link=index_safe_link(o.main_link))
        # No store given: fall back to the one its link was enriched with.
        link_store = (
            select(_pl.c.store).where(_pl.c.url == o.main_link).scalar_subquery()
            if o.main_link is not None
            else None
        )
        values = {
            "channel_id": o.channel_id,
            "message_id": o.message_id,
            "posted_at": o.posted_at,
            "title": o.title,
            "price_cents": o.price_cents,
            "store": func.coalesce(literal(o.store, CleanText), link_store)
            if link_store is not None
            else o.store,
            "main_link": o.main_link,
            "has_photo": o.has_photo,
            "text": o.text,
            "norm_text": o.norm_text,
            "origin_channel_id": o.origin_channel_id,
            "origin_message_id": o.origin_message_id,
            "sold_out": o.sold_out,
            "deleted": o.deleted,
            "updated_at": o.updated_at,
            "comparable": o.comparable,
            "kind": OfferKind(o.kind).value,
            "coupons": [strip_nul(c) for c in o.coupons] if o.coupons else None,
            "coupon_discount": o.coupon_discount,
            "coupon_min_cents": o.coupon_min_cents,
            "coupon_scope": o.coupon_scope,
            "redeem_link": o.redeem_link,
            "cart_link": o.cart_link,
            "coupon_tiers": encode_tiers(o.coupon_tiers),
        }
        ins = pg_insert(offers).values(**values)
        update_cols = {
            name: ins.excluded[name] for name in values if name not in ("channel_id", "message_id")
        }
        upsert = ins.on_conflict_do_update(
            index_elements=[offers.c.channel_id, offers.c.message_id], set_=update_cols
        )
        with self._engine.begin() as conn:
            conn.execute(upsert)
            key = (offer_codes.c.channel_id == o.channel_id) & (
                offer_codes.c.message_id == o.message_id
            )
            conn.execute(delete(offer_codes).where(key))
            if OfferKind(o.kind) is OfferKind.product:
                codes = sorted(model_codes(o.title))
                if codes:
                    conn.execute(
                        pg_insert(offer_codes)
                        .values(
                            [
                                {"channel_id": o.channel_id, "message_id": o.message_id, "code": c}
                                for c in codes
                            ]
                        )
                        .on_conflict_do_nothing()
                    )

    def get(self, channel_id: int, message_id: int) -> Offer | None:
        stmt = select(*OFFER_COLUMNS).where(
            offers.c.channel_id == channel_id, offers.c.message_id == message_id
        )
        with self._engine.connect() as conn:
            row = conn.execute(stmt).first()
        return to_offer(row) if row is not None else None

    def get_many(self, keys: Sequence[tuple[int, int]]) -> list[Offer]:
        """The stored offers among `keys` (channel_id, message_id), in one statement."""
        if not keys:
            return []
        stmt = select(*OFFER_COLUMNS).where(
            tuple_(offers.c.channel_id, offers.c.message_id).in_(set(keys))
        )
        with self._engine.connect() as conn:
            return [to_offer(r) for r in conn.execute(stmt)]

    def mark_deleted(self, channel_id: int, message_ids: Sequence[int], at: datetime) -> None:
        if not message_ids:
            return
        stmt = (
            update(offers)
            .where(offers.c.channel_id == channel_id, offers.c.message_id.in_(message_ids))
            .values(deleted=True, updated_at=at)
        )
        with self._engine.begin() as conn:
            conn.execute(stmt)

    def iter_offers_with_text(self, since: datetime, batch_size: int) -> Iterator[list[OfferText]]:
        cursor: tuple[datetime, int, int] = (since, _MIN_INT, _MIN_INT)
        # A fresh keyset query per batch: no read cursor stays open while the caller awaits.
        while True:
            stmt = (
                select(
                    offers.c.channel_id,
                    offers.c.message_id,
                    offers.c.posted_at,
                    offers.c.price_cents,
                    offers.c.norm_text,
                )
                .where(
                    offers.c.norm_text.is_not(None),
                    offers.c.deleted.is_(False),
                    offers.c.kind == "product",
                    tuple_(offers.c.posted_at, offers.c.channel_id, offers.c.message_id)
                    > tuple_(*cursor),
                )
                .order_by(offers.c.posted_at, offers.c.channel_id, offers.c.message_id)
                .limit(batch_size)
            )
            with self._engine.connect() as conn:
                rows = conn.execute(stmt).all()
            if not rows:
                return
            yield [
                OfferText(
                    int(r.channel_id),
                    int(r.message_id),
                    r.posted_at,
                    r.price_cents,
                    str(r.norm_text),
                )
                for r in rows
            ]
            last = rows[-1]
            cursor = (last.posted_at, int(last.channel_id), int(last.message_id))
            if len(rows) < batch_size:
                return

    def recent_store_offers(self, store: str, since: datetime, limit: int = 500) -> list[Offer]:
        stmt = (
            select(*OFFER_COLUMNS)
            .where(
                offers.c.store == store,
                offers.c.kind == "product",
                offers.c.posted_at >= since,
                offers.c.price_cents.is_not(None),
                offers.c.deleted.is_(False),
                offers.c.sold_out.is_(False),
            )
            .order_by(
                offers.c.posted_at.desc(), offers.c.channel_id.desc(), offers.c.message_id.desc()
            )
            .limit(limit)
        )
        with self._engine.connect() as conn:
            return [to_offer(r) for r in conn.execute(stmt)]

    def product_urls(self, main_links: Sequence[str]) -> dict[str, str]:
        if not main_links:
            return {}
        stmt = select(_pl.c.url, _pl.c.store, _pl.c.product_id, _pl.c.kind, _pl.c.final_url).where(
            _pl.c.url.in_(main_links)
        )
        found: dict[str, str] = {}
        with self._engine.connect() as conn:
            for r in conn.execute(stmt):
                url = real_product_url(r.store, r.product_id, r.kind, r.final_url)
                if url is not None:
                    found[str(r.url)] = url
        return found

    def purge_text_before(self, cutoff: datetime) -> int:
        stmt = (
            update(offers)
            .where(offers.c.posted_at < cutoff, offers.c.text.is_not(None))
            .values(text=None, norm_text=None)
        )
        with self._engine.begin() as conn:
            return conn.execute(stmt).rowcount
