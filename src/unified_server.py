"""Unified FastAPI server — single entry point for the open-source core.

Serves the dashboard REST API, workflow/automation, Human Inbox, knowledge,
RAG, tickets, Meta channel ingress and the control-plane routes in one process.
Commercial routers (billing, payments, provisioning, demo funnels, marketing)
are not part of the open-source core and are not mounted here.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import re
import sys
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool

from src.auth import get_bearer_token, verify_jwt
from src.provider_errors import META_ACCESS_TOKEN_RE
from src.unified_server_agent_routes import router as agent_router
from src.unified_server_knowledge_routes import router as knowledge_router
from src.unified_server_ops_routes import router as ops_router
from src.unified_server_rag_routes import router as rag_router
from src.unified_server_tickets_routes import router as tickets_router
from src.unified_server_promise_routes import maintain_promises, router as promises_router
from src.ticket_promises import PromiseError
from src.unified_server_template_routes import router as message_templates_router
from src.unified_server_inbox_routes import router as inbox_router
from src.unified_server_webchat_routes import WebchatCorsMiddleware
from src.unified_server_webchat_routes import router as webchat_router

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

KNOWLEDGE_PATH = Path(__file__).resolve().parent.parent / "data" / "knowledge.yaml"


def resolve_knowledge_path() -> Path:
    from src.prompts.knowledge import default_path as _dp

    default = Path(__file__).resolve().parent.parent / "data" / "knowledge.yaml"
    return KNOWLEDGE_PATH if KNOWLEDGE_PATH != default else _dp()


KNOWLEDGE_VERSIONS_DIR = Path(__file__).resolve().parent.parent / "data" / "knowledge_versions"
RECORDINGS_DIR = Path(__file__).resolve().parent.parent / "recordings"

from src.sse_bus import get_cors_origins  # noqa: E402

# Compat: legacy tests patch `_JWKS_CACHE` / `_fetch_jwks` on this module.
_JWKS_CACHE = {"keys": None, "ts": 0}


def _fetch_jwks():  # pragma: no cover - test compat shim
    return {"keys": []}


def _verify_jwt(token: str) -> dict:  # pragma: no cover - test compat shim
    """Delegate to the real verifier while keeping the patchable name."""
    return verify_jwt(token)


class _RedactUrlTokens(logging.Filter):
    """Never log bearer tokens passed as query parameters.

    EventSource/WebSocket clients must pass the login JWT as ``?token=`` because
    they cannot set custom headers; uvicorn's access log must not carry it. Meta
    webhook handshakes also reach the access log with the verify token repeated
    as dotted, underscore, URL-encoded or mixed-case query parameters, so every
    verify-token spelling is redacted wherever it appears in a query string.
    """

    _RE = re.compile(
        r"(?i)([?&](?:token|access_token|input_token|client_secret|ticket|"
        r"(?:hub(?:[._-]|%2e|%5f))?verify(?:[._-]|%2e|%5f)?token)=)[^&\s\"']+"
    )

    def filter(self, record: logging.LogRecord) -> bool:
        def scrub(text: str) -> str:
            text = self._RE.sub(r"\1[redacted]", text)
            return META_ACCESS_TOKEN_RE.sub("[redacted]", text)

        if isinstance(record.msg, str):
            record.msg = scrub(record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(
                scrub(a) if isinstance(a, str) else a
                for a in record.args
            )
        elif isinstance(record.args, dict):
            record.args = {
                key: scrub(value)
                if isinstance(value, str)
                else value
                for key, value in record.args.items()
            }
        elif isinstance(record.args, str):
            record.args = scrub(record.args)
        return True


def _silence_http_client_logs() -> None:
    """Keep secret-bearing HTTP client URLs out of runtime logs.

    ``httpx`` logs the full request URL at INFO (for example Meta
    ``debug_token?input_token=...`` or a webhook ``hub.verify_token=...``
    handshake). Uvicorn runs at INFO, so raise the HTTP client loggers to
    WARNING while leaving uvicorn's own access/error logs enabled.
    """

    for name in ("httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)


_silence_http_client_logs()


for _log_name in ("uvicorn.access", "uvicorn.error"):
    logging.getLogger(_log_name).addFilter(_RedactUrlTokens())

CORS_ORIGINS = get_cors_origins()
EVENT_INGEST_TOKEN = os.environ.get("EVENT_INGEST_TOKEN", "dev-token")

# Paths that must stay public: liveness, public policy metadata, channel
# webhooks (verified by their own HMAC signatures) and machine-to-machine
# internal relays (verified by their own bearer keys).
_EXEMPT = {
    "/healthz",
    "/api/healthz",
    "/api/policy",
    "/api/internal/events",
    "/api/meta/webhook",
    # Tenant MCP endpoint: authenticated by its own agent token (Bearer vna_…)
    # inside the route, so a dashboard Supabase JWT is not required or accepted.
    "/api/mcp",
    # Public web chat: the visitor is anonymous. Each route verifies the site
    # key and the request origin against that site's allow-list itself, and the
    # response never names a tenant.
    "/api/webchat/message",
    "/api/webchat/stream",
    "/api/webchat/config",
}


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Start the local store and background workers, then shut them down cleanly."""
    try:
        from src import storage

        await run_in_threadpool(storage.init_db)
        from src.storage.demo_transcripts import purge as _purge_demo_text

        await run_in_threadpool(_purge_demo_text)
    except Exception as e:  # noqa: BLE001 - local store is fail-open at boot
        print(f"[server] local store init skipped: {e}", file=sys.stderr)

    # MCP transport (Streamable HTTP). Entered here so the existing routes and
    # their auth are untouched; a broken SDK leaves the rest of the app serving
    # and /api/mcp answers 503 instead of taking the process down.
    mcp_stack = AsyncExitStack()
    try:
        from src.unified_server_mcp_routes import mcp_lifespan

        await mcp_stack.enter_async_context(mcp_lifespan())
    except Exception as e:  # noqa: BLE001 - the dashboard must keep serving
        print(f"[server] MCP transport not started: {e}", file=sys.stderr)

    tasks: list[asyncio.Task] = [asyncio.create_task(maintain_promises())]
    try:
        from src.meta_runtime import run as run_channel_runtime

        tasks.append(asyncio.create_task(run_channel_runtime()))
    except Exception as e:  # noqa: BLE001 - channel worker is optional
        print(f"[server] channel runtime not started: {e}", file=sys.stderr)
    try:
        yield
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await mcp_stack.aclose()


