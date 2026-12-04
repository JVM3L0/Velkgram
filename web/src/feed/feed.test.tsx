import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { FEED_STUBS, ME, OPTIONS, card, json, mockApi, renderApp } from "../test/utils";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

const base = { ...FEED_STUBS, "GET /me": () => json(ME) };

test("the feed renders its cards and keeps the Telegram ids as strings", async () => {
  mockApi({
    ...base,
    "GET /offers": () =>
      json({
        items: [
          card(),
          card({ message_id: "2", title: "Teclado", price_cents: 25000, peers: [{ store: "kabum", store_name: "Kabum", price_cents: 20000, cheaper: true }] }),
        ],
        next_cursor: null,
        newest_cursor: "n1",
      }),
  });
  renderApp("/");
  expect(await screen.findByText("Monitor Gamer 27")).toBeInTheDocument();
  expect(screen.getByText("R$ 1.299,00")).toBeInTheDocument();
  expect(screen.getByText(/Mais barato em Kabum \(R\$ 200,00\)/)).toBeInTheDocument();
  const first = screen.getByText("Monitor Gamer 27").closest("li")!;
  expect(first).toHaveAttribute("data-channel-id", "-1001234567890123456");
  expect(first).toHaveAttribute("data-message-id", "9007199254740993");
});

test("an empty feed says so", async () => {
  mockApi(base);
  renderApp("/");
  expect(await screen.findByText("Nenhuma oferta encontrada.")).toBeInTheDocument();
});

test("the URL filters reach the API, with the stores repeated", async () => {
  const calls = mockApi(base);
  renderApp("/?q=tv&min=1000&store=amazon&store=kabum&priced=true");
  await screen.findByText("Nenhuma oferta encontrada.");
  const feed = calls.find((c) => c.startsWith("GET /offers?"))!;
  expect(feed).toContain("q=tv");
  expect(feed).toContain("min=1000");
  expect(feed).toContain("store=amazon&store=kabum");
  expect(feed).toContain("priced=true");
  expect(feed).toContain("limit=30");
});

test("applying the filter sheet writes the filters to the URL", async () => {
  mockApi({ ...base, "GET /offers/filters": () => json(OPTIONS) });
  const { router } = renderApp("/");
  const user = userEvent.setup();
  await user.click(await screen.findByRole("button", { name: "Filtros" }));
  const sheet = await screen.findByRole("dialog", { name: "Filtros" });
  await user.type(within(sheet).getByLabelText("Preço máximo (R$)"), "2.500");
  await user.click(await within(sheet).findByRole("checkbox", { name: "Amazon" }));
  await user.click(within(sheet).getByRole("checkbox", { name: "Só com preço" }));
  await user.click(within(sheet).getByRole("button", { name: "Aplicar" }));
  await waitFor(() => expect(router.state.location.search).toContain("max=250000"));
  expect(router.state.location.search).toContain("store=amazon");
  expect(router.state.location.search).toContain("priced=true");
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
});

test("Escape closes the filter sheet", async () => {
  mockApi(base);
  renderApp("/");
  const user = userEvent.setup();
  await user.click(await screen.findByRole("button", { name: "Filtros" }));
  await screen.findByRole("dialog");
  await user.keyboard("{Escape}");
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
});

test("typing in the search waits, then filters", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  mockApi(base);
  const { router } = renderApp("/");
  const box = await screen.findByLabelText("Buscar ofertas");
  const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
  await user.type(box, "monitor");
  expect(router.state.location.search).toBe("");
  await act(() => vi.advanceTimersByTimeAsync(500));
  expect(router.state.location.search).toBe("?q=monitor");
});

