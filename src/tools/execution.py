"""Tool execution: the timeout envelope and the dispatch table.

``run_with_timeout`` is the only seam between the async orchestrator and the
(synchronous) tool implementations; ``TOOL_DISPATCH`` maps tool names to those
wrapped handlers.
"""
from __future__ import annotations

import asyncio
import concurrent.futures
import contextvars
import inspect
import os
from typing import Any, Callable

from src.tools.automation import _fire_automation
from src.tools.base import ToolError, ToolFn, TOOL_TIMEOUT_DEFAULT_S, TOOL_TIMEOUTS
from src.tools.browser import fill_calculator, navigate_browser, preview_ticket
from src.tools.knowledge import _search_business_info


# NR-03: timeout TIDAK retryable — dulu memicu percobaan kedua yang juga
# ditunggu penuh (≥2x durasi tool hening sebelum jawaban apa pun).
_TIMEOUT_PAYLOAD: dict = {"ok": False, "error": "lookup timed out"}

# NR-03: executor bersama, BUKAN executor default loop. _execute_batch memakai
# asyncio.run, yang saat selesai menunggu executor default sampai thread tool
# selesai (Py3.13 shutdown_default_executor, ≤300 dtk) — timeout tool jadi tak
# membatasi waktu tunggu penelepon. Thread yang ditinggal selesai di latar.
# ponytail: 32 worker global; naikkan bila tool lambat menumpuk lintas panggilan.
_TOOL_POOL = concurrent.futures.ThreadPoolExecutor(max_workers=32, thread_name_prefix="tool")


async def run_with_timeout(fn: Callable[[dict], Any], args: dict, timeout_s: int) -> dict:
    if args.get("__timeout_test__"):
        return await _timeout_test_payload(timeout_s)
    try:
        if inspect.iscoroutinefunction(fn):
            return await asyncio.wait_for(fn(args), timeout=timeout_s)
        return await _run_off_loop(fn, args, timeout_s)
    except (asyncio.TimeoutError, asyncio.CancelledError):
        return dict(_TIMEOUT_PAYLOAD)
    except concurrent.futures.TimeoutError:
        return dict(_TIMEOUT_PAYLOAD)
    except Exception as e:
        # ToolError keeps friendly message + retryable flag, never leaks traceback
        return _error_payload(e)


async def _timeout_test_payload(timeout_s: int) -> dict:
    """Timing-test seam: sleep past the budget, then report a timeout either way."""
    try:
        await asyncio.wait_for(asyncio.sleep(timeout_s + 1), timeout=timeout_s)
    except (asyncio.TimeoutError, asyncio.CancelledError):
        return dict(_TIMEOUT_PAYLOAD)
    return dict(_TIMEOUT_PAYLOAD)


async def _run_off_loop(fn: Callable[[dict], Any], args: dict, timeout_s: int) -> dict:
    """Sync tool on the shared pool, carrying the caller's contextvars snapshot.

    ONB-R1: run_in_executor TIDAK menyalin contextvars — tenant_id_var yang
    diset Orchestrator.run hilang di thread executor, sehingga tool read-only
    (search_business_info) jalan sebagai tenant DUMMY dan preview onboarding
    dilayani KB demo host alih-alih chunk milik tenant. copy_context() +
    ctx.run menyematkan snapshot context di thread eksekusi.
    """
    loop = asyncio.get_running_loop()
    ctx = contextvars.copy_context()
    fut = loop.run_in_executor(_TOOL_POOL, lambda: ctx.run(fn, args))
    try:
        return await asyncio.wait_for(fut, timeout=timeout_s)
    except (asyncio.TimeoutError, asyncio.CancelledError):
        try:
            fut.cancel()
        except Exception:
            pass
        return dict(_TIMEOUT_PAYLOAD)


def _error_payload(e: Exception) -> dict:
    """Typed failure payload; ``ToolError`` keeps its message and retryable flag."""
    if isinstance(e, ToolError):
        payload: dict = {"ok": False, "error": e.user_message}
        if e.retryable:
            payload["retryable"] = True
        return payload
    return {"ok": False, "error": str(e)}


