# React front Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Ship the first slice of the React front in `web/` (login, offers feed, new-offers banner) with the Material 3 Expressive motion system, served by the backend at `/app`.

**Architecture:** An isolated Vite + React + TypeScript app (own toolchain, no import from `velkgram/`), typed from `web/openapi.json`, built in a Docker Node stage and served as static files by the backend under `/app` with an `index.html` fallback. The Jinja pages and `/api/v1` are untouched.

**Tech Stack:** React, Vite, TypeScript strict, pnpm, TanStack Query, React Router, Tailwind, Motion for React, openapi-typescript, Vitest + Testing Library, Playwright; backend side: FastAPI static mount, pytest.

**Status:** Tasks 1-8 done (2026-12-04); Task 9 docs done, code review pending. The Playwright slice passes (login, feed, filter, banner, 320/768/1440 px, reduced motion) and caught a 320 px overflow, fixed. Not done: a contrast check per theme in the front (the colour pairs are copied from the Jinja stylesheet, whose backend test checks them) and the e2e job in CI (it needs uv and Chromium). Nothing is pushed.

**Spec:** `docs/superpowers/specs/2026-12-04-velkgram-react-front-design.md` (the owner accepted its open points as proposed: `/app` mount, keep Google Sans Flex, only the components the slice uses). Its decisions are binding; if a task contradicts it, stop and report.

