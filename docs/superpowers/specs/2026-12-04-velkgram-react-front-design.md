# React front in `web/`

Date: 2026-12-04. Status: implemented (every screen; the Jinja pages are removed). Plan: `docs/superpowers/plans/2026-12-04-velkgram-react-front.md`. Builds on
`2026-12-04-velkgram-api-v1-design.md` (the contract) and the "Front layout" note in `CLAUDE.md`.

## Relation to the 2026-11-13 front-end spec
That spec chose "refine the Jinja pages, no SPA". On 2026-12-03 the owner decided on a React front
fed by `/api/v1`, which supersedes its "Why not a single-page app" section. Its **visual** decisions
that are already shipped stay: the Velk brand palette, Google Sans Flex, the Material 3 colour
roles, the quality floor (visible focus, `prefers-reduced-motion`, WCAG AA contrast, 40 px taps).
The Jinja pages keep working until each screen has a React replacement.

## Goals
1. A React + Vite + TypeScript app in `web/`, isolated from the backend: its own toolchain, no
   import from `velkgram/`; the only contract is `web/openapi.json` (types generated from it).
2. **Fluid motion in the Material 3 Expressive style**: spring physics, shape that responds to
   state, list and layout transitions that are interruptible. This is the reason to have the SPA.
3. The brand does not change: palette, the app icon (the keycaps tile) and the wordmark stay as
   they are.
4. First slice: login, the offers feed, and the new-offers banner. Every other screen later, one
   per change, keeping the Jinja page until the React one has parity.

## Stack
- React, Vite, TypeScript (strict), pnpm.
- TanStack Query (server state, polling, invalidation), React Router, Tailwind (layout and
  utilities; colours, shape and motion come from tokens, not Tailwind defaults).
- Motion for React (`motion/react`): springs, `layout` and `layoutId` animations,
  `AnimatePresence`. The browser View Transitions API is not used for in-page changes (not
  interruptible); it may be used later for route changes.
- `openapi-typescript` generates `src/api/schema.d.ts` from `web/openapi.json`; a thin typed
  `fetch` client adds the `X-Requested-With: velkgram` header and the error shape.
- No third-party component library: the few components (button, chip, card, FAB, banner, field,
  sheet) are built here on the tokens.
- Tests: Vitest + Testing Library for components and hooks; Playwright for the slice end to end
  against a real backend (login, feed, banner).

## Where it lives and how it is served
- `web/` holds `package.json`, the lockfile, `src/`, `public/`, `openapi.json` (already there).
- **Same origin, under `/app`.** The backend serves the built files at `/app/*` with an
  `index.html` fallback for client routes; `/api/v1` and the Jinja pages are untouched. The session
  cookie is shared, so a user logged in on a Jinja page is logged in in React.
- Dev: `pnpm dev` (Vite) proxies `/api` and `/img` to the backend; no CORS.
- Docker: a Node stage runs `pnpm build` and copies `dist/` into the image; the Python stage never
  runs Node. CI: a front job (lint, typecheck, test, build) and the backend job, each path-filtered.
- A drift check: regenerating `schema.d.ts` must not change the committed file.

## Design tokens
- **Colour:** the exact roles already in `velkgram/apps/web/static/velkgram.css` (`--primary` and
  friends as `light-dark()` pairs), copied into `src/styles/tokens.css`. Themes: Sistema, Claro,
  Escuro follow the existing `theme` cookie; `oled` stays optional as the brand allows. No
  gradients; text on a pastel is ink; the error colour only for errors and destructive actions.
- **Typography:** Google Sans Flex (the same woff2 files the app serves today, copied into
  `web/public/fonts`, so no third-party request). The M3 scale plus its **emphasized** styles for
  prices and headlines; tabular numerals for prices.
- **Shape:** the M3 corner scale (0, 4, 8, 12, 16, 20, 28, 32, 48 dp, full). Expressive pieces
  change shape with state: a pressed button goes from the large to the small corner, a selected
  chip goes from rounded to full, a card lifts its corner on expand.
- **Icon:** `web/public/favicon.svg` and the apple touch icon are byte copies of the existing
  ones; nothing redraws them.

