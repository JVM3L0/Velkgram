/** The feed filters live in the URL, so a filtered feed can be shared and survives a reload. */
export interface FeedFilters {
  q: string;
  /** Cents. */
  min: number | null;
  max: number | null;
  stores: string[];
  priced: boolean;
  /** A Telegram channel id: a string, never a number (64 bits). */
  channel: string | null;
}

export const NO_FILTERS: FeedFilters = {
  q: "",
  min: null,
  max: null,
  stores: [],
  priced: false,
  channel: null,
};

function cents(raw: string | null): number | null {
  if (raw === null || !/^\d{1,15}$/.test(raw)) return null;
  return Number(raw);
}

export function parseFilters(params: URLSearchParams): FeedFilters {
  return {
    q: params.get("q")?.trim() ?? "",
    min: cents(params.get("min")),
    max: cents(params.get("max")),
    stores: [...new Set(params.getAll("store").filter(Boolean))],
    priced: params.get("priced") === "true",
    channel: params.get("channel") || null,
  };
}

export function serializeFilters(filters: FeedFilters): URLSearchParams {
  const params = new URLSearchParams();
  if (filters.q) params.set("q", filters.q);
  if (filters.min !== null) params.set("min", String(filters.min));
  if (filters.max !== null) params.set("max", String(filters.max));
  for (const store of filters.stores) params.append("store", store);
  if (filters.priced) params.set("priced", "true");
  if (filters.channel) params.set("channel", filters.channel);
  return params;
}

/** The query the API takes: the same filters, as `api.get` serialises them. */
export function filterQuery(filters: FeedFilters) {
  return {
    q: filters.q,
    min: filters.min,
    max: filters.max,
    store: filters.stores,
    priced: filters.priced ? true : null,
    channel: filters.channel,
  };
}

export function activeCount(filters: FeedFilters): number {
  return [
    filters.min !== null || filters.max !== null,
    filters.stores.length > 0,
    filters.priced,
    filters.channel !== null,
  ].filter(Boolean).length;
}
