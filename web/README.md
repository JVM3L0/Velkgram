# Velkgram web

The React front. It is isolated from the backend: it imports nothing from `velkgram/` and the only
contract is `openapi.json` (regenerate it with `uv run python -m velkgram.apps.openapi_dump`).

```bash
pnpm install
pnpm dev          # http://localhost:5173/app/, proxies /api and /img to the backend (:8000)
pnpm gen:api      # types from openapi.json -> src/api/schema.d.ts
pnpm lint && pnpm typecheck && pnpm test && pnpm build
```

Set `VELKGRAM_BACKEND` to proxy to another backend. The built files go to `dist/`, which the
Docker image serves at `/app`.
