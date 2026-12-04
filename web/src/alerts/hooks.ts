import { useInfiniteQuery } from "@tanstack/react-query";

import { api } from "../api/client";
import type { components } from "../api/schema";

export type AlertPage = components["schemas"]["AlertPageOut"];
export type Alert = components["schemas"]["AlertOut"];

const PAGE = 50;

export function useAlerts() {
  return useInfiniteQuery({
    queryKey: ["alerts"],
    initialPageParam: null as string | null,
    queryFn: ({ pageParam, signal }) =>
      api.get<AlertPage>("/alerts", { query: { cursor: pageParam, limit: PAGE }, signal }),
    getNextPageParam: (last) => last.next_cursor,
  });
}
