import { MutationCache, QueryCache, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";

import { Unauthenticated } from "../api/errors";
import { ME_KEY } from "../auth/useMe";

/**
 * A 401 anywhere means the session ended: ask `/me` again, so `RequireAuth` sends the user to the
 * login instead of leaving a screen of errors. (The login's own 401 is a wrong password: the
 * refetch of `/me` answers 401 too, which changes nothing.)
 */
export function makeQueryClient() {
  const expired = (error: unknown, key?: readonly unknown[]) => {
    if (key?.[0] === ME_KEY[0]) return; // `/me` answering 401 is the answer, not a reason to ask again
    if (error instanceof Unauthenticated) void client.invalidateQueries({ queryKey: ME_KEY });
  };
  const client: QueryClient = new QueryClient({
    queryCache: new QueryCache({ onError: (error, query) => expired(error, query.queryKey) }),
    mutationCache: new MutationCache({ onError: (error) => expired(error) }),
    defaultOptions: {
      queries: {
        refetchOnWindowFocus: false,
        // A 401 will not get better by asking again.
        retry: (count, error) => !(error instanceof Unauthenticated) && count < 2,
      },
    },
  });
  return client;
}

export function Providers({ client, children }: { client: QueryClient; children: ReactNode }) {
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}
