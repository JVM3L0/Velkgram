"""Display helpers of the offers API: prices in pt-BR, safe links and the picture route."""

from velkgram.offers.domain.channel_page import is_telegram_cdn_url
from velkgram.offers.domain.urls import is_safe_https_url, is_safe_url
from velkgram.offers.ports.queries import OfferCard

SQLITE_MAX_INT = 2**63 - 1  # larger ints overflow SQLite bindings


def brl(cents: int | None) -> str:
    """Format integer cents as "R$ 1.299,90"; None as the unknown-price text."""
    if cents is None:
        return "preço não identificado"
    reais, rest = divmod(cents, 100)
    return f"R$ {reais:,}".replace(",", ".") + f",{rest:02d}"


def safe_href(url: str | None) -> str | None:
    """The URL only when its scheme is http or https (never javascript:, tg:, data:)."""
    return url if is_safe_url(url) else None


def card_image(card: OfferCard) -> str | None:
    """A post picture goes through `/img`, which keeps a copy: Telegram's own link expires."""
    if is_telegram_cdn_url(card.image_url):
        return f"/img/{card.channel_id}/{card.message_id}"
    return card.image_url if is_safe_https_url(card.image_url) else None
