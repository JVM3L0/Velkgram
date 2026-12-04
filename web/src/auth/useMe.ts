import { useQuery } from "@tanstack/react-query";

import { api } from "../api/client";
import { Unauthenticated } from "../api/errors";
import type { Me } from "../api/types";

export const ME_KEY = ["me"] as const;

/** The logged-in user. A 401 is data, not a failure to retry: `error` is `Unauthenticated`. */
export function useMe() {
  return useQuery({
    queryKey: ME_KEY,
    queryFn: ({ signal }) => api.get<Me>("/me", { signal }),
    retry: (count, error) => !(error instanceof Unauthenticated) && count < 1,
    staleTime: 5 * 60_000,
  });
}
