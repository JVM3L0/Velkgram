import { keepPreviousData, useInfiniteQuery, useQuery } from "@tanstack/react-query";

import { api } from "../api/client";
import { ApiError } from "../api/errors";
import type { components } from "../api/schema";
import type { Feed, NewCount } from "../api/types";

// schema.d.ts predates `chart_svg` (regenerate with `pnpm gen:api`); the intersection covers it until then.
export type Product = components["schemas"]["ProductOut"] & { chart_svg: string };
export type StoreOption = components["schemas"]["StoreOption"];

export const NEW_POLL_MS = 30_000;
const PAGE = 30;

export type Range = "30" | "90" | "all";
export const RANGES: readonly (readonly [Range, string])[] = [
  ["30", "30 dias"],
  ["90", "90 dias"],
  ["all", "Tudo"],
];

export function useProduct(channelId: string, messageId: string, range: Range) {
  return useQuery({
    queryKey: ["product", channelId, messageId, range],
    // Switching the range keeps the page up while the new chart loads.
    placeholderData: keepPreviousData,
    retry: (count, error) => !(error instanceof ApiError && error.status === 404) && count < 2,
    queryFn: ({ signal }) =>
      api.get<Product>(`/offers/${encodeURIComponent(channelId)}/${encodeURIComponent(messageId)}`, {
        query: { range },
        signal,
      }),
  });
}

export interface CouponFilters {
  q: string;
  stores: string[];
  /** Only the coupons posted in the last 24 hours. */
  active: boolean;
}

export function useCoupons(filters: CouponFilters) {
  return useInfiniteQuery({
    queryKey: ["coupons", filters],
    initialPageParam: null as string | null,
    queryFn: ({ pageParam, signal }) =>
      api.get<Feed>("/coupons", {
        query: { q: filters.q, store: filters.stores, active: filters.active, cursor: pageParam, limit: PAGE },
        signal,
      }),
    getNextPageParam: (last) => last.next_cursor,
  });
}

export function useCouponStores() {
  return useQuery({
    queryKey: ["coupon-filters"],
    queryFn: ({ signal }) => api.get<StoreOption[]>("/coupons/filters", { signal }),
    staleTime: 5 * 60_000,
  });
}

/** How many coupons arrived after `since`; polls every 30 s, paused while the tab is hidden. */
export function useNewCoupons(filters: CouponFilters, since: string | null | undefined) {
  return useQuery({
    queryKey: ["coupons-new", filters, since],
    enabled: !!since,
    refetchInterval: NEW_POLL_MS,
    refetchIntervalInBackground: false,
    queryFn: ({ signal }) =>
      api.get<NewCount>("/coupons/new", {
        query: { q: filters.q, store: filters.stores, active: filters.active, since },
        signal,
      }),
  });
}
