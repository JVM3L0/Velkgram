import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { FEED_STUBS, ME, apiError, json, mockApi, renderApp } from "../test/utils";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const ADMIN = { ...ME, user: { ...ME.user, id: 1, username: "root", role: "admin" } };
const admin = { ...FEED_STUBS, "GET /me": () => json(ADMIN) };

function channel(over: Record<string, unknown> = {}) {
  return {
    id: 5,
    ref: "@promos",
    telegram_id: "-1001234567890123456",
    name: "Promoções",
    status: "active",
    error: null,
    enabled: true,
    silent_after_hours: 24,
    last_message_at: null,
    created_at: "2026-12-01T00:00:00Z",
    ...over,
  };
}

function user(over: Record<string, unknown> = {}) {
  return {
    id: 2,
    username: "bia",
    role: "user",
    enabled: true,
    can_login: true,
    telegram_chat_id: null,
    created_at: "2026-12-01T00:00:00Z",
    ...over,
  };
}

test.each(["/channels", "/status", "/usuarios"])("a non-admin is sent back to the feed from %s", async (path) => {
  const calls = mockApi({ ...FEED_STUBS, "GET /me": () => json(ME) });
  const { router } = renderApp(path);
  await waitFor(() => expect(router.state.location.pathname).toBe("/"));
  expect(calls.some((c) => c.startsWith("GET /channels") || c.startsWith("GET /users"))).toBe(false);
});

