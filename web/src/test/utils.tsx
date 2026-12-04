import { render } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router-dom";

import { Providers, makeQueryClient } from "../app/providers";
import { routes } from "../app/router";

type Handler = (request: { url: URL; method: string; body: unknown }) => Response | Promise<Response>;

export function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

export function apiError(status: number, code: string, message: string, fields = {}): Response {
  return json({ error: { code, message, fields } }, status);
}

/** Routes fetch by "METHOD /path" (the path without `/api/v1`); an unknown call fails the test. */
export function mockApi(handlers: Record<string, Handler>) {
  const calls: string[] = [];
  vi.stubGlobal("fetch", async (input: string, init: RequestInit = {}) => {
    const url = new URL(input, "http://localhost");
    const method = init.method ?? "GET";
    const key = `${method} ${url.pathname.replace("/api/v1", "")}`;
    calls.push(`${key}${url.search}`);
    const handler = handlers[key];
    if (!handler) throw new Error(`unmocked call: ${key}`);
    const body = typeof init.body === "string" ? JSON.parse(init.body) : undefined;
    return handler({ url, method, body });
  });
  return calls;
}

export function renderApp(path = "/") {
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  const client = makeQueryClient();
  const view = render(
    <Providers client={client}>
      <RouterProvider router={router} />
    </Providers>,
  );
  return { router, client, ...view };
}

export const ME = {
  user: { id: 1, username: "ana", role: "user", telegram_configured: false, telegram_chat_id: null },
  theme: "system",
  push_available: false,
};

export function card(over: Record<string, unknown> = {}) {
  return {
    channel_id: "-1001234567890123456",
    message_id: "9007199254740993",
    channel_name: "Promoções",
    title: "Monitor Gamer 27",
    price_cents: 129900,
    store: "amazon",
    store_name: "Amazon",
    image_url: null,
    kind: "product",
    link: null,
    product_url: null,
    cart_link: null,
    redeem_link: null,
    text: null,
    posted_at: "2026-12-04T12:00:00Z",
    comparable: true,
    deleted: false,
    sold_out: false,
    repost_count: 0,
    seen_channels: [],
    peers: [],
    coupons: [],
    coupon_tiers: [],
    coupon_discount: null,
    coupon_min_cents: null,
    coupon_scope: null,
    store_coupons: 0,
    ...over,
  };
}

export const EMPTY_FEED = { items: [], next_cursor: null, newest_cursor: "n0" };
export const OPTIONS = {
  stores: [{ key: "amazon", name: "Amazon" }],
  channels: [{ id: "-1001234567890123456", name: "Promoções" }],
};

/** The feed endpoints with an empty feed, for tests that only need an authenticated shell. */
export const FEED_STUBS: Record<string, Handler> = {
  "GET /offers": () => json(EMPTY_FEED),
  "GET /offers/filters": () => json(OPTIONS),
  "GET /offers/new": () => json({ count: 0, capped: false }),
};