app = FastAPI(title="Voice Now Unified Server", version="0.2.0", lifespan=lifespan)

# ---------- routers ---------------------------------------------------------

from src.unified_server_booking_routes import router as booking_addon_router  # noqa: E402
from src.unified_server_install_routes import router as install_router  # noqa: E402
from src.unified_server_model_routes import router as model_router  # noqa: E402
from src.unified_server_team_routes import router as team_router  # noqa: E402
from src.unified_server_meta_routes import router as meta_router  # noqa: E402
from src.unified_server_onboarding_routes import router as onboarding_router  # noqa: E402
from src.unified_server_flow_routes import router as flow_router  # noqa: E402
from src.unified_server_studio_routes import router as studio_router  # noqa: E402
from src.routes.tools import router as tools_router  # noqa: E402
from src.unified_server_policy_routes import router as policy_router  # noqa: E402
from src.unified_server_mcp_routes import MCP_ROUTE as mcp_route  # noqa: E402
from src.unified_server_mcp_routes import router as mcp_router  # noqa: E402
from src.control_plane.admin import router as admin_router  # noqa: E402
from src.control_plane.usage import router as usage_router  # noqa: E402

app.include_router(booking_addon_router)
app.include_router(install_router)
app.include_router(model_router)
app.include_router(meta_router)
app.include_router(onboarding_router)
app.include_router(team_router)
app.include_router(tickets_router)
app.include_router(promises_router)
app.include_router(message_templates_router)
app.include_router(inbox_router)
app.include_router(webchat_router)
app.include_router(knowledge_router)
app.include_router(ops_router)
app.include_router(rag_router)
# agent_router AFTER ops_router: /api/calls/{call_id} must not shadow
# /api/calls/live (SSE) — FastAPI matches routes in registration order.
app.include_router(agent_router)
app.include_router(flow_router)
# OSS Agent Studio (template galeri, blueprint, SOP, insight, uji otomatis).
app.include_router(studio_router)
# Agent tools (Run 4b): the tenant's HTTP tools, stored on the tenant row.
app.include_router(tools_router)
app.include_router(policy_router)
app.include_router(admin_router)
app.include_router(usage_router)
app.include_router(mcp_router)
# The MCP transport is a raw ASGI app at exactly /api/mcp; a Starlette Route
# keeps it out of FastAPI's request/response dependency layer.
app.router.routes.append(mcp_route)


@app.exception_handler(PromiseError)
async def promise_error(request: Request, exc: PromiseError):
    return JSONResponse({"detail": {"code": str(exc)}}, status_code=exc.status)


