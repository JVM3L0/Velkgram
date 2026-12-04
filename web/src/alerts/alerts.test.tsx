import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { FEED_STUBS, ME, apiError, json, mockApi, renderApp } from "../test/utils";
import { formatWhen } from "./AlertCard";

afterEach(() => vi.unstubAllGlobals());

const base = { ...FEED_STUBS, "GET /me": () => json(ME) };

function alert(over: Record<string, unknown> = {}) {
  return {
    kind: "offer",
    status: "sent",
    wish_id: 7,
    wish: "Monitor 27",
    channel_id: "-1001234567890123456",
    message_id: "9007199254740993",
    channel: "Promoções",
    price_cents: 129900,
    over_max: false,
    coupon_codes: [],
    dedup_keys: 1,
    latency_telegram_ms: 120,
    latency_internal_ms: 15,
    created_at: "2026-12-04T15:30:00Z",
    telegram_url: "https://t.me/c/1234567890123456/9007199254740993",
    product_url: "https://store.example/p/1",
    error_note: null,
    ...over,
  };
}

test("an alert renders with its status, price, latency and links as the old pages card", async () => {
  mockApi({
    ...base,
    "GET /alerts": () => json({ items: [alert()], next_cursor: null }),
  });
  renderApp("/alerts");
  const card = (await screen.findByText("Monitor 27")).closest("li")!;
  expect(card).toHaveClass("alert-card", "alert-sent");
  expect(within(card).getByText("enviado")).toHaveClass("status-sent");
  expect(within(card).getByText("R$ 1.299,00")).toBeInTheDocument();
  expect(within(card).getByText("Promoções")).toBeInTheDocument();
  expect(within(card).getByText("Telegram 120 ms · interno 15 ms · 1 chave")).toBeInTheDocument();
  const when = card.querySelector("time")!;
  expect(when).toHaveAttribute("datetime", "2026-12-04T15:30:00Z");
  expect(when).toHaveTextContent(/^\d\d\/\d\d\/2026 \d\d:\d\d$/);
  const product = within(card).getByRole("link", { name: /Produto/ });
  expect(product).toHaveAttribute("href", "https://store.example/p/1");
  expect(product).toHaveAttribute("target", "_blank");
  expect(product).toHaveAttribute("rel", "noopener noreferrer");
  expect(within(card).getByRole("link", { name: /Abrir/ })).toHaveAttribute(
    "href",
    "https://t.me/c/1234567890123456/9007199254740993",
  );
  expect(screen.getByText("Fim da lista")).toBeInTheDocument();
});

test("the date is DD/MM/YYYY HH:MM in local time", () => {
  expect(formatWhen(new Date(2026, 0, 5, 9, 7))).toBe("05/01/2026 09:07");
});

test("coupons, the over-limit flag, unknown prices, error notes and plural keys", async () => {
  mockApi({
    ...base,
    "GET /alerts": () =>
      json({
        items: [
          alert({
            kind: "coupon",
            status: "failed",
            coupon_codes: ["A1", "B2"],
            over_max: true,
            price_cents: null,
            dedup_keys: 3,
            product_url: null,
            error_note: "Telegram não configurado: informe o seu id em Perfil para receber alertas",
          }),
        ],
        next_cursor: null,
      }),
  });
  renderApp("/alerts");
  const card = (await screen.findByText("Monitor 27")).closest("li")!;
  expect(card).toHaveClass("alert-failed");
  expect(within(card).getByText("falhou")).toBeInTheDocument();
  expect(within(card).getByText("cupom A1, B2")).toBeInTheDocument();
  expect(within(card).getByText("acima do limite")).toBeInTheDocument();
  expect(within(card).getByText("preço não identificado")).toBeInTheDocument();
  expect(within(card).getByText(/Telegram não configurado/)).toBeInTheDocument();
  expect(within(card).getByText(/3 chaves/)).toBeInTheDocument();
  expect(within(card).queryByRole("link", { name: /Produto/ })).not.toBeInTheDocument();
});

test("the cursor pages the history and 'Carregar mais' asks for the next page", async () => {
  const seen: (string | null)[] = [];
  mockApi({
    ...base,
    "GET /alerts": ({ url }) => {
      const cursor = url.searchParams.get("cursor");
      seen.push(cursor);
      return json(
        cursor
          ? { items: [alert({ wish: "Segundo", message_id: "2" })], next_cursor: null }
          : { items: [alert({ wish: "Primeiro" })], next_cursor: "c2" },
      );
    },
  });
  renderApp("/alerts");
  await screen.findByText("Primeiro");
  await userEvent.click(screen.getByRole("button", { name: "Carregar mais" }));
  expect(await screen.findByText("Segundo")).toBeInTheDocument();
  expect(seen).toEqual([null, "c2"]);
  expect(screen.queryByRole("button", { name: "Carregar mais" })).not.toBeInTheDocument();
});

test("an empty history says so and links to the wishes", async () => {
  mockApi({ ...base, "GET /alerts": () => json({ items: [], next_cursor: null }) });
  renderApp("/alerts");
  expect(await screen.findByText("Nenhum alerta ainda")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: /Ver desejos/ })).toHaveAttribute("href", "/wishes");
});

test("a failed load offers to try again", async () => {
  let fail = true;
  mockApi({
    ...base,
    "GET /alerts": () =>
      fail ? apiError(500, "error", "Falha") : json({ items: [alert()], next_cursor: null }),
  });
  renderApp("/alerts");
  const retry = await screen.findByRole("button", { name: "Tentar de novo" }, { timeout: 5000 });
  fail = false;
  await userEvent.click(retry);
  expect(await screen.findByText("Monitor 27")).toBeInTheDocument();
});
