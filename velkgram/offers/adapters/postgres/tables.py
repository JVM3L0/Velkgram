"""Tables owned by `offers`."""

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    Computed,
    DateTime,
    Identity,
    Index,
    Integer,
    MetaData,
    PrimaryKeyConstraint,
    Table,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR

from velkgram.shared.adapters.postgres.types import CleanText

metadata = MetaData()

offers = Table(
    "offers",
    metadata,
    Column("id", Integer, Identity(always=False), primary_key=True),
    Column("channel_id", BigInteger, nullable=False),
    Column("message_id", BigInteger, nullable=False),
    Column("posted_at", DateTime(timezone=True), nullable=False),
    Column("title", CleanText, nullable=False),
    Column("price_cents", BigInteger),
    Column("store", CleanText),
    Column("main_link", CleanText),
    Column("has_photo", Boolean, nullable=False),
    Column("text", CleanText),
    Column("norm_text", CleanText),
    Column("origin_channel_id", BigInteger),
    Column("origin_message_id", BigInteger),
    Column("sold_out", Boolean, nullable=False),
    Column("deleted", Boolean, nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("comparable", Boolean, nullable=False, server_default="true"),
    Column("kind", CleanText, nullable=False, server_default="product"),
    Column("coupons", JSONB(none_as_null=True)),  # JSON array of codes
    Column("coupon_discount", CleanText),
    Column("coupon_min_cents", BigInteger),
    Column("coupon_scope", CleanText),
    Column("redeem_link", CleanText),
    Column("cart_link", CleanText),
    Column("coupon_tiers", CleanText),  # JSON [[discount, min_cents, cap_cents, [codes]], ...]
    # Full-text value of title + text (see revision 0008); NULL once the text is purged.
    Column(
        "search",
        TSVECTOR,
        Computed(
            "CASE WHEN text IS NULL THEN NULL ELSE to_tsvector('vg_simple', "
            "regexp_replace(title || ' ' || text, '(\\W|_)+', ' ', 'g')) END",
            persisted=True,
        ),
    ),
    UniqueConstraint("channel_id", "message_id", name="offers_channel_id_message_id_key"),
)
Index("idx_offers_posted_at", offers.c.posted_at.desc())
Index("idx_offers_store_posted_at", offers.c.store, offers.c.posted_at)
Index("idx_offers_origin", offers.c.origin_channel_id, offers.c.origin_message_id)
# Keyset paging orders by (posted_at, channel_id, message_id): all three in the index, so a page
# is a range read with no sort even when many rows share one posted_at.
Index(
    "idx_offers_kind_feed",
    offers.c.kind,
    offers.c.posted_at.desc(),
    offers.c.channel_id.desc(),
    offers.c.message_id.desc(),
)
Index(
    "idx_offers_store_kind_feed",
    offers.c.store,
    offers.c.kind,
    offers.c.posted_at.desc(),
    offers.c.channel_id.desc(),
    offers.c.message_id.desc(),
)
# Feed filter by one channel: channel_id is an equality term, so (posted_at, message_id) below
# it still gives the page order.
Index(
    "idx_offers_kind_channel_feed",
    offers.c.kind,
    offers.c.channel_id,
    offers.c.posted_at.desc(),
    offers.c.message_id.desc(),
)
Index("idx_offers_main_link", offers.c.main_link)
Index("idx_offers_search", offers.c.search, postgresql_using="gin")
# Dominant-product counting joins offers by (channel_id, message_id) and reads these two columns.
Index(
    "idx_offers_key_cover",
    offers.c.channel_id,
    offers.c.message_id,
    offers.c.comparable,
    offers.c.main_link,
)

offer_matches = Table(
    "offer_matches",
    metadata,
    Column("wish_id", Integer, nullable=False),
    Column("channel_id", BigInteger, nullable=False),
    Column("message_id", BigInteger, nullable=False),
    Column("price_cents", BigInteger),
    Column("posted_at", DateTime(timezone=True), nullable=False),
    Column("source", CleanText, nullable=False),
    Column("matched_at", DateTime(timezone=True), nullable=False),
    PrimaryKeyConstraint("wish_id", "channel_id", "message_id"),
    CheckConstraint("source IN ('live', 'retro')", name="offer_matches_source_check"),
)
Index(
    "idx_offer_matches_wish_feed",
    offer_matches.c.wish_id,
    offer_matches.c.posted_at.desc(),
    offer_matches.c.channel_id.desc(),
    offer_matches.c.message_id.desc(),
)
Index(
    "idx_offer_matches_wish_cover",
    offer_matches.c.wish_id,
    offer_matches.c.channel_id,
    offer_matches.c.message_id,
    offer_matches.c.price_cents,
)

retro_runs = Table(
    "retro_runs",
    metadata,
    Column("wish_id", Integer, primary_key=True),
    Column("fingerprint", CleanText, nullable=False),
    Column("status", CleanText, nullable=False),
    Column("started_at", DateTime(timezone=True), nullable=False),
    Column("finished_at", DateTime(timezone=True)),
    Column("error", CleanText),
    CheckConstraint("status IN ('running', 'done', 'failed')", name="retro_runs_status_check"),
)

product_links = Table(
    "product_links",
    metadata,
    Column("id", Integer, Identity(always=False), primary_key=True),
    Column("url", CleanText, nullable=False, unique=True),
    Column("final_url", CleanText),
    Column("store", CleanText),
    Column("product_id", CleanText),
    Column("title", CleanText),
    Column("image_url", CleanText),
    Column("kind", CleanText, nullable=False, server_default="unknown"),
    Column("status", CleanText, nullable=False, server_default="pending"),
    Column("attempts", Integer, nullable=False, server_default="0"),
    Column("next_try_at", DateTime(timezone=True)),
    Column("fetched_at", DateTime(timezone=True)),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("offer_posted_at", DateTime(timezone=True), nullable=False),
    Column("host", CleanText, nullable=False),
    Column("final_host", CleanText),
    Column("blocks", Integer, nullable=False, server_default="0"),
    Column("page_price_cents", BigInteger),
    CheckConstraint(
        "kind IN ('product', 'not_product', 'unknown')", name="product_links_kind_check"
    ),
    CheckConstraint(
        "status IN ('pending', 'done', 'failed', 'blocked')", name="product_links_status_check"
    ),
)
Index("idx_product_links_status_next", product_links.c.status, product_links.c.next_try_at)
Index("idx_product_links_offer_posted_at", product_links.c.offer_posted_at)
Index("idx_product_links_store_product", product_links.c.store, product_links.c.product_id)

link_enrich_state = Table(
    "link_enrich_state",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("last_run_at", DateTime(timezone=True)),
    Column("pending", Integer, nullable=False, server_default="0"),
    Column("done", Integer, nullable=False, server_default="0"),
    Column("failed", Integer, nullable=False, server_default="0"),
    Column("blocked", Integer, nullable=False, server_default="0"),
    CheckConstraint("id = 1", name="link_enrich_state_id_check"),
)

post_images = Table(
    "post_images",
    metadata,
    Column("channel_id", BigInteger, nullable=False),
    Column("message_id", BigInteger, nullable=False),
    Column("url", CleanText, nullable=False),
    Column("fetched_at", DateTime(timezone=True), nullable=False),
    PrimaryKeyConstraint("channel_id", "message_id"),
)
Index("idx_post_images_fetched_at", post_images.c.fetched_at)

offer_codes = Table(
    "offer_codes",
    metadata,
    Column("channel_id", BigInteger, nullable=False),
    Column("message_id", BigInteger, nullable=False),
    Column("code", CleanText, nullable=False),
    PrimaryKeyConstraint("channel_id", "message_id", "code"),
)
Index("idx_offer_codes_code", offer_codes.c.code)
