/** The pure part of the Web Push client (ported from `static/push.js`): testable without a browser. */

export const TEXT = {
  on: "Notificações ativadas neste aparelho.",
  off: "Sem notificações neste aparelho: os alertas continuam no Telegram.",
  denied: "Permissão negada: libere as notificações nas configurações do site.",
  unsupported: "Este navegador não suporta notificações.",
  enable: "Ativar notificações neste aparelho",
  disable: "Desativar neste aparelho",
  failed: "Não foi possível ativar as notificações. Tente de novo.",
  notGranted: "Permissão não concedida. Toque em Ativar de novo quando quiser.",
  testFailed: "Não foi possível enviar a notificação de teste.",
  checking: "Verificando…",
} as const;

export type ProfileState = "on" | "off" | "denied" | "unsupported";

export interface DeviceSnapshot {
  supported: boolean;
  permission: NotificationPermission;
  subscribed: boolean;
  dismissed: boolean;
}

/** What to show for a device. */
export function pushUiState(s: DeviceSnapshot): { banner: boolean; profile: ProfileState } {
  if (!s.supported) return { banner: false, profile: "unsupported" };
  if (s.permission === "denied") return { banner: false, profile: "denied" };
  if (s.subscribed) return { banner: false, profile: "on" };
  return { banner: !s.dismissed, profile: "off" };
}

export function urlBase64ToUint8Array(value: string): Uint8Array<ArrayBuffer> {
  const padded = (value + "=".repeat((4 - (value.length % 4)) % 4)).replace(/-/g, "+").replace(/_/g, "/");
  const raw = atob(padded);
  return Uint8Array.from(raw, (ch) => ch.charCodeAt(0));
}

/** One flag per login: on a shared device the next user's subscription is checked too. */
export const healedKey = (userId: number | string) => `push-healed:${userId}`;

/**
 * Set while this user has a working subscription on this device. Only then may healing make a new
 * one on its own: a device that never enabled push, or turned it off, stays untouched.
 */
export const enabledKey = (userId: number | string) => `push-enabled:${userId}`;

export const DISMISS_KEY = "push-dismissed"; // per device, in localStorage

/** A subscription made with another VAPID key can never receive our pushes. */
export function sameKey(subscription: PushSubscription, key: Uint8Array): boolean {
  const have = subscription.options?.applicationServerKey;
  if (!have) return false;
  const bytes = new Uint8Array(have);
  return bytes.length === key.length && bytes.every((byte, i) => byte === key[i]);
}

export interface Server {
  /** Tells the server about a subscription; rejects when it is not saved. */
  subscribe(body: unknown): Promise<void>;
  /** Whether the server knows the endpoint; null when it could not answer. */
  status(endpoint: string): Promise<boolean | null>;
}

interface Registration {
  pushManager: PushManager;
}

/** Reuse the device's subscription when its key still matches, else make a new one. */
export async function subscribeDevice(
  reg: Registration,
  key: Uint8Array<ArrayBuffer>,
  server: Server,
): Promise<void> {
  let subscription = await reg.pushManager.getSubscription();
  if (subscription && !sameKey(subscription, key)) {
    await subscription.unsubscribe(); // the server key changed: the old one is dead
    subscription = null;
  }
  let created = false;
  if (!subscription) {
    subscription = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key });
    created = true;
  }
  try {
    await server.subscribe(subscription.toJSON());
  } catch (error) {
    // Only undo what this call made: a working subscription survives a server hiccup.
    if (created) await subscription.unsubscribe();
    throw error;
  }
}

export async function enableDevice(deps: {
  requestPermission: () => Promise<NotificationPermission>;
  getRegistration: () => Promise<Registration>;
  getKey: () => Promise<Uint8Array<ArrayBuffer>>;
  server: Server;
}): Promise<"ok" | "permission"> {
  const permission = await deps.requestPermission(); // first, while the tap is still fresh
  if (permission !== "granted") return "permission";
  const reg = await deps.getRegistration();
  const key = await deps.getKey();
  await subscribeDevice(reg, key, deps.server);
  return "ok";
}

export type HealResult = "none" | "recreated" | "resubscribed" | "error" | "ok" | "restored";

/**
 * Tell the server about a subscription the device already has, replace one made with an old server
 * key, and (with `recreate`) make a new one when the browser dropped it on its own: with the
 * permission already granted that needs no prompt.
 */
export async function healDevice(deps: {
  reg: Registration;
  key: Uint8Array<ArrayBuffer>;
  server: Server;
  recreate?: boolean;
}): Promise<HealResult> {
  const { reg, key, server, recreate = false } = deps;
  const subscription = await reg.pushManager.getSubscription();
  if (!subscription) {
    if (!recreate) return "none";
    await subscribeDevice(reg, key, server);
    return "recreated";
  }
  if (!sameKey(subscription, key)) {
    await subscribeDevice(reg, key, server);
    return "resubscribed";
  }
  const known = await server.status(subscription.endpoint);
  if (known === null) return "error";
  if (known) return "ok";
  await server.subscribe(subscription.toJSON());
  return "restored";
}
