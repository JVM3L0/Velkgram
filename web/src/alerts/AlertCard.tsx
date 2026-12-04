import { motion } from "motion/react";

import { Icon } from "../components/Icon";
import { formatPrice } from "../lib/format";
import { useMotion } from "../motion/useMotion";
import type { Alert } from "./hooks";

export const STAGGER_S = 0.03;
export const STAGGER_MAX = 8;

const STATUS_ICON: Record<Alert["status"], string> = {
  sent: "notifications_active",
  failed: "error",
  pending: "schedule",
  expired: "timer_off",
};

const STATUS_PT: Record<Alert["status"], string> = {
  sent: "enviado",
  failed: "falhou",
  pending: "pendente",
  expired: "expirado",
};

const pad = (n: number) => String(n).padStart(2, "0");

/** `DD/MM/YYYY HH:MM` in the browser's time zone, as the Jinja page printed it. */
export function formatWhen(at: Date): string {
  return `${pad(at.getDate())}/${pad(at.getMonth() + 1)}/${at.getFullYear()} ${pad(at.getHours())}:${pad(at.getMinutes())}`;
}

interface Props {
  alert: Alert;
  /** Position in the first page, for the entrance stagger; null for later pages (no stagger). */
  stagger: number | null;
}

/** One alert of the history, with the Jinja card's markup and classes. */
export function AlertCard({ alert: a, stagger }: Props) {
  const { transition, distance } = useMotion();
  const delay = stagger === null ? 0 : Math.min(stagger, STAGGER_MAX) * STAGGER_S;
  return (
    <motion.li
      className={`alert-card alert-${a.status}`}
      initial={{ opacity: 0, y: distance(24) }}
      animate={{ opacity: 1, y: 0 }}
      transition={{
        y: { ...transition("spatial", "default"), delay },
        opacity: { ...transition("effects", "default"), delay },
      }}
    >
      <span className="alert-icon" aria-hidden="true">
        <i>{STATUS_ICON[a.status]}</i>
      </span>
      <div className="alert-body">
        <p className="alert-head">
          <span className="alert-wish">{a.wish}</span>
          <span className={`chip small status-${a.status}`}>{STATUS_PT[a.status]}</span>
          {a.kind === "coupon" ? (
            <span className="chip small tonal-chip">
              <Icon name="confirmation_number" />
              <span className="coupon-text">
                cupom{a.coupon_codes.length > 0 ? ` ${a.coupon_codes.join(", ")}` : ""}
              </span>
            </span>
          ) : null}
          {a.over_max ? <span className="chip small flag-warn">acima do limite</span> : null}
        </p>
        <p className="alert-price">
          {a.price_cents !== null ? (
            formatPrice(a.price_cents)
          ) : (
            <span className="alert-price-unknown">preço não identificado</span>
          )}
        </p>
        <p className="alert-meta">
          <span className="chip small chip-muted">
            <span className="alert-channel">{a.channel}</span>
          </span>
          <time dateTime={a.created_at}>{formatWhen(new Date(a.created_at))}</time>
        </p>
        {a.error_note ? (
          <p className="alert-note">
            <Icon name="info" /> {a.error_note}
          </p>
        ) : null}
        <p className="alert-tech hide-compact">
          Telegram {a.latency_telegram_ms} ms · interno {a.latency_internal_ms} ms · {a.dedup_keys}{" "}
          {a.dedup_keys === 1 ? "chave" : "chaves"}
        </p>
      </div>
      <div className="alert-actions">
        {a.product_url ? (
          <a className="button small border" href={a.product_url} rel="noopener noreferrer" target="_blank">
            <Icon name="shopping_bag" />
            <span>Produto</span>
          </a>
        ) : null}
        {a.telegram_url ? (
          <a className="button small" href={a.telegram_url} rel="noopener noreferrer" target="_blank">
            <Icon name="open_in_new" />
            <span>Abrir</span>
          </a>
        ) : null}
      </div>
    </motion.li>
  );
}
