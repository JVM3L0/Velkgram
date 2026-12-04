import { act, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { ME, card, json, mockApi, renderApp } from "../test/utils";
import { bestTier, headline, looseCodes, tierText } from "./CouponCard";
import { couponLiveLabel } from "./CouponLivePill";
import { parseCouponFilters, serializeCouponFilters } from "./couponFilters";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

const STORES = [
  { key: "amazon", name: "Amazon" },
  { key: "kabum", name: "Kabum" },
];

function coupon(over: Record<string, unknown> = {}) {
  return card({
    kind: "coupon",
    title: "Cupom Amazon",
    price_cents: null,
    coupons: ["PROMO10"],
    coupon_discount: "10% OFF",
    coupon_min_cents: 4000,
    coupon_scope: "eletrônicos",
    redeem_link: "https://amazon.example/redeem",
    cart_link: "https://amazon.example/cart",
    link: "https://amazon.example/post",
    ...over,
  });
}

const page = (items: unknown[], next: string | null = null, newest: string | null = "n1") => ({
  items,
  next_cursor: next,
  newest_cursor: newest,
});

const base = {
  "GET /me": () => json(ME),
  "GET /coupons/filters": () => json(STORES),
  "GET /coupons": () => json(page([coupon()])),
  "GET /coupons/new": () => json({ count: 0, capped: false }),
};

test("a coupon card shows the discount, terms, copyable code and its actions", async () => {
  mockApi({ ...base, "GET /coupons": () => json(page([coupon({ text: "Veja https://x.example/a" })])) });
  renderApp("/cupons");
  expect(await screen.findByText("10% OFF")).toHaveClass("coupon-discount");
  const article = screen.getByText("10% OFF").closest("article")!;
  expect(article).toHaveClass("offer", "offer-coupon");
  expect(article).toHaveAttribute("id", "cupom--1001234567890123456-9007199254740993");
  expect(screen.getByText(/em compras a partir de R\$\s*40 · em eletrônicos/)).toHaveClass("coupon-terms");
  expect(screen.getByRole("link", { name: /Resgatar/ })).toHaveAttribute("href", "https://amazon.example/redeem");
  expect(screen.getByRole("link", { name: /Carrinho/ })).toHaveAttribute("target", "_blank");
  expect(screen.queryByRole("link", { name: /^open_in_new\s*Abrir$/ })).not.toBeInTheDocument();
  expect(screen.getByText("Ver post completo")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "https://x.example/a" })).toBeInTheDocument();
  expect(screen.getByText("Fim da lista")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: /Cupons/ })).toHaveAttribute("aria-current", "page");
});

test("a coupon without redeem or cart links falls back to Abrir", async () => {
  mockApi({ ...base, "GET /coupons": () => json(page([coupon({ redeem_link: null, cart_link: null })])) });
  renderApp("/cupons");
  expect(await screen.findByRole("link", { name: /Abrir/ })).toHaveAttribute("href", "https://amazon.example/post");
  expect(screen.queryByRole("link", { name: /Resgatar/ })).not.toBeInTheDocument();
});

test("a multi-tier coupon lists its tiers with their codes and the loose ones apart", async () => {
  const tiers = [
    { discount: "R$ 20 OFF", min_cents: 10000, cap_cents: null, codes: ["A20"] },
    { discount: "R$ 50 OFF", min_cents: 30000, cap_cents: 5000, codes: ["B50"] },
  ];
  mockApi({
    ...base,
    "GET /coupons": () =>
      json(page([coupon({ coupon_tiers: tiers, coupons: ["A20", "B50", "LOOSE"], coupon_discount: "R$ 20 OFF" })])),
  });
  renderApp("/cupons");
  expect(await screen.findByText("Até R$ 50 OFF")).toBeInTheDocument();
  expect(screen.getByText(/^R\$ 20 OFF em R\$\s*100$/)).toHaveClass("tier-text");
  expect(screen.getByText(/R\$ 50 OFF em R\$\s*300 · até R\$\s*50 OFF/)).toBeInTheDocument();
  expect(screen.queryByText(/em compras a partir de/)).not.toBeInTheDocument();
  const tierItems = document.querySelectorAll(".coupon-tiers li");
  expect(tierItems).toHaveLength(2);
  expect(tierItems[0]).toContainElement(screen.getByRole("button", { name: "Copiar cupom A20" }));
  expect(tierItems[1]).toContainElement(screen.getByRole("button", { name: "Copiar cupom B50" }));
  const loose = screen.getByRole("button", { name: "Copiar cupom LOOSE" });
  expect(loose.closest(".coupon-tiers")).toBeNull();
});

