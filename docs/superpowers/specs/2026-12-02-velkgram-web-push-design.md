# Web Push notifications

Date: 2026-12-02. Plan: `docs/superpowers/plans/2026-12-02-velkgram-web-push.md`. Status: implemented.

## Goal
Deliver alerts as Web Push notifications on the user's Android phone and desktop browsers, with Telegram as the automatic fallback. Alerts are never lost to the new channel.

## Decisions
- **No channel setting.** A user with at least one push subscription gets alerts by push; a user without one gets them on Telegram. Disabling push (or every device expiring) returns the user to Telegram on its own. A "both" mode is a follow-up.
- **Never lose an alert.** With push disabled on the server nothing changes. When every device fails, the alert goes to Telegram in the same attempt; only when Telegram also fails does the notifier raise, so the retry handling takes over. A user with devices and no Telegram chat is delivered by push alone.
- **Android and desktop first.** iOS needs a web manifest with `display: standalone` and an installed app; it is out of scope.
- **First-visit prompt is an in-app banner.** Browsers only show the permission dialog after a tap. The banner "Receba os alertas como notificação neste aparelho" has **Ativar** (the subscribe flow) and **Agora não** (remembered in the device's `localStorage`). It is hidden when push is off on the server, the browser lacks support, the device is subscribed, the permission was denied, or the user dismissed it.
- **Subscriptions are per device** and several per user (at most 10; the oldest is dropped). Registering an endpoint that exists moves it to the caller, which is right for a shared device.
- **Click target is `/alerts`.** The `SameSite=Lax` session cookie keeps the login when the notification opens the app.
- **Endpoints are capability URLs.** They never reach logs, exception text or rendered pages.
- **SSRF guard.** The server POSTs to whatever endpoint a user registers, so only `https` endpoints on known push services are accepted (`fcm.googleapis.com`, `*.push.services.mozilla.com`, `*.push.apple.com`, `*.notify.windows.com`), on subscribe and again on send.
- **Expired subscriptions** (HTTP 404 or 410) are deleted on the spot.
- **Minimal payload:** title (wish name), one body line, and the click URL. Messages expire after 2 hours (TTL): a deal alert that is hours old is noise.
- **Disabled users get nothing.** The push notifier asks the same question as the Telegram router (user exists and is enabled) before it looks at subscriptions; the rows stay for when the user is enabled again.
- **Key rotation.** A 401/403 from a push service is a failure, not proof the device is gone (it can also mean a server misconfiguration), so the row is kept and the HTTP status is logged. The device heals itself: on the next visit `push.js` compares the server key with the subscription's and resubscribes when they differ. Until then those users get Telegram.
- **Dropped subscriptions.** If the browser loses a subscription on its own (permission still granted), `heal()` creates a new one without a prompt, only on a device that had a working subscription for that user (marker `push-enabled:<user>` in `localStorage`, set by "Ativar" or by a healthy heal and cleared by "Desativar"), and at most once per tab session if it fails. The server row of the lost one stays until a push to it returns 404/410.
- **Shared devices.** The heal flag is kept per login in the tab; the last user to subscribe a device owns it. Logging out does not unsubscribe the device.
- **Keys:** `VAPID_PRIVATE_KEY`, `VAPID_PUBLIC_KEY`, `VAPID_SUBJECT`; push is on only when all three are set. `velkgram vapid-keys` generates a pair.
- **accounts is untouched.** No migration, model or command change there.

## Design
- `alerting/domain/push.py`: `PushSubscription`, `is_allowed_endpoint`, `push_payload`.
- `alerting/ports/push_subscriptions.py`, `push_sender.py`; adapters `sqlite/push_subscriptions.py`, `push_pywebpush.py` (the only `pywebpush` import) and `notify_webpush.py`.
- `alerting/services/fanout.py`: `FanOutNotifier(telegram, push)`. Its `attempt_timeout` is the push budget plus the Telegram one, because `send_with_retry` reads it; a slow push must still leave time for the fallback. The push budget is 5 s in the collector.
- `UserRoutedNotifier` passes the wrapped notifier's `attempt_timeout` through, so Telegram alerts keep the bot's 10 s budget.
- Web: `alerting/web/push_router.py` (`/push/key`, `/subscribe`, `/unsubscribe`, `/status`, `/teste`, all POST except the key, behind login), `/sw.js` served from the root with `Service-Worker-Allowed: /`, `static/push.js`, and banner and profile partials.
- The collector wraps its notifier in the fan-out only when push is enabled; otherwise it is unchanged.

## Security notes
- Every state-changing route is POST, which keeps the `SameSite=Lax` cookie safe from CSRF.
- Unsubscribing only affects the caller's own rows.
- The service worker only opens paths on this site; anything else goes to `/alerts`.
- Subscribe bodies are capped at 8 KiB and key fields are validated (base64url, length).

## Not covered
- iOS; a "both channels" option; deep links to the product page; a "last delivered" line per device; Android Live Updates (native only).