## Motion system
Springs follow the official M3 tokens (Material Components for Android, `Motion.md`). Two kinds per
speed: **spatial** moves or resizes (damping 0.9) and **effects** changes colour or opacity
(damping 1, never overshoots).

| Token | Damping | Stiffness | Use |
|---|---|---|---|
| `spatial.fast` | 0.9 | 1400 | switch, button, chip, press |
| `spatial.default` | 0.9 | 700 | card enter, sheet, menu, list reorder |
| `spatial.slow` | 0.9 | 300 | full-screen and route changes |
| `effects.fast` | 1 | 3800 | small colour and opacity changes |
| `effects.default` | 1 | 1600 | partial-screen fades |
| `effects.slow` | 1 | 800 | full-screen fades |

Rules:
1. Pick the speed by the size or distance; pick spatial or effects by the property.
2. Everything is driven by these tokens in one module (`src/motion/springs.ts`); no ad-hoc
   durations or easing strings in components.
3. Interruptible: a change mid-animation retargets from the current velocity, never snaps.
4. Feed: a new card enters with `spatial.default` (translate and scale from 0.96) plus an
   `effects.default` fade; the cards below move with `layout`. First-page cards stagger by 30 ms,
   capped at 8 items; later pages append without a stagger.
5. New-offers banner: appears with `spatial.default`, its count morphs with `effects.fast`; the
   tap scrolls to the top and invalidates the feed query.
6. Filters sheet and menus: `spatial.default`, with a scrim on `effects.default`.
7. Route changes: `spatial.slow` shared-axis between top-level screens; a card to its product page
   uses `layoutId` for the image and the price.
8. `prefers-reduced-motion`: springs become instant opacity changes (no translate, scale or
   layout motion); the banner and focus rings still appear.
9. Performance budget: only `transform` and `opacity` are animated on lists; no animation of
   `width`, `height`, `top` or `left` except through Motion's `layout` (which uses transforms).
   Long lists use `content-visibility` and cap the animated cards to the visible ones.

## First slice: behaviour
- **Login** (`/app/login`): `POST /auth/login`; the errors (`invalid_credentials`,
  `rate_limited`) show inline; success goes to the feed. Unauthenticated calls (`401`) send the
  user to login and return after.
- **Feed** (`/app`): `GET /offers` with the filters in the URL (`q`, `min`, `max`, `store[]`,
  `priced`, `channel`); cursor pagination as infinite scroll (`next_cursor`); filter sheet fed by
  `/offers/filters`; the card shows image, title, price, store, peers and coupon counts from the
  card schema. Telegram ids are strings and stay strings.
- **Banner:** the first page returns `newest_cursor`; the app polls
  `/offers/new?since=<newest_cursor>` with the same filters every 30 s (paused when the tab is
  hidden); a count above zero shows the banner (`99+` when `capped`); the tap refetches the first
  page, which brings a new `newest_cursor`. No server cache is involved.
- **Errors:** the server's `message` (pt-BR) is shown as is; `fields` map to the form fields.

## Quality floor
Visible keyboard focus, contrast AA in all themes, 40 px tap targets, the layout holds from 320 to
1440 px, `prefers-reduced-motion` honoured, no layout shift when images load (the card reserves
the image box), and an animation never blocks input.

## Not covered
Offline or an installable PWA (the push service worker stays on the Jinja side for now), SSR,
the other screens (wishes, product page, coupons, alerts, admin, profile), async on the backend.

## Amendment (2026-12-04, after the first slice)
The first slice was built with its own Tailwind look and read as foreign next to the Jinja pages.
Decision with the owner: **reproduce the Jinja screens faithfully** (same markup, classes and
stylesheet) and add the Material 3 Expressive motion on top. So Tailwind is gone; the front uses
the Jinja `velkgram.css` and Beer CSS (stylesheet only), copied from the backend by
`pnpm sync:assets` with a drift test, plus the icon font and fonts. The "Design tokens" section
above is superseded by those shared files. New screens copy the Jinja template's markup.

## Open points for the owner
1. Mount at `/app` while both UIs exist, moving to `/` when the last Jinja page goes. (Proposed.)
2. Keep the existing Google Sans Flex files (proposed) or switch the family.
3. The M3 Expressive component set to build first beyond the slice: FAB, button groups, split
   buttons, loading indicator. (Proposed: only what the slice uses.)
