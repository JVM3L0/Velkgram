import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { detachPushDevice } from "../push";
import { FEED_STUBS, ME, apiError, json, mockApi, renderApp } from "../test/utils";

vi.mock("../push", async (original) => ({
  ...(await original<typeof import("../push")>()),
  detachPushDevice: vi.fn().mockResolvedValue(undefined),
}));

afterEach(() => {
  vi.mocked(detachPushDevice).mockClear();
  vi.unstubAllGlobals();
  document.body.classList.remove("light", "dark");
});

test("without a session the app goes to the login and remembers the page", async () => {
  mockApi({ "GET /me": () => apiError(401, "unauthenticated", "Faça login para continuar") });
  const { router } = renderApp("/?q=tv");
  await screen.findByRole("heading", { name: "Entrar" });
  expect(router.state.location.pathname).toBe("/login");
  expect(router.state.location.state).toEqual({ from: "/?q=tv" });
});

test("a valid login lands on the page that was asked for", async () => {
  let loggedIn = false;
  mockApi({
    ...FEED_STUBS,
    "GET /me": () => (loggedIn ? json(ME) : apiError(401, "unauthenticated", "Faça login")),
    "POST /auth/login": ({ body }) => {
      expect(body).toEqual({ username: "ana", password: "senha-forte-1" });
      loggedIn = true;
      return json(ME.user);
    },
  });
  const { router } = renderApp("/?q=tv");
  const user = userEvent.setup();
  await user.type(await screen.findByLabelText("Usuário"), "ana");
  await user.type(screen.getByLabelText("Senha"), "senha-forte-1");
  await user.click(screen.getByRole("button", { name: "Entrar" }));
  await waitFor(() => expect(router.state.location.pathname).toBe("/"));
  expect(router.state.location.search).toBe("?q=tv");
});

