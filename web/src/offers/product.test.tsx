import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { ME, apiError, json, mockApi, renderApp } from "../test/utils";

afterEach(() => vi.unstubAllGlobals());

const PATH = "/produto/-1001234567890123456/9007199254740993";
const ENDPOINT = "GET /offers/-1001234567890123456/9007199254740993";

function product(over: Record<string, unknown> = {}) {
  return {
    channel_id: "-1001234567890123456",
    message_id: "9007199254740993",
    title: "Monitor Gamer 27",
    store: "amazon",
    range: "90",
    stats: { lowest_cents: 110000, current_cents: 129900, offer_count: 7 },
    insight: { verdict: "below", average_cents: 150000 },
    points: [],
    chart_svg: '<svg class="chart-svg" viewBox="0 0 10 10"><title>grafico</title></svg>',
    stores: [
      {
        store: "amazon",
        store_name: "Amazon",
        latest_cents: 129900,
        lowest_cents: 110000,
        lowest_at: "2026-12-01T15:00:00Z",
        offers: 3,
        last_seen_at: "2026-12-04T12:00:00Z",
        history_cents: [150000, 140000, 129900],
        link: "https://amazon.example/p",
        cheapest_now: false,
      },
      {
        store: "kabum",
        store_name: "Kabum",
        latest_cents: 120000,
        lowest_cents: 120000,
        lowest_at: "2026-12-03T15:00:00Z",
        offers: 1,
        last_seen_at: "2026-12-03T12:00:00Z",
        history_cents: [120000],
        link: null,
        cheapest_now: true,
      },
    ],
    other_stores: true,
    offers: [
      {
        store: "kabum",
        store_name: "Kabum",
        price_cents: 120000,
        at: "2026-12-03T12:00:00Z",
        link: "https://kabum.example/o",
        channel_id: "-1001234567890123456",
        message_id: "5",
      },
    ],
    ...over,
  };
}

const base = { "GET /me": () => json(ME) };

test("the product page shows the insight, stores and offers", async () => {
  const calls = mockApi({ ...base, [ENDPOINT]: () => json(product()) });
  renderApp(PATH);
  expect(await screen.findByRole("heading", { name: "Monitor Gamer 27", level: 1 })).toBeInTheDocument();
  expect(calls.some((c) => c.startsWith(`${ENDPOINT}?range=90`))).toBe(true);
  expect(screen.getByText("Preço atual")).toBeInTheDocument();
  expect(screen.getByText("abaixo da média")).toBeInTheDocument();
  expect(screen.getByText(/Média do período: R\$\s*1\.500,00/)).toBeInTheDocument();
  expect(screen.getByText("Menor preço (sempre)").nextSibling).toHaveTextContent(/R\$\s*1\.100,00/);
  expect(screen.getByText("mais barato agora")).toBeInTheDocument();
  expect(document.querySelector(".chart-frame svg.chart-svg")).not.toBeNull();
  const stores = within(screen.getByRole("heading", { name: "Por loja" }).closest("section")!);
  expect(stores.getAllByRole("listitem")).toHaveLength(2);
  // A sparkline only for stores with two or more offers.
  expect(document.querySelectorAll(".store-spark")).toHaveLength(1);
  expect(stores.getByText(/1 oferta ·/)).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Abrir a oferta da Kabum" })).toHaveAttribute("href", "https://kabum.example/o");
  expect(screen.getByRole("link", { name: "Abrir a oferta da Kabum" })).toHaveAttribute("target", "_blank");
  expect(screen.queryByText(/Não encontrei este produto/)).not.toBeInTheDocument();
});

test("the range switch reloads with the chosen range and keeps it in the URL", async () => {
  const calls = mockApi({
    ...base,
    [ENDPOINT]: ({ url }) => json(product({ range: url.searchParams.get("range") })),
  });
  const { router } = renderApp(`${PATH}?range=30`);
  await screen.findByRole("heading", { name: "Monitor Gamer 27" });
  expect(calls.some((c) => c.includes("range=30"))).toBe(true);
  expect(screen.getByRole("link", { name: "30 dias" })).toHaveAttribute("aria-current", "true");
  await userEvent.click(screen.getByRole("link", { name: "Tudo" }));
  expect(router.state.location.search).toBe("?range=all");
  expect(await screen.findByRole("link", { name: "Tudo" })).toHaveAttribute("aria-current", "true");
  expect(calls.some((c) => c.includes("range=all"))).toBe(true);
});

test("a product sold in one store only says so, with no verdict price when unknown", async () => {
  mockApi({
    ...base,
    [ENDPOINT]: () =>
      json(
        product({
          other_stores: false,
          stats: { lowest_cents: null, current_cents: null, offer_count: 0 },
          insight: { verdict: "unknown", average_cents: null },
          stores: [],
          offers: [],
        }),
      ),
  });
  renderApp(PATH);
  expect(await screen.findByText(/Não encontrei este produto em outras lojas/)).toBeInTheDocument();
  expect(screen.getByText("Poucos dados para comparar")).toBeInTheDocument();
  expect(screen.queryByText("Preço atual")).not.toBeInTheDocument();
  expect(screen.getByText("Ofertas", { selector: "dt" }).nextSibling).toHaveTextContent("—");
  expect(screen.queryByRole("heading", { name: "Por loja" })).not.toBeInTheDocument();
});

test("an unknown product shows the API message and a way back", async () => {
  mockApi({ ...base, [ENDPOINT]: () => apiError(404, "not_found", "Produto não encontrado") });
  renderApp(PATH);
  expect(await screen.findByText("Produto não encontrado")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Voltar às ofertas" })).toHaveAttribute("href", "/");
});

test("a failed load offers a retry", async () => {
  let ok = false;
  mockApi({
    ...base,
    [ENDPOINT]: () => (ok ? json(product()) : apiError(500, "error", "Algo deu errado")),
  });
  renderApp(PATH);
  const retry = await screen.findByRole("button", { name: "Tentar de novo" }, { timeout: 5000 });
  ok = true;
  await userEvent.click(retry);
  expect(await screen.findByRole("heading", { name: "Monitor Gamer 27" })).toBeInTheDocument();
});