test("the tier helpers follow the old pages rules", () => {
  const cash = { discount: "R$ 30 OFF", min_cents: null, cap_cents: null, codes: [] };
  const pct = { discount: "50% OFF", min_cents: null, cap_cents: null, codes: [] };
  expect(bestTier([pct, cash])).toBe(cash); // cash beats a bigger percentage
  expect(bestTier([])).toBeNull();
  expect(headline(card({ coupon_discount: null }) as never)).toBe("Cupom");
  expect(tierText(cash)).toBe("R$ 30 OFF");
  expect(looseCodes(card({ coupons: ["X"] }) as never)).toEqual(["X"]);
});

test("a coupon code is copied and the tag says so", async () => {
  mockApi(base);
  renderApp("/cupons");
  const user = userEvent.setup();
  const writeText = vi.spyOn(navigator.clipboard, "writeText");
  await user.click(await screen.findByRole("button", { name: "Copiar cupom PROMO10" }));
  expect(writeText).toHaveBeenCalledWith("PROMO10");
  expect(await screen.findByText("Copiado")).toBeInTheDocument();
});

test("the URL filters reach the API: loja repeated, ativos off", async () => {
  const calls = mockApi(base);
  renderApp("/cupons?q=amazon&loja=amazon&loja=kabum&ativos=0");
  await screen.findByText("10% OFF");
  const call = calls.find((c) => c.startsWith("GET /coupons?"))!;
  const query = new URLSearchParams(call.split("?")[1]);
  expect(query.get("q")).toBe("amazon");
  expect(query.getAll("store")).toEqual(["amazon", "kabum"]);
  expect(query.get("active")).toBe("false");
  expect(screen.getByRole("checkbox", { name: "Só ativos" })).not.toBeChecked();
  expect(screen.getByRole("checkbox", { name: "Amazon" })).toBeChecked();
});

test("the feed's ?loja= link preselects the store, and ativos defaults on", async () => {
  const calls = mockApi(base);
  renderApp("/cupons?loja=amazon");
  await screen.findByText("10% OFF");
  expect(screen.getByRole("checkbox", { name: "Amazon" })).toBeChecked();
  expect(screen.getByRole("checkbox", { name: "Kabum" })).not.toBeChecked();
  expect(screen.getByRole("checkbox", { name: "Só ativos" })).toBeChecked();
  expect(calls.find((c) => c.startsWith("GET /coupons?"))).toContain("active=true");
});

test("a store from the URL that the API does not list stays as a chip", async () => {
  mockApi(base);
  renderApp("/cupons?loja=magalu");
  expect(await screen.findByRole("checkbox", { name: "magalu" })).toBeChecked();
});

test("the store chips and the switch write the URL", async () => {
  const calls = mockApi(base);
  const { router } = renderApp("/cupons");
  const user = userEvent.setup();
  await user.click(await screen.findByRole("checkbox", { name: "Kabum" }));
  expect(router.state.location.search).toBe("?loja=kabum");
  await user.click(screen.getByRole("checkbox", { name: "Só ativos" }));
  expect(router.state.location.search).toBe("?loja=kabum&ativos=0");
  await waitFor(() => expect(calls.some((c) => c.includes("store=kabum") && c.includes("active=false"))).toBe(true));
  await user.click(screen.getByRole("checkbox", { name: "Kabum" }));
  expect(router.state.location.search).toBe("?ativos=0");
});

test("typing in the search box writes q to the URL after a pause", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  mockApi(base);
  const { router } = renderApp("/cupons");
  const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
  await user.type(await screen.findByLabelText("Buscar cupons"), "frete");
  expect(router.state.location.search).toBe("");
  await act(async () => {
    await vi.advanceTimersByTimeAsync(500);
  });
  expect(router.state.location.search).toBe("?q=frete");
});

