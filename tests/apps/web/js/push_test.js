// Runs the service worker and the page script against small fakes. Exit code 0 = all passed.
const assert = require("node:assert/strict");
const path = require("node:path");

const STATIC = path.join(__dirname, "..", "..", "..", "..", "velkgram", "apps", "web", "static");
let failures = 0;
async function test(name, fn) {
  try {
    await fn();
  } catch (err) {
    failures += 1;
    console.error(`FAIL ${name}\n  ${err.message}`);
  }
}

// ---- service worker --------------------------------------------------------------------

function loadWorker(clients) {
  const handlers = {};
  const shown = [];
  global.self = {
    addEventListener: (type, fn) => { handlers[type] = fn; },
    registration: { showNotification: (title, options) => { shown.push({ title, options }); return Promise.resolve(); } },
    clients,
  };
  delete require.cache[require.resolve(path.join(STATIC, "sw.js"))];
  require(path.join(STATIC, "sw.js"));
  return { handlers, shown };
}

function pushEvent(data) {
  const event = { waitUntil(p) { this.promise = p; } };
  event.data = data === undefined ? null : { json: () => { if (data instanceof Error) throw data; return data; } };
  return event;
}

(async () => {
  await test("push shows title, body and url", async () => {
    const { handlers, shown } = loadWorker({});
    const event = pushEvent({ title: "RTX 4060", body: "Placa · R$ 1.500,00", url: "/alerts" });
    handlers.push(event);
    await event.promise;
    assert.equal(shown.length, 1);
    assert.equal(shown[0].title, "RTX 4060");
    assert.equal(shown[0].options.body, "Placa · R$ 1.500,00");
    assert.equal(shown[0].options.data.url, "/alerts");
    assert.ok(shown[0].options.icon.startsWith("/static/"));
  });

  for (const [label, payload] of [["no data", undefined], ["bad json", new Error("bad")], ["empty object", {}], ["wrong types", { title: 5, body: [], url: {} }]]) {
    await test(`push still shows a notification: ${label}`, async () => {
      const { handlers, shown } = loadWorker({});
      const event = pushEvent(payload);
      handlers.push(event);
      await event.promise; // browsers require a visible notification for every push
      assert.equal(shown.length, 1);
      assert.equal(shown[0].title, "Velkgram");
      assert.equal(shown[0].options.data.url, "/alerts");
    });
  }

  for (const url of ["https://evil.example/x", "//evil.example/x", "javascript:alert(1)", "alerts", "/\\evil.example", "/ok\nHost: x"]) {
    await test(`push never carries a foreign url: ${JSON.stringify(url)}`, async () => {
      const { handlers, shown } = loadWorker({});
      const event = pushEvent({ title: "x", body: "y", url });
      handlers.push(event);
      await event.promise;
      assert.equal(shown[0].options.data.url, "/alerts");
    });
  }

  await test("click focuses an open window and navigates it", async () => {
    const calls = [];
    const client = { focus: () => { calls.push("focus"); return Promise.resolve(client); }, navigate: (u) => { calls.push(`navigate ${u}`); return Promise.resolve(); } };
    const { handlers } = loadWorker({ matchAll: () => Promise.resolve([client]), openWindow: () => { calls.push("open"); return Promise.resolve(); } });
    let closed = false;
    const event = { notification: { close: () => { closed = true; }, data: { url: "/alerts" } }, waitUntil(p) { this.promise = p; } };
    handlers.notificationclick(event);
    await event.promise;
    assert.ok(closed);
    assert.deepEqual(calls, ["focus", "navigate /alerts"]);
  });

  await test("click opens a window when none is open", async () => {
    const calls = [];
    const { handlers } = loadWorker({ matchAll: () => Promise.resolve([]), openWindow: (u) => { calls.push(u); return Promise.resolve(); } });
    const event = { notification: { close() {}, data: { url: "/alerts" } }, waitUntil(p) { this.promise = p; } };
    handlers.notificationclick(event);
    await event.promise;
    assert.deepEqual(calls, ["/alerts"]);
  });

  await test("click falls back to /alerts without data", async () => {
    const calls = [];
    const { handlers } = loadWorker({ matchAll: () => Promise.resolve([]), openWindow: (u) => { calls.push(u); return Promise.resolve(); } });
    const event = { notification: { close() {} }, waitUntil(p) { this.promise = p; } };
    handlers.notificationclick(event);
    await event.promise;
    assert.deepEqual(calls, ["/alerts"]);
  });

  // ---- page script: the pure rules ---------------------------------------------------------

  delete global.self;
  const { pushUiState, urlBase64ToUint8Array, sameKey, enableDevice, healDevice, healedKey, enabledKey } = require(path.join(STATIC, "push.js"));
  const state = (over) => pushUiState({ supported: true, permission: "default", subscribed: false, dismissed: false, ...over });

  await test("banner shows for a supported, undecided, undismissed device", () => {
    assert.deepEqual(state({}), { banner: true, profile: "off" });
  });
  await test("banner stays hidden after Agora não", () => {
    assert.deepEqual(state({ dismissed: true }), { banner: false, profile: "off" });
  });
  await test("banner stays hidden when already subscribed", () => {
    assert.deepEqual(state({ permission: "granted", subscribed: true }), { banner: false, profile: "on" });
  });
  await test("banner stays hidden when the permission was denied", () => {
    assert.deepEqual(state({ permission: "denied" }), { banner: false, profile: "denied" });
  });
  await test("banner stays hidden when the browser has no push support", () => {
    assert.deepEqual(state({ supported: false }), { banner: false, profile: "unsupported" });
  });
  await test("granted but not subscribed still offers the banner", () => {
    assert.deepEqual(state({ permission: "granted" }), { banner: true, profile: "off" });
  });
  await test("the application server key decodes from base64url", () => {
    const bytes = urlBase64ToUint8Array("AQID-_8");
    assert.deepEqual(Array.from(bytes), [1, 2, 3, 251, 255]);
  });

  // ---- page script: enabling and healing a device --------------------------------------------

  const KEY = new Uint8Array([4, 1, 2, 3]);
  const OTHER_KEY = new Uint8Array([4, 9, 9, 9]);
  const EP = "https://fcm.googleapis.com/fcm/send/x";

  function makeSub(key) {
    const sub = {
      endpoint: EP,
      unsubscribed: false,
      options: { applicationServerKey: key.buffer.slice(key.byteOffset, key.byteOffset + key.byteLength) },
      toJSON: () => ({ endpoint: EP, keys: { p256dh: "p", auth: "a" } }),
      unsubscribe: async () => { sub.unsubscribed = true; return true; },
    };
    return sub;
  }

  function makeReg(existing) {
    const reg = { current: existing, subscribed: 0 };
    reg.pushManager = {
      getSubscription: async () => reg.current,
      subscribe: async (options) => {
        reg.subscribed += 1;
        reg.current = makeSub(options.applicationServerKey);
        return reg.current;
      },
    };
    return reg;
  }

  function makePost(responses) {
    const calls = [];
    const post = async (url, body) => {
      calls.push({ url, body });
      const r = responses[url] || { status: 204, ok: true, json: async () => ({}) };
      return { status: 204, ok: true, json: async () => ({}), ...r };
    };
    post.calls = calls;
    return post;
  }

  const deps = (reg, post, permission = "granted") => ({
    requestPermission: async () => permission,
    getRegistration: async () => reg,
    getKey: async () => KEY,
    post,
  });

  await test("sameKey compares the bytes of the application server key", () => {
    assert.ok(sameKey(makeSub(KEY), KEY));
    assert.ok(!sameKey(makeSub(OTHER_KEY), KEY));
    assert.ok(!sameKey({ options: {} }, KEY));
  });

  for (const permission of ["denied", "default"]) {
    await test(`enable stops with a message when the permission is ${permission}`, async () => {
      const reg = makeReg(null);
      const post = makePost({});
      assert.equal(await enableDevice(deps(reg, post, permission)), "permission");
      assert.equal(reg.subscribed, 0);
      assert.equal(post.calls.length, 0);
    });
  }

  await test("enable subscribes a new device and tells the server", async () => {
    const reg = makeReg(null);
    const post = makePost({});
    assert.equal(await enableDevice(deps(reg, post)), "ok");
    assert.equal(reg.subscribed, 1);
    assert.deepEqual(post.calls.map((c) => c.url), ["/push/subscribe"]);
  });

  await test("a server error never drops a subscription that was already there", async () => {
    const existing = makeSub(KEY);
    const reg = makeReg(existing);
    const post = makePost({ "/push/subscribe": { status: 500, ok: false } });
    await assert.rejects(enableDevice(deps(reg, post)));
    assert.equal(existing.unsubscribed, false);
    assert.equal(reg.subscribed, 0);
  });

  await test("a server error undoes a subscription created by this very call", async () => {
    const reg = makeReg(null);
    const post = makePost({ "/push/subscribe": { status: 500, ok: false } });
    await assert.rejects(enableDevice(deps(reg, post)));
    assert.equal(reg.current.unsubscribed, true);
  });

  await test("enable replaces a subscription made with another server key", async () => {
    const old = makeSub(OTHER_KEY);
    const reg = makeReg(old);
    const post = makePost({});
    assert.equal(await enableDevice(deps(reg, post)), "ok");
    assert.equal(old.unsubscribed, true);
    assert.equal(reg.subscribed, 1);
    assert.ok(sameKey(reg.current, KEY));
  });

  await test("heal does nothing for a device without a subscription", async () => {
    const reg = makeReg(null);
    const post = makePost({});
    assert.equal(await healDevice({ reg, key: KEY, post }), "none");
    assert.equal(post.calls.length, 0);
  });

  await test("heal recreates a subscription the browser dropped when asked to", async () => {
    const reg = makeReg(null);
    const post = makePost({});
    assert.equal(await healDevice({ reg, key: KEY, post, recreate: true }), "recreated");
    assert.equal(reg.subscribed, 1);
    assert.ok(sameKey(reg.current, KEY));
    assert.deepEqual(post.calls.map((c) => c.url), ["/push/subscribe"]);
  });

  await test("a failed recreate leaves no orphan subscription behind", async () => {
    const reg = makeReg(null);
    const post = makePost({ "/push/subscribe": { status: 500, ok: false } });
    await assert.rejects(healDevice({ reg, key: KEY, post, recreate: true }));
    assert.equal(reg.current.unsubscribed, true);
  });

  await test("heal resubscribes when the server key changed (VAPID rotated)", async () => {
    const old = makeSub(OTHER_KEY);
    const reg = makeReg(old);
    const post = makePost({});
    assert.equal(await healDevice({ reg, key: KEY, post }), "resubscribed");
    assert.equal(old.unsubscribed, true);
    assert.ok(sameKey(reg.current, KEY));
    assert.deepEqual(post.calls.map((c) => c.url), ["/push/subscribe"]);
  });

  await test("heal leaves a healthy subscription alone", async () => {
    const existing = makeSub(KEY);
    const reg = makeReg(existing);
    const post = makePost({ "/push/status": { json: async () => ({ subscribed: true }) } });
    assert.equal(await healDevice({ reg, key: KEY, post }), "ok");
    assert.equal(existing.unsubscribed, false);
    assert.deepEqual(post.calls.map((c) => c.url), ["/push/status"]);
  });

  await test("heal re-registers a subscription the server no longer has", async () => {
    const existing = makeSub(KEY);
    const reg = makeReg(existing);
    const post = makePost({ "/push/status": { json: async () => ({ subscribed: false }) } });
    assert.equal(await healDevice({ reg, key: KEY, post }), "restored");
    assert.equal(existing.unsubscribed, false);
    assert.deepEqual(post.calls.map((c) => c.url), ["/push/status", "/push/subscribe"]);
  });

  await test("heal gives up quietly when the status call fails", async () => {
    const reg = makeReg(makeSub(KEY));
    const post = makePost({ "/push/status": { status: 303, ok: false } });
    assert.equal(await healDevice({ reg, key: KEY, post }), "error");
    assert.deepEqual(post.calls.map((c) => c.url), ["/push/status"]);
  });

  await test("the enabled marker is kept per user so one login never re-enables another's device", () => {
    assert.equal(enabledKey("7"), "push-enabled:7");
    assert.notEqual(enabledKey("7"), enabledKey("8"));
    assert.equal(enabledKey(undefined), "push-enabled:");
  });

  await test("the heal flag is kept per user so another login on the device is checked", () => {
    assert.equal(healedKey("7"), "push-healed:7");
    assert.notEqual(healedKey("7"), healedKey("8"));
    assert.equal(healedKey(undefined), "push-healed:");
  });

  if (failures) process.exit(1);
  console.log("all passed");
})();