test("offers that arrive raise the banner; the tap returns to the first page and resets the count", async () => {
  let arrived = true;
  let cursor = "n1";
  mockApi({
    ...base,
    "GET /offers": () => json({ items: [card()], next_cursor: null, newest_cursor: cursor }),
    "GET /offers/new": ({ url }) => {
      expect(url.searchParams.get("since")).toBe(cursor);
      return json({ count: arrived ? 3 : 0, capped: false });
    },
  });
  window.scrollTo = vi.fn();
  renderApp("/");
  const banner = await screen.findByRole("button", { name: "3 ofertas novas" });
  arrived = false;
  cursor = "n2";
  await userEvent.setup().click(banner);
  // The banner leaves: gone, or inert while its exit animation finishes (jsdom frames are slow).
  await waitFor(() => {
    const left = screen.queryByRole("button", { name: /ofertas novas/ });
    expect(left === null || left.hasAttribute("inert")).toBe(true);
  });
  expect(window.scrollTo).toHaveBeenCalledWith({ top: 0, behavior: "smooth" });
});

test("a capped count reads 99+", async () => {
  mockApi({ ...base, "GET /offers/new": () => json({ count: 99, capped: true }) });
  renderApp("/");
  expect(await screen.findByRole("button", { name: "99+ ofertas novas" })).toBeInTheDocument();
});

test("with reduced motion a card does not travel or scale", async () => {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: query.includes("prefers-reduced-motion"),
    media: query,
    addEventListener: () => {},
    removeEventListener: () => {},
  }));
  mockApi({ ...base, "GET /offers": () => json({ items: [card()], next_cursor: null, newest_cursor: "n1" }) });
  renderApp("/");
  const li = (await screen.findByText("Monitor Gamer 27")).closest("li")!;
  expect(li.style.transform === "" || li.style.transform === "none").toBe(true);
});

test("a search typed just before applying the sheet keeps the sheet's filters", async () => {
  mockApi({ ...base, "GET /offers/filters": () => json(OPTIONS) });
  const { router } = renderApp("/");
  const user = userEvent.setup();
  await user.type(await screen.findByLabelText("Buscar ofertas"), "ps5");
  await user.click(screen.getByRole("button", { name: "Filtros" }));
  const sheet = await screen.findByRole("dialog", { name: "Filtros" });
  await user.type(within(sheet).getByLabelText("Preço máximo (R$)"), "100");
  await user.click(within(sheet).getByRole("button", { name: "Aplicar" }));
  await waitFor(() => expect(router.state.location.search).toContain("max=10000"));
  await new Promise((r) => setTimeout(r, 700));
  expect(router.state.location.search).toContain("max=10000");
  expect(router.state.location.search).toContain("q=ps5");
});

test("an invalid price in the sheet is explained and nothing is applied", async () => {
  mockApi(base);
  const { router } = renderApp("/");
  const user = userEvent.setup();
  await user.click(await screen.findByRole("button", { name: "Filtros" }));
  const sheet = await screen.findByRole("dialog", { name: "Filtros" });
  await user.type(within(sheet).getByLabelText("Preço mínimo (R$)"), "abc");
  await user.click(within(sheet).getByRole("button", { name: "Aplicar" }));
  expect(await within(sheet).findByText(/Informe um valor/)).toBeInTheDocument();
  expect(router.state.location.search).toBe("");
});

test("closing the sheet returns the focus to the Filtros button", async () => {
  mockApi(base);
  renderApp("/");
  const user = userEvent.setup();
  const button = await screen.findByRole("button", { name: "Filtros" });
  await user.click(button);
  await screen.findByRole("dialog");
  await user.keyboard("{Escape}");
  await waitFor(() => expect(button).toHaveFocus());
});

test("Tab stays inside the open sheet", async () => {
  mockApi({ ...base, "GET /offers/filters": () => json(OPTIONS) });
  renderApp("/");
  const user = userEvent.setup();
  await user.click(await screen.findByRole("button", { name: "Filtros" }));
  const sheet = await screen.findByRole("dialog", { name: "Filtros" });
  for (let i = 0; i < 12; i++) await user.tab();
  expect(sheet).toContainElement(document.activeElement as HTMLElement);
});
