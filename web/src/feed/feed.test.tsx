import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { FEED_STUBS, ME, OPTIONS, card, json, mockApi, renderApp } from "../test/utils";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

const base = { ...FEED_STUBS, "GET /me": () => json(ME) };

test("the feed renders the old pages card with its ids kept as strings", async () => {
  mockApi({
    ...base,
    "GET /offers": () =>
      json({
        items: [
          card(),
          card({
            message_id: "2",
            title: "Teclado",
            price_cents: 25000,
            peers: [{ store: "kabum", store_name: "Kabum", price_cents: 20000, cheaper: true }],
          }),
        ],
        next_cursor: null,
        newest_cursor: "n1",
      }),
  });
  renderApp("/");
  expect(await screen.findByText("Monitor Gamer 27")).toBeInTheDocument();
  expect(screen.getByText("R$ 1.299,00")).toBeInTheDocument();
  expect(screen.getByText(/Kabum R\$\s*200,00/)).toBeInTheDocument();
  const first = screen.getByText("Monitor Gamer 27").closest("article")!;
  expect(first).toHaveClass("offer", "offer-product");
  expect(first).toHaveAttribute("data-channel-id", "-1001234567890123456");
  expect(first).toHaveAttribute("data-message-id", "9007199254740993");
  expect(screen.getByText("Fim da lista")).toBeInTheDocument();
});

test("the shell carries the old pages rail, tabs and title", async () => {
  mockApi(base);
  renderApp("/");
  await screen.findByLabelText("Buscar ofertas");
  expect(screen.getByRole("heading", { name: "Ofertas", level: 1 })).toBeInTheDocument();
  expect(screen.getAllByRole("link", { name: /Desejos/ })[0]).toHaveAttribute("href", "/wishes");
  expect(screen.getByRole("link", { name: /Cupons/ })).toHaveAttribute("href", "/cupons");
  expect(screen.queryByRole("link", { name: /Canais/ })).not.toBeInTheDocument(); // admins only
});

test("an empty feed says so", async () => {
  mockApi(base);
  renderApp("/");
  expect(await screen.findByText("Nenhuma oferta encontrada")).toBeInTheDocument();
});

test("the URL filters reach the API, with the stores repeated", async () => {
  const calls = mockApi(base);
  renderApp("/?q=tv&min=1000&store=amazon&store=kabum&priced=true");
  await screen.findByText("Nenhuma oferta encontrada");
  const feed = calls.find((c) => c.startsWith("GET /offers?"))!;
  expect(feed).toContain("q=tv");
  expect(feed).toContain("min=1000");
  expect(feed).toContain("store=amazon&store=kabum");
  expect(feed).toContain("priced=true");
  expect(feed).toContain("limit=30");
});

test("a store chip, the switch and the channel apply at once", async () => {
  mockApi({ ...base, "GET /offers/filters": () => json(OPTIONS) });
  const { router } = renderApp("/");
  const user = userEvent.setup();
  await user.click(await screen.findByRole("button", { name: "Filtros" }));
  await user.click(await screen.findByRole("checkbox", { name: "Amazon" }));
  await waitFor(() => expect(router.state.location.search).toContain("store=amazon"));
  await user.click(screen.getByRole("checkbox", { name: "Só com preço" }));
  await waitFor(() => expect(router.state.location.search).toContain("priced=true"));
  await user.selectOptions(screen.getByLabelText("Canal"), "-1001234567890123456");
  await waitFor(() => expect(router.state.location.search).toContain("channel=-1001234567890123456"));
});

test("a price applies when the field loses focus", async () => {
  mockApi(base);
  const { router } = renderApp("/");
  const user = userEvent.setup();
  await user.click(await screen.findByRole("button", { name: "Filtros" }));
  await user.type(await screen.findByLabelText("Máximo (R$)"), "2.500");
  expect(router.state.location.search).toBe("");
  await user.tab();
  await waitFor(() => expect(router.state.location.search).toContain("max=250000"));
});

