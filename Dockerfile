FROM node:22-alpine AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web .
RUN npm run build

FROM ghcr.io/astral-sh/uv:0.9-python3.13-bookworm-slim
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --no-install-project
COPY src src
RUN uv sync --locked --no-dev
COPY --from=web /web/dist web/dist
ENV PATH=/app/.venv/bin:$PATH
USER 1000
CMD ["uvicorn", "accounts.api:create_app", "--factory", "--host", "0.0.0.0", "--no-access-log"]
