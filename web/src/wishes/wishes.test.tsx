import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { FEED_STUBS, ME, apiError, card, json, mockApi, renderApp } from "../test/utils";
import { deltaPercent } from "./WishCard";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

const base = { ...FEED_STUBS, "GET /me": () => json(ME) };

function wish(over: Record<string, unknown> = {}) {
  return {
    id: 7,
    name: "Monitor 27",
    required_terms: ["monitor", "27|27pol"],
    excluded_terms: ["usado"],
    max_price_cents: 129900,
    enabled: true,
    stats: {
      last_price_cents: 119900,
      previous_price_cents: 129900,
      match_count: 3,
      recent_prices_cents: [129900, 119900],
    },
    ...over,
  };
}

function product(over: Record<string, unknown> = {}) {
  return {
    wish: { id: 7, name: "Monitor 27", max_price_cents: 129900 },
    range: "90",
    stats: { lowest_cents: 99900, current_cents: 119900, offer_count: 3 },
    insight: { verdict: "below", average_cents: 125000 },
    points: [],
    chart_svg: '<svg class="chart-svg" data-testid="chart"></svg>',
    matches: { items: [], next_cursor: null },
    retro: { status: "done" },
    ...over,
  };
}

function match(over: Record<string, unknown> = {}) {
  return { ...card(), source: "live", matched_price_cents: 129900, other_product: false, ...over };
}

const detail = {
  ...base,
  "GET /wishes/7": () => json(wish()),
  "GET /wishes/7/product": () => json(product()),
  "GET /wishes/7/matches": () => json({ items: [match()], next_cursor: null }),
  "GET /wishes/7/history": () => json({ status: "done" }),
};

test("deltaPercent rounds half up and hides zero", () => {
  expect(deltaPercent(119900, 129900)).toBe(-8);
  expect(deltaPercent(100, 100)).toBeNull();
  expect(deltaPercent(100, null)).toBeNull();
});

test("the list renders cards with price, delta, alert and counts", async () => {
  mockApi({
    ...base,
    "GET /wishes": () =>
      json([wish(), wish({ id: 8, name: "Teclado", enabled: false, stats: null, required_terms: [] })]),
  });
  renderApp("/wishes");
  const first = (await screen.findByText("Monitor 27")).closest("article")!;
  expect(first).toHaveClass("wish-card");
  expect(within(first).getByText("R$ 1.199,00")).toBeInTheDocument();
  expect(within(first).getByText("8%")).toBeInTheDocument();
  expect(within(first).getByText("abaixo do seu alerta")).toBeInTheDocument();
  expect(within(first).getByText("3 ofertas")).toHaveAttribute("href", "/wishes/7");
  expect(within(first).getByText("Alerta até R$ 1.299,00")).toBeInTheDocument();
  const second = screen.getByText("Teclado").closest("article")!;
  expect(second).toHaveClass("wish-paused");
  expect(within(second).getByText("pausado")).toBeInTheDocument();
  expect(within(second).getByText("sem ofertas ainda")).toBeInTheDocument();
  expect(within(second).getByRole("button", { name: /Retomar/ })).toBeInTheDocument();
});

test("an empty list says so", async () => {
  mockApi({ ...base, "GET /wishes": () => json([]) });
  renderApp("/wishes");
  expect(await screen.findByText("Nenhum desejo ainda")).toBeInTheDocument();
});

test("pause calls the enabled endpoint and refreshes the list", async () => {
  let enabled = true;
  const calls = mockApi({
    ...base,
    "GET /wishes": () => json([wish({ enabled })]),
    "PUT /wishes/7/enabled": ({ body }) => {
      enabled = (body as { enabled: boolean }).enabled;
      return json(wish({ enabled }));
    },
  });
  renderApp("/wishes");
  const user = userEvent.setup();
  await user.click(await screen.findByRole("button", { name: /Pausar/ }));
  expect(await screen.findByRole("button", { name: /Retomar/ })).toBeInTheDocument();
  expect(calls).toContain("PUT /wishes/7/enabled");
});

