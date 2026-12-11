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

# Seeds the writable /app/data from the read-only ./data mount Compose adds, so
# `cp data/knowledge.example.yaml data/knowledge.yaml` reaches the agent without
# rebuilding the image. Runs as the unprivileged user below.
COPY --chown=voicenow:voicenow docker/api-entrypoint.sh /usr/local/bin/api-entrypoint.sh
RUN chmod 0755 /usr/local/bin/api-entrypoint.sh

# Consent activation keeps an independent journal outside the database (a
# restore must not resurrect old consent). The API runs unprivileged, so the
# state directory has to exist and be writable, and Compose mounts a named
# volume here to keep it across container recreation.
RUN mkdir -p /app/cache && chown voicenow:voicenow /app/cache

ENV PATH="/app/.venv/bin:$PATH" \
    APP_ENV=production \
    DASHBOARD_HOST=0.0.0.0 \
    DASHBOARD_PORT=3000 \
    VOICE_NOW_STATE_DIR=/app/cache

USER voicenow

EXPOSE 3000

# `/healthz` is a dependency-free liveness probe (no DB round-trip), so the
# container is healthy as soon as uvicorn accepts connections. The probe reads
# the same port precedence as the CMD below, so it keeps working when a PaaS
# (Render, Railway, Coolify, Fly) injects `PORT` at runtime.
HEALTHCHECK --interval=10s --timeout=5s --start-period=15s --retries=5 \
  CMD ["python", "-c", "import os,urllib.request,sys; port=os.environ.get('PORT') or os.environ.get('DASHBOARD_PORT') or '3000'; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:%s/healthz' % port, timeout=3).status == 200 else 1)"]

# `PORT` wins when a platform assigns a port dynamically; otherwise the
# Compose default (`DASHBOARD_PORT`, then 3000) keeps the local stack stable.
ENTRYPOINT ["/usr/local/bin/api-entrypoint.sh"]
CMD ["sh", "-c", "exec uvicorn src.unified_server:app --host 0.0.0.0 --port \"${PORT:-${DASHBOARD_PORT:-3000}}\""]
