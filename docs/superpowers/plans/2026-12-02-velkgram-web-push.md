# Web Push Notifications Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Deliver alerts as Web Push notifications on the user's Android phone (and desktop browsers), with Telegram as the automatic fallback.

**Architecture:** A `WebPushNotifier` adapter in alerting implements the existing `Notifier` port and sends through `pywebpush` behind a small `PushSender` protocol, so alerting never imports the library outside the adapter. Push subscriptions are alerting-owned rows. There is no per-user channel setting: a `FanOutNotifier` in alerting services sends to the user's devices when it has any, and to Telegram otherwise. The web app serves a service worker at `/sw.js`, a first-visit banner that asks the user to enable notifications, and a toggle on the profile page.

**Tech Stack:** Python 3.13, FastAPI and Jinja2, SQLite, `pywebpush` (new dependency), a vanilla-JS service worker, pytest.

**Spec:** none yet. The decisions below are binding; if a task contradicts them, stop and report. Write `docs/superpowers/specs/2026-12-02-velkgram-web-push-design.md` from them if the work grows.

## Decisions
- **Android and desktop first.** No iOS work: no manifest changes, no install prompt. The existing icon and theme colour stay as they are.
- **No channel setting. The rule is automatic:** a user with at least one push subscription gets alerts by push; a user without one gets them on Telegram, exactly as today. Enabling push is one tap; disabling it (or every device expiring) returns the user to Telegram on its own. A "both" mode and a "also on Telegram" checkbox are a follow-up, not part of this plan.
- **Never lose an alert.** When push is not enabled on the server, nothing changes. When a push send fails for every device, the alert goes to Telegram in the same attempt; only when Telegram also fails does the notifier raise `NotifierError`, so the existing retry handling takes over. A user with push devices and no Telegram chat is delivered by push alone.
- **Per device, several per user.** One subscription per browser; the profile toggle acts on the current device only.
- **First-visit prompt is an in-app banner, not an automatic permission request.** Browsers only show the permission dialog after a user tap, so the banner "Receba os alertas como notificação neste aparelho" has **Ativar** (does the subscribe flow, which is the required gesture) and **Agora não**. "Agora não" is remembered in the device's `localStorage` (`push-dismissed`), so it never returns on that device; the profile toggle still works. The banner is hidden when: push is disabled on the server, the browser has no push support, the device is already subscribed, permission was denied (the profile explains how to unblock it), or the user dismissed it.
- **Click target is `/alerts`** (already behind login). The `lax` session cookie keeps the login when the notification opens the app.
- **Subscription endpoints are capability URLs.** Never log them, never render them, never put them in exceptions.
- **SSRF guard:** the server POSTs to whatever endpoint a user registers, so only `https` endpoints on known push services are accepted (`fcm.googleapis.com`, `*.push.services.mozilla.com`, `*.push.apple.com`, `*.notify.windows.com`). Anything else is rejected at subscribe time and again at send time.
- **Expired subscriptions** (push service answers 404 or 410) are deleted on the spot.
- **Payload is minimal:** title, one body line and the click URL. No price history, no tokens.
- **Keys:** `VAPID_PRIVATE_KEY`, `VAPID_PUBLIC_KEY`, `VAPID_SUBJECT` (a `mailto:` or `https:` URL) as environment variables. Push is enabled only when all three are set; otherwise no push UI is shown and the collector keeps its current notifier.
- **accounts is untouched.** No migration, model or command change there.

## Global Constraints
- User-facing text is in pt-BR. Everything else (code, comments, docs, `.env.example`) is in English.
- One new dependency only: `pywebpush`. Add it through `uv add` so `uv.lock` updates.
- `uv run lint-imports` keeps every contract:
  - `pywebpush` is imported only in `velkgram/alerting/adapters/`, never in domain or services;
  - the profile and base templates reach push through plain URLs and template globals; accounts and the other modules never import alerting;
  - only `velkgram/apps/` wires adapters.
