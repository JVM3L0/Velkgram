import { motion } from "motion/react";
import { Link } from "react-router-dom";

import { Icon } from "../components/Icon";
import { Sparkline } from "../components/Sparkline";
import { formatPrice } from "../lib/format";
import { useMotion } from "../motion/useMotion";
import { useToggleWish } from "./hooks";
import type { Wish } from "./types";

const TERMS_SHOWN = 5;
const STAGGER_S = 0.03;
const STAGGER_MAX = 8;

/** Whole-percent change since the previous price (half up); null when 0 or unknown. */
export function deltaPercent(last: number | null, before: number | null): number | null {
  if (last === null || before === null || before <= 0) return null;
  const pct = Math.floor(((last - before) * 100) / before + 0.5);
  return pct || null;
}

export function WishCard({ wish, stagger }: { wish: Wish; stagger: number }) {
  const { transition, distance } = useMotion();
  const toggle = useToggleWish();
  const paused = !wish.enabled;
  const stats = wish.stats;
  const matchCount = stats?.match_count ?? 0;
  const last = stats?.last_price_cents ?? null;
  const delta = stats ? deltaPercent(last, stats.previous_price_cents) : null;
  const below = last !== null && last <= wish.max_price_cents;
  const href = `/wishes/${wish.id}`;
  const delay = Math.min(stagger, STAGGER_MAX) * STAGGER_S;
  return (
    <motion.article
      layout="position"
      id={`wish-${wish.id}`}
      className={`wish-card${paused ? " wish-paused" : ""}`}
      initial={{ opacity: 0, y: distance(24) }}
      animate={{ opacity: 1, y: 0 }}
      transition={{
        y: { ...transition("spatial", "default"), delay },
        opacity: { ...transition("effects", "default"), delay },
        layout: transition("spatial", "default"),
      }}
    >
      <div className="wish-head">
        <h2 className="wish-name">
          <Link to={href}>{wish.name}</Link>
        </h2>
        {paused ? <span className="chip small state-off">pausado</span> : null}
      </div>
      {wish.required_terms.length > 0 ? (
        <p className="wish-terms">
          {wish.required_terms.slice(0, TERMS_SHOWN).map((term, i) => (
            <span key={`${i}:${term}`} className="chip small tonal-chip">
              {term}
            </span>
          ))}
          {wish.required_terms.length > TERMS_SHOWN ? (
            <span className="chip small chip-muted">+{wish.required_terms.length - TERMS_SHOWN}</span>
          ) : null}
        </p>
      ) : null}
      {stats && matchCount > 0 ? (
        <>
          <p className="wish-price">
            {last !== null ? formatPrice(last) : <span className="wish-price-unknown">preço não identificado</span>}
          </p>
          {delta || below ? (
            <p className="wish-signals">
              {delta ? (
                <span
                  className={`wish-delta ${delta < 0 ? "wish-delta-down" : "wish-delta-up"}`}
                  title="Desde o preço anterior"
                >
                  <Icon name={delta < 0 ? "arrow_downward" : "arrow_upward"} />
                  <span>{Math.abs(delta)}%</span>
                </span>
              ) : null}
              {below ? (
                <span className="chip small wish-below">
                  <Icon name="check_circle" />
                  abaixo do seu alerta
                </span>
              ) : null}
            </p>
          ) : null}
          <div className="wish-spark">
            <Sparkline values={stats.recent_prices_cents} />
          </div>
        </>
      ) : (
        <p className="wish-price wish-price-unknown">sem ofertas ainda</p>
      )}
      <p className="wish-foot">
        {matchCount > 0 ? (
          <span className="wish-count">
            <Link to={href}>
              {matchCount} {matchCount === 1 ? "oferta" : "ofertas"}
            </Link>
          </span>
        ) : null}
        <span className="wish-limit">Alerta até {formatPrice(wish.max_price_cents)}</span>
      </p>
      <div className="wish-actions">
        <button
          className="border"
          type="button"
          disabled={toggle.isPending}
          onClick={() => toggle.mutate({ id: wish.id, enabled: paused })}
        >
          <Icon name={paused ? "play_arrow" : "pause"} />
          <span>{paused ? "Retomar" : "Pausar"}</span>
        </button>
        <Link className="button tonal" to={href}>
          <Icon name="list" />
          <span>Ver ofertas</span>
        </Link>
      </div>
      {toggle.isError ? (
        <p className="error" role="alert">
          <Icon name="error" /> {toggle.error.message}
        </p>
      ) : null}
    </motion.article>
  );
}
