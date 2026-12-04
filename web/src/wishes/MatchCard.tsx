import { motion } from "motion/react";
import { Link } from "react-router-dom";

import { Icon } from "../components/Icon";
import { PressLink } from "../components/PressLink";
import { CouponCode } from "../feed/CouponCode";
import { formatPrice } from "../lib/format";
import { Linkified } from "../lib/Linkified";
import { relativeTime } from "../lib/relativeTime";
import { useMotion } from "../motion/useMotion";
import type { Match } from "./types";

const STAGGER_S = 0.03;
const STAGGER_MAX = 8;
const RETRO_TITLE = "Encontrada na busca retroativa ao criar ou editar o desejo";
const LIVE_TITLE = "Recebida em tempo real";

/**
 * One offer that matched the wish: the feed card's markup (without "Acompanhar") plus where the
 * match came from (live or retroactive) and the flags for offers outside the chart.
 */
export function MatchCard({ match, now, stagger }: { match: Match; now: Date; stagger: number | null }) {
  const { transition, distance } = useMotion();
  const delay = stagger === null ? 0 : Math.min(stagger, STAGGER_MAX) * STAGGER_S;
  const priced = match.price_cents !== null;
  const retro = match.source === "retro";
  const peers = match.peers.slice(0, 2);
  const notComparable = !match.comparable;
  const showFlags =
    match.sold_out ||
    match.deleted ||
    match.repost_count > 0 ||
    match.seen_channels.length >= 2 ||
    match.other_product ||
    match.store_coupons > 0 ||
    notComparable;
  return (
    <motion.article
      layout="position"
      className={`offer offer-product${match.sold_out || match.deleted ? " offer-gone" : ""}${!priced || notComparable ? " offer-quiet" : ""}`}
      initial={{ opacity: 0, y: distance(24) }}
      animate={{ opacity: 1, y: 0 }}
      transition={{
        y: { ...transition("spatial", "default"), delay },
        opacity: { ...transition("effects", "default"), delay },
        layout: transition("spatial", "default"),
      }}
    >
      <div className="offer-media">
        <Icon name="image" />
        {match.image_url ? (
          <img
            className="offer-thumb"
            src={match.image_url}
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
          {match.store_name ? (
            <span className="chip small store-chip" data-store={match.store ?? undefined}>
              {match.store_name}
            </span>
          ) : null}
          {match.channel_name ? (
            <span className="chip small chip-muted">
              <span className="offer-channel">{match.channel_name}</span>
            </span>
          ) : null}
          <time className="offer-when" dateTime={match.posted_at}>
            {relativeTime(new Date(match.posted_at), now)}
          </time>
          <span
            className={`chip small ${retro ? "source-retro" : "source-live"}`}
            title={retro ? RETRO_TITLE : LIVE_TITLE}
            aria-describedby={retro ? "source-retro-desc" : "source-live-desc"}
          >
            {retro ? "histórico" : "ao vivo"}
          </span>
        </p>
        <h2 className="offer-title">
          {priced && match.kind === "product" ? (
            <Link
              className="offer-title-link"
              to={`/produto/${match.channel_id}/${match.message_id}`}
              title="Ver o histórico de preço deste produto"
            >
              {match.title}
            </Link>
          ) : (
            match.title
          )}
        </h2>
        <p className={`offer-price${priced ? "" : " offer-price-unknown"}`}>
          {priced ? formatPrice(match.price_cents as number) : "Sem preço"}
          {match.coupons.length > 0 ? <span className="offer-with-coupon">com cupom</span> : null}
        </p>
        {peers.length > 0 ? (
          <p className="offer-peers">
            <Link to={`/produto/${match.channel_id}/${match.message_id}`} title="Comparar este produto entre lojas">
              Também em{" "}
              {peers.map((p) => (
                <span key={p.store} className={`peer${p.cheaper ? " peer-cheaper" : ""}`}>
                  {p.store_name} {formatPrice(p.price_cents)}
                </span>
              ))}
              <Icon name="chevron_right" />
            </Link>
          </p>
        ) : null}
        {showFlags ? (
          <p className="offer-flags">
            {match.sold_out ? <span className="chip small flag-warn">esgotado</span> : null}
            {match.deleted ? <span className="chip small flag-error">removida</span> : null}
            {match.store_coupons > 0 ? (
              <Link className="chip small tonal-chip store-coupons" to={`/cupons?loja=${encodeURIComponent(match.store ?? "")}`}>
                <Icon name="confirmation_number" />
                {match.store_coupons} {match.store_coupons === 1 ? "cupom" : "cupons"} da loja
              </Link>
            ) : null}
            {match.seen_channels.length >= 2 ? (
              <span className="chip small">visto em {match.seen_channels.length} canais</span>
            ) : null}
            {match.other_product ? (
              <span
                className="chip small chip-muted"
                title="Produto diferente do mais frequente deste desejo — fora do gráfico e das estatísticas"
              >
                outro produto
              </span>
            ) : null}
            {notComparable ? (
              <span
                className="chip small chip-muted"
                title="Cupom ou post com vários preços — fora do gráfico e das estatísticas"
              >
                não comparável
              </span>
            ) : null}
            {match.repost_count > 0 ? (
              <span className="chip small">
                +{match.repost_count} {match.repost_count === 1 ? "repostagem" : "repostagens"}
              </span>
            ) : null}
          </p>
        ) : null}
      </div>
      {match.coupons.length > 0 ? (
        <div className="coupon-codes">
          {match.coupons.map((code) => (
            <CouponCode key={code} code={code} />
          ))}
        </div>
      ) : null}
      <div className="offer-actions">
        {match.product_url ? (
          <PressLink className="button small border" href={match.product_url} rel="noopener noreferrer" target="_blank">
            <Icon name="shopping_bag" />
            <span>Produto</span>
          </PressLink>
        ) : null}
        {match.link ? (
          <PressLink className="button small" href={match.link} rel="noopener noreferrer" target="_blank">
            <Icon name="open_in_new" />
            <span>Abrir</span>
          </PressLink>
        ) : null}
      </div>
      {match.text ? (
        <details className="post-full">
          <summary>Ver post completo</summary>
          <div className="post-text">
            <Linkified text={match.text} />
          </div>
        </details>
      ) : null}
    </motion.article>
  );
}
