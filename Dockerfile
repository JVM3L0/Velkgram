# Front build: Node runs only here; the Python image gets the static files.
FROM node:24-slim AS web
RUN npm install -g pnpm@12.26.0
WORKDIR /web
COPY web/package.json web/pnpm-lock.yaml web/pnpm-workspace.yaml ./
RUN pnpm install --frozen-lockfile
COPY web ./
RUN pnpm build

FROM python:3.13-slim

COPY --from=ghcr.io/astral-sh/uv:0.13.2 /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1 \
    PATH=/app/.venv/bin:$PATH

# pg_dump/pg_restore for `velkgram backup`. Its major version must be >= the Postgres server's.
RUN apt-get update \
    && apt-get install -y --no-install-recommends postgresql-client \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY velkgram ./velkgram
COPY --from=web /web/dist ./web/dist
RUN uv sync --frozen --no-dev

RUN useradd --uid 1000 --home-dir /app velkgram \
    && mkdir -p /app/data \
    && chown velkgram:velkgram /app/data
USER velkgram

CMD ["velkgram", "--help"]