## Global Constraints
- `web/` imports nothing from `velkgram/` and no Python file imports `web/`; the only link is `web/openapi.json`.
- The app icon (`velkgram/apps/web/static/favicon.svg`, `apple-touch-icon.png`) is copied byte for byte, never redrawn.
- No gradients; text on a pastel is ink; error colour only for errors; tokens copied from `velkgram.css`, not re-invented.
- All motion comes from `src/motion/springs.ts`; no ad-hoc durations or easing strings; `prefers-reduced-motion` honoured.
- No third-party runtime requests (fonts, icons self-hosted).
- Repo artifacts in English; user-facing text in Portuguese (the server's `message` is shown as is).
- TDD where it applies (hooks, API client, components); every task ends with its checks green and a commit. Never commit secrets, `.env`, `node_modules`, `dist`. Never push.
- Backend checks unchanged: `uv run ruff check . && uv run ruff format --check . && uv run pyright && uv run lint-imports && uv run pytest -q`. Front checks: `pnpm lint && pnpm typecheck && pnpm test && pnpm build` inside `web/`.
- Subagents run on Sonnet or Haiku; implementers never dispatch subagents.

## Review Focus
1. **Isolation.** No cross-imports; the Docker Python stage never runs Node. Task 1, 8.
2. **Contract.** Types generated, drift check, ids stay strings, CSRF header on every write. Task 2.
3. **Motion discipline.** One springs module, interruptible, reduced-motion path, only transform and opacity on lists. Tasks 3, 6, 7.
4. **Auth.** 401 sends to login and back; no session data in JS storage. Task 4.
5. **Serving.** `/app` fallback does not shadow `/api`, `/static`, `/img`, Jinja routes. Task 8.

## Phase 1: foundation

### Task 1: scaffold `web/`
**Files:** `web/package.json`, `web/pnpm-lock.yaml`, `web/tsconfig*.json`, `web/vite.config.ts`, `web/index.html`, `web/eslint.config.js`, `web/.gitignore`, `web/src/main.tsx`, `web/README.md`.
- [ ] Install pnpm (corepack) and create the Vite React-TS app in `web/` keeping `openapi.json`; strict TypeScript, ESLint, Vitest + Testing Library, Tailwind; scripts `dev`, `build`, `lint`, `typecheck`, `test`.
- [ ] Vite `base: "/app/"`; dev server proxies `/api` and `/img` to `http://localhost:8000`.
- [ ] `web/.gitignore` (`node_modules`, `dist`); a smoke test that renders the app root.

### Task 2: typed API client
**Files:** `web/src/api/{schema.d.ts,client.ts,errors.ts}`, `web/package.json` (`gen:api`), tests.
- [ ] `pnpm gen:api` runs `openapi-typescript ../web/openapi.json`; commit `schema.d.ts`; a `check:api` script fails when regenerating changes it.
- [ ] `client.ts`: typed `fetch` wrapper with `credentials: "same-origin"`, `X-Requested-With: velkgram` on non-GET, JSON body, parsing of the `{error:{code,message,fields}}` shape into an `ApiError`, `401` raising a typed `Unauthenticated`.
- [ ] Tests (Vitest, mocked fetch): header only on writes, error mapping, 401, ids stay strings, query arrays (`store[]`) serialised as repeated keys.

### Task 3: tokens, fonts, motion springs
**Files:** `web/src/styles/{tokens.css,fonts.css,index.css}`, `web/public/{fonts/*.woff2,favicon.svg,apple-touch-icon.png}`, `web/src/motion/{springs.ts,reduced.ts}`, tests.
- [ ] Copy the colour roles from `velkgram.css` into `tokens.css` (light-dark pairs, themes `claro|escuro|oled` by `data-theme`, default follows the system) and the Google Sans Flex woff2 files plus the icon files byte for byte; a test compares the icon bytes to the backend copies.
- [ ] Shape scale (0, 4, 8, 12, 16, 20, 28, 32, 48, full) and the M3 type scale with its emphasized styles as CSS variables; tabular numerals for prices.
- [ ] `springs.ts`: the six spring tokens (spatial 0.9 with stiffness 1400/700/300; effects 1 with 3800/1600/800) as Motion transitions; `reduced.ts`: a hook that returns instant transitions when `prefers-reduced-motion` is set. Unit tests assert the values and the reduced branch.

## Phase 2: slice

### Task 4: auth and shell
**Files:** `web/src/{app/router.tsx,auth/*,pages/Login.tsx,components/AppShell.tsx}`, tests.
- [ ] `GET /me` as a query; `Login` posts `/auth/login`, shows `message` and `fields` inline, handles `rate_limited`; logout; a `RequireAuth` route guard that sends a `401` to login and returns to the requested URL.
- [ ] Shell: top bar with the wordmark and the user menu (theme: Sistema, Claro, Escuro through `PUT /me/theme`), animated with the springs.
- [ ] Tests: login success and failure, guard redirect and return, logout clears the cached user.

### Task 5: feed data layer
**Files:** `web/src/feed/{useFeed.ts,filters.ts,useNewCount.ts}`, tests.
- [ ] Filters live in the URL (`q`, `min`, `max`, `store[]`, `priced`, `channel`); a parser and serialiser with round-trip tests.
- [ ] `useFeed` as an infinite query over `next_cursor`; `useFilters` over `/offers/filters`.
- [ ] `useNewCount`: polls `/offers/new?since=<newest_cursor>` with the same filters every 30 s, paused when the tab is hidden; a test with fake timers covers pause, the `capped` flag and reset after the first page refetches.

### Task 6: feed UI and motion
**Files:** `web/src/feed/{FeedPage.tsx,OfferCard.tsx,FilterSheet.tsx,NewBanner.tsx}`, `web/src/components/{Button,Chip,Field,Sheet}.tsx`, tests.
- [ ] `OfferCard` from the card schema (image box reserved, title, price in the emphasized style, store, peers, coupon counts); entry with `spatial.default` plus an `effects.default` fade, stagger 30 ms capped at 8 for the first page, none for later pages; `layout` on the list so neighbours move.
- [ ] State-driven shape: pressed button and selected chip change corner radius with `spatial.fast`.
- [ ] `FilterSheet` (dialog with a scrim), infinite scroll sentinel, empty and loading states, `NewBanner` (count morph with `effects.fast`; tap scrolls up and invalidates the feed query).
- [ ] Component tests: banner shows and hides by count, filters change the URL, the cards render the string ids untouched, reduced-motion renders without translate.

### Task 7: end to end and quality floor
**Files:** `web/e2e/*`, `web/playwright.config.ts`, CI notes.
- [ ] Playwright against a real backend on a temporary SQLite database seeded through the Python test helpers: login, feed renders, filters narrow it, a new offer inserted behind the scenes raises the banner, the tap shows it.
- [ ] Checks at 320, 768 and 1440 px: no horizontal overflow, tap targets of 40 px or more, visible focus, no layout shift on image load; contrast AA for the three themes.

## Phase 3: serving and CI

### Task 8: serve `/app`, Docker, CI
**Files:** `velkgram/apps/web/main.py` (+ a small `spa.py`), `Dockerfile`, `.github/workflows/ci.yml`, `tests/apps/web/test_spa.py`, `.dockerignore`.
- [ ] A static mount of `web/dist` at `/app` with an `index.html` fallback for client routes, only when the directory exists; it never answers `/api`, `/static`, `/img` or Jinja paths. Tests: fallback, a missing asset returns 404, `/api/v1/*` and `/login` are unaffected.
- [ ] Dockerfile: a Node stage (`pnpm install --frozen-lockfile`, `pnpm build`) and `COPY --from` the `dist` into the Python image; the Python stage runs no Node.
- [ ] CI: a `web` job (install, lint, typecheck, test, build, `check:api`) and the backend job, each path-filtered (`web/**` and `velkgram/**`); the OpenAPI drift test still guards `web/openapi.json`.

### Task 9: wrap-up
- [ ] Update `CLAUDE.md` (front status), the README (running the front, `pnpm`, `/app`), the `velkgram-architecture` skill (the `web/` front) and the memory.
- [ ] Run the code-review skill over the branch (read-only agent first), fix findings. Push only when asked.
