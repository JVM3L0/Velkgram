import { useInfiniteQuery, useQuery } from "@tanstack/react-query";

import { api } from "../api/client";
import type { Feed, Filters, NewCount } from "../api/types";
import { type FeedFilters, filterQuery } from "./filters";

export const NEW_POLL_MS = 30_000;
const PAGE = 30;

export function useFeed(filters: FeedFilters) {
  return useInfiniteQuery({
    queryKey: ["feed", filters],
    initialPageParam: null as string | null,
    queryFn: ({ pageParam, signal }) =>
      api.get<Feed>("/offers", {
        query: { ...filterQuery(filters), cursor: pageParam, limit: PAGE },
        signal,
      }),
    getNextPageParam: (last) => last.next_cursor,
  });
}

export function useFilterOptions() {
  return useQuery({
    queryKey: ["offer-filters"],
    queryFn: ({ signal }) => api.get<Filters>("/offers/filters", { signal }),
    staleTime: 5 * 60_000,
  });
}

/**
 * How many offers arrived after `since` (the first page's `newest_cursor`) for these filters.
 * Polls every 30 s and pauses while the tab is hidden (TanStack's default for background tabs).
 */
export function useNewCount(filters: FeedFilters, since: string | null | undefined) {
  return useQuery({
    queryKey: ["feed-new", filters, since],
    enabled: !!since,
    refetchInterval: NEW_POLL_MS,
    refetchIntervalInBackground: false,
    queryFn: ({ signal }) =>
      api.get<NewCount>("/offers/new", {
        query: { ...filterQuery(filters), since },
        signal,
      }),
  });
}
