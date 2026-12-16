"""Turn pieces: ticket key, history, tool specs/execution and the system prompt.

Imported by ``src.orchestrator.whatsapp``; see the package docstring of
``src.orchestrator.parts.whatsapp``.
"""
from __future__ import annotations

import copy
import hashlib
from collections.abc import Mapping, Sequence
from typing import Any

from src.providers.llm import LLMToolSpec

from src.orchestrator.parts.whatsapp.contracts import TenantProfile, ToolExecutor
from src.orchestrator.parts.whatsapp.settings import (
    CHAT_RULES,
    CHAT_RULES_EN,
    CHAT_RULES_ID,
    TOOL_NAMES,
    _DELIVERED,
    log,
)


# ---------------------------------------------------------------------------
# Turn pieces
# ---------------------------------------------------------------------------


def chat_call_id(tenant_id: str, conversation: str, generation: int) -> str:
    """Ticket key per chat ownership epoch; the customer number is never stored raw."""
    digest = hashlib.sha256(f"{tenant_id}:{conversation}:{generation}".encode()).hexdigest()
    return "wa-chat:" + digest[:32]


def history_turns(
    rows: Sequence[Mapping[str, Any]], current: str, *, exclude_event_id: str, epoch_only: bool = False
) -> list[dict[str, str]]:
    """Role/content turns; the current message appears exactly once as the last turn.

    ``epoch_only``: start after the latest staff mode-change marker (a ``system``
    row written by ``inbox_wa.set_mode``) so a request already handed to staff is
    not replayed by the Flow.
    """
    turns: list[dict[str, str]] = []
    for row in rows:
        if not isinstance(row, Mapping) or row.get("provider_message_id") == exclude_event_id:
            continue
        if epoch_only and row.get("direction") == "outbound" and row.get("sender") == "system":
            turns.clear()
            continue
        body = str(row.get("body") or "").strip()
        if not body:
            continue
        if row.get("direction") == "inbound":
            turns.append({"role": "user", "content": body})
        elif row.get("direction") == "outbound" and row.get("status") in _DELIVERED:
            turns.append({"role": "assistant", "content": body})
    turns.append({"role": "user", "content": current})
    return turns


def tool_specs() -> list[LLMToolSpec]:
    """Tenant tool schemas from ``src.tools`` without the ``vertical`` argument (pinned server-side)."""
    from src.tools import TOOLS_SCHEMA

    specs: list[LLMToolSpec] = []
    for entry in TOOLS_SCHEMA:
        fn = entry.get("function") or {}
        if fn.get("name") not in TOOL_NAMES:
            continue
        params = copy.deepcopy(fn.get("parameters") or {})
        props = params.setdefault("properties", {})
        props.pop("vertical", None)
        params["required"] = [k for k in params.get("required") or [] if k in props]
        specs.append(
            LLMToolSpec(name=fn["name"], description=fn.get("description", ""), parameters=params)
        )
    return specs


def _tool_params(name: str) -> dict[str, Any]:
    return next((s.parameters for s in tool_specs() if s.name == name), {})


async def run_tool(
    name: str,
    raw_args: Mapping[str, Any] | None,
    *,
    tenant_id: str,
    call_id: str,
    vertical: str,
    executor: ToolExecutor,
    request_text: str = "",
) -> dict[str, Any]:
    """Run one tenant tool. Tenant/conversation/vertical always come from the server context.

    ``request_text`` fills an empty ``kebutuhan`` so a request is recorded verbatim.
    """
    from src import tools
    from src.booking import vertical_var
    from src.call_context import call_id_var, tenant_id_var

    if name not in TOOL_NAMES:
        return {"ok": False, "error": f"unknown tool: {name}"}
    params = _tool_params(name)
    args: dict[str, Any] = {k: v for k, v in (raw_args or {}).items() if k in params.get("properties", {})}
    if name == "create_ticket" and not args.get("kebutuhan") and request_text:
        args["kebutuhan"] = request_text[:300]
    missing = [k for k in params.get("required", []) if args.get(k) in (None, "")]
    if missing:
        return {"ok": False, "error": f"missing required slots: {', '.join(missing)}"}
    # Allowlist + server-owned keys: model arguments cannot choose another tenant or ticket.
    args.update(__tenant_id__=tenant_id, _tenant_id=tenant_id, __call_id__=call_id, _call_id=call_id)
    tokens = (tenant_id_var.set(tenant_id), call_id_var.set(call_id), vertical_var.set(vertical or None))
    try:
        check = tools.validate_tool_call(name, args)
        if not check.get("ok"):
            return dict(check)
        result = await executor(name, args)
    except Exception as exc:
        log.warning("chat tool %s failed (%s)", name, type(exc).__name__)
        return {"ok": False, "error": "tool_failed"}
    finally:
        vertical_var.reset(tokens[2])
        call_id_var.reset(tokens[1])
        tenant_id_var.reset(tokens[0])
    return dict(result) if isinstance(result, Mapping) else {"ok": False, "error": "tool_invalid_result"}


def system_prompt(profile: TenantProfile, node_prompt: str = "") -> str:
    """Compose this turn's system prompt.

    ``node_prompt`` is the exact text a graph ``prompt_agent`` node wanted when
    the graph had no model bound. It is appended once, last, below the tenant's
    own instructions and the channel rules, so it cannot replace the knowledge
    or language sections. An empty value leaves the output byte-identical.
    """
    try:
        from src.prompts.tenant_prompt import build_tenant_system_prompt

        language = profile.language.strip().lower()
        locale = "id" if language.startswith("id") else "en"
        base = build_tenant_system_prompt(
            dict(profile.agent_config), profile.name, None, profile.vertical or None,
            locale=locale, localize_labels=True,
        )
    except Exception as exc:
        log.warning("tenant prompt unavailable (%s)", type(exc).__name__)
        base = f"## PERSONA\nYou are the WhatsApp assistant for {profile.name or 'this business'}."
    language = profile.language.strip().lower()
    if language.startswith("id"):
        rules = CHAT_RULES_ID
    elif language == "auto":
        rules = CHAT_RULES
    else:
        rules = CHAT_RULES_EN
    composed = base + "\n\n" + rules
    if node_prompt:
        composed += "\n\n" + node_prompt
    return composed
