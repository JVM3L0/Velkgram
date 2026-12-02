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
  const { pushUiState, urlBase64ToUint8Array } = require(path.join(STATIC, "push.js"));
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

  if (failures) process.exit(1);
  console.log("all passed");
})();