test("an invalid price is explained and nothing is applied", async () => {
  mockApi(base);
  const { router } = renderApp("/");
  const user = userEvent.setup();
  await user.click(await screen.findByRole("button", { name: "Filtros" }));
  await user.type(await screen.findByLabelText("Mínimo (R$)"), "abc");
  await user.tab();
  expect(await screen.findByText(/Informe um valor/)).toBeInTheDocument();
  expect(router.state.location.search).toBe("");
});

test("the Filtros button opens the panel and Ver ofertas closes it", async () => {
  mockApi(base);
  renderApp("/");
  const user = userEvent.setup();
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  await user.click(await screen.findByRole("button", { name: "Filtros" }));
  const panel = await screen.findByRole("dialog", { name: "Filtros" });
  await user.click(within(panel).getByRole("button", { name: "Ver ofertas" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
});

test("the list view is kept in the URL", async () => {
  mockApi(base);
  const { router } = renderApp("/");
  const user = userEvent.setup();
  await user.click(await screen.findByRole("radio", { name: /Lista/ }));
  await waitFor(() => expect(router.state.location.search).toBe("?view=list"));
  expect(document.getElementById("feed")).toHaveClass("feed-list");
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

test("a search typed just before a filter keeps the filter", async () => {
  mockApi({ ...base, "GET /offers/filters": () => json(OPTIONS) });
  const { router } = renderApp("/");
  const user = userEvent.setup();
  await user.click(await screen.findByRole("button", { name: "Filtros" }));
  await user.type(await screen.findByLabelText("Buscar ofertas"), "ps5");
  await user.click(await screen.findByRole("checkbox", { name: "Amazon" }));
  await waitFor(() => expect(router.state.location.search).toContain("store=amazon"));
  await new Promise((r) => setTimeout(r, 700));
  expect(router.state.location.search).toContain("store=amazon");
  expect(router.state.location.search).toContain("q=ps5");
});

test("offers that arrive raise the pill; the tap returns to the first page and resets the count", async () => {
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
  const pill = await screen.findByRole("button", { name: /3 ofertas novas/ });
  arrived = false;
  cursor = "n2";
  await userEvent.setup().click(pill);
  // The pill leaves: gone, or inert while its exit animation finishes (jsdom frames are slow).
  await waitFor(() => {
    const left = screen.queryByRole("button", { name: /ofertas novas/ });
    expect(left === null || left.hasAttribute("inert")).toBe(true);
  });
  expect(window.scrollTo).toHaveBeenCalledWith({ top: 0, behavior: "smooth" });
});

test("a capped count reads 99+", async () => {
  mockApi({ ...base, "GET /offers/new": () => json({ count: 99, capped: true }) });
  renderApp("/");
  expect(await screen.findByRole("button", { name: /99\+ ofertas novas/ })).toBeInTheDocument();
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
  const article = (await screen.findByText("Monitor Gamer 27")).closest("article")!;
  expect(article.style.transform === "" || article.style.transform === "none").toBe(true);
});

test("the Carregar mais button asks for the next page and the list ends with Fim da lista", async () => {
  const seen: (string | null)[] = [];
  mockApi({
    ...base,
    "GET /offers": ({ url }) => {
      const cursor = url.searchParams.get("cursor");
      seen.push(cursor);
      return json(
        cursor
          ? { items: [card({ message_id: "2", title: "Segunda página" })], next_cursor: null, newest_cursor: null }
          : { items: [card()], next_cursor: "c2", newest_cursor: "n1" },
      );
    },
  });
  renderApp("/");
  const user = userEvent.setup();
  await user.click(await screen.findByRole("button", { name: "Carregar mais" }));
  expect(await screen.findByText("Segunda página")).toBeInTheDocument();
  expect(seen).toEqual([null, "c2"]);
  expect(await screen.findByText("Fim da lista")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Carregar mais" })).not.toBeInTheDocument();
});

test("a failed next page is said on the button, which tries again", async () => {
  let fail = true;
  mockApi({
    ...base,
    "GET /offers": ({ url }) => {
      if (url.searchParams.get("cursor") && fail) return new Response("x", { status: 502 });
      return json(
        url.searchParams.get("cursor")
          ? { items: [card({ message_id: "2", title: "Segunda página" })], next_cursor: null, newest_cursor: null }
          : { items: [card()], next_cursor: "c2", newest_cursor: "n1" },
      );
    },
  });
  renderApp("/");
  const user = userEvent.setup();
  await user.click(await screen.findByRole("button", { name: "Carregar mais" }));
  const retry = await screen.findByRole("button", { name: /Falha ao carregar/ }, { timeout: 10000 });
  fail = false;
  await user.click(retry);
  expect(await screen.findByText("Segunda página")).toBeInTheDocument();
}, 20000);

test("a coupon code is copied and the tag says so", async () => {
  mockApi({
    ...base,
    "GET /offers": () => json({ items: [card({ coupons: ["PROMO10"] })], next_cursor: null, newest_cursor: "n1" }),
  });
  renderApp("/");
  const user = userEvent.setup(); // installs its own clipboard on `navigator`
  const writeText = vi.spyOn(navigator.clipboard, "writeText");
  await user.click(await screen.findByRole("button", { name: "Copiar cupom PROMO10" }));
  expect(writeText).toHaveBeenCalledWith("PROMO10");
  expect(await screen.findByText("Copiado")).toBeInTheDocument();
});

test("the back-to-top button appears after about two screens and scrolls up", async () => {
  mockApi({ ...base, "GET /offers": () => json({ items: [card()], next_cursor: null, newest_cursor: "n1" }) });
  window.scrollTo = vi.fn();
  renderApp("/");
  await screen.findByText("Monitor Gamer 27");
  expect(screen.queryByRole("button", { name: "Voltar ao topo" })).not.toBeInTheDocument();
  Object.defineProperty(window, "scrollY", { value: window.innerHeight * 3, configurable: true });
  act(() => {
    window.dispatchEvent(new Event("scroll"));
  });
  const top = await screen.findByRole("button", { name: "Voltar ao topo" });
  await userEvent.setup().click(top);
  expect(window.scrollTo).toHaveBeenCalledWith({ top: 0, behavior: "smooth" });
  Object.defineProperty(window, "scrollY", { value: 0, configurable: true });
});

test("while the first page loads the skeleton cards stand in", async () => {
  mockApi({ ...base, "GET /offers": () => new Promise<Response>(() => {}) });
  const { container } = renderApp("/");
  await screen.findByLabelText("Buscar ofertas");
  await waitFor(() => expect(container.querySelectorAll(".offer-skeleton")).toHaveLength(4));
  expect(screen.getByText("Carregando ofertas…")).toBeInTheDocument();
});

test("pulling down at the top refreshes the feed; a short pull does not", async () => {
  const calls = mockApi({
    ...base,
    "GET /offers": () => json({ items: [card()], next_cursor: null, newest_cursor: "n1" }),
  });
  renderApp("/");
  await screen.findByText("Monitor Gamer 27");
  const feedCalls = () => calls.filter((c) => c.startsWith("GET /offers?")).length;
  const before = feedCalls();
  const touch = (y: number) => ({ touches: [{ clientY: y }], cancelable: true });
  // Too short: 60 px of finger is 30 px of pull, under the threshold.
  fireEvent.touchStart(window, touch(0));
  fireEvent.touchMove(window, touch(60));
  fireEvent.touchEnd(window);
  await new Promise((r) => setTimeout(r, 100));
  expect(feedCalls()).toBe(before);
  // Far enough: 200 px of finger passes the threshold.
  fireEvent.touchStart(window, touch(0));
  fireEvent.touchMove(window, touch(200));
  fireEvent.touchEnd(window);
  await waitFor(() => expect(feedCalls()).toBe(before + 1));
});

test("a pull that starts below the top of the page does not refresh", async () => {
  const calls = mockApi({
    ...base,
    "GET /offers": () => json({ items: [card()], next_cursor: null, newest_cursor: "n1" }),
  });
  renderApp("/");
  await screen.findByText("Monitor Gamer 27");
  const before = calls.filter((c) => c.startsWith("GET /offers?")).length;
  Object.defineProperty(window, "scrollY", { value: 300, configurable: true });
  fireEvent.touchStart(window, { touches: [{ clientY: 0 }] });
  fireEvent.touchMove(window, { touches: [{ clientY: 300 }], cancelable: true });
  fireEvent.touchEnd(window);
  await new Promise((r) => setTimeout(r, 100));
  expect(calls.filter((c) => c.startsWith("GET /offers?")).length).toBe(before);
  Object.defineProperty(window, "scrollY", { value: 0, configurable: true });
});

test("the heart fills when Acompanhar is tapped, then the wish form opens in the app", async () => {
  mockApi({ ...base, "GET /offers": () => json({ items: [card()], next_cursor: null, newest_cursor: "n1" }) });
  const { container, router } = renderApp("/");
  const user = userEvent.setup();
  const follow = await screen.findByRole("link", { name: "Acompanhar" });
  expect(container.querySelector("svg[data-followed]")).toBeNull();
  await user.click(follow);
  expect(container.querySelector("svg[data-followed]")).not.toBeNull();
  await waitFor(() => expect(router.state.location.pathname).toBe("/wishes/new"), { timeout: 2000 });
  expect(router.state.location.search).toContain("name=");
});

test("a modified click on Acompanhar is left to the browser", async () => {
  mockApi({ ...base, "GET /offers": () => json({ items: [card()], next_cursor: null, newest_cursor: "n1" }) });
  const { container } = renderApp("/");
  const follow = await screen.findByRole("link", { name: "Acompanhar" });
  const event = new MouseEvent("click", { bubbles: true, cancelable: true, ctrlKey: true });
  act(() => {
    follow.dispatchEvent(event);
  });
  expect(event.defaultPrevented).toBe(false);
  expect(container.querySelector("svg[data-followed]")).toBeNull();
});

test("the active pill follows the destination", async () => {
  mockApi({ ...base, "GET /alerts": () => json({ items: [], next_cursor: null }) });
  const { container, router } = renderApp("/");
  await screen.findByLabelText("Buscar ofertas");
  const bottom = container.querySelector("nav.bottom") as HTMLElement;
  expect(within(bottom).getByRole("link", { name: /Feed/ })).toHaveAttribute("aria-current", "page");
  await userEvent.setup().click(within(bottom).getByRole("link", { name: /Desejos/ }));
  await waitFor(() => expect(router.state.location.pathname).toBe("/wishes"));
  expect(within(bottom).getByRole("link", { name: /Desejos/ })).toHaveAttribute("aria-current", "page");
  expect(within(bottom).getByRole("link", { name: /Feed/ })).not.toHaveAttribute("aria-current");
  expect(bottom.querySelectorAll(".nav-pill")).toHaveLength(1);
});

test("Escape closes the filter sheet", async () => {
  mockApi(base);
  renderApp("/");
  const user = userEvent.setup();
  await user.click(await screen.findByRole("button", { name: "Filtros" }));
  const panel = await screen.findByRole("dialog", { name: "Filtros" });
  fireEvent(panel, new Event("cancel", { cancelable: true }));
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
});

test("the rail shrinks to its icons and the choice is remembered", async () => {
  localStorage.removeItem("rail-collapsed");
  mockApi(base);
  const { container, unmount } = renderApp("/");
  await screen.findByLabelText("Buscar ofertas");
  const shell = () => container.querySelector(".shell") as HTMLElement;
  expect(shell()).not.toHaveClass("rail-collapsed");
  await userEvent.setup().click(screen.getByRole("button", { name: "Recolher o menu" }));
  expect(shell()).toHaveClass("rail-collapsed");
  expect(localStorage.getItem("rail-collapsed")).toBe("1");
  expect(screen.getByRole("button", { name: "Expandir o menu" })).toHaveAttribute("aria-expanded", "false");
  unmount();
  const again = renderApp("/");
  await screen.findByLabelText("Buscar ofertas");
  expect(again.container.querySelector(".shell")).toHaveClass("rail-collapsed"); // remembered
  await userEvent.setup().click(screen.getByRole("button", { name: "Expandir o menu" }));
  expect(again.container.querySelector(".shell")).not.toHaveClass("rail-collapsed");
  localStorage.removeItem("rail-collapsed");
});