def _wrap_with_timeout(name: str, fn: Callable[[dict], dict]) -> Callable[[dict], Any]:
    timeout_s = TOOL_TIMEOUTS.get(name, TOOL_TIMEOUT_DEFAULT_S)

    async def wrapper(args: dict) -> dict:
        return await run_with_timeout(fn, args, timeout_s)

    return wrapper  # type: ignore[return-value]


# --- Dispatch handlers: vertical profile + ticket/booking calls --------------


def _profile(args: dict) -> dict:
    """BT-02: profil vertical final — pin server (contextvar/env) mengalahkan
    args.vertical dari LLM; tanpa pin → args (jalur legacy) → villa."""
    from src.booking import active_vertical, load_profile

    return load_profile(active_vertical(args))


def _check_availability(args: dict) -> dict:
    from src.booking import check_availability

    return check_availability(args, _profile(args))


def _find_tickets(args: dict) -> dict:
    from src.ticket import find_tickets
    from src.call_context import tenant_id_var

    # The model controls args; only the server's call context or tenant
    # container configuration may select the tenant for a read operation.
    tenant = str(tenant_id_var.get() or "").strip()
    if not tenant or tenant == "unknown":
        tenant = os.environ.get("TENANT_ID", "").strip()
    if not tenant or tenant == "unknown":
        if os.environ.get("SUPABASE_URL"):
            return {"ok": False, "error": "tenant unavailable"}
        tenant = "default"
    safe_args = {key: value for key, value in args.items() if not key.startswith("_")}
    return find_tickets({**safe_args, "_tenant_id": tenant}, _profile(safe_args))


def _with_call_context(args: dict) -> dict:
    """Add the server-owned call/tenant ids to the model's arguments."""
    from src.call_context import call_id_var

    cid = args.get("__call_id__") or args.get("_call_id") or call_id_var.get()
    tid = args.get("__tenant_id__")
    try:
        from src.call_context import tenant_id_var as _tvar

        if tid is None:
            tid = _tvar.get()
    except Exception:
        pass
    extra: dict = {"_call_id": cid}
    if tid is not None:
        extra["_tenant_id"] = tid
    return {**args, **extra}


def _create_ticket(args: dict) -> dict:
    # NR-16: tool suara = pencatat permintaan; ticket.create_ticket (slot + gate
    # konfirmasi) tetap untuk REST /api/tickets dari dashboard.
    from src.ticket import capture_request as create_ticket

    args = _with_call_context(args)
    result = create_ticket(args, _profile(args))
    _fire_automation("request_new", result, args)
    return result


def _update_ticket(args: dict) -> dict:
    from src.ticket import update_ticket

    args = _with_call_context(args)
    result = update_ticket(args, _profile(args))
    status = str((result or {}).get("status") or "") if isinstance(result, dict) else ""
    if status == "confirmed":
        _fire_automation("request_confirmed", result, args)
    elif status == "completed":
        _fire_automation("request_done", result, args)
    return result


def _escalate(args: dict) -> dict:
    from src.ticket import escalate

    if not args.get("__tenant_id__"):
        try:
            from src.call_context import tenant_id_var as _tvar

            args = {**args, "__tenant_id__": _tvar.get()}
        except Exception:
            pass
    return escalate(args, _profile(args))


# --- Dispatch table ----------------------------------------------------------


TOOL_DISPATCH: dict[str, ToolFn] = {
    "check_availability": _wrap_with_timeout("check_availability", _check_availability),
    "find_tickets": _wrap_with_timeout("find_tickets", _find_tickets),
    "create_ticket": _wrap_with_timeout("create_ticket", _create_ticket),
    "update_ticket": _wrap_with_timeout("update_ticket", _update_ticket),
    "escalate": _wrap_with_timeout("escalate", _escalate),
    "search_business_info": _wrap_with_timeout("search_business_info", _search_business_info),
    "navigate_browser": _wrap_with_timeout("navigate_browser", navigate_browser),
    "fill_calculator": _wrap_with_timeout("fill_calculator", fill_calculator),
    "preview_ticket": _wrap_with_timeout("preview_ticket", preview_ticket),
}