@app.exception_handler(RequestValidationError)
async def redacted_request_validation(request: Request, exc: RequestValidationError):
    """Keep FastAPI's 422 body from echoing a submitted API key.

    The framework default includes ``input`` per field, which would echo the
    owner's key (and the whole body) back on an invalid model form. For the
    model routes the answer is a bounded code instead; every other route keeps
    FastAPI's behaviour.
    """
    if request.url.path.startswith("/api/model/"):
        return JSONResponse(
            {
                "detail": {
                    "code": "invalid_request",
                    "message": "Check the form values and try again.",
                    "retryable": False,
                }
            },
            status_code=422,
        )
    return await request_validation_exception_handler(request, exc)


# task-20/task-19 compat: expose RAG/knowledge helpers on this module for tests
# that monkeypatch the unified server rather than the route module.
def _rag_supabase():  # pragma: no cover - replaced by the real helper when importable
    return None


def _rag_tenant_id(request):  # pragma: no cover - replaced by the real helper
    raise HTTPException(status_code=401, detail="tenant context unavailable")


MAX_RAG_UPLOAD_BYTES = 0
try:
    from src.unified_server_rag_routes import (
        MAX_RAG_UPLOAD_BYTES as _RAG_MAX,
        _rag_supabase as _rag_supabase_rag,
        _rag_tenant_id as _rag_tenant_id_rag,
    )

    MAX_RAG_UPLOAD_BYTES = _RAG_MAX
    _rag_supabase = _rag_supabase_rag
    _rag_tenant_id = _rag_tenant_id_rag
except Exception as e:  # noqa: BLE001
    print(f"[server] suppressed exception: {e}", file=sys.stderr)

try:
    from src.unified_server_knowledge_routes import (
        _list_versions as _list_versions_k,
        _validate_kb_text as _validate_kb_text_k,
        _version_files as _version_files_k,
        _write_versioned as _write_versioned_k,
    )

    _list_versions = _list_versions_k
    _validate_kb_text = _validate_kb_text_k
    _version_files = _version_files_k
    _write_versioned = _write_versioned_k
except Exception as e:  # noqa: BLE001
    print(f"[server] suppressed exception: {e}", file=sys.stderr)


@app.middleware("http")
async def _jwt_middleware(request: Request, call_next):
    from src.tenant_staff_access import operational_path, runtime_operation

    path = request.url.path
    scope_token = runtime_operation.set(operational_path(request.method, path))
    try:
        return await _authenticate_http_request(request, call_next)
    finally:
        runtime_operation.reset(scope_token)


async def _authenticate_http_request(request: Request, call_next):
    path = request.url.path
    is_exempt = (
        path in _EXEMPT
        or (path == "/api/install/state" and request.method == "GET")
        or (path.startswith("/api/invite/") and request.method == "GET")
        or (path == "/api/meta/webhook" and request.method in ("GET", "POST"))
        # Hub-forwarded binding is authenticated by its own HMAC over the raw
        # body (X-VoiceNow-Hub-Signature), not by a dashboard JWT.
        or (path == "/api/integrations/meta/hub-bind" and request.method == "POST")
        or path.startswith("/api/internal/events")
        or path.startswith("/api/internal/ai-inbox/")
        # Tenant runtime reads (config/persona/KB) use per-tenant ingest keys.
        or path.startswith("/api/internal/tenant/")
    )
    is_api = path.startswith("/api/")
    if request.method == "OPTIONS":
        return await call_next(request)
    if is_api and not is_exempt:
        if not os.environ.get("SUPABASE_URL"):
            # Fail closed: without SUPABASE_URL auth cannot run. Local dev may
            # opt out explicitly with ALLOW_OPEN_API=1 (set by dev.sh/tests).
            if os.environ.get("ALLOW_OPEN_API", "").strip().lower() in ("1", "true", "yes"):
                return await call_next(request)
            print(
                "[server] REFUSED: SUPABASE_URL empty — set ALLOW_OPEN_API=1 for local dev",
                file=sys.stderr,
            )
            return JSONResponse(
                {"detail": "auth unavailable: SUPABASE_URL not set"}, status_code=503
            )
        token = get_bearer_token(request)
        if not token:
            return JSONResponse({"detail": "missing bearer token"}, status_code=401)
        try:
            _vf = globals().get("_verify_jwt") or verify_jwt
            # LF-098: verified claims reused downstream (audit log) without a second verify.
            request.state.jwt_claims = await run_in_threadpool(_vf, token)
        except PermissionError as e:
            return JSONResponse({"detail": str(e)}, status_code=403)
        except RuntimeError as e:
            return JSONResponse({"detail": f"jwks unavailable: {e}"}, status_code=503)
        except Exception as e:  # noqa: BLE001 - surfaced as 401, scrubbed
            return JSONResponse({"detail": f"invalid token: {e}"}, status_code=401)
    return await call_next(request)


# LF-098 (Batch 6): the audit log wraps the JWT middleware so it sees verified claims.
from src import audit as _audit  # noqa: E402

