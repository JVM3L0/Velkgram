# API v1

Date: 2026-12-04. Status: implemented 2026-12-04 (see the plan for deviations). Plan: `docs/superpowers/plans/2026-12-04-velkgram-api-v1.md`.

## Goal
A versioned JSON API under `/api/v1`, described by OpenAPI, that the React front in `web/` consumes
(see `CLAUDE.md`, "Front layout"). Behaviour does not change: the API exposes what the Jinja pages
show today, through the same services, ports and queries. The Jinja pages stay until each one is
replaced; nothing is deleted by this work.

## Decisions
- **Same origin, session cookie.** The front is served by the backend, so the existing signed
  session cookie (`SESSION_KEY`, scrypt login, `LoginThrottle`) is reused. No tokens, no CORS.
  Not chosen: bearer/JWT tokens (a second credential store and refresh logic for one same-origin
  front and about ten users).
- **CSRF.** A cookie session on JSON endpoints needs a guard. Every non-GET `/api/v1` call must
  carry `X-Requested-With: velkgram` (a custom header a cross-site form cannot send) and, when an
  `Origin` header is present, it must match the host. Missing either returns `403 csrf`. The cookie
  stays `SameSite=Lax`.
- **A new `api/` layer per module**, next to `web/`: `<module>/api/router.py` and
  `<module>/api/schemas.py` (Pydantic models). Same rules as `web/`: it uses the module's own
  services, ports and public API, never another module's internals and never an adapter. Only
  `apps/web/main.py` mounts the routers under `/api/v1`. `import-linter` gets the same contracts
  for `api` as for `web`. Pydantic is allowed in `api/` and nowhere in `domain/` or `services/`.
- **Schemas are the contract.** Response and request models are explicit Pydantic classes, not the
  domain dataclasses (a domain rename must not break the front). The OpenAPI document is committed
  at `web/openapi.json` and a test fails when the generated one differs, so a contract change is
  always a visible diff. The front generates its TypeScript types from that file.
- **No behaviour in the API layer.** Validation messages come from the domain (`message_pt`),
  filters and cursors reuse the web layer's parsing, moved to shared helpers where both need it.

## Conventions
- **Money** is integer cents (`price_cents`), as in the domain. **Datetimes** are ISO 8601 UTC
  with `Z`. **IDs** are integers; offers are addressed by `(channel_id, message_id)` as in the
  Jinja routes. Telegram ids are 64-bit: the front must read them as strings in JS, so
  `channel_id` and `message_id` are serialised as **strings** in every response and accepted as
  strings or integers in paths.
- **Pagination** is keyset: `?cursor=<opaque>&limit=<n>` and the response carries
  `next_cursor` (null at the end). The cursor is the existing `FeedCursor` base64-encoded;
  clients never parse it. Default limit 30, maximum 100.
- **Errors** are one shape: `{"error": {"code": "<slug>", "message": "<pt-BR text>", "fields": {...}}}`.
  `code` is stable and for programs (`invalid_wish`, `not_found`, `csrf`, `unauthenticated`,
  `forbidden`, `rate_limited`, `validation`); `message` is user-facing Portuguese; `fields` maps a
  field name to its message for form errors. Status codes: 400 validation, 401 not logged in,
  403 forbidden or csrf, 404, 409 conflict, 429 login throttle. No redirects (303) in the API.
- **Language:** paths, field names and codes in English; `message` in Portuguese.
- **Auth for every route** except `POST /auth/login`; admin routes use `require_admin`.
  Data is scoped to the logged-in user exactly as the pages scope it today.

## Endpoints
Read endpoints first; each row maps to the page it replaces.

### Session and account (`accounts`)
| Method and path | Replaces | Notes |
|---|---|---|
| `POST /auth/login` | `POST /login` | JSON `{username, password}`; sets the session; `429` when throttled |
| `POST /auth/logout` | `POST /logout` | |
| `GET /me` | session lookup | user, role, theme, whether Telegram and push are set up |
| `PUT /me/telegram` | `/conta/telegram` | chat id |
| `PUT /me/password` | `/conta/senha` | current and new password |
| `POST /me/telegram/test` | `/conta/teste` | sends a test message |
| `PUT /me/theme` | `POST /theme` | `light`, `dark`, `system` |
| `GET /users`, `POST /users` | admin users page | admin only |
| `POST /users/{id}/password-reset`, `PUT /users/{id}/enabled`, `PUT /users/{id}/telegram`, `POST /users/test` | admin actions | admin only; a reset returns the generated password once (a POST, since the server picks it) |

