const BRL = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" });

/** `129900` -> `R$\u00a01.299,00` (Intl puts a non-breaking space after the symbol). Money is integer cents. */
export function formatPrice(cents: number): string {
  return BRL.format(cents / 100);
}

/** Reais typed by the user (`1299,5`, `1.299`) to cents; null when it is not a price. */
export function parseReais(raw: string): number | null {
  const text = raw.trim().replace(/\./g, "").replace(",", ".");
  if (!/^\d+(\.\d{1,2})?$/.test(text)) return null;
  const cents = Math.round(Number(text) * 100);
  return Number.isSafeInteger(cents) ? cents : null;
}

export function reaisText(cents: number | null): string {
  return cents === null ? "" : (cents / 100).toFixed(2).replace(".", ",");
}
