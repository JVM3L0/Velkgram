import { motion } from "motion/react";

import type { OfferCard as Card } from "../api/types";
import { Icon } from "../components/Icon";
import { formatPrice } from "../lib/format";
import { Linkified } from "../lib/Linkified";
import { relativeTime } from "../lib/relativeTime";
import { useMotion } from "../motion/useMotion";

interface Props {
  card: Card;
  now: Date;
  /** Position in the first page, for the entrance stagger; null for later pages (no stagger). */
  stagger: number | null;
}

export const STAGGER_S = 0.03;
export const STAGGER_MAX = 8;

/** The new-wish form prefilled with the offer's name and price (the page suggests the terms). */
function followHref(card: Card): string {
  const params = new URLSearchParams({ name: card.title.slice(0, 60) });
  if (card.price_cents !== null) {
    params.set("max_price", `${Math.floor(card.price_cents / 100)},${String(card.price_cents % 100).padStart(2, "0")}`);
  }
  return `/wishes/new?${params}`;
}

/** One offer, with the Jinja card's markup and classes; the motion is this app's. */
export function OfferCard({ card, now, stagger }: Props) {
  const { transition, distance } = useMotion();
  const delay = stagger === null ? 0 : Math.min(stagger, STAGGER_MAX) * STAGGER_S;
  const priced = card.price_cents !== null;
  const quiet = !priced || !card.comparable;
  const peers = card.peers.slice(0, 2);
  return (
    <motion.article
      layout="position"
      className={`offer offer-product${card.sold_out || card.deleted ? " offer-gone" : ""}${quiet ? " offer-quiet" : ""}`}
      initial={{ opacity: 0, y: distance(24), scale: distance(0.04) ? 0.96 : 1 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      transition={{
        y: { ...transition("spatial", "default"), delay },
        scale: { ...transition("spatial", "default"), delay },
        opacity: { ...transition("effects", "default"), delay },
        layout: transition("spatial", "default"),
      }}
      data-channel-id={card.channel_id}
      data-message-id={card.message_id}
    >
      <div className="offer-media">
        <Icon name="image" />
        {card.image_url ? (
          <img
            className="offer-thumb"
            src={card.image_url}
            loading="lazy"
            decoding="async"
            referrerPolicy="no-referrer"
            alt=""
            width={96}
            height={96}
          />
        ) : null}
      </div>
      <div className="offer-body">
        <p className="offer-meta">
          {card.store_name ? (
            <span className="chip small store-chip" data-store={card.store ?? undefined}>
              {card.store_name}
            </span>
          ) : null}
          {card.channel_name ? (
            <span className="chip small chip-muted">
              <span className="offer-channel">{card.channel_name}</span>
            </span>
          ) : null}
          <time className="offer-when" dateTime={card.posted_at}>
            {relativeTime(new Date(card.posted_at), now)}
          </time>
        </p>
        <h2 className="offer-title">
          {priced && card.kind === "product" ? (
            <a
              className="offer-title-link"
              href={`/produto/${card.channel_id}/${card.message_id}`}
              title="Ver o histórico de preço deste produto"
            >
              {card.title}
            </a>
          ) : (
            card.title
          )}
        </h2>
        <p className={`offer-price${priced ? "" : " offer-price-unknown"}`}>
          {priced ? formatPrice(card.price_cents as number) : "Sem preço"}
          {card.coupons.length > 0 ? <span className="offer-with-coupon">com cupom</span> : null}
        </p>
        {peers.length > 0 ? (
          <p className="offer-peers">
            <a href={`/produto/${card.channel_id}/${card.message_id}`} title="Comparar este produto entre lojas">
              Também em{" "}
              {peers.map((p) => (
                <span key={p.store} className={`peer${p.cheaper ? " peer-cheaper" : ""}`}>
                  {p.store_name} {formatPrice(p.price_cents)}
                </span>
              ))}
              <Icon name="chevron_right" />
            </a>
          </p>
        ) : null}
        {card.sold_out || card.deleted || card.repost_count > 0 || card.seen_channels.length >= 2 || card.store_coupons > 0 ? (
          <p className="offer-flags">
            {card.sold_out ? <span className="chip small flag-warn">esgotado</span> : null}
            {card.deleted ? <span className="chip small flag-error">removida</span> : null}
            {card.store_coupons > 0 ? (
              <a className="chip small tonal-chip store-coupons" href={`/cupons?loja=${encodeURIComponent(card.store ?? "")}`}>
                <Icon name="confirmation_number" />
                {card.store_coupons} {card.store_coupons === 1 ? "cupom" : "cupons"} da loja
              </a>
            ) : null}
            {card.seen_channels.length >= 2 ? (
              <span className="chip small">visto em {card.seen_channels.length} canais</span>
            ) : null}
            {card.repost_count > 0 ? (
              <span className="chip small">
                +{card.repost_count} {card.repost_count === 1 ? "repostagem" : "repostagens"}
              </span>
            ) : null}
          </p>
        ) : null}
      </div>
      {card.coupons.length > 0 ? (
        <div className="coupon-codes">
          {card.coupons.map((code) => (
            <span key={code} className="coupon-wrap">
              <button
                type="button"
                className="coupon-code"
                aria-label={`Copiar cupom ${code}`}
                onClick={() => void navigator.clipboard?.writeText(code)}
              >
                <span className="coupon-text">{code}</span>
                <Icon name="content_copy" />
              </button>
            </span>
          ))}
        </div>
      ) : null}
      <div className="offer-actions">
        {card.product_url ? (
          <a className="button small border" href={card.product_url} rel="noopener noreferrer" target="_blank">
            <Icon name="shopping_bag" />
            <span>Produto</span>
          </a>
        ) : null}
        {card.link ? (
          <a className="button small" href={card.link} rel="noopener noreferrer" target="_blank">
            <Icon name="open_in_new" />
            <span>Abrir</span>
          </a>
        ) : null}
        <a className="button circle tonal" href={followHref(card)} aria-label="Acompanhar" title="Acompanhar">
          <Icon name="favorite" />
        </a>
      </div>
      {card.text ? (
        <details className="post-full">
          <summary>Ver post completo</summary>
          <div className="post-text">
            <Linkified text={card.text} />
          </div>
        </details>
      ) : null}
    </motion.article>
  );
}
