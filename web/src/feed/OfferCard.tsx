import { motion } from "motion/react";

import type { OfferCard as Card } from "../api/types";
import { formatPrice } from "../lib/format";
import { useMotion } from "../motion/useMotion";

interface Props {
  card: Card;
  /** Position in the first page, for the entrance stagger; null for later pages (no stagger). */
  stagger: number | null;
}

export const STAGGER_S = 0.03;
export const STAGGER_MAX = 8;

export function OfferCard({ card, stagger }: Props) {
  const { transition, distance } = useMotion();
  const delay = stagger === null ? 0 : Math.min(stagger, STAGGER_MAX) * STAGGER_S;
  const cheaper = card.peers.filter((p) => p.cheaper);
  return (
    <motion.li
      layout="position"
      className="grid grid-cols-[5rem_1fr] gap-4 rounded-[var(--shape-md)] bg-surface-container p-4 sm:grid-cols-[7rem_1fr]"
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
      <div className="aspect-square overflow-hidden rounded-[var(--shape-sm)] bg-surface-container-high">
        {card.image_url ? (
          <img
            src={card.image_url}
            alt=""
            loading="lazy"
            width={112}
            height={112}
            className="size-full object-cover"
          />
        ) : null}
      </div>
      <div className="grid min-w-0 content-start gap-1">
        <h2 className="line-clamp-2 text-[length:var(--type-title-md)] font-medium">{card.title}</h2>
        {card.price_cents !== null ? (
          <p className="price text-[length:var(--type-headline-sm)]">{formatPrice(card.price_cents)}</p>
        ) : null}
        <p className="text-[length:var(--type-body-md)] text-on-surface-variant">
          {[card.store_name, card.channel_name].filter(Boolean).join(" · ")}
        </p>
        {card.sold_out ? <p className="text-error">Esgotado</p> : null}
        {cheaper.length > 0 ? (
          <p className="text-[length:var(--type-body-sm)] text-on-surface-variant">
            Mais barato em {cheaper.map((p) => `${p.store_name} (${formatPrice(p.price_cents)})`).join(", ")}
          </p>
        ) : null}
        {card.coupons.length > 0 ? (
          <p className="text-[length:var(--type-body-sm)]">Cupom: {card.coupons.join(", ")}</p>
        ) : null}
      </div>
    </motion.li>
  );
}