_audit.install(app)
app.include_router(_audit.router)

# CORS outermost — Starlette LIFO: the last added middleware wraps earlier ones,
# so CORSMiddleware must be added AFTER _jwt_middleware to add headers on 401/403/503.
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
# Outermost: embed sites are configured at runtime, so their preflight cannot
# be answered by the static CORS list above.
app.add_middleware(WebchatCorsMiddleware)


@app.get("/reservations")
def reservations_redirect():
    return RedirectResponse(url="/tickets?vertical=villa", status_code=307)


@app.get("/healthz")
async def healthz() -> dict[str, str]:
    """Liveness probe (separate from /api/healthz for monitoring)."""
    return {"status": "ok"}


from src.sse_bus import push_event  # noqa: E402,F401 - re-export for tests/legacy


@app.get("/api/healthz")
def api_healthz() -> dict[str, str]:
    """Liveness probe."""
    return {"status": "ok"}


async def _require_preview_jwt(authorization: str | None = Header(None)) -> dict:
    """Guard TTS preview: any valid JWT, same verifier as admin.

    Fail-closed 401 when missing/invalid; 403 on tenant mismatch. Dev bypass when
    SUPABASE_URL is unset (local/test). No token is ever logged.
    """
    if not os.environ.get("SUPABASE_URL"):
        return {"sub": "local", "dev_bypass": True}
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="missing bearer token")
    token = authorization[7:].strip()
    if not token:
        raise HTTPException(status_code=401, detail="missing bearer token")
    try:
        payload = verify_jwt(token)
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e))
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=401, detail=f"invalid token: {e}")
    if not payload.get("sub"):
        raise HTTPException(status_code=401, detail="invalid token: missing sub")
    return payload


def _tenants_mine_rest(owner_id: str, user_token: str) -> list:
    """PostgREST fallback for /api/tenants/mine.

    The pip `supabase` package is not installed, so the RAG client is often
    ``None``. Query the Supabase REST endpoint directly with the caller's JWT so
    RLS (``owner_id = auth.uid()``) scopes the rows.
    """
    import httpx

    url = os.environ.get("SUPABASE_URL", "").rstrip("/")
    key = (
        os.environ.get("SUPABASE_ANON_KEY", "").strip()
        or os.environ.get("NEXT_PUBLIC_SUPABASE_ANON_KEY", "").strip()
    )
    if not url or not key or not user_token:
        return []
    try:
        r = httpx.get(
            f"{url}/rest/v1/tenants",
            params={
                "select": "id,name,vertical,status,updated_at",
                "owner_id": f"eq.{owner_id}",
                "status": "neq.deleted",
                "order": "updated_at.desc",
            },
            headers={"apikey": key, "Authorization": f"Bearer {user_token}"},
            timeout=5.0,
        )
        r.raise_for_status()
        return r.json() or []
    except Exception as e:  # noqa: BLE001 - empty list degrades the dashboard
        print(f"[tenants/mine] rest fallback failed: {e}", file=sys.stderr)
        return []


@app.get("/api/tenants/mine")
def tenants_mine(request: Request) -> dict:
    token = get_bearer_token(request)
    if not token:
        return JSONResponse({"detail": "missing bearer token"}, status_code=401)
    try:
        _vf = globals().get("_verify_jwt") or verify_jwt
        payload = _vf(token)
    except Exception as e:  # noqa: BLE001
        return JSONResponse({"detail": f"invalid token: {e}"}, status_code=401)
    sub = str(payload.get("sub") or "").strip()
    if not sub:
        return JSONResponse({"detail": "invalid token: missing sub"}, status_code=401)
    client = _rag_supabase()
    if client is None:
        return {"tenants": _tenants_mine_rest(sub, token)}
    try:
        resp = (
            client.table("tenants")
            .select("id, name, vertical, status, updated_at")
            .eq("owner_id", sub)
            .neq("status", "deleted")
            .order("updated_at", desc=True)
            .execute()
        )
        return {"tenants": resp.data or []}
    except Exception as e:  # noqa: BLE001
        return JSONResponse({"detail": f"tenant list failed: {e}"}, status_code=500)


def __getattr__(name: str):
    if name == "_verify_jwt":
        from src.auth import verify_jwt as _vj

        return _vj
    raise AttributeError(f"module 'src.unified_server' has no attribute {name!r}")


# ---------- entry point ------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Voice Now unified server.")
    parser.add_argument("--host", default=os.environ.get("DASHBOARD_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("DASHBOARD_PORT", "3000")))
    args = parser.parse_args(argv)

    import uvicorn

    _silence_http_client_logs()
    uvicorn.run(
        "src.unified_server:app",
        host=args.host,
        port=args.port,
        log_level="info",
        reload=False,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
