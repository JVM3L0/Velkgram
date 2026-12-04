import type { CouponFilters } from "./hooks";

/** The coupon filters live in the URL as on the Jinja page: `q`, `loja` (repeated), `ativos`. */
export function parseCouponFilters(params: URLSearchParams): CouponFilters {
  const flags = params.getAll("ativos");
  return {
    q: params.get("q")?.trim() ?? "",
    stores: [...new Set(params.getAll("loja").filter(Boolean))],
    // The last value wins; anything but "0" keeps the default (only the last 24 hours).
    active: flags.length === 0 || flags[flags.length - 1] !== "0",
  };
}

export function serializeCouponFilters(filters: CouponFilters): URLSearchParams {
  const params = new URLSearchParams();
  if (filters.q) params.set("q", filters.q);
  for (const store of filters.stores) params.append("loja", store);
  if (!filters.active) params.set("ativos", "0");
  return params;
}