test("the filter helpers round-trip the URL", () => {
  const filters = parseCouponFilters(new URLSearchParams("q=%20tv%20&loja=a&loja=a&loja=b&ativos=1&ativos=0"));
  expect(filters).toEqual({ q: "tv", stores: ["a", "b"], active: false });
  expect(serializeCouponFilters(filters).toString()).toBe("q=tv&loja=a&loja=b&ativos=0");
  expect(parseCouponFilters(new URLSearchParams("ativos=x")).active).toBe(true);
});

test("an empty active list explains the 24 hours and links to the old coupons", async () => {
  mockApi({ ...base, "GET /coupons": () => json(page([])) });
  renderApp("/cupons");
  expect(await screen.findByText("Nenhum cupom por aqui.")).toBeInTheDocument();
  expect(screen.getByText("Os cupons ativos são os postados nas últimas 24 horas.")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Ver cupons antigos" })).toHaveAttribute("href", "/cupons?ativos=0");
});

test("an empty filtered list offers to clear the filters", async () => {
  mockApi({ ...base, "GET /coupons": () => json(page([])) });
  renderApp("/cupons?q=zzz");
  expect(await screen.findByText("Ajuste a busca ou limpe os filtros para ver mais cupons.")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Limpar filtros" })).toHaveAttribute("href", "/cupons");
});

test("a failed load says so and retries", async () => {
  let ok = false;
  mockApi({ ...base, "GET /coupons": () => (ok ? json(page([coupon()])) : json({ error: { code: "x", message: "m", fields: {} } }, 500)) });
  renderApp("/cupons");
  const retry = await screen.findByRole("button", { name: "Tentar de novo" }, { timeout: 5000 });
  expect(screen.getByText("Não foi possível carregar os cupons.")).toBeInTheDocument();
  ok = true;
  await userEvent.click(retry);
  expect(await screen.findByText("10% OFF")).toBeInTheDocument();
});

test("Carregar mais asks for the next page by cursor", async () => {
  const seen: (string | null)[] = [];
  mockApi({
    ...base,
    "GET /coupons": ({ url }) => {
      const cursor = url.searchParams.get("cursor");
      seen.push(cursor);
      return json(
        cursor
          ? page([coupon({ message_id: "2", coupon_discount: "5% OFF" })], null, null)
          : page([coupon()], "c2"),
      );
    },
  });
  renderApp("/cupons");
  const user = userEvent.setup();
  await user.click(await screen.findByRole("button", { name: "Carregar mais" }));
  expect(await screen.findByText("5% OFF")).toBeInTheDocument();
  expect(seen).toEqual([null, "c2"]);
  expect(await screen.findByText("Fim da lista")).toBeInTheDocument();
});

test("the live pill counts new coupons from the first page's cursor and reloads on tap", async () => {
  let count = 3;
  let loads = 0;
  const calls = mockApi({
    ...base,
    "GET /coupons": () => {
      loads += 1;
      return json(page([coupon()], null, `n${loads}`));
    },
    "GET /coupons/new": () => json({ count, capped: false }),
  });
  window.scrollTo = vi.fn();
  renderApp("/cupons");
  await screen.findByText("10% OFF");
  await waitFor(() => expect(calls.some((c) => c.startsWith("GET /coupons/new?"))).toBe(true));
  expect(calls.find((c) => c.startsWith("GET /coupons/new?"))).toContain("since=n1");
  const pill = await screen.findByRole("button", { name: /3 novos cupons/ });
  count = 0;
  await userEvent.click(pill);
  await waitFor(() => expect(loads).toBeGreaterThan(1));
  // The pill leaves: gone, or inert while its exit animation finishes (jsdom frames are slow).
  await waitFor(() => {
    const left = screen.queryByRole("button", { name: /novos cupons/ });
    expect(left === null || left.hasAttribute("inert")).toBe(true);
  });
  expect(window.scrollTo).toHaveBeenCalledWith({ top: 0, behavior: "smooth" });
});

test("the live label is singular for one and shows a cap", () => {
  expect(couponLiveLabel(1, false)).toBe("1 novo cupom");
  expect(couponLiveLabel(2, false)).toBe("2 novos cupons");
  expect(couponLiveLabel(99, true)).toBe("99+ novos cupons");
});
