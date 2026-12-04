import { formatPrice } from "../lib/format";

const pad = (n: number) => String(n).padStart(2, "0");

/** `DD/MM/YYYY`, in the browser's time zone. */
export function dateText(iso: string): string {
  const d = new Date(iso);
  return `${pad(d.getDate())}/${pad(d.getMonth() + 1)}/${d.getFullYear()}`;
}

/** `DD/MM/YYYY HH:MM`, in the browser's time zone. */
export function dateTimeText(iso: string): string {
  const d = new Date(iso);
  return `${dateText(iso)} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

/** Whole reais without cents when there are none: "R$ 40" (coupon thresholds). */
export function formatShort(cents: number): string {
  return formatPrice(cents).replace(/,00$/, "");
}
