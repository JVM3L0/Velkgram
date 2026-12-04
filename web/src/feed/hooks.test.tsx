import { QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";

import { makeQueryClient } from "../app/providers";
import { json, mockApi } from "../test/utils";
import { NO_FILTERS } from "./filters";
import { NEW_POLL_MS, useFeed, useNewCount } from "./hooks";

function wrapper() {
  const client = makeQueryClient();
  return ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>{children}</QueryClientProvider>
  );
}

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

test("the feed follows next_cursor and stops when it is null", async () => {
  const seen: (string | null)[] = [];
  mockApi({
    "GET /offers": ({ url }) => {
      const cursor = url.searchParams.get("cursor");
      seen.push(cursor);
      return json(
        cursor
          ? { items: [{ title: "b" }], next_cursor: null, newest_cursor: null }
          : { items: [{ title: "a" }], next_cursor: "c2", newest_cursor: "n1" },
      );
    },
  });
  const { result } = renderHook(() => useFeed(NO_FILTERS), { wrapper: wrapper() });
  await waitFor(() => expect(result.current.data?.pages).toHaveLength(1));
  expect(result.current.hasNextPage).toBe(true);
  await act(() => result.current.fetchNextPage());
  await waitFor(() => expect(result.current.data?.pages).toHaveLength(2));
  expect(result.current.hasNextPage).toBe(false);
  expect(seen).toEqual([null, "c2"]);
});

test("the new count is not asked without a cursor", async () => {
  const calls = mockApi({});
  renderHook(() => useNewCount(NO_FILTERS, null), { wrapper: wrapper() });
  await new Promise((r) => setTimeout(r, 20));
  expect(calls).toEqual([]);
});

test("the new count sends the cursor and the same filters, and polls every 30 s", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const calls = mockApi({ "GET /offers/new": () => json({ count: 3, capped: false }) });
  const filters = { ...NO_FILTERS, q: "tv", stores: ["a", "b"] };
  const { result } = renderHook(() => useNewCount(filters, "n1"), { wrapper: wrapper() });
  await waitFor(() => expect(result.current.data).toEqual({ count: 3, capped: false }));
  expect(calls[0]).toContain("since=n1");
  expect(calls[0]).toContain("q=tv");
  expect(calls[0]).toContain("store=a&store=b");
  await act(() => vi.advanceTimersByTimeAsync(NEW_POLL_MS + 100));
  expect(calls.length).toBeGreaterThanOrEqual(2);
});

test("a new cursor asks again from the new point (the count resets)", async () => {
  const sinces: (string | null)[] = [];
  mockApi({
    "GET /offers/new": ({ url }) => {
      sinces.push(url.searchParams.get("since"));
      return json({ count: sinces.length === 1 ? 4 : 0, capped: false });
    },
  });
  const { result, rerender } = renderHook(({ since }) => useNewCount(NO_FILTERS, since), {
    wrapper: wrapper(),
    initialProps: { since: "n1" },
  });
  await waitFor(() => expect(result.current.data?.count).toBe(4));
  rerender({ since: "n2" });
  await waitFor(() => expect(result.current.data?.count).toBe(0));
  expect(sinces).toEqual(["n1", "n2"]);
});
