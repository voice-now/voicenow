# syntax=docker/dockerfile:1
#
# Voice Now API image — FastAPI/uvicorn unified server.
#
# Build:  docker build -t voicenow-api .
# Run:    docker run --env-file .env -p 3000:3000 voicenow-api
#
# The runtime image only carries the production dependency set (no pytest,
# ruff, playwright, numpy or psql client) and runs as an unprivileged user.

FROM python:3.13-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/app/.venv \
    UV_PYTHON_DOWNLOADS=never

# ---------------------------------------------------------------------------
# Dependency layer: resolved from the committed lockfile so the image never
# drifts from `uv.lock`. `--no-dev` keeps the test/lint toolchain out.
# ---------------------------------------------------------------------------
FROM base AS builder

COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /uvx /bin/

WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

# ---------------------------------------------------------------------------
# Runtime
# ---------------------------------------------------------------------------
FROM base AS runtime

WORKDIR /app

# Create the unprivileged user first so every copy lands with the right owner.
# `COPY --chown` avoids a recursive `chown` layer that would duplicate the
# whole virtualenv (≈85 MB) in the final image.
RUN useradd --system --uid 10001 --create-home --shell /usr/sbin/nologin voicenow

COPY --chown=voicenow:voicenow --from=builder /app/.venv /app/.venv
COPY --chown=voicenow:voicenow src ./src
COPY --chown=voicenow:voicenow shared ./shared
COPY --chown=voicenow:voicenow data ./data
COPY --chown=voicenow:voicenow migrations ./migrations

ENV PATH="/app/.venv/bin:$PATH" \
    APP_ENV=production \
    DASHBOARD_HOST=0.0.0.0 \
    DASHBOARD_PORT=3000

USER voicenow

EXPOSE 3000

# `/healthz` is a dependency-free liveness probe (no DB round-trip), so the
# container is healthy as soon as uvicorn accepts connections.
HEALTHCHECK --interval=10s --timeout=5s --start-period=15s --retries=5 \
  CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:3000/healthz', timeout=3).status == 200 else 1)"]

CMD ["uvicorn", "src.unified_server:app", "--host", "0.0.0.0", "--port", "3000"]
