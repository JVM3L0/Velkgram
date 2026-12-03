// Web Push on the page: the first-visit banner and the profile controls.
// The permission dialog only opens from a tap, so the banner's "Ativar" button is what asks.
(() => {
  "use strict";

  const DISMISS_KEY = "push-dismissed"; // per device, in localStorage

  const TEXT = {
    on: "Notificações ativadas neste aparelho.",
    off: "Sem notificações neste aparelho: os alertas continuam no Telegram.",
    denied: "Permissão negada: libere as notificações nas configurações do site.",
    unsupported: "Este navegador não suporta notificações.",
    enable: "Ativar notificações neste aparelho",
    disable: "Desativar neste aparelho",
    failed: "Não foi possível ativar as notificações. Tente de novo.",
    notGranted: "Permissão não concedida. Toque em Ativar de novo quando quiser.",
    testFailed: "Não foi possível enviar a notificação de teste.",
  };

  // What to show for a device: pure, so it can be tested without a browser.
  function pushUiState({ supported, permission, subscribed, dismissed }) {
    if (!supported) return { banner: false, profile: "unsupported" };
    if (permission === "denied") return { banner: false, profile: "denied" };
    if (subscribed) return { banner: false, profile: "on" };
    return { banner: !dismissed, profile: "off" };
  }

  function urlBase64ToUint8Array(value) {
    const padded = (value + "=".repeat((4 - (value.length % 4)) % 4)).replace(/-/g, "+").replace(/_/g, "/");
    const raw = atob(padded);
    return Uint8Array.from(raw, (ch) => ch.charCodeAt(0));
  }

  // One flag per login: on a shared device the next user's subscription is checked too.
  const healedKey = (userId) => `push-healed:${userId || ""}`;

  // Set while this user has a working subscription on this device. Only then may heal() make a
  // new one on its own: a device that never enabled push, or was turned off, stays untouched.
  const enabledKey = (userId) => `push-enabled:${userId || ""}`;

  // A subscription made with another VAPID key can never receive our pushes.
  function sameKey(subscription, key) {
    const have = subscription.options && subscription.options.applicationServerKey;
    if (!have) return false;
    const bytes = new Uint8Array(have);
    return bytes.length === key.length && bytes.every((byte, i) => byte === key[i]);
  }

  // Reuse the device's subscription when its key still matches, else make a new one.
  async function subscribeDevice({ reg, key, post }) {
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
    const saved = await post("/push/subscribe", subscription.toJSON());
    if (saved.status !== 204) {
      // Only undo what this call made: a working subscription survives a server hiccup.
      if (created) await subscription.unsubscribe();
      throw new Error("not_saved");
    }
  }

  async function enableDevice({ requestPermission, getRegistration, getKey, post }) {
    const permission = await requestPermission(); // first, while the tap is still fresh
    if (permission !== "granted") return "permission";
    const reg = await getRegistration();
    const key = await getKey();
    await subscribeDevice({ reg, key, post });
    return "ok";
  }

  // Tell the server about a subscription the device already has, replace one made with an old
  // server key, and (with `recreate`) make a new one when the browser dropped it on its own:
  // with the permission already granted that needs no prompt. Returns what it did.
  async function healDevice({ reg, key, post, recreate = false }) {
    const subscription = await reg.pushManager.getSubscription();
    if (!subscription) {
      if (!recreate) return "none";
      await subscribeDevice({ reg, key, post });
      return "recreated";
    }
    if (!sameKey(subscription, key)) {
      await subscribeDevice({ reg, key, post });
      return "resubscribed";
    }
    const status = await post("/push/status", { endpoint: subscription.endpoint });
    if (!status.ok) return "error";
    if ((await status.json()).subscribed) return "ok";
    await post("/push/subscribe", subscription.toJSON());
    return "restored";
  }

  if (typeof module !== "undefined") {
    module.exports = {
      pushUiState,
      urlBase64ToUint8Array,
      healedKey,
      enabledKey,
      sameKey,
      enableDevice,
      healDevice,
    };
  }
  if (typeof document === "undefined") return;

  const userId = document.currentScript ? document.currentScript.dataset.user : "";
  const supported = "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;

  const stored = (storage, key) => {
    try {
      return storage.getItem(key);
    } catch (_err) {
      return null; // private mode or blocked storage
    }
  };
  const store = (storage, key, value) => {
    try {
      storage.setItem(key, value);
    } catch (_err) {
      /* nothing to do: the banner may come back next visit */
    }
  };

  // A redirect means the session ended: `manual` keeps fetch from following it to the login page.
  const post = (url, body) =>
    fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
      credentials: "same-origin",
      redirect: "manual",
    });

  const registration = () => navigator.serviceWorker.register("/sw.js").then(() => navigator.serviceWorker.ready);
  const currentSubscription = async () => (await registration()).pushManager.getSubscription();

  async function serverKey() {
    const response = await fetch("/push/key", { credentials: "same-origin", redirect: "manual" });
    if (!response.ok) throw new Error("no_key");
    return urlBase64ToUint8Array((await response.json()).key);
  }

  const enable = async () => {
    const result = await enableDevice({
      requestPermission: () => Notification.requestPermission(),
      getRegistration: registration,
      getKey: serverKey,
      post,
    });
    if (result === "ok") store(localStorage, enabledKey(userId), "1");
    return result;
  };

  async function disable() {
    const subscription = await currentSubscription();
    if (subscription) {
      await post("/push/unsubscribe", { endpoint: subscription.endpoint });
      await subscription.unsubscribe();
    }
    store(localStorage, enabledKey(userId), "0"); // keeps heal() from turning it back on
  }

  async function snapshot() {
    const subscription = supported ? await currentSubscription().catch(() => null) : null;
    return {
      supported,
      permission: supported ? Notification.permission : "default",
      subscribed: Boolean(subscription) && Notification.permission === "granted",
      dismissed: stored(localStorage, DISMISS_KEY) === "1",
    };
  }

  const all = (selector) => document.querySelectorAll(selector);

  async function render() {
    const ui = pushUiState(await snapshot());
    all("[data-push-banner]").forEach((el) => {
      el.hidden = !ui.banner;
    });
    all("[data-push-status]").forEach((el) => {
      el.textContent = TEXT[ui.profile];
    });
    all("[data-push-toggle]").forEach((el) => {
      el.hidden = ui.profile === "unsupported" || ui.profile === "denied";
      el.dataset.action = ui.profile === "on" ? "disable" : "enable";
      el.querySelector("span").textContent = ui.profile === "on" ? TEXT.disable : TEXT.enable;
    });
    all("[data-push-test]").forEach((el) => {
      el.hidden = ui.profile !== "on";
    });
  }

  const message = (text) => all("[data-push-message]").forEach((el) => (el.textContent = text));

  async function guarded(button, action) {
    button.disabled = true;
    message("");
    try {
      if ((await action()) === "permission") message(TEXT.notGranted);
    } catch (err) {
      console.error("push:", err); // the cause (e.g. a push service error) stays visible in DevTools
      message(TEXT.failed);
    } finally {
      button.disabled = false;
      await render();
    }
  }

  async function sendTest() {
    const response = await post("/push/teste");
    try {
      message((await response.json()).message);
    } catch (_err) {
      message(TEXT.testFailed);
    }
  }

  document.addEventListener("click", (event) => {
    const target = event.target.closest("[data-push-enable],[data-push-dismiss],[data-push-toggle],[data-push-test]");
    if (!target) return;
    if (target.matches("[data-push-dismiss]")) {
      store(localStorage, DISMISS_KEY, "1");
      render();
    } else if (target.matches("[data-push-enable]")) {
      guarded(target, enable);
    } else if (target.matches("[data-push-toggle]")) {
      guarded(target, target.dataset.action === "disable" ? disable : enable);
    } else if (target.matches("[data-push-test]")) {
      guarded(target, sendTest);
    }
  });

  // Once per login in this tab: a subscription the server dropped, one made with an old
  // server key (VAPID rotated), or one left by another user of a shared device heals itself.
  async function heal() {
    if (!supported || Notification.permission !== "granted") return;
    const flag = healedKey(userId);
    if (stored(sessionStorage, flag) === "1") return;
    const recreate = stored(localStorage, enabledKey(userId)) === "1";
    try {
      const result = await healDevice({ reg: await registration(), key: await serverKey(), post, recreate });
      if (result === "error") return;
      // A subscription that works marks the device, so a later drop by the browser is repaired.
      if (result !== "none") store(localStorage, enabledKey(userId), "1");
    } catch (err) {
      console.error("push:", err); // once per tab session: no retry storm against the server
    }
    store(sessionStorage, flag, "1");
  }

  if (supported) registration().catch(() => undefined);
  render()
    .then(() => heal())
    .then(() => render())
    .catch(() => undefined);
})();
