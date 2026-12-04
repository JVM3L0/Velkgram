/** Test doubles for the browser's push APIs (`navigator.serviceWorker`, `PushManager`, `Notification`). */

export interface FakeSubscription {
  endpoint: string;
  options: { applicationServerKey: ArrayBuffer | null };
  toJSON: () => unknown;
  unsubscribe: ReturnType<typeof vi.fn>;
}

export const VAPID_KEY = "AQID"; // base64url of bytes 1, 2, 3
export const VAPID_BYTES = new Uint8Array([1, 2, 3]);

export function fakeSubscription(key: Uint8Array | null = VAPID_BYTES, endpoint = "https://push.example/1") {
  const sub: FakeSubscription = {
    endpoint,
    options: { applicationServerKey: key ? (key.buffer.slice(0) as ArrayBuffer) : null },
    toJSON: () => ({ endpoint, keys: { p256dh: "p", auth: "a" } }),
    unsubscribe: vi.fn(async () => true),
  };
  return sub;
}

export interface FakeBrowser {
  register: ReturnType<typeof vi.fn>;
  getSubscription: ReturnType<typeof vi.fn>;
  subscribe: ReturnType<typeof vi.fn>;
  requestPermission: ReturnType<typeof vi.fn>;
  state: { subscription: FakeSubscription | null; permission: NotificationPermission };
}

/** Installs the fakes; `restoreBrowser` removes them. */
export function installBrowser(
  initial: { subscription?: FakeSubscription | null; permission?: NotificationPermission } = {},
): FakeBrowser {
  const state = {
    subscription: initial.subscription ?? null,
    permission: initial.permission ?? ("default" as NotificationPermission),
  };
  const getSubscription = vi.fn(async () => state.subscription);
  const subscribe = vi.fn(async () => {
    const made = fakeSubscription();
    made.unsubscribe.mockImplementation(async () => {
      state.subscription = null;
      return true;
    });
    state.subscription = made;
    return made;
  });
  const registration = { pushManager: { getSubscription, subscribe } };
  const register = vi.fn(async () => registration);
  Object.defineProperty(navigator, "serviceWorker", {
    configurable: true,
    value: { register, ready: Promise.resolve(registration) },
  });
  const requestPermission = vi.fn(async () => state.permission);
  vi.stubGlobal("PushManager", class {});
  vi.stubGlobal("Notification", {
    requestPermission,
    get permission() {
      return state.permission;
    },
  });
  return { register, getSubscription, subscribe, requestPermission, state };
}

export function restoreBrowser() {
  Reflect.deleteProperty(navigator, "serviceWorker");
  localStorage.clear();
  sessionStorage.clear();
}
