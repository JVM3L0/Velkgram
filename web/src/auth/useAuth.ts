import { useMutation, useQueryClient } from "@tanstack/react-query";

import { api } from "../api/client";
import { Unauthenticated } from "../api/errors";
import type { Theme, User } from "../api/types";
import { ME_KEY } from "./useMe";

export function useLogin() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: { username: string; password: string }) => api.post<User>("/auth/login", body),
    onSuccess: () => client.invalidateQueries({ queryKey: ME_KEY }),
  });
}

export function useLogout() {
  const client = useQueryClient();
  return useMutation({
    // A session that already ended is as good as logged out.
    mutationFn: () => api.post<void>("/auth/logout").catch((e: unknown) => { if (!(e instanceof Unauthenticated)) throw e; }),
    onSuccess: () => client.clear(), // nothing of the session may stay cached
  });
}

export function useSetTheme() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (mode: Theme) => api.put<void>("/me/theme", { mode }),
    onSuccess: () => client.invalidateQueries({ queryKey: ME_KEY }),
  });
}
