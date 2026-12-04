import { keepPreviousData, useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";

import { api } from "../api/client";
import { ApiError } from "../api/errors";
import type { MatchPage, RangeKey, Retro, Wish, WishProduct } from "./types";

export const RETRO_POLL_MS = 2000;

// A 4xx will not get better by asking again.
const retry = (count: number, error: unknown) => !(error instanceof ApiError) && count < 2;

export function useWishes() {
  return useQuery({
    queryKey: ["wishes"],
    retry,
    queryFn: ({ signal }) => api.get<Wish[]>("/wishes", { signal }),
  });
}

export function useWish(id: string | undefined) {
  return useQuery({
    queryKey: ["wish", id],
    enabled: !!id,
    retry,
    queryFn: ({ signal }) => api.get<Wish>(`/wishes/${id}`, { signal }),
  });
}

/** Everything that shows a wish or its offers is stale after the wish changes. */
export function useInvalidateWishes() {
  const client = useQueryClient();
  return () =>
    Promise.all([
      client.invalidateQueries({ queryKey: ["wishes"] }),
      client.invalidateQueries({ queryKey: ["wish"] }),
      client.invalidateQueries({ queryKey: ["wish-product"] }),
      client.invalidateQueries({ queryKey: ["wish-matches"] }),
      client.invalidateQueries({ queryKey: ["wish-history"] }),
    ]);
}

export function useToggleWish() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, enabled }: { id: number; enabled: boolean }) =>
      api.put<Wish>(`/wishes/${id}/enabled`, { enabled }),
    onSuccess: () =>
      Promise.all([
        client.invalidateQueries({ queryKey: ["wishes"] }),
        client.invalidateQueries({ queryKey: ["wish"] }),
      ]),
  });
}

export function useDeleteWish() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => api.delete<void>(`/wishes/${id}`),
    onSuccess: (_data, id) => {
      // Not refetched: the wish is gone, asking for it again would only 404.
      client.removeQueries({ queryKey: ["wish", String(id)] });
      client.removeQueries({ queryKey: ["wish-product", String(id)] });
      client.removeQueries({ queryKey: ["wish-matches", String(id)] });
      client.removeQueries({ queryKey: ["wish-history", String(id)] });
      return client.invalidateQueries({ queryKey: ["wishes"] });
    },
  });
}

export function useProduct(id: string | undefined, range: RangeKey) {
  return useQuery({
    queryKey: ["wish-product", id, range],
    enabled: !!id,
    placeholderData: keepPreviousData,
    retry,
    // The matches come from their own paged query; here only the chart, insight and stats.
    queryFn: ({ signal }) =>
      api.get<WishProduct>(`/wishes/${id}/product`, { query: { range, limit: 1 }, signal }),
  });
}

export function useMatches(id: string | undefined) {
  return useInfiniteQuery({
    queryKey: ["wish-matches", id],
    enabled: !!id,
    retry,
    initialPageParam: null as string | null,
    queryFn: ({ pageParam, signal }) =>
      api.get<MatchPage>(`/wishes/${id}/matches`, { query: { cursor: pageParam }, signal }),
    getNextPageParam: (last) => last.next_cursor,
  });
}

/**
 * The retroactive search of a wish. Polls every 2 s while it runs; when a poll sees it finish the
 * chart and the matches are fetched again (the Jinja page's `retro-done`).
 */
export function useRetro(id: string | undefined, initial: Retro | undefined) {
  const client = useQueryClient();
  const query = useQuery({
    queryKey: ["wish-history", id],
    enabled: !!id && !!initial,
    retry,
    initialData: initial,
    staleTime: RETRO_POLL_MS,
    refetchInterval: (q) => (q.state.data?.status === "running" ? RETRO_POLL_MS : false),
    refetchIntervalInBackground: false,
    queryFn: ({ signal }) => api.get<Retro>(`/wishes/${id}/history`, { signal }),
  });
  const status = query.data?.status;
  const previous = useRef(status);
  useEffect(() => {
    if (previous.current === "running" && status === "done") {
      void client.invalidateQueries({ queryKey: ["wish-product", id] });
      void client.invalidateQueries({ queryKey: ["wish-matches", id] });
    }
    previous.current = status;
  }, [status, client, id]);
  const retryMutation = useMutation({
    mutationFn: () => api.post<Retro>(`/wishes/${id}/history/retry`),
    onSuccess: (data) => client.setQueryData(["wish-history", id], data),
  });
  return { status, retry: retryMutation };
}