test("a wrong password shows the server message and stays on the login", async () => {
  mockApi({
    "GET /me": () => apiError(401, "unauthenticated", "Faça login"),
    "POST /auth/login": () => apiError(401, "invalid_credentials", "Usuário ou senha incorretos"),
  });
  const { router } = renderApp("/login");
  const user = userEvent.setup();
  await user.type(await screen.findByLabelText("Usuário"), "ana");
  await user.type(screen.getByLabelText("Senha"), "errada");
  await user.click(screen.getByRole("button", { name: "Entrar" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Usuário ou senha incorretos");
  expect(router.state.location.pathname).toBe("/login");
});

test("a throttled login shows the rate limit message", async () => {
  mockApi({
    "GET /me": () => apiError(401, "unauthenticated", "Faça login"),
    "POST /auth/login": () => apiError(429, "rate_limited", "Muitas tentativas. Tente novamente em alguns minutos."),
  });
  renderApp("/login");
  const user = userEvent.setup();
  await user.type(await screen.findByLabelText("Usuário"), "ana");
  await user.type(screen.getByLabelText("Senha"), "x");
  await user.click(screen.getByRole("button", { name: "Entrar" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Muitas tentativas");
});

test("the theme from the account is applied to the document", async () => {
  mockApi({ ...FEED_STUBS, "GET /me": () => json({ ...ME, theme: "dark" }) });
  renderApp("/");
  await screen.findByLabelText("Buscar ofertas");
  expect(document.body).toHaveClass("dark");
});

test("logging out clears the cached session and returns to the login", async () => {
  let loggedIn = true;
  mockApi({
    ...FEED_STUBS,
    "GET /me": () => (loggedIn ? json(ME) : apiError(401, "unauthenticated", "Faça login")),
    "POST /auth/logout": () => {
      loggedIn = false;
      return new Response(null, { status: 204 });
    },
  });
  const { router, client } = renderApp("/");
  const user = userEvent.setup();
  await user.click(await screen.findByRole("button", { name: "Tema" }));
  await user.click(screen.getByRole("button", { name: "Sair" }));
  await waitFor(() => expect(router.state.location.pathname).toBe("/login"));
  expect(client.getQueryData(["me"])).toBeUndefined();
});

test("choosing a theme saves it", async () => {
  let saved: unknown;
  mockApi({
    ...FEED_STUBS,
    "GET /me": () => json(ME),
    "PUT /me/theme": ({ body }) => {
      saved = body;
      return new Response(null, { status: 204 });
    },
  });
  renderApp("/");
  const user = userEvent.setup();
  await user.click(await screen.findByRole("button", { name: "Tema" }));
  await user.click(screen.getByRole("button", { name: "Escuro" }));
  await waitFor(() => expect(saved).toEqual({ mode: "dark" }));
});

test("Escape and a click elsewhere close the theme menu", async () => {
  mockApi({ ...FEED_STUBS, "GET /me": () => json(ME) });
  renderApp("/");
  const user = userEvent.setup();
  const opener = await screen.findByRole("button", { name: "Tema" });
  await user.click(opener);
  expect(opener).toHaveAttribute("aria-expanded", "true");
  await user.keyboard("{Escape}");
  expect(opener).toHaveAttribute("aria-expanded", "false");
  expect(opener).toHaveFocus();
  await user.click(opener);
  await user.click(screen.getByLabelText("Buscar ofertas"));
  expect(opener).toHaveAttribute("aria-expanded", "false");
});

test("a session that ends while the app is open sends the user to the login", async () => {
  let alive = true;
  mockApi({
    ...FEED_STUBS,
    "GET /me": () => (alive ? json(ME) : apiError(401, "unauthenticated", "Faça login")),
    "GET /offers": () => (alive ? json({ items: [], next_cursor: null, newest_cursor: "n0" }) : apiError(401, "unauthenticated", "Faça login")),
  });
  const { router } = renderApp("/");
  const user = userEvent.setup();
  await screen.findByLabelText("Buscar ofertas");
  alive = false;
  await user.type(screen.getByLabelText("Buscar ofertas"), "tv");
  await waitFor(() => expect(router.state.location.pathname).toBe("/login"), { timeout: 3000 });
});

test("logging out with a session that already ended still leaves", async () => {
  let alive = true;
  mockApi({
    ...FEED_STUBS,
    "GET /me": () => (alive ? json(ME) : apiError(401, "unauthenticated", "Faça login")),
    "POST /auth/logout": () => apiError(401, "unauthenticated", "Faça login"),
  });
  const { router } = renderApp("/");
  const user = userEvent.setup();
  await screen.findByLabelText("Buscar ofertas");
  alive = false; // the session ended while the page was open
  await user.click(screen.getByRole("button", { name: "Sair" }));
  await waitFor(() => expect(router.state.location.pathname).toBe("/login"));
});

test("the password shows as one shape per character, and the eye shows the text", async () => {
  mockApi({ "GET /me": () => apiError(401, "unauthenticated", "Faça login") });
  const { container } = renderApp("/login");
  const user = userEvent.setup();
  const field = await screen.findByLabelText("Senha", { exact: true });
  await user.type(field, "abc123");
  await waitFor(() => expect(container.querySelectorAll(".pw-shape")).toHaveLength(6));
  expect(field).toHaveAttribute("type", "password"); // the real input stays for autofill and readers
  expect(container.querySelector(".pw-shapes")).toHaveAttribute("aria-hidden", "true");
  await user.click(screen.getByRole("button", { name: "Mostrar senha" }));
  expect(field).toHaveAttribute("type", "text");
  await user.clear(field);
  await waitFor(() => expect(container.querySelectorAll(".pw-shape")).toHaveLength(0));
});

test("logging out first drops this device's push subscription, only when push is available", async () => {
  const order: string[] = [];
  vi.mocked(detachPushDevice).mockImplementation(async () => {
    order.push("detach");
  });
  let alive = true;
  mockApi({
    ...FEED_STUBS,
    "GET /me": () => (alive ? json({ ...ME, push_available: true }) : apiError(401, "unauthenticated", "x")),
    "POST /auth/logout": () => {
      order.push("logout");
      alive = false;
      return new Response(null, { status: 204 });
    },
  });
  const { router } = renderApp("/");
  await screen.findByLabelText("Buscar ofertas");
  await userEvent.setup().click(screen.getByRole("button", { name: "Sair" }));
  await waitFor(() => expect(router.state.location.pathname).toBe("/login"));
  expect(order).toEqual(["detach", "logout"]); // while the session still exists
});

test("without push the logout does not touch the push device", async () => {
  let alive = true;
  mockApi({
    ...FEED_STUBS,
    "GET /me": () => (alive ? json(ME) : apiError(401, "unauthenticated", "x")),
    "POST /auth/logout": () => {
      alive = false;
      return new Response(null, { status: 204 });
    },
  });
  const { router } = renderApp("/");
  await screen.findByLabelText("Buscar ofertas");
  await userEvent.setup().click(screen.getByRole("button", { name: "Sair" }));
  await waitFor(() => expect(router.state.location.pathname).toBe("/login"));
  expect(detachPushDevice).not.toHaveBeenCalled();
});