### Wishes (`wishlist`)
| Method and path | Replaces |
|---|---|
| `GET /wishes` | wishes list (with summary: last price, match count, recent prices) |
| `POST /wishes` | create |
| `GET /wishes/{id}` | edit form data |
| `PUT /wishes/{id}` | update |
| `PUT /wishes/{id}/enabled` | toggle |
| `DELETE /wishes/{id}` | delete (also removes its matches and retro run) |

Wish body: `name`, `required_terms[]`, `excluded_terms[]`, `max_price_cents`, `enabled`. The `a|b`
alternatives syntax stays inside the term strings, as today.

### Offers, feed, coupons, product (`offers`)
| Method and path | Replaces | Notes |
|---|---|---|
| `GET /offers` | `/` feed | query: `q`, `min`, `max` (cents), `store[]`, `priced`, `channel`, `cursor`, `limit` |
| `GET /offers/new` | `/novidades` | count of offers newer than `since` (the live banner) |
| `GET /offers/filters` | feed filter form | stores seen and channels, for the filter controls |
| `GET /offers/{channel_id}/{message_id}` | `/produto/...` | the card plus the same-product history across stores |
| `GET /coupons` | `/cupons` | query: `q`, `store[]`, `active` (default true: last 24 h), `cursor`, `limit` |
| `GET /coupons/new` | `/cupons/novidades` | live count |
| `GET /coupons/filters` | coupons filter form | stores that have coupons |
| `GET /wishes/{id}/product` | `/wishes/{id}` | stats, chart points, first page of matches; query `range_days` |
| `GET /wishes/{id}/matches` | `/wishes/{id}/matches` | paginated matches |
| `GET /wishes/{id}/history` | `.../history` | retro run state |
| `POST /wishes/{id}/history/retry` | `.../history/retry` | re-run the retroactive search |

An offer card carries: ids, `posted_at`, `title`, `price_cents`, `store` (key and display name),
`image_url`, `product_url`, `kind`, flags (`sold_out`, `deleted`, `comparable`), `repost_count`,
`seen_channel_ids`, coupon fields for coupons, and `peers[]` (other stores' latest prices).
Card images keep using `GET /img/{channel_id}/{message_id}`, which is not versioned.

### Channels and system (`channels`, `ingestion`, `alerting`)
| Method and path | Replaces | Notes |
|---|---|---|
| `GET /channels` | channels page | admin only |
| `POST /channels` | add | admin only |
| `PUT /channels/{id}/enabled`, `DELETE /channels/{id}` | toggle, delete | admin only |
| `GET /system/ingestion` | ingestion status page | admin only |
| `GET /alerts` | alerts page | the user's alerts; the opaque cursor wraps the offset the history port uses |
| `GET /push/key`, `POST /push/subscribe`, `POST /push/unsubscribe`, `POST /push/status`, `POST /push/test` | push router | same contracts, JSON errors |

`/api/v1/openapi.json` and `/api/v1/docs` serve the schema (docs only when `WEB_API_DOCS=1`;
off in production by default).

## Phases
1. **Foundation:** the `api/` layer skeleton, error shape, CSRF guard, auth endpoints, `GET /me`,
   the committed OpenAPI file and its drift test, `import-linter` contracts, CI job.
2. **Read endpoints** for the feed, coupons, product page and wish history (what the first React
   screens need).
3. **Wishes and account writes**, then the admin routes (users, channels, ingestion), then push.

Each phase is shippable on its own and leaves the Jinja pages untouched.

## Testing
- Per endpoint: success, 401 without a session, 403 for a non-admin where it applies, validation
  error shape, user scoping (user A never sees user B's wishes or alerts).
- Contract tests reuse the existing fakes and the Postgres fixtures; no new test database setup.
- CSRF: a mutating call without the header is rejected on every non-GET route (one parametrised
  test over the generated route table, so a new route cannot forget the guard).
- OpenAPI drift test (above). Latency: the feed endpoint stays within the budget of the page it
  replaces (statement count asserted for `peers`, as today).

## Not covered
The React app itself, async (asyncpg), WebSocket or SSE live updates (the live banner polls the
`/new` counts, like the page), public or third-party API access, API keys, rate limiting beyond
the login throttle, pagination by page number.

## Decisions confirmed (2026-12-04)
1. **IDs as strings** for Telegram `channel_id` and `message_id`.
2. **Phase order** as written: foundation, read endpoints, then writes, admin and push.
3. **`/api/v1/docs` off in production**, on only with `WEB_API_DOCS=1`.
