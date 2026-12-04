"""Maps an `OfferCard` to its JSON model: the one place a card's public shape is decided."""

from velkgram.offers.api.schemas import CouponTierOut, OfferCardOut, PeerOut
from velkgram.offers.domain.coupon import coupon_title
from velkgram.offers.domain.models import OfferKind
from velkgram.offers.domain.title import STORE_TITLES
from velkgram.offers.ports.queries import OfferCard, StorePrice
from velkgram.offers.web.format import card_image, safe_href


def card_out(
    card: OfferCard,
    names: dict[int, str],
    store_counts: dict[str, int],
    peers: tuple[StorePrice, ...] = (),
) -> OfferCardOut:
    is_coupon = card.kind is OfferKind.coupon
    return OfferCardOut(
        channel_id=str(card.channel_id),
        message_id=str(card.message_id),
        channel_name=names.get(card.channel_id),
        posted_at=card.posted_at,
        kind="coupon" if is_coupon else "product",
        # A coupon's title is cleaned as on the old pages: no discount phrase, no "Cupom <Loja>".
        title=coupon_title(card.title) if is_coupon else card.title,
        price_cents=card.price_cents,
        store=card.store,
        store_name=STORE_TITLES.get(card.store, card.store) if card.store else None,
        link=safe_href(card.main_link),
        product_url=safe_href(card.product_url),
        image_url=card_image(card),
        sold_out=card.sold_out,
        deleted=card.deleted,
        comparable=card.comparable,
        repost_count=card.repost_count,
        seen_channels=[names[c] for c in card.seen_channel_ids if c in names],
        store_coupons=0 if is_coupon else store_counts.get(card.store or "", 0),
        peers=[
            PeerOut(
                store=p.store,
                store_name=STORE_TITLES.get(p.store, p.store),
                price_cents=p.price_cents,
                cheaper=card.price_cents is not None and p.price_cents < card.price_cents,
            )
            for p in peers
        ],
        coupons=list(card.coupons),
        coupon_discount=card.coupon_discount,
        coupon_min_cents=card.coupon_min_cents,
        coupon_scope=card.coupon_scope,
        coupon_tiers=[
            CouponTierOut(
                discount=t.discount,
                min_cents=t.min_cents,
                cap_cents=t.cap_cents,
                codes=list(t.codes),
            )
            for t in card.coupon_tiers
        ],
        redeem_link=safe_href(card.redeem_link),
        cart_link=safe_href(card.cart_link),
        text=card.text,
    )
