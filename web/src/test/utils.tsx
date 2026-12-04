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