- Alert first: a push failure never blocks Telegram delivery and never blocks ingestion. The push send runs in `asyncio.to_thread` with a hard timeout (10 s), because `pywebpush` is blocking.
- Every state-changing route is POST (the session cookie is `SameSite=Lax`; a GET that writes would be open to CSRF). Subscribe, unsubscribe and test are POST with a JSON body, behind `require_user`.
- No test touches the network. Use a `FakePushSender`; the real library is reached only through the adapter's protocol seam.
- TDD: run each test red before implementing. Full checks before each commit: `uv run ruff check . && uv run ruff format --check . && uv run pyright && uv run lint-imports && uv run pytest -q`.
- Never use `.env` or `data/velkgram.db` in tests. Never commit secrets or VAPID keys. Never push.
- Load the skills `velkgram-architecture`, `velkgram-conventions`, `velkgram-testing` and `velkgram-task`.
- Subagents run on Sonnet or Haiku. Implementers never dispatch subagents.

## Review Focus
1. **SSRF through the subscription endpoint.** Allowlist enforced on subscribe and on send; test with `http://`, an IP literal, `fcm.googleapis.com.evil.example` and userinfo tricks (`https://fcm.googleapis.com@evil.example`). Task 2.
2. **Ownership.** A user can only add or remove their own subscriptions; unsubscribing someone else's endpoint changes nothing. Tasks 2 and 5.
3. **No leaks.** Endpoint, `p256dh`, `auth` and the VAPID private key appear in no log record, exception text, rendered page or CLI output, except the one-time `vapid-keys` output. Tasks 1, 3 and 5.
4. **No alert lost.** No subscription, every device failing, push disabled on the server: each ends on Telegram, identical to today's behaviour. A user with devices and no Telegram chat still gets the alert. Tasks 3 and 4.
5. **The banner never nags.** One dismissal is permanent per device, and it never shows for denied, unsupported, already subscribed or server-disabled cases. Task 5.

---

### Task 1: Dependency, settings and key generation
**Files:**
- Modify: `pyproject.toml` and `uv.lock` (via `uv add pywebpush`), `velkgram/shared/config.py`, `velkgram/apps/cli.py`, `.env.example`, `README.md` (env table).
- Tests: `tests/shared/test_config.py`, the existing CLI test file under `tests/apps/`.

**Interfaces (produces):**
- `Settings.vapid_private_key: str | None`, `Settings.vapid_public_key: str | None`, `Settings.vapid_subject: str | None`, and a property `push_enabled: bool`, true only when all three are set.
- CLI `velkgram vapid-keys` prints a fresh key pair and a reminder to set `VAPID_SUBJECT`. It writes nothing to disk.

- [ ] Red test: `load_settings` reads the three variables; `push_enabled` is false when any is missing or blank.
- [ ] Red test: `Settings.__repr__` masks `vapid_private_key` the same way `web_secret_key` is masked (see `config.py:43`).
- [ ] Red test: `vapid-keys` prints a private and a public key that `load_settings` accepts, and exits 0.
- [ ] Implement, run the full checks, commit: `feat(push): add VAPID settings and a key generator`.

### Task 2: Subscriptions (alerting-owned) and the endpoint guard
**Files:**
- Create:
  - `velkgram/alerting/domain/push.py` (`PushSubscription` dataclass, `is_allowed_endpoint(url)`);
  - `velkgram/alerting/ports/push_subscriptions.py` (`PushSubscriptionStore` protocol);
  - `velkgram/alerting/migrations/004_push_subscriptions.sql` (check the next free number first);
  - `velkgram/alerting/adapters/sqlite/push_subscriptions.py`.
- Tests: `tests/alerting/domain/test_push.py`, `tests/contracts/test_push_subscriptions.py`; add `FakePushSubscriptionStore` to `tests/fakes/`.

