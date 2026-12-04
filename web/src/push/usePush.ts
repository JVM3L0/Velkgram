import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { ApiError } from "../api/errors";
import { useMe } from "../auth/useMe";
import { dismiss, disable, enable, heal, isSupported, registration, sendTest, snapshot } from "./device";
import { TEXT, pushUiState } from "./logic";

const KEY = ["push", "device"] as const;

/** The device's push state, shared by every component that shows it (banner, profile controls). */
export function usePushDevice() {
  const query = useQuery({ queryKey: KEY, queryFn: snapshot, staleTime: Infinity, retry: false });
  return query.data ? pushUiState(query.data) : null;
}

/**
 * Registers the service worker and, once per login in this tab, heals the device's subscription.
 * Call it from something mounted on every page; `PushBanner` does.
 */
export function usePushHeal(): void {
  const { data } = useMe();
  const client = useQueryClient();
  const userId = data?.user.id;
  const available = data?.push_available ?? false;
  useEffect(() => {
    if (!available || userId === undefined) return;
    if (isSupported()) registration().catch(() => undefined);
    heal(userId)
      .then(() => client.invalidateQueries({ queryKey: KEY }))
      .catch(() => undefined);
  }, [available, userId, client]);
}

/** Enable, disable, dismiss and test, with the message each outcome shows. */
export function usePushActions() {
  const { data } = useMe();
  const client = useQueryClient();
  const userId = data?.user.id ?? 0;
  const [message, setMessage] = useState("");

  const run = useMutation({
    mutationFn: async (action: () => Promise<string | void>) => {
      setMessage("");
      try {
        const result = await action();
        if (result === "permission") setMessage(TEXT.notGranted);
        else if (typeof result === "string") setMessage(result);
      } catch (err) {
        console.error("push:", err); // the cause (e.g. a push service error) stays visible in DevTools
        setMessage(TEXT.failed);
      } finally {
        await client.invalidateQueries({ queryKey: KEY });
      }
    },
  });

  return {
    message,
    busy: run.isPending,
    enable: () => run.mutate(() => enable(userId)),
    disable: () => run.mutate(() => disable(userId)),
    test: () =>
      run.mutate(async () => {
        try {
          return await sendTest();
        } catch (err) {
          return err instanceof ApiError ? err.message : TEXT.testFailed;
        }
      }),
    dismiss: () => {
      dismiss();
      void client.invalidateQueries({ queryKey: KEY });
    },
  };
}