test("a failed toggle shows the error", async () => {
  mockApi({
    ...base,
    "GET /wishes": () => json([wish()]),
    "PUT /wishes/7/enabled": () => apiError(404, "not_found", "Desejo não encontrado"),
  });
  renderApp("/wishes");
  await userEvent.setup().click(await screen.findByRole("button", { name: /Pausar/ }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Desejo não encontrado");
});

test("the new-wish link opens the form prefilled from the query", async () => {
  mockApi(base);
  renderApp("/wishes/new?name=Monitor%20Gamer&max_price=599,90&required=monitor&required=27");
  expect(await screen.findByLabelText("Nome")).toHaveValue("Monitor Gamer");
  expect(screen.getByLabelText("Preço máximo (R$)")).toHaveValue("599,90");
  expect(screen.getByLabelText("Termos obrigatórios")).toHaveValue("monitor\n27");
});

test("a malformed prefilled price is dropped", async () => {
  mockApi(base);
  renderApp("/wishes/new?max_price=abc");
  expect(await screen.findByLabelText("Preço máximo (R$)")).toHaveValue("");
});

test("saving creates the wish in cents and goes back to the list", async () => {
  let sent: unknown;
  mockApi({
    ...base,
    "GET /wishes": () => json([]),
    "POST /wishes": ({ body }) => {
      sent = body;
      return json(wish(), 201);
    },
  });
  const { router } = renderApp("/wishes/new");
  const user = userEvent.setup();
  await user.type(await screen.findByLabelText("Nome"), " Monitor ");
  await user.type(screen.getByLabelText("Termos obrigatórios"), "monitor{Enter}  27|27pol ");
  await user.type(screen.getByLabelText("Preço máximo (R$)"), "1.299,90");
  await user.click(screen.getByRole("button", { name: /Salvar/ }));
  await waitFor(() => expect(router.state.location.pathname).toBe("/wishes"));
  expect(sent).toEqual({
    name: "Monitor",
    required_terms: ["monitor", "27|27pol"],
    excluded_terms: [],
    max_price_cents: 129990,
  });
});

test("a bad price is refused before any request", async () => {
  const calls = mockApi(base);
  renderApp("/wishes/new");
  const user = userEvent.setup();
  await user.type(await screen.findByLabelText("Nome"), "X");
  await user.type(screen.getByLabelText("Preço máximo (R$)"), "12,345");
  await user.click(screen.getByRole("button", { name: /Salvar/ }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Preço inválido");
  expect(calls.some((c) => c.startsWith("POST"))).toBe(false);
});

test("the API's validation message is shown and the form stays", async () => {
  mockApi({
    ...base,
    "POST /wishes": () =>
      apiError(400, "invalid_wish", "Informe ao menos um termo obrigatório", {
        required_terms: "Informe ao menos um termo obrigatório",
      }),
  });
  const { router } = renderApp("/wishes/new");
  const user = userEvent.setup();
  await user.type(await screen.findByLabelText("Nome"), "X");
  await user.type(screen.getByLabelText("Preço máximo (R$)"), "10");
  await user.click(screen.getByRole("button", { name: /Salvar/ }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Informe ao menos um termo obrigatório");
  expect(router.state.location.pathname).toBe("/wishes/new");
  expect(screen.getByLabelText("Nome")).toHaveValue("X");
});

test("editing loads the wish and puts the changes", async () => {
  let sent: unknown;
  mockApi({
    ...base,
    "GET /wishes": () => json([]),
    "GET /wishes/7": () => json(wish()),
    "PUT /wishes/7": ({ body }) => {
      sent = body;
      return json(wish());
    },
  });
  const { router } = renderApp("/wishes/7/edit");
  const user = userEvent.setup();
  expect(await screen.findByRole("heading", { name: "Editar desejo" })).toBeInTheDocument();
  expect(screen.getByLabelText("Preço máximo (R$)")).toHaveValue("1299,00");
  expect(screen.getByLabelText("Termos proibidos")).toHaveValue("usado");
  await user.clear(screen.getByLabelText("Nome"));
  await user.type(screen.getByLabelText("Nome"), "Novo");
  await user.click(screen.getByRole("button", { name: /Salvar/ }));
  await waitFor(() => expect(router.state.location.pathname).toBe("/wishes"));
  expect(sent).toMatchObject({ name: "Novo", required_terms: ["monitor", "27|27pol"], max_price_cents: 129900 });
});

test("editing someone else's wish shows not found", async () => {
  mockApi({ ...base, "GET /wishes/9": () => apiError(404, "not_found", "Desejo não encontrado") });
  renderApp("/wishes/9/edit");
  expect(await screen.findByRole("alert")).toHaveTextContent("Desejo não encontrado");
});

test("the wish page shows the header, insight, stats and matches", async () => {
  const calls = mockApi(detail);
  renderApp("/wishes/7");
  expect(await screen.findByRole("heading", { name: "Monitor 27", level: 1 })).toBeInTheDocument();
  expect(screen.getByText("ativo")).toBeInTheDocument();
  expect(screen.getByText("usado")).toBeInTheDocument();
  expect(await screen.findByText("abaixo da média")).toBeInTheDocument();
  expect(screen.getByText("Preço atual").closest(".insight")).toHaveClass("insight-below");
  expect(screen.getByText("Média do período: R$ 1.250,00")).toBeInTheDocument();
  expect(screen.getByText("R$ 999,00")).toBeInTheDocument();
  expect(screen.getByTestId("chart")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "90 dias" })).toHaveAttribute("aria-current", "true");
  expect(screen.getByRole("link", { name: "Editar" })).toHaveAttribute("href", "/wishes/7/edit");
  expect(await screen.findByText("Monitor Gamer 27")).toBeInTheDocument();
  expect(screen.getByText("ao vivo")).toHaveClass("source-live");
  expect(screen.getByText("Histórico atualizado")).toBeInTheDocument();
  expect(calls.find((c) => c.startsWith("GET /wishes/7/product"))).toContain("range=90");
});

test("the range switch asks the API for the other range", async () => {
  const calls = mockApi(detail);
  renderApp("/wishes/7");
  await userEvent.setup().click(await screen.findByRole("link", { name: "30 dias" }));
  await waitFor(() => expect(calls.some((c) => c.includes("range=30"))).toBe(true));
  expect(screen.getByRole("link", { name: "30 dias" })).toHaveAttribute("aria-current", "true");
});

test("a retro match carries the history chip and not-comparable flags", async () => {
  mockApi({
    ...detail,
    "GET /wishes/7/matches": () =>
      json({ items: [match({ source: "retro", comparable: false, other_product: true })], next_cursor: null }),
  });
  renderApp("/wishes/7");
  expect(await screen.findByText("histórico")).toHaveClass("source-retro");
  expect(screen.getByText("outro produto")).toBeInTheDocument();
  expect(screen.getByText("não comparável")).toBeInTheDocument();
});

test("matches load more with the cursor", async () => {
  const calls = mockApi({
    ...detail,
    "GET /wishes/7/matches": ({ url }) =>
      url.searchParams.get("cursor")
        ? json({ items: [match({ message_id: "2", title: "Segunda" })], next_cursor: null })
        : json({ items: [match()], next_cursor: "c1" }),
  });
  renderApp("/wishes/7");
  await userEvent.setup().click(await screen.findByRole("button", { name: "Carregar mais" }));
  expect(await screen.findByText("Segunda")).toBeInTheDocument();
  expect(calls.some((c) => c.includes("cursor=c1"))).toBe(true);
  expect(screen.getByText("Fim da lista")).toBeInTheDocument();
});

test("no matches shows the empty state", async () => {
  mockApi({ ...detail, "GET /wishes/7/matches": () => json({ items: [], next_cursor: null }) });
  renderApp("/wishes/7");
  expect(await screen.findByText("Nenhuma oferta ainda")).toBeInTheDocument();
});

test("a running retro polls and, once done, refreshes the chart and the matches", async () => {
  let status = "running";
  let matchCalls = 0;
  mockApi({
    ...detail,
    "GET /wishes/7/product": () => json(product({ retro: { status } })),
    "GET /wishes/7/history": () => json({ status }),
    "GET /wishes/7/matches": () => {
      matchCalls += 1;
      return json({ items: [match()], next_cursor: null });
    },
  });
  vi.useFakeTimers({ shouldAdvanceTime: true });
  renderApp("/wishes/7");
  expect(await screen.findByText("Buscando no histórico…")).toBeInTheDocument();
  status = "done";
  await act(async () => {
    await vi.advanceTimersByTimeAsync(2100);
  });
  expect(await screen.findByText("Histórico atualizado")).toBeInTheDocument();
  await waitFor(() => expect(matchCalls).toBeGreaterThan(1));
});

test("a failed retro offers a retry that starts it again", async () => {
  let status = "failed";
  const calls = mockApi({
    ...detail,
    "GET /wishes/7/product": () => json(product({ retro: { status: "failed" } })),
    "GET /wishes/7/history": () => json({ status }),
    "POST /wishes/7/history/retry": () => {
      status = "running";
      return json({ status: "running" }, 202);
    },
  });
  renderApp("/wishes/7");
  await userEvent.setup().click(await screen.findByRole("button", { name: "Tentar de novo" }));
  expect(await screen.findByText("Buscando no histórico…")).toBeInTheDocument();
  expect(calls).toContain("POST /wishes/7/history/retry");
});

test("removing asks first, deletes and goes to the list", async () => {
  const calls = mockApi({
    ...detail,
    "GET /wishes": () => json([]),
    "DELETE /wishes/7": () => new Response(null, { status: 204 }),
  });
  const confirm = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValueOnce(true);
  const { router } = renderApp("/wishes/7");
  const user = userEvent.setup();
  await user.click(await screen.findByRole("button", { name: /Remover/ }));
  expect(calls).not.toContain("DELETE /wishes/7");
  await user.click(screen.getByRole("button", { name: /Remover/ }));
  await waitFor(() => expect(router.state.location.pathname).toBe("/wishes"));
  expect(calls).toContain("DELETE /wishes/7");
  expect(confirm).toHaveBeenCalledWith("Remover este desejo e o histórico de ofertas dele?");
});

test("a wish that is not yours is not found", async () => {
  mockApi({ ...base, "GET /wishes/9": () => apiError(404, "not_found", "Desejo não encontrado"),
    "GET /wishes/9/product": () => apiError(404, "not_found", "Desejo não encontrado"),
    "GET /wishes/9/matches": () => apiError(404, "not_found", "Desejo não encontrado") });
  renderApp("/wishes/9");
  expect(await screen.findByText("Desejo não encontrado")).toBeInTheDocument();
});
