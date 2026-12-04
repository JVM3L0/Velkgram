"""Same-product matching across stores: peers for the cards and the product-page history."""

from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import Engine, bindparam, text

from velkgram.offers.adapters.postgres.query_sql import OFFER_PRICE_COLUMNS, row_price
from velkgram.offers.adapters.postgres.repository import PostgresOfferRepository
from velkgram.offers.domain.models import Offer, OfferKind
from velkgram.offers.domain.product_match import compatible, signature, specific_codes
from velkgram.offers.ports.queries import SameProduct, StorePrice

# A code carried by more offers than this names a chip or a family, not a model (RTX5060 is on
# dozens of different cards), so it never links two offers.
RARE_MAX_OFFERS = 20
PEER_DAYS = 14
PEERS_SHOWN = 3


class SameProductQueries:
    """Mixin of `PostgresOfferQueries`: reads through the engine and repository it provides."""

    _engine: Engine
    _repo: PostgresOfferRepository

    def _code_frequencies(self, codes: Sequence[str]) -> dict[str, int]:
        if not codes:
            return {}
        stmt = text(
            "SELECT c.code, COUNT(DISTINCT o.store || '|' || lower(o.title)) FROM offer_codes c "
            "JOIN offers o ON o.channel_id = c.channel_id AND o.message_id = c.message_id "
            "WHERE c.code IN :codes AND o.kind = 'product' AND NOT o.deleted "
            "AND o.store IS NOT NULL GROUP BY c.code"
        ).bindparams(bindparam("codes", expanding=True))
        with self._engine.connect() as conn:
            return {str(r[0]): int(r[1]) for r in conn.execute(stmt, {"codes": list(codes)})}

    def _linked(self, base: Offer, since: datetime | None) -> list[StorePrice]:
        """Priced offers of the same product (any store, the base itself included), oldest first.

        Candidates share a rare model code with the base; the title vetoes (brand, capacity, size,
        kit, variant code) then drop what is provably another product.
        """
        return self._linked_many([base], since)[(base.channel_id, base.message_id)]

    def _linked_many(
        self, bases: Sequence[Offer], since: datetime | None
    ) -> dict[tuple[int, int], list[StorePrice]]:
        """`_linked` for many offers in four statements, whatever their number.

        One statement per offer made a page of cards cost 80+ round trips, which a database
        one network hop away turns into hundreds of milliseconds.
        """
        sigs = {(b.channel_id, b.message_id): signature(b.title) for b in bases}
        frequency = self._code_frequencies(sorted({c for s in sigs.values() for c in s.codes}))
        rare = {
            key: [c for c in sorted(sig.codes) if 0 < frequency.get(c, 0) <= RARE_MAX_OFFERS]
            for key, sig in sigs.items()
        }
        by_code = self._offers_by_code(sorted({c for codes in rare.values() for c in codes}), since)
        by_link = self._offers_by_link(sorted({b.main_link for b in bases if b.main_link}), since)
        candidate_sigs: dict[str, Any] = {}  # the same candidate meets many bases: parse once
        out: dict[tuple[int, int], list[StorePrice]] = {}
        for base in bases:
            key = (base.channel_id, base.message_id)
            sig = sigs[key]
            found: dict[tuple[int, int], StorePrice] = {}
            for code in rare[key]:
                for o in by_code.get(code, ()):
                    other = candidate_sigs.get(o.title)
                    if other is None:
                        other = candidate_sigs[o.title] = signature(o.title)
                    if compatible(sig, other) and specific_codes(
                        sig, other, frequency, RARE_MAX_OFFERS
                    ):
                        found.setdefault((o.channel_id, o.message_id), o)
            for o in by_link.get(base.main_link or "", ()):
                found.setdefault((o.channel_id, o.message_id), o)
            own = self._as_store_price(base)
            if own is not None and (since is None or base.posted_at >= since):
                found.setdefault(key, own)
            out[key] = sorted(
                found.values(), key=lambda o: (o.posted_at, o.channel_id, o.message_id)
            )
        return out

    @staticmethod
    def _as_store_price(o: Offer) -> StorePrice | None:
        if o.price_cents is None or o.store is None or o.deleted or o.kind is not OfferKind.product:
            return None
        return StorePrice(
            o.store, o.price_cents, o.posted_at, o.channel_id, o.message_id, o.title, o.main_link
        )

    def _offers_by_link(
        self, urls: Sequence[str], since: datetime | None
    ) -> dict[str, list[StorePrice]]:
        """Offers whose link the enricher resolved to the same product id in the same store."""
        if not urls:
            return {}
        window = "AND o.posted_at >= :since " if since is not None else ""
        stmt = text(
            f"SELECT DISTINCT me.url AS src, {OFFER_PRICE_COLUMNS} FROM product_links me "
            "JOIN product_links p ON p.store = me.store AND p.product_id = me.product_id "
            "AND p.kind = 'product' "
            "JOIN offers o ON o.main_link = p.url "
            "WHERE me.url IN :urls AND me.kind = 'product' AND me.product_id IS NOT NULL "
            "AND o.kind = 'product' AND NOT o.deleted AND o.price_cents IS NOT NULL "
            f"AND o.store IS NOT NULL AND o.origin_message_id IS NULL {window}"
        ).bindparams(bindparam("urls", expanding=True))
        params: dict[str, object] = {"urls": list(urls)}
        if since is not None:
            params["since"] = since
        grouped: dict[str, list[StorePrice]] = {}
        with self._engine.connect() as conn:
            for r in conn.execute(stmt, params):
                grouped.setdefault(str(r.src), []).append(row_price(r))
        return grouped

    def _offers_by_code(
        self, codes: Sequence[str], since: datetime | None
    ) -> dict[str, list[StorePrice]]:
        """Offers carrying each of `codes`, keyed by code."""
        if not codes:
            return {}
        window = "AND o.posted_at >= :since " if since is not None else ""
        stmt = text(
            f"SELECT DISTINCT c.code AS code, {OFFER_PRICE_COLUMNS} FROM offer_codes c "
            "JOIN offers o ON o.channel_id = c.channel_id AND o.message_id = c.message_id "
            "WHERE c.code IN :codes AND o.kind = 'product' AND NOT o.deleted "
            "AND o.price_cents IS NOT NULL AND o.store IS NOT NULL "
            f"AND o.origin_message_id IS NULL {window}"
        ).bindparams(bindparam("codes", expanding=True))
        params: dict[str, object] = {"codes": list(codes)}
        if since is not None:
            params["since"] = since
        grouped: dict[str, list[StorePrice]] = {}
        with self._engine.connect() as conn:
            for r in conn.execute(stmt, params):
                grouped.setdefault(str(r.code), []).append(row_price(r))
        return grouped

    def peers(
        self, keys: Sequence[tuple[int, int]], now: datetime
    ) -> dict[tuple[int, int], tuple[StorePrice, ...]]:
        since = now - timedelta(days=PEER_DAYS)
        bases = {
            (o.channel_id, o.message_id): o
            for o in self._repo.get_many(keys)
            if o.kind is OfferKind.product and o.store is not None
        }
        linked = self._linked_many(list(bases.values()), since)
        out: dict[tuple[int, int], tuple[StorePrice, ...]] = {}
        for key in keys:
            base = bases.get(key)
            if base is None:
                continue
            latest: dict[str, StorePrice] = {}
            for offer in linked[key]:  # oldest first: a newer price replaces
                if offer.store != base.store:
                    latest[offer.store] = offer
            if latest:
                ranked = sorted(latest.values(), key=lambda o: (o.price_cents, o.store))
                out[key] = tuple(ranked[:PEERS_SHOWN])
        return out

    def same_product(self, channel_id: int, message_id: int) -> SameProduct | None:
        base = self._repo.get(channel_id, message_id)
        if base is None or base.kind is not OfferKind.product:
            return None
        return SameProduct(base.title, base.store, tuple(self._linked(base, None)))
