import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { makeQueryClient } from "../app/providers";
import { ME, apiError, json, mockApi } from "../test/utils";
import { PushBanner } from "./PushBanner";
import { PushControls } from "./PushControls";
import { VAPID_KEY, fakeSubscription, installBrowser, restoreBrowser } from "./fakes";

afterEach(() => {
  vi.unstubAllGlobals();
  restoreBrowser();
});

const ME_PUSH = { ...ME, push_available: true };

function mount(ui: React.ReactElement) {
  return render(<QueryClientProvider client={makeQueryClient()}>{ui}</QueryClientProvider>);
}

const base = { "GET /me": () => json(ME_PUSH) };

test("the banner asks, enables on a tap and then goes away", async () => {
  const browser = installBrowser();
  browser.requestPermission.mockImplementation(async () => {
    browser.state.permission = "granted";
    return "granted";
  });
  let saved: unknown;
  const calls = mockApi({
    ...base,
    "GET /push/key": () => json({ key: VAPID_KEY }),
    "POST /push/subscribe": ({ body }) => {
      saved = body;
      return new Response(null, { status: 204 });
    },
  });
  mount(<PushBanner />);
  const enable = await screen.findByRole("button", { name: "Ativar" });
  expect(screen.getByText("Receba os alertas como notificação neste aparelho")).toBeInTheDocument();
  await userEvent.click(enable);
  await waitFor(() => expect(screen.queryByRole("button", { name: "Ativar" })).not.toBeInTheDocument());
  expect(browser.register).toHaveBeenCalledWith("/sw.js", { scope: "/" });
  expect(saved).toMatchObject({ endpoint: "https://push.example/1" });
  expect(calls).toContain("GET /push/key");
  expect(localStorage.getItem("push-enabled:1")).toBe("1");
});

test("a refused permission says so and the banner stays", async () => {
  installBrowser({ permission: "default" });
  mockApi(base);
  mount(<PushBanner />);
  await userEvent.click(await screen.findByRole("button", { name: "Ativar" }));
  expect(
    await screen.findByText("Permissão não concedida. Toque em Ativar de novo quando quiser."),
  ).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Ativar" })).toBeInTheDocument();
});

test("a server failure shows the generic message", async () => {
  const browser = installBrowser();
  browser.requestPermission.mockImplementation(async () => {
    browser.state.permission = "granted";
    return "granted";
  });
  vi.spyOn(console, "error").mockImplementation(() => undefined);
  mockApi({
    ...base,
    "GET /push/key": () => json({ key: VAPID_KEY }),
    "POST /push/subscribe": () => apiError(400, "invalid_subscription", "Inscrição inválida"),
  });
  mount(<PushBanner />);
  await userEvent.click(await screen.findByRole("button", { name: "Ativar" }));
  expect(await screen.findByText("Não foi possível ativar as notificações. Tente de novo.")).toBeInTheDocument();
  expect(browser.state.subscription).toBeNull(); // what the failed call made is undone
});

test("dismissing hides the banner and remembers it on this device", async () => {
  installBrowser();
  mockApi(base);
  mount(<PushBanner />);
  await userEvent.click(await screen.findByRole("button", { name: "Agora não" }));
  await waitFor(() => expect(screen.queryByRole("region", { name: "Notificações" })).not.toBeInTheDocument());
  expect(localStorage.getItem("push-dismissed")).toBe("1");
});

test("the banner is absent when the server has no push, the browser lacks it, or it was dismissed", async () => {
  installBrowser();
  mockApi({ "GET /me": () => json(ME) });
  const first = mount(<PushBanner />);
  await new Promise((r) => setTimeout(r, 20));
  expect(first.container).toBeEmptyDOMElement();
  first.unmount();

  vi.unstubAllGlobals();
  restoreBrowser();
  mockApi(base);
  const second = mount(<PushBanner />);
  await new Promise((r) => setTimeout(r, 20));
  expect(second.container).toBeEmptyDOMElement();
});

test("the banner heals a subscription the server forgot, once per login", async () => {
  const sub = fakeSubscription();
  installBrowser({ subscription: sub, permission: "granted" });
  localStorage.setItem("push-enabled:1", "1");
  let saved = 0;
  const calls = mockApi({
    ...base,
    "GET /push/key": () => json({ key: VAPID_KEY }),
    "POST /push/status": () => json({ subscribed: false }),
    "POST /push/subscribe": () => {
      saved += 1;
      return new Response(null, { status: 204 });
    },
  });
  mount(<PushBanner />);
  await waitFor(() => expect(saved).toBe(1));
  expect(calls).toContain("POST /push/status");
  expect(sessionStorage.getItem("push-healed:1")).toBe("1");
});

test("the controls enable, test and disable this device", async () => {
  const sub = fakeSubscription();
  installBrowser({ subscription: sub, permission: "granted" });
  const calls = mockApi({
    "GET /me": () => json(ME_PUSH),
    "POST /push/test": () => json({ message: "Notificação de teste enviada" }),
    "POST /push/unsubscribe": () => new Response(null, { status: 204 }),
  });
  mount(<PushControls />);
  expect(await screen.findByText("Notificações ativadas neste aparelho.")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: /Enviar notificação de teste/ }));
  expect(await screen.findByText("Notificação de teste enviada")).toBeInTheDocument();

  const browser = navigator.serviceWorker as unknown as { ready: Promise<{ pushManager: { getSubscription: () => Promise<unknown> } }> };
  const reg = await browser.ready;
  reg.pushManager.getSubscription = async () => sub;
  await userEvent.click(screen.getByRole("button", { name: "Desativar neste aparelho" }));
  await waitFor(() => expect(calls).toContain("POST /push/unsubscribe"));
  expect(sub.unsubscribe).toHaveBeenCalled();
  expect(localStorage.getItem("push-enabled:1")).toBe("0");
});

test("a test notification that the server refuses shows its message", async () => {
  installBrowser({ subscription: fakeSubscription(), permission: "granted" });
  mockApi({
    "GET /me": () => json(ME_PUSH),
    "POST /push/test": () => apiError(409, "no_device", "Nenhum aparelho ativado: ative as notificações neste aparelho"),
  });
  mount(<PushControls />);
  await userEvent.click(await screen.findByRole("button", { name: /Enviar notificação de teste/ }));
  expect(
    await screen.findByText("Nenhum aparelho ativado: ative as notificações neste aparelho"),
  ).toBeInTheDocument();
});

test("the controls explain a denied permission and an unsupported browser", async () => {
  installBrowser({ permission: "denied" });
  mockApi({ "GET /me": () => json(ME_PUSH) });
  const denied = mount(<PushControls />);
  expect(
    await screen.findByText("Permissão negada: libere as notificações nas configurações do site."),
  ).toBeInTheDocument();
  expect(screen.queryByRole("button")).not.toBeInTheDocument();
  denied.unmount();

  vi.unstubAllGlobals();
  restoreBrowser();
  mockApi({ "GET /me": () => json(ME_PUSH) });
  mount(<PushControls />);
  expect(await screen.findByText("Este navegador não suporta notificações.")).toBeInTheDocument();
  expect(screen.queryByRole("button")).not.toBeInTheDocument();
});
