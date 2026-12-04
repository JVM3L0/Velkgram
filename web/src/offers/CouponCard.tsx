import { motion } from "motion/react";

import type { OfferCard } from "../api/types";
import { Icon } from "../components/Icon";
import { PressLink } from "../components/PressLink";
import { CouponCode } from "../feed/CouponCode";
import { Linkified } from "../lib/Linkified";
import { relativeTime } from "../lib/relativeTime";
import { useMotion } from "../motion/useMotion";
import { formatShort } from "./format";

type Tier = OfferCard["coupon_tiers"][number];

const STAGGER_S = 0.03;
const STAGGER_MAX = 8;

function tierValue(tier: Tier): number {
  const number = /\d[\d.]*(?:,\d+)?/.exec(tier.discount);
  return number ? Number(number[0].replace(/\./g, "").replace(",", ".")) : 0;
}

/** The headline tier: the biggest cash discount, else the biggest percentage. */
export function bestTier(tiers: readonly Tier[]): Tier | null {
  const cash = tiers.filter((t) => t.discount.startsWith("R$"));
  const pool = cash.length > 0 ? cash : tiers;
  let best: Tier | null = null;
  for (const t of pool) if (best === null || tierValue(t) > tierValue(best)) best = t;
  return best;
}

export function headline(card: OfferCard): string {
  if (card.coupon_tiers.length > 1) {
    const best = bestTier(card.coupon_tiers);
    if (best) return `Até ${best.discount}`;
  }
  return card.coupon_discount ?? "Cupom";
}

export function tierText(tier: Tier): string {
  let text = tier.discount;
  if (tier.min_cents !== null) text += ` em ${formatShort(tier.min_cents)}`;
  if (tier.cap_cents !== null) text += ` · até ${formatShort(tier.cap_cents)} OFF`;
  return text;
}

/** The conditions of a single-tier coupon: a minimum spend and a scope. */
export function couponTerms(card: OfferCard): string[] {
  const terms: string[] = [];
  if (card.coupon_min_cents !== null) terms.push(`em compras a partir de ${formatShort(card.coupon_min_cents)}`);
  if (card.coupon_scope) terms.push(`em ${card.coupon_scope}`);
  return terms;
}

/** Codes of a multi-tier coupon that no tier line carries (all of them for single tiers). */
export function looseCodes(card: OfferCard): string[] {
  if (card.coupon_tiers.length < 2) return card.coupons;
  const tied = new Set(card.coupon_tiers.flatMap((t) => t.codes));
  return card.coupons.filter((c) => !tied.has(c));
}

function Codes({ codes }: { codes: readonly string[] }) {
  if (codes.length === 0) return null;
  return (
    <div className="coupon-codes">
      {codes.map((code) => (
        <CouponCode key={code} code={code} />
      ))}
    </div>
  );
}

/** One coupon, with the Jinja card's markup and classes; the motion is this app's. */
export function CouponCard({ card, now, stagger }: { card: OfferCard; now: Date; stagger: number | null }) {
  const { transition, distance } = useMotion();
  const delay = stagger === null ? 0 : Math.min(stagger, STAGGER_MAX) * STAGGER_S;
  const tiers = card.coupon_tiers.length > 1 ? card.coupon_tiers : [];
  const terms = tiers.length === 0 ? couponTerms(card) : [];
  const hasAction = card.redeem_link || card.cart_link || card.link;
  return (
    <motion.article
      layout="position"
      id={`cupom-${card.channel_id}-${card.message_id}`}
      className={`offer offer-coupon${card.sold_out || card.deleted ? " offer-gone" : ""}`}
      initial={{ opacity: 0, y: distance(24), scale: distance(0.04) ? 0.96 : 1 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      transition={{
        y: { ...transition("spatial", "default"), delay },
        scale: { ...transition("spatial", "default"), delay },
        opacity: { ...transition("effects", "default"), delay },
        layout: transition("spatial", "default"),
      }}
    >
      <p className="coupon-discount">{headline(card)}</p>
      {tiers.length > 0 ? (
        <ul className="coupon-tiers">
          {tiers.map((tier, i) => (
            <li key={i}>
              <span className="tier-text">{tierText(tier)}</span>
              <Codes codes={tier.codes} />
            </li>
          ))}
        </ul>
      ) : terms.length > 0 ? (
        <p className="coupon-terms">{terms.join(" · ")}</p>
      ) : null}
      {card.title ? <h2 className="offer-title">{card.title}</h2> : null}
      <p className="offer-meta">
        {card.store_name ? <span className="chip small tonal-chip">{card.store_name}</span> : null}
        {card.channel_name ? <span className="offer-channel">{card.channel_name}</span> : null}
        <time dateTime={card.posted_at}>{relativeTime(new Date(card.posted_at), now)}</time>
      </p>
      <Codes codes={looseCodes(card)} />
      {hasAction ? (
        <div className="offer-actions">
          {card.redeem_link ? (
            <PressLink className="button small" href={card.redeem_link} rel="noopener noreferrer" target="_blank">
              <Icon name="redeem" />
              <span>Resgatar</span>
            </PressLink>
          ) : null}
          {card.cart_link ? (
            <PressLink className="button small tonal" href={card.cart_link} rel="noopener noreferrer" target="_blank">
              <Icon name="shopping_cart" />
              <span>Carrinho</span>
            </PressLink>
          ) : null}
          {!card.redeem_link && !card.cart_link && card.link ? (
            <PressLink className="button small" href={card.link} rel="noopener noreferrer" target="_blank">
              <Icon name="open_in_new" />
              <span>Abrir</span>
            </PressLink>
          ) : null}
        </div>
      ) : (
        <div className="offer-actions" />
      )}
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
