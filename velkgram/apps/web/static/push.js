// Web Push on the page: the first-visit banner and the profile controls.
// The permission dialog only opens from a tap, so the banner's "Ativar" button is what asks.
(() => {
  "use strict";

  const DISMISS_KEY = "push-dismissed"; // per device, in localStorage
  const HEALED_KEY = "push-healed"; // once per browser session

  const TEXT = {
    on: "Notificações ativadas neste aparelho.",
    off: "Sem notificações neste aparelho: os alertas continuam no Telegram.",
    denied: "Permissão negada: libere as notificações nas configurações do site.",
    unsupported: "Este navegador não suporta notificações.",
    enable: "Ativar notificações neste aparelho",
    disable: "Desativar neste aparelho",
    failed: "Não foi possível ativar as notificações. Tente de novo.",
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

  if (typeof module !== "undefined") module.exports = { pushUiState, urlBase64ToUint8Array };
  if (typeof document === "undefined") return;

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

  function sameKey(subscription, key) {
    const have = subscription.options && subscription.options.applicationServerKey;
    if (!have) return false;
    const a = new Uint8Array(have);
    return a.length === key.length && a.every((byte, i) => byte === key[i]);
  }

  async function enable() {
    const permission = await Notification.requestPermission(); // first, while the tap is fresh
    if (permission !== "granted") return;
    const reg = await registration();
    const response = await fetch("/push/key", { credentials: "same-origin", redirect: "manual" });
    if (!response.ok) throw new Error("no_key");
    const key = urlBase64ToUint8Array((await response.json()).key);
    let subscription = await reg.pushManager.getSubscription();
    if (subscription && !sameKey(subscription, key)) {
      await subscription.unsubscribe(); // the server key changed: the old subscription is dead
      subscription = null;
    }
    if (!subscription) {
      subscription = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key });
    }
    const saved = await post("/push/subscribe", subscription.toJSON());
    if (saved.status !== 204) {
      await subscription.unsubscribe();
      throw new Error("not_saved");
    }
  }

  async function disable() {
    const subscription = await currentSubscription();
    if (!subscription) return;
    await post("/push/unsubscribe", { endpoint: subscription.endpoint });
    await subscription.unsubscribe();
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
      await action();
    } catch (_err) {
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

  // A device that already has a subscription tells the server once per session, so a
  // subscription the server dropped (or another login on a shared device) heals itself.
  async function heal() {
    if (!supported || Notification.permission !== "granted") return;
    if (stored(sessionStorage, HEALED_KEY) === "1") return;
    const subscription = await currentSubscription();
    if (!subscription) return;
    const status = await post("/push/status", { endpoint: subscription.endpoint });
    if (!status.ok) return;
    if (!(await status.json()).subscribed) await post("/push/subscribe", subscription.toJSON());
    store(sessionStorage, HEALED_KEY, "1");
  }

  if (supported) registration().catch(() => undefined);
  render().then(() => heal()).catch(() => undefined);
})();