describe("channels", () => {
  test("lists channels with status chips and handles", async () => {
    mockApi({
      ...admin,
      "GET /channels": () =>
        json([
          channel(),
          channel({ id: 6, ref: "@pausa", name: null, enabled: false }),
          channel({ id: 7, ref: "@ruim", name: null, status: "error", error: "canal privado" }),
          channel({ id: 8, ref: "+abc", name: null, status: "pending" }),
        ]),
    });
    renderApp("/channels");
    expect(await screen.findByText("Promoções")).toBeInTheDocument();
    expect(screen.getByText("@promos")).toHaveClass("channel-handle");
    expect(screen.getByText("ativo")).toBeInTheDocument();
    expect(screen.getAllByText("nenhuma mensagem ainda")).toHaveLength(2); // active channels only
    expect(screen.getByText("pausado")).toBeInTheDocument();
    expect(screen.getByText("erro: canal privado")).toHaveClass("flag-error");
    expect(screen.getByText("pendente")).toBeInTheDocument();
    expect(document.getElementById("channel-6")).toHaveClass("channel-paused");
  });

  test("an empty list says so", async () => {
    mockApi({ ...admin, "GET /channels": () => json([]) });
    renderApp("/channels");
    expect(await screen.findByText("Nenhum canal cadastrado")).toBeInTheDocument();
  });

  test("adding posts the ref and refreshes; a bad one shows the field error", async () => {
    let list = [channel()];
    const bodies: unknown[] = [];
    mockApi({
      ...admin,
      "GET /channels": () => json(list),
      "POST /channels": ({ body }) => {
        bodies.push(body);
        if ((body as { ref: string }).ref === "lixo") {
          return apiError(400, "invalid_channel", "Canal inválido", { ref: "Canal inválido" });
        }
        list = [...list, channel({ id: 9, ref: "@novo", name: null })];
        return json(list[1], 201);
      },
    });
    renderApp("/channels");
    const user = userEvent.setup();
    await screen.findByText("Promoções");
    await user.type(screen.getByLabelText("Canal"), "lixo");
    await user.click(screen.getByRole("button", { name: "Adicionar canal" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Canal inválido");
    expect(screen.getByLabelText("Canal")).toHaveValue("lixo");
    await user.clear(screen.getByLabelText("Canal"));
    await user.type(screen.getByLabelText("Canal"), "@novo");
    await user.click(screen.getByRole("button", { name: "Adicionar canal" }));
    expect(await screen.findByText("@novo")).toBeInTheDocument();
    expect(bodies).toEqual([{ ref: "lixo" }, { ref: "@novo" }]);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  test("the switch pauses a channel through PUT enabled", async () => {
    let enabled = true;
    const bodies: unknown[] = [];
    mockApi({
      ...admin,
      "GET /channels": () => json([channel({ enabled })]),
      "PUT /channels/5/enabled": ({ body }) => {
        bodies.push(body);
        enabled = (body as { enabled: boolean }).enabled;
        return json(channel({ enabled }));
      },
    });
    renderApp("/channels");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("checkbox", { name: "Ativo" }));
    expect(await screen.findByText("pausado")).toBeInTheDocument();
    expect(bodies).toEqual([{ enabled: false }]);
  });

  test("removing asks for confirmation and then deletes", async () => {
    let rows = [channel()];
    const confirm = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValueOnce(true);
    const calls = mockApi({
      ...admin,
      "GET /channels": () => json(rows),
      "DELETE /channels/5": () => {
        rows = [];
        return new Response(null, { status: 204 });
      },
    });
    renderApp("/channels");
    const user = userEvent.setup();
    await screen.findByText("Promoções");
    const remove = () => screen.getByRole("button", { name: "Remover", hidden: true });
    await user.click(remove());
    expect(confirm).toHaveBeenLastCalledWith(
      "Remover o canal Promoções? As ofertas já coletadas continuam no histórico.",
    );
    expect(calls.some((c) => c.startsWith("DELETE"))).toBe(false);
    await user.click(remove());
    expect(await screen.findByText("Nenhum canal cadastrado")).toBeInTheDocument();
    expect(calls).toContain("DELETE /channels/5");
  });
});

describe("status", () => {
  const status = (over: Record<string, unknown> = {}) => ({
    banner: { kind: "ok", title: "Coletor funcionando", detail: "Último sinal há 5 s." },
    collector: {
      state: "connected",
      reason: null,
      last_seen_at: "2026-12-04T12:00:00Z",
      stale: false,
      messages_seen: 1,
      alerts_sent: 3,
    },
    stale_after_seconds: 90,
    channels: [
      { name: "Promoções", last_message_at: "2026-12-04T11:00:00Z", silent: false, silent_after_hours: 24 },
      { name: "Quieto", last_message_at: null, silent: true, silent_after_hours: 12 },
    ],
    failures: [{ wish: "Monitor", status: "failed", at: "2026-12-04T10:00:00Z" }],
    enrich: { last_run_at: null, pending: 0, blocked: 0 },
    bot: { status: "needs_start", detail: null },
    ...over,
  });

  test("renders banner, collector, bot, channels and failures", async () => {
    mockApi({ ...admin, "GET /system/ingestion": () => json(status()) });
    renderApp("/status");
    expect(await screen.findByText("Coletor funcionando")).toBeInTheDocument();
    expect(screen.getByRole("status", { name: "Situação do coletor" })).toHaveClass("health-ok");
    expect(screen.getByText("conectado")).toHaveClass("state-on");
    expect(screen.getByText("1 mensagem")).toBeInTheDocument();
    expect(screen.getByText("3 alertas enviados")).toBeInTheDocument();
    expect(screen.getByText("Enriquecimento de links: ainda não executado")).toBeInTheDocument();
    expect(screen.getByText("Bot de alertas: abra o bot no Telegram e toque em Iniciar")).toBeInTheDocument();
    expect(screen.getByText("2 canais, 1 silencioso")).toBeInTheDocument();
    expect(screen.getByText("silencioso (> 12 h)")).toBeInTheDocument();
    expect(screen.getByText("nenhuma")).toBeInTheDocument();
    expect(screen.getByText("falhou")).toHaveClass("status-failed");
  });

  test("a collector that never ran, no channels and no failures", async () => {
    mockApi({
      ...admin,
      "GET /system/ingestion": () =>
        json(
          status({
            banner: { kind: "error", title: "Coletor nunca rodou", detail: "Inicie o coletor." },
            collector: null,
            channels: [],
            failures: [],
            bot: null,
          }),
        ),
    });
    renderApp("/status");
    expect(await screen.findByText("coletor nunca rodou")).toBeInTheDocument();
    expect(screen.getByText("Nenhum canal ativo")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Adicionar canal/ })).toHaveAttribute("href", "/channels");
    expect(screen.getByText("Nenhuma falha recente")).toBeInTheDocument();
  });

  test("polls the status every 30 seconds", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const calls = mockApi({ ...admin, "GET /system/ingestion": () => json(status()) });
    renderApp("/status");
    await screen.findByText("Coletor funcionando");
    const count = () => calls.filter((c) => c === "GET /system/ingestion").length;
    expect(count()).toBe(1);
    await vi.advanceTimersByTimeAsync(30_000);
    await waitFor(() => expect(count()).toBe(2));
    vi.useRealTimers();
  });
});

describe("users", () => {
  test("lists users with role, state and Telegram id", async () => {
    mockApi({
      ...admin,
      "GET /users": () =>
        json([
          user(),
          user({ id: 3, username: "cris", role: "admin", enabled: false, telegram_chat_id: "123" }),
        ]),
    });
    renderApp("/usuarios");
    expect(await screen.findByText("bia")).toBeInTheDocument();
    expect(screen.getByText("Telegram: não configurado")).toBeInTheDocument();
    expect(screen.getByText("Telegram: 123")).toBeInTheDocument();
    expect(screen.getByText("administrador")).toBeInTheDocument();
    expect(screen.getByText("desativado")).toBeInTheDocument();
    expect(screen.getByLabelText("Id do Telegram de cris")).toHaveValue("123");
    expect(screen.getByRole("button", { name: "Ativar" })).toBeInTheDocument();
  });

  test("creating shows the password once and keeps it out of the query cache", async () => {
    let rows = [user()];
    const bodies: unknown[] = [];
    mockApi({
      ...admin,
      "GET /users": () => json(rows),
      "POST /users": ({ body }) => {
        bodies.push(body);
        const created = user({ id: 4, username: "davi", role: "admin" });
        rows = [...rows, created];
        return json({ user: created, password: "s3cret-pass" }, 201);
      },
    });
    const { client } = renderApp("/usuarios");
    const u = userEvent.setup();
    await screen.findByText("bia");
    await u.type(screen.getByLabelText("Usuário"), "davi");
    await u.selectOptions(screen.getByLabelText("Perfil", { selector: "select" }), "admin");
    await u.click(screen.getByRole("button", { name: "Criar" }));
    const box = await screen.findByText("s3cret-pass");
    expect(box).toHaveAttribute("data-generated-password");
    expect(screen.getByText(/Ela aparece só desta vez/)).toBeInTheDocument();
    expect(bodies).toEqual([{ username: "davi", role: "admin" }]);
    await screen.findByText("davi", { selector: ".alert-wish" });
    await waitFor(() => expect(JSON.stringify(client.getMutationCache().getAll().map((m) => m.state.data))).not.toContain("s3cret-pass"));
    expect(JSON.stringify(client.getQueryCache().getAll().map((q) => q.state.data))).not.toContain("s3cret-pass");
  });

  test("a duplicate username shows the server's message", async () => {
    mockApi({
      ...admin,
      "GET /users": () => json([user()]),
      "POST /users": () =>
        apiError(400, "invalid_user", "Esse usuário já existe", { username: "Esse usuário já existe" }),
    });
    renderApp("/usuarios");
    const u = userEvent.setup();
    await screen.findByText("bia");
    await u.type(screen.getByLabelText("Usuário"), "bia");
    await u.click(screen.getByRole("button", { name: "Criar" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Esse usuário já existe");
  });

  test("a password reset shows the new password once", async () => {
    mockApi({
      ...admin,
      "GET /users": () => json([user()]),
      "POST /users/2/password-reset": () => json({ user: user(), password: "nova-senha-1" }),
    });
    const { client } = renderApp("/usuarios");
    const u = userEvent.setup();
    await u.click(await screen.findByRole("button", { name: "Nova senha" }));
    expect(await screen.findByText("nova-senha-1")).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("Senha de bia.");
    await waitFor(() => expect(client.getMutationCache().getAll()).toHaveLength(0));
  });

  test("enable and disable go through PUT enabled", async () => {
    let enabled = true;
    const bodies: unknown[] = [];
    mockApi({
      ...admin,
      "GET /users": () => json([user({ enabled })]),
      "PUT /users/2/enabled": ({ body }) => {
        bodies.push(body);
        enabled = (body as { enabled: boolean }).enabled;
        return json(user({ enabled }));
      },
    });
    renderApp("/usuarios");
    const u = userEvent.setup();
    await u.click(await screen.findByRole("button", { name: "Desativar" }));
    expect(await screen.findByRole("button", { name: "Ativar" })).toBeInTheDocument();
    expect(screen.getByText("desativado")).toBeInTheDocument();
    expect(bodies).toEqual([{ enabled: false }]);
  });

  test("saving the Telegram id sends it as a string; a bad one shows the error", async () => {
    const bodies: unknown[] = [];
    let chat: string | null = null;
    mockApi({
      ...admin,
      "GET /users": () => json([user({ telegram_chat_id: chat })]),
      "PUT /users/2/telegram": ({ body }) => {
        bodies.push(body);
        if ((body as { chat_id: string }).chat_id === "abc") {
          return apiError(400, "invalid_chat_id", "Id do Telegram inválido", { chat_id: "Id do Telegram inválido" });
        }
        chat = "9007199254740993";
        return json(user({ telegram_chat_id: chat }));
      },
    });
    renderApp("/usuarios");
    const u = userEvent.setup();
    const input = await screen.findByLabelText("Id do Telegram de bia");
    await u.type(input, "abc");
    await u.click(screen.getByRole("button", { name: "Salvar id" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Id do Telegram inválido");
    await u.clear(input);
    await u.type(input, "9007199254740993");
    await u.click(screen.getByRole("button", { name: "Salvar id" }));
    expect(await screen.findByText("Telegram: 9007199254740993")).toBeInTheDocument();
    expect(bodies).toEqual([{ chat_id: "abc" }, { chat_id: "9007199254740993" }]);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  test("the broadcast test lists each user's result", async () => {
    mockApi({
      ...admin,
      "GET /users": () => json([user()]),
      "POST /users/test": () =>
        json({
          results: [
            { username: "bia", sent: true, detail: "enviado" },
            { username: "cris", sent: false, detail: "sem id do Telegram" },
          ],
        }),
    });
    renderApp("/usuarios");
    const u = userEvent.setup();
    await u.click(await screen.findByRole("button", { name: /Enviar teste para todos/ }));
    const ok = (await screen.findByText("bia", { selector: "strong" })).closest("li")!;
    expect(ok).toHaveClass("test-ok");
    expect(ok).toHaveTextContent("bia: enviado");
    const fail = screen.getByText("cris", { selector: "strong" }).closest("li")!;
    expect(fail).toHaveClass("test-fail");
    expect(within(fail).getByText("sem id do Telegram", { exact: false })).toBeInTheDocument();
  });

  test("a broadcast with nobody to send to shows the error", async () => {
    mockApi({
      ...admin,
      "GET /users": () => json([user()]),
      "POST /users/test": () =>
        apiError(400, "no_telegram_ids", "Nenhum usuário ativo tem o id do Telegram salvo"),
    });
    renderApp("/usuarios");
    const u = userEvent.setup();
    await u.click(await screen.findByRole("button", { name: /Enviar teste para todos/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Nenhum usuário ativo tem o id do Telegram salvo");
  });
});