**Interfaces (produces):**
- `PushSubscription(id, user_id, endpoint, p256dh, auth, created_at)`.
- `PushSubscriptionStore`: `add(sub) -> None` (upsert on endpoint, re-assigning it to the caller's user), `for_user(user_id) -> list[PushSubscription]`, `remove(user_id, endpoint) -> bool`, `remove_endpoint(endpoint) -> None` (used after 404/410), `has_endpoint(user_id, endpoint) -> bool` (lets the page know if this device is subscribed).
- Table `push_subscriptions(id, user_id, endpoint UNIQUE, p256dh, auth, created_at)`. No foreign key into `users` (rule 5: alerting does not touch accounts' table). A disabled or removed user never reaches the notifier, so stale rows do no harm.
- Cap: 10 subscriptions per user; the 11th replaces the oldest.

- [ ] Red tests for `is_allowed_endpoint`: accepts the four hosts over `https`; rejects `http`, IP literals, other hosts, a lookalike suffix (`fcm.googleapis.com.evil.example`), userinfo (`https://fcm.googleapis.com@evil.example`), and non-strings.
- [ ] Red contract tests: add and list, upsert on the same endpoint, `remove` only for the owner, `remove_endpoint`, `has_endpoint`, the per-user cap.
- [ ] Implement, run the full checks, commit: `feat(push): store push subscriptions and guard their endpoints`.

### Task 3: The Web Push adapter
**Files:**
- Create:
  - `velkgram/alerting/ports/push_sender.py` (`PushSender` protocol, `PushGone` and `PushFailed` exceptions);
  - `velkgram/alerting/adapters/push_pywebpush.py` (real `PushSender`, the only `pywebpush` import);
  - `velkgram/alerting/adapters/notify_webpush.py` (`WebPushNotifier`).
- Modify: `velkgram/alerting/domain/push.py` (add `push_payload(message) -> str`, JSON with `title`, `body`, `url`).
- Tests: `tests/alerting/adapters/test_notify_webpush.py`, `tests/alerting/domain/test_push.py`; add `FakePushSender` to `tests/fakes/`.

**Interfaces (produces):**
- `PushSender.send(subscription, payload: str) -> None` raises `PushGone` for HTTP 404/410 and `PushFailed` for anything else.
- `WebPushNotifier(sender, store)` implements `Notifier`:
  - `notify(message)` loads `store.for_user(message.user_id)`; none: raises `NotConfigured("no_subscription")`; otherwise sends to each device in `asyncio.to_thread` bounded by `asyncio.timeout(10)`; `PushGone` removes the row; it succeeds when at least one device got the push, and raises `NotifierError` (with `from None`) when none did. Dropping the last device by `PushGone` counts as a failure of that send.
  - `notify_system(text)` is a no-op: system alerts stay on the bot's own chat.
- Title is the wish name; body is the first line of the offer title plus the price when known; url is `/alerts`. The real sender uses a TTL of 1 day so a stale alert does not pop up the next morning.

- [ ] Red tests with `FakePushSender`: all devices OK; one gone (row removed, still delivered); all failed (raises `NotifierError`); no subscriptions (raises `NotConfigured`); timeout counts as a failure; a stored endpoint outside the allowlist is skipped and removed.
- [ ] Red test: the error text, log records and exception chain never contain the endpoint, `p256dh` or `auth`.
- [ ] Implement the notifier and the `pywebpush` sender (`vapid_private_key` and `vapid_subject` injected). Commit: `feat(push): add the Web Push notifier`.

### Task 4: Fan-out and wiring
**Files:**
- Create: `velkgram/alerting/services/fanout.py` (`FanOutNotifier`).
- Modify: `velkgram/apps/collector/main.py` (`build_notifier`), and `velkgram/apps/notifier_wiring.py` if the push sender belongs there.
- Tests: `tests/alerting/services/test_fanout.py`, `tests/apps/` (wiring).

**Interfaces (produces):**
- `FanOutNotifier(telegram: Notifier, push: Notifier)` implements `Notifier`:
  - `notify(message)` tries `push.notify` first;
  - on success: done;
  - on `NotConfigured` (no devices): `telegram.notify(message)`;
  - on any other `NotifierError` (devices exist, every send failed): log a warning without recipient data, then `telegram.notify(message)`; if Telegram also fails, raise its error so the retry handling runs;
  - `notify_system(text)` goes to `telegram` only.
- `build_notifier` wraps the existing `UserRoutedNotifier` in the fan-out only when `settings.push_enabled`; otherwise it returns exactly what it returns today.

- [ ] Red tests: device present -> push only, Telegram untouched; no device -> Telegram receives it; devices all failing -> Telegram receives it and a warning is logged; push fails and Telegram fails -> raises; a user with devices and no Telegram chat -> delivered by push; `notify_system` never touches push.
- [ ] Red test: with `push_enabled` false, `build_notifier` returns the same notifier type as before this change.
- [ ] Implement, run the full checks, commit: `feat(push): send alerts by push first, Telegram as fallback`.

### Task 5: Web routes, service worker, banner and profile toggle
**Files:**
- Create: `velkgram/alerting/web/push_router.py` (`build_push_router`), `velkgram/apps/web/static/sw.js`, `velkgram/apps/web/static/push.js`, a banner partial template (included from `base.html` for logged-in pages).
- Modify: `velkgram/apps/web/main.py` (serve `/sw.js`, include the router behind `require_user`, expose `push_enabled` as a template global), `velkgram/apps/web/templates/base.html`, the profile template under `velkgram/accounts/web/templates/`.
- Tests: `tests/apps/web/test_push.py`.

**Interfaces (produces):**
- `GET /sw.js` (public): `Content-Type: text/javascript`, `Cache-Control: no-cache`, `Service-Worker-Allowed: /`. An explicit route in `main.py`, because `/static` would limit the worker's scope.
- `GET /push/key` returns `{"key": "<VAPID public key>"}`; 404 when push is not enabled.
- `POST /push/subscribe` with JSON `{endpoint, keys: {p256dh, auth}}`: validates with `is_allowed_endpoint` and field sizes (400 otherwise), stores for the logged-in user.
- `POST /push/unsubscribe` with JSON `{endpoint}`: removes only the caller's row, always answers 204.
- `POST /push/status` with JSON `{endpoint}`: `{"subscribed": bool}` for the caller (POST because the endpoint is a capability URL and must stay out of query strings and logs).
- `POST /push/teste`: sends a real test push to the caller's devices; the result shows a pt-BR message.
- `sw.js`: on `push` shows the notification (title, body, icon, `data.url`); on `notificationclick` focuses an open tab on the app or opens `data.url`; ignores malformed payloads without throwing.
- `push.js` (loaded only when `push_enabled`): feature-detects `serviceWorker` and `PushManager`; registers `/sw.js`; on **Ativar** it calls `Notification.requestPermission()` from the click handler, then `pushManager.subscribe({userVisibleOnly: true, applicationServerKey})`, then posts the result. On page load, when a subscription already exists, it re-posts it to heal rotated endpoints. It owns the banner's visibility rules from the Decisions section and the `push-dismissed` flag.
- Copy (pt-BR): banner "Receba os alertas como notificação neste aparelho" with **Ativar** / **Agora não**; profile toggle "Ativar notificações neste aparelho" / "Desativar neste aparelho"; messages "Permissão negada: libere as notificações nas configurações do site" and "Este navegador não suporta notificações"; hint for a user with no device: "Sem notificações neste aparelho: os alertas continuam no Telegram".

- [ ] Red tests: every `/push/*` route redirects (or answers 401 for HTMX/JSON clients, following `require_user`) without a session; subscribe stores for the caller only; a hostile endpoint gets 400; unsubscribe of another user's endpoint changes nothing; `/push/key` is 404 when disabled; `/sw.js` headers.
- [ ] Red test: no GET route in this task writes (a GET leaves the subscription count unchanged).
- [ ] Red tests: the banner and profile controls are rendered only for a logged-in user when push is enabled; neither appears when it is disabled or on `/login`.
- [ ] Implement. Run the full checks, commit: `feat(web): ask users to enable push and manage devices from the profile`.

### Task 6: Docs and a real-device check
**Files:** `README.md` (setup: run `velkgram vapid-keys`, set the three variables on Railway, HTTPS is required, the Android steps, the Telegram fallback rule), `.env.example`, `docs/superpowers/specs/2026-12-02-velkgram-web-push-design.md` (short spec from the Decisions section).

- [ ] Update the docs. State plainly that iOS is not supported yet.
- [ ] Manual check on Android Chrome against the deployed HTTPS app (not automated, not for subagents): the banner appears once after login; **Agora não** never brings it back on that device; **Ativar** asks for permission and subscribes; the test button; a real alert arrives as a notification; tapping it opens `/alerts` still logged in; with the permission revoked in Chrome, the next alert falls back to Telegram and the stale row is removed; the profile toggle turns it off.
- [ ] Run the `code-review` skill over the whole feature, fix what it finds, and only then push (the owner's rule: never push before a code review). Also run the `security-review` skill over the whole feature.
- [ ] Commit: `docs(push): document web push setup`.

## Open follow-ups (not in this plan)
- A "also on Telegram" option for users who want both channels.
- iOS support (manifest with `display: standalone`, install hint).
- Deep link to the product page instead of `/alerts`.
- A "last delivered" line per device on the profile page.
