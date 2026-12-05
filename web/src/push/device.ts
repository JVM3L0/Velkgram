import { api } from "../api/client";
import {
  DISMISS_KEY,
  type DeviceSnapshot,
  type HealResult,
  type Server,
  enableDevice,
  enabledKey,
  healDevice,
  healedKey,
  urlBase64ToUint8Array,
} from "./logic";

export function isSupported(): boolean {
  return "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
}

export function stored(storage: Storage, key: string): string | null {
  try {
    return storage.getItem(key);
  } catch {
    return null; // private mode or blocked storage
  }
}

export function store(storage: Storage, key: string, value: string): void {
  try {
    storage.setItem(key, value);
  } catch {
    /* nothing to do: the banner may come back next visit */
  }
}

/** The API calls of the push client; a failed status check is "unknown", not "not subscribed". */
export const server: Server = {
  async subscribe(body) {
    await api.post<void>("/push/subscribe", body);
  },
  async status(endpoint) {
    try {
      return (await api.post<{ subscribed: boolean }>("/push/status", { endpoint })).subscribed;
    } catch {
      return null;
    }
  },
};

export async function registration(): Promise<ServiceWorkerRegistration> {
  await navigator.serviceWorker.register("/sw.js", { scope: "/" });
  return navigator.serviceWorker.ready;
}

async function currentSubscription(): Promise<PushSubscription | null> {
  return (await registration()).pushManager.getSubscription();
}

async function serverKey(): Promise<Uint8Array<ArrayBuffer>> {
  const { key } = await api.get<{ key: string }>("/push/key");
  return urlBase64ToUint8Array(key);
}

export async function enable(userId: number): Promise<"ok" | "permission"> {
  const result = await enableDevice({
    requestPermission: () => Notification.requestPermission(),
    getRegistration: registration,
    getKey: serverKey,
    server,
  });
  if (result === "ok") store(localStorage, enabledKey(userId), "1");
  return result;
}

export async function disable(userId: number): Promise<void> {
  const subscription = await currentSubscription();
  if (subscription) {
    await api.post<void>("/push/unsubscribe", { endpoint: subscription.endpoint });
    await subscription.unsubscribe();
  }
  store(localStorage, enabledKey(userId), "0"); // keeps healing from turning it back on
}

/**
 * Leaves the push subscription of this device before a logout, so the next person to use it does
 * not receive the previous user's alerts. The "enabled" flag stays: logging in again heals it.
 */
export async function detach(): Promise<void> {
  if (!isSupported()) return;
  const subscription = await currentSubscription();
  if (!subscription) return;
  await api.post<void>("/push/unsubscribe", { endpoint: subscription.endpoint });
  await subscription.unsubscribe();
}

export async function snapshot(): Promise<DeviceSnapshot> {
  const supported = isSupported();
  const subscription = supported ? await currentSubscription().catch(() => null) : null;
  const permission = supported ? Notification.permission : "default";
  return {
    supported,
    permission,
    subscribed: Boolean(subscription) && permission === "granted",
    dismissed: stored(localStorage, DISMISS_KEY) === "1",
  };
}

export function dismiss(): void {
  store(localStorage, DISMISS_KEY, "1");
}

/** The server's own message ("Notificação de teste enviada"); errors carry theirs too. */
export async function sendTest(): Promise<string> {
  return (await api.post<{ message: string }>("/push/test")).message;
}

/**
 * Once per login in this tab: a subscription the server dropped, one made with an old server key
 * (VAPID rotated), or one left by another user of a shared device heals itself.
 */
export async function heal(userId: number): Promise<HealResult | "skipped"> {
  if (!isSupported() || Notification.permission !== "granted") return "skipped";
  const flag = healedKey(userId);
  if (stored(sessionStorage, flag) === "1") return "skipped";
  const recreate = stored(localStorage, enabledKey(userId)) === "1";
  let result: HealResult = "error";
  try {
    result = await healDevice({ reg: await registration(), key: await serverKey(), server, recreate });
    if (result === "error") return result;
    // A subscription that works marks the device, so a later drop by the browser is repaired.
    if (result !== "none") store(localStorage, enabledKey(userId), "1");
  } catch (err) {
    console.error("push:", err); // once per tab session: no retry storm against the server
  }
  store(sessionStorage, flag, "1");
  return result;
}
