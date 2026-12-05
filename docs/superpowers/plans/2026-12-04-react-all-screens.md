# React: every screen, remove Jinja, deploy

**Goal:** Rebuild every remaining Jinja screen in the React front (`web/`), serve the front at `/`, delete the Jinja pages, then prepare the deploy, review and push.

**Status:** Phases 1-3 done (screens built by four parallel agents, merged, Jinja removed, the front served at `/`); phase 4 done: the image builds and answers (static, API, shell fallback, health), two read-only reviews were run and their findings fixed (logout drops the push subscription, a catch-all route, CSP and security headers on the front, JSON 404 under /api, dead code and python-multipart removed, an image build job in CI). Pushed on 2026-12-05. Decided with the owner on 2026-12-04: all screens, then remove Jinja, then deploy prep, review, fixes and push (the owner authorised that push).

## Rules for every screen (the brief)
- **Markup source:** the Jinja template of the page (path listed per screen) and its web router (`velkgram/<module>/web/router.py`) for behaviour and error texts. Reproduce the same markup and class names: the stylesheet (`src/styles/jinja/velkgram.css` + Beer CSS) is shared, so the look comes for free. User-facing text stays Portuguese, identical to the template.
- **Data:** only `/api/v1` through `src/api/client.ts` (`api.get/post/put/delete`, errors are `ApiError` with `message` and `fields`). Types: `components["schemas"]["X"]` from `src/api/schema.d.ts`. Telegram ids are strings. Money is cents (`formatPrice` in `src/lib/format.ts`). If the API lacks something a screen needs, do not change the backend: report it.
- **Links:** inside the app always `Link`/`useNavigate` (paths below), never `<a href="/wishes">`. External links keep `rel="noopener noreferrer" target="_blank"`.
- **Routes** (final, same as the Jinja paths): `/` feed, `/cupons`, `/produto/:channelId/:messageId`, `/wishes`, `/wishes/new`, `/wishes/:id`, `/wishes/:id/edit`, `/alerts`, `/channels`, `/status`, `/usuarios`, `/perfil`, `/login`. Each group of screens replaces its stub in `src/routes/<group>.tsx` (an array of `RouteObject` with `handle: { title }`). Do not edit `src/app/router.tsx`, `AppShell.tsx` or other groups' files.
- **Motion:** only through `src/motion/` (`useMotion().transition(kind, speed)`, `distance`, `reduced`); no ad-hoc durations (a looping keyframe pulse is the one allowed exception, with a comment). Cards/rows enter with `spatial.default` + `effects.default`; buttons that are links may use `PressLink`. Honour reduced motion.
- **Charts:** `PriceChart` (takes the API's `chart_svg`) and `Sparkline` exist in `src/components/`.
- **Shared pieces to reuse:** `Icon`, `PressLink`, `CouponCode`, `OfferCard` (feed), `useFeed`-style infinite queries (`useInfiniteQuery` over `next_cursor`), `usePullToRefresh`/`PullIndicator` where a list is paged.
- **Tests (Vitest):** `src/test/utils.tsx` has `mockApi`, `renderApp(path)`, `json`, `apiError`, `ME`, `card`. Per screen: renders from the API data, each action calls the right endpoint with the CSRF-bearing client, error messages and field errors are shown, empty state, and admin-only screens redirect a non-admin. Put test helpers in your own folder.
- **Checks before each commit** (inside `web/`, `export PATH=$HOME/.local/bin:$PATH`): `./node_modules/.bin/eslint . && pnpm typecheck && ./node_modules/.bin/vitest run`. Use `pnpm build` when you add routes. The Playwright suite and the dev server are not for you (the owner's server owns port 8765).
- **Commits:** English message, one logical change each, ending with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`. Never commit `node_modules`, `dist`, `.env`, `.vscode`. Never push. Never `git add -A` at the repo root.

## Phase 1: foundation (done)
Routes registry and stubs, `RequireAdmin`, all internal links as router links, destinations driven by the location, `PriceChart`, `Sparkline`, `chart_svg` in the product API.

## Phase 2: screens (parallel, one worktree each)
| Group | Jinja source | Routes |
|---|---|---|
| Wishes | `wishlist/web/templates/{wishes,_wish_grid,_wish_row,wish_form}.html`, `wishlist/web/router.py`; wish detail: `offers/web/templates/{product,_product_matches,_retro_status}.html` + `offers/web/router.py` (`/wishes/{id}`) | `/wishes`, `/wishes/new`, `/wishes/:id`, `/wishes/:id/edit` |
| Offers | `offers/web/templates/{compare,cupons,_coupons_page,_coupon_card}.html`, `offers/web/router.py` (`/produto/...`, `/cupons`) | `/produto/:channelId/:messageId`, `/cupons` |
| Alerts and profile | `alerting/web/templates/{alerts,push_banner,push_controls}.html`, `accounts/web/templates/profile.html`, `static/push.js`, `static/sw.js` | `/alerts`, `/perfil` (+ push UI) |
| Admin | `channels/web/templates/*`, `ingestion/web/templates/status.html`, `accounts/web/templates/users.html` | `/channels`, `/status`, `/usuarios` |

## Phase 3: cutover (after every screen is merged)
- [ ] Serve the front at `/` (basename `/`, `base: "/"`, the SPA fallback at the site root without shadowing `/api`, `/img`, `/sw.js`, `/healthz`); the service worker stays at `/sw.js`.
- [ ] Delete the Jinja pages: every `<module>/web/` router and templates, `apps/web` page routes (`/login`, `/logout`, `/theme`), the static Jinja assets, their tests, the import-linter `web` entries; keep what the API imports (chart, format helpers) in `<module>/api/` or a service.
- [ ] Move the stylesheet and fonts into `web/` for good (drop the sync script and its drift tests).
- [ ] Update README, CLAUDE.md, the architecture skill and the memory.

## Phase 4: deploy, review, push
- [ ] Dockerfile and Railway settings for the new layout (the Node stage already builds `web/`); smoke the built image locally.
- [ ] Full checks (ruff, format, pyright, lint-imports, pytest with Postgres, front lint/types/tests/e2e).
- [ ] Review with a read-only agent over the whole branch; fix the findings.
- [ ] Push (authorised by the owner for this work).
