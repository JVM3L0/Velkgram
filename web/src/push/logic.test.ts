import { VAPID_BYTES, fakeSubscription } from "./fakes";
import {
  enableDevice,
  healDevice,
  pushUiState,
  sameKey,
  subscribeDevice,
  urlBase64ToUint8Array,
} from "./logic";
import type { Server } from "./logic";

const key = Uint8Array.from(VAPID_BYTES);

function setup(existing: ReturnType<typeof fakeSubscription> | null = null) {
  const created = fakeSubscription();
  const reg = {
    pushManager: {
      getSubscription: vi.fn(async () => existing),
      subscribe: vi.fn(async () => created),
    },
  } as unknown as { pushManager: PushManager };
  const server: Server = { subscribe: vi.fn(async () => undefined), status: vi.fn(async () => true) };
  return { reg, server, created };
}

test("the ui state follows support, permission, subscription and dismissal", () => {
  const base = { supported: true, permission: "default" as const, subscribed: false, dismissed: false };
  expect(pushUiState({ ...base, supported: false })).toEqual({ banner: false, profile: "unsupported" });
  expect(pushUiState({ ...base, permission: "denied" })).toEqual({ banner: false, profile: "denied" });
  expect(pushUiState({ ...base, subscribed: true })).toEqual({ banner: false, profile: "on" });
  expect(pushUiState(base)).toEqual({ banner: true, profile: "off" });
  expect(pushUiState({ ...base, dismissed: true })).toEqual({ banner: false, profile: "off" });
});

test("base64url keys decode with and without padding", () => {
  expect([...urlBase64ToUint8Array("AQID")]).toEqual([1, 2, 3]);
  expect([...urlBase64ToUint8Array("-_8")]).toEqual([251, 255]);
});

test("sameKey compares the VAPID key bytes", () => {
  expect(sameKey(fakeSubscription() as unknown as PushSubscription, key)).toBe(true);
  expect(sameKey(fakeSubscription(new Uint8Array([9])) as unknown as PushSubscription, key)).toBe(false);
  expect(sameKey(fakeSubscription(null) as unknown as PushSubscription, key)).toBe(false);
});

test("subscribing reuses a subscription with the right key", async () => {
  const existing = fakeSubscription();
  const { reg, server } = setup(existing);
  await subscribeDevice(reg, key, server);
  expect(reg.pushManager.subscribe).not.toHaveBeenCalled();
  expect(server.subscribe).toHaveBeenCalledWith(existing.toJSON());
});

test("subscribing replaces a subscription made with another key", async () => {
  const stale = fakeSubscription(new Uint8Array([9, 9]));
  const { reg, server, created } = setup(stale);
  await subscribeDevice(reg, key, server);
  expect(stale.unsubscribe).toHaveBeenCalled();
  expect(server.subscribe).toHaveBeenCalledWith(created.toJSON());
});

test("a subscription this call made is undone when the server does not save it", async () => {
  const { reg, server, created } = setup();
  vi.mocked(server.subscribe).mockRejectedValue(new Error("boom"));
  await expect(subscribeDevice(reg, key, server)).rejects.toThrow("boom");
  expect(created.unsubscribe).toHaveBeenCalled();
});

test("a working subscription survives a server hiccup", async () => {
  const existing = fakeSubscription();
  const { reg, server } = setup(existing);
  vi.mocked(server.subscribe).mockRejectedValue(new Error("boom"));
  await expect(subscribeDevice(reg, key, server)).rejects.toThrow();
  expect(existing.unsubscribe).not.toHaveBeenCalled();
});

test("enabling stops at a permission that is not granted", async () => {
  const { reg, server } = setup();
  const result = await enableDevice({
    requestPermission: async () => "denied",
    getRegistration: async () => reg,
    getKey: async () => key,
    server,
  });
  expect(result).toBe("permission");
  expect(server.subscribe).not.toHaveBeenCalled();
});

test("healing: nothing, recreate, resubscribe, ok, restored and error", async () => {
  let s = setup();
  expect(await healDevice({ reg: s.reg, key, server: s.server })).toBe("none");
  expect(await healDevice({ reg: s.reg, key, server: s.server, recreate: true })).toBe("recreated");

  s = setup(fakeSubscription(new Uint8Array([9])));
  expect(await healDevice({ reg: s.reg, key, server: s.server })).toBe("resubscribed");

  s = setup(fakeSubscription());
  expect(await healDevice({ reg: s.reg, key, server: s.server })).toBe("ok");
  expect(s.server.subscribe).not.toHaveBeenCalled();

  vi.mocked(s.server.status).mockResolvedValue(false);
  expect(await healDevice({ reg: s.reg, key, server: s.server })).toBe("restored");
  expect(s.server.subscribe).toHaveBeenCalledOnce();

  vi.mocked(s.server.status).mockResolvedValue(null);
  expect(await healDevice({ reg: s.reg, key, server: s.server })).toBe("error");
});
