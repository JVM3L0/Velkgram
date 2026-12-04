import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { installBrowser, restoreBrowser } from "../push/fakes";
import { FEED_STUBS, ME, apiError, json, mockApi, renderApp } from "../test/utils";

afterEach(() => {
  vi.unstubAllGlobals();
  restoreBrowser();
});

const meWith = (user: Record<string, unknown> = {}, over: Record<string, unknown> = {}) => ({
  ...ME,
  ...over,
  user: { ...ME.user, ...user },
});

const base = (me = meWith()) => ({ ...FEED_STUBS, "GET /me": () => json(me) });

test("the profile shows who is connected, and flags administrators", async () => {
  mockApi(base(meWith({ role: "admin" })));
  renderApp("/perfil");
  expect(await screen.findByRole("heading", { name: "Perfil", level: 1 })).toBeInTheDocument();
  expect(screen.getByText("ana")).toBeInTheDocument();
  expect(screen.getByText(/\(administrador\)/)).toBeInTheDocument();
  expect(screen.queryByText("Notificações neste aparelho")).not.toBeInTheDocument(); // no push configured
});

test("saving the Telegram id sends it as a string and shows the notice", async () => {
  let sent: unknown;
  mockApi({
    ...base(),
    "PUT /me/telegram": ({ body }) => {
      sent = body;
      return json({ ...ME.user, telegram_configured: true, telegram_chat_id: "123456789012345678" });
    },
  });
  renderApp("/perfil");
  const test = await screen.findByRole("button", { name: /Enviar alerta de teste/ });
  expect(test).toBeDisabled();
  await userEvent.type(screen.getByLabelText("Id do Telegram"), "123456789012345678");
  await userEvent.click(screen.getByRole("button", { name: "Salvar" }));
  expect(await screen.findByText("Id do Telegram salvo")).toBeInTheDocument();
  expect(sent).toEqual({ chat_id: "123456789012345678" });
  expect(screen.getByRole("button", { name: /Enviar alerta de teste/ })).toBeEnabled();
  expect(screen.getByLabelText("Id do Telegram")).toHaveValue("123456789012345678");
});

test("an invalid Telegram id shows the API message", async () => {
  mockApi({
    ...base(),
    "PUT /me/telegram": () =>
      apiError(400, "invalid_chat_id", "Id do Telegram inválido", { chat_id: "Id do Telegram inválido" }),
  });
  renderApp("/perfil");
  await userEvent.type(await screen.findByLabelText("Id do Telegram"), "abc");
  await userEvent.click(screen.getByRole("button", { name: "Salvar" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Id do Telegram inválido");
});

test("the test alert is sent, or its failure shown", async () => {
  let fail = false;
  const calls = mockApi({
    ...base(meWith({ telegram_configured: true, telegram_chat_id: "42" })),
    "POST /me/telegram/test": () =>
      fail ? apiError(502, "telegram_failed", "O Telegram recusou") : json({ sent: true }),
  });
  renderApp("/perfil");
  await userEvent.click(await screen.findByRole("button", { name: /Enviar alerta de teste/ }));
  expect(await screen.findByText("Alerta de teste enviado")).toBeInTheDocument();
  fail = true;
  await userEvent.click(screen.getByRole("button", { name: /Enviar alerta de teste/ }));
  expect(await screen.findByRole("alert")).toHaveTextContent("O Telegram recusou");
  expect(calls.filter((c) => c === "POST /me/telegram/test")).toHaveLength(2);
});

async function fillPassword(current: string, next: string, repeat: string) {
  await userEvent.type(await screen.findByLabelText("Senha atual"), current);
  await userEvent.type(screen.getByLabelText("Nova senha (8 ou mais caracteres)"), next);
  await userEvent.type(screen.getByLabelText("Repita a nova senha"), repeat);
  await userEvent.click(screen.getByRole("button", { name: "Trocar senha" }));
}

test("changing the password sends current and new, then clears the form", async () => {
  let sent: unknown;
  mockApi({
    ...base(),
    "PUT /me/password": ({ body }) => {
      sent = body;
      return new Response(null, { status: 204 });
    },
  });
  renderApp("/perfil");
  await fillPassword("antiga123", "novasenha1", "novasenha1");
  expect(await screen.findByText("Senha alterada")).toBeInTheDocument();
  expect(sent).toEqual({ current: "antiga123", new: "novasenha1" });
  expect(screen.getByLabelText("Senha atual")).toHaveValue("");
});

test("passwords that do not match never reach the API", async () => {
  const calls = mockApi(base());
  renderApp("/perfil");
  await fillPassword("antiga123", "novasenha1", "novasenha2");
  expect(await screen.findByRole("alert")).toHaveTextContent("As senhas novas não conferem");
  expect(calls.some((c) => c.startsWith("PUT"))).toBe(false);
});

test("a wrong current password shows the API message", async () => {
  mockApi({
    ...base(),
    "PUT /me/password": () =>
      apiError(400, "wrong_password", "Senha atual incorreta", { current: "Senha atual incorreta" }),
  });
  renderApp("/perfil");
  await fillPassword("errada123", "novasenha1", "novasenha1");
  expect(await screen.findByRole("alert")).toHaveTextContent("Senha atual incorreta");
});

test("the push controls appear only when the server has push", async () => {
  installBrowser({ permission: "default" });
  mockApi(base(meWith({}, { push_available: true })));
  renderApp("/perfil");
  expect(await screen.findByText("Notificações neste aparelho")).toBeInTheDocument();
  expect(await screen.findByText("Sem notificações neste aparelho: os alertas continuam no Telegram.")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Ativar notificações neste aparelho" })).toBeInTheDocument();
});
