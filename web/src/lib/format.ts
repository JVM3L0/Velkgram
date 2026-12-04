const BRL = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" });

/** `129900` -> `R$\u00a01.299,00` (Intl puts a non-breaking space after the symbol). Money is integer cents. */
export function formatPrice(cents: number): string {
  return BRL.format(cents / 100);
}

/**
 * Reais typed by the user to cents; null when it is not a price. A comma is the decimal mark
 * (`1299,5`); dots are thousands separators only in groups of three (`1.299`); a lone dot with
 * one or two digits after it is a decimal (`1.5` is R$ 1,50, never R$ 15).
 */
export function parseReais(raw: string): number | null {
  const text = raw.trim();
  let normalized: string;
  if (/^\d{1,3}(\.\d{3})+(,\d{1,2})?$/.test(text)) normalized = text.replace(/\./g, "").replace(",", ".");
  else if (/^\d+(,\d{1,2})?$/.test(text)) normalized = text.replace(",", ".");
  else if (/^\d+\.\d{1,2}$/.test(text)) normalized = text;
  else return null;
  const cents = Math.round(Number(normalized) * 100);
  return Number.isSafeInteger(cents) ? cents : null;
}

export function reaisText(cents: number | null): string {
  return cents === null ? "" : (cents / 100).toFixed(2).replace(".", ",");
}
