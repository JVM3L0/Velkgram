import { api, queryString } from "./client";
import { ApiError, Unauthenticated } from "./errors";

const fetchMock = vi.fn();

beforeEach(() => {
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(() => vi.unstubAllGlobals());

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

test("a GET carries no CSRF header", async () => {
  fetchMock.mockResolvedValue(json({ ok: true }));
  await api.get("/me");
  const init = fetchMock.mock.calls[0]![1] as RequestInit;
  expect(init.headers).not.toHaveProperty("X-Requested-With");
  expect(init.credentials).toBe("same-origin");
});

test("every write carries the CSRF header and a JSON body", async () => {
  fetchMock.mockImplementation(() => Promise.resolve(json({ ok: true })));
  await api.post("/auth/login", { username: "a", password: "b" });
  await api.put("/me/theme", { mode: "dark" });
  await api.delete("/wishes/1");
  for (const call of fetchMock.mock.calls) {
    expect((call[1] as RequestInit).headers).toMatchObject({ "X-Requested-With": "velkgram" });
  }
  const login = fetchMock.mock.calls[0]![1] as RequestInit;
  expect(login.body).toBe('{"username":"a","password":"b"}');
});

test("an array in the query repeats the key and empty values are left out", () => {
  expect(queryString({ q: "tv", store: ["a", "b"], priced: true, min: null, max: "" })).toBe(
    "?q=tv&store=a&store=b&priced=true",
  );
  expect(queryString({})).toBe("");
});

test("a 204 answers undefined", async () => {
  fetchMock.mockResolvedValue(new Response(null, { status: 204 }));
  await expect(api.post("/auth/logout")).resolves.toBeUndefined();
});

test("the error shape becomes an ApiError with its fields", async () => {
  fetchMock.mockResolvedValue(
    json({ error: { code: "validation", message: "Dados inválidos", fields: { q: "longo" } } }, 400),
  );
  const error = await api.get("/offers").catch((e: unknown) => e);
  expect(error).toBeInstanceOf(ApiError);
  expect(error).toMatchObject({ status: 400, code: "validation", fields: { q: "longo" } });
  expect((error as ApiError).message).toBe("Dados inválidos");
});

test("a 401 is an Unauthenticated error", async () => {
  fetchMock.mockResolvedValue(
    json({ error: { code: "unauthenticated", message: "Faça login", fields: {} } }, 401),
  );
  await expect(api.get("/me")).rejects.toBeInstanceOf(Unauthenticated);
});

test("a body that is not the error shape still gives an ApiError", async () => {
  fetchMock.mockResolvedValue(new Response("<html>", { status: 502 }));
  await expect(api.get("/me")).rejects.toMatchObject({ status: 502, code: "error" });
});

test("a Telegram id above 2^53 stays a string end to end", async () => {
  const big = "-9007199254740993";
  fetchMock.mockResolvedValue(new Response(`{"channel_id": "${big}"}`, { status: 200 }));
  const data = await api.get<{ channel_id: string }>("/offers/x");
  expect(data.channel_id).toBe(big);
});
