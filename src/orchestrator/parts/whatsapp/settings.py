"""Orchestrator settings: logger, budgets, modes and the chat prompt rules.

Imported by ``src.orchestrator.whatsapp``; see the package docstring of
``src.orchestrator.parts.whatsapp``.
"""
from __future__ import annotations

import logging
import os
import re
from typing import Final, Literal
from urllib.parse import urlsplit

log = logging.getLogger(__name__)

OrchestratorMode = Literal["pipeline", "standalone", "auto"]

# Values accepted by ``AGENT_ORCHESTRATOR``; ``elevenlabs`` is a rename alias.
_MODE_ALIASES: Final = {"elevenlabs": "pipeline"}

MAX_TOOL_ROUNDS = 3
# Total budget for one turn (the webhook is processed synchronously). A voice
# note also downloads, transcribes, synthesizes and uploads.
TEXT_BUDGET_S = 20.0
VOICE_BUDGET_S = 40.0
#: CPU-only local models need a longer first-turn budget (model load + prompt
#: eval of the full tenant prompt). Overridable with AGENT_TEXT_BUDGET_S /
#: AGENT_VOICE_BUDGET_S; hosted endpoints keep the fast defaults.
LOCAL_TEXT_BUDGET_S = 180.0
LOCAL_VOICE_BUDGET_S = 240.0


def _configured_llm_base_url() -> str:
    return str(os.environ.get("LLM_BASE_URL") or "").strip()


def _is_local_endpoint(base_url: str) -> bool:
    """True for the bundled Ollama target and other loopback/local model hosts."""
    text = str(base_url or "").strip()
    if not text:
        return False
    try:
        parts = urlsplit(text)
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    if not host:
        return False
    if host == "ollama" or host.startswith("ollama.") or host.endswith(".ollama"):
        return True
    if host in ("localhost", "127.0.0.1", "::1", "host.docker.internal"):
        return True
    try:
        return parts.port == 11434
    except ValueError:
        return False


def _env_budget(name: str, default: float) -> float:
    raw = str(os.environ.get(name) or "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        return default
    return value if 0.01 <= value <= 900.0 else default


def turn_budget_s(has_text: bool = True) -> float:
    """Total turn budget for the standalone orchestrator.

    An explicit ``AGENT_TEXT_BUDGET_S`` / ``AGENT_VOICE_BUDGET_S`` wins (tests
    and operators can still pin the old behaviour). Otherwise a configured
    local Ollama endpoint gets the CPU-safe budget while hosted endpoints keep
    ``TEXT_BUDGET_S`` / ``VOICE_BUDGET_S``. ``TEXT_BUDGET_S`` is read from the
    facade so existing monkeypatches keep working.
    """
    import src.orchestrator.whatsapp as _facade

    env_name = "AGENT_TEXT_BUDGET_S" if has_text else "AGENT_VOICE_BUDGET_S"
    raw = str(os.environ.get(env_name) or "").strip()
    if raw:
        fallback = _facade.TEXT_BUDGET_S if has_text else _facade.VOICE_BUDGET_S
        return _env_budget(env_name, float(fallback))
    base = float(_facade.TEXT_BUDGET_S if has_text else _facade.VOICE_BUDGET_S)
    default = TEXT_BUDGET_S if has_text else VOICE_BUDGET_S
    if base != default:
        # Explicit monkeypatch/override of the facade constant wins.
        return base
    if _is_local_endpoint(_configured_llm_base_url()):
        local = LOCAL_TEXT_BUDGET_S if has_text else LOCAL_VOICE_BUDGET_S
        return max(base, local)
    return base
LLM_TURNS = 20  # history sent to the model
FLOW_TURNS = 120  # the Flow needs more history: one need can collect many fields
MAX_REPLY_CHARS = 4096
MAX_TOOL_RESULT_CHARS = 6000
TOOL_NAMES: tuple[str, ...] = ("search_business_info", "create_ticket", "escalate")
_CAPTURE_KEYS = ("kebutuhan", "nama", "tanggal", "jam", "pax", "catatan")
_DELIVERED = frozenset({"sent", "delivered", "read"})
_URL = re.compile(r"https?://", re.IGNORECASE)
_TENANT_UUID = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)

CHAT_RULES = (
    "## CHAT_CHANNEL\n"
    "- You answer WhatsApp messages, not phone calls: 'caller' means a chat customer.\n"
    "- Reply in 1-3 short sentences, plain text without voice markup, in the customer's language.\n"
    "- Only greet when the chat history is still empty.\n"
    "- Business facts come only from this prompt or from search_business_info; if absent, "
    "say so honestly and offer a staff follow-up. Never promise availability.\n"
)

CHAT_RULES_EN = (
    "## CHAT_CHANNEL\n"
    "- You answer WhatsApp messages, not phone calls: 'caller' means a chat customer.\n"
    "- Reply ONLY in English, even when the business data, flow labels, or earlier notes are in Indonesian.\n"
    "- Reply in 1-3 short sentences, plain text without voice markup.\n"
    "- Only greet when the chat history is still empty.\n"
    "- Business facts come only from this prompt or from search_business_info; if absent, "
    "say so honestly and offer a staff follow-up. Never promise availability.\n"
)

CHAT_RULES_ID = (
    "## KANAL_CHAT\n"
    "- Kamu membalas pesan WhatsApp, bukan panggilan telepon: 'penelepon' berarti pelanggan chat.\n"
    "- Jawab hanya dalam Bahasa Indonesia, meskipun data bisnis, label alur, atau catatan sebelumnya berbahasa Inggris.\n"
    "- Jawab singkat (1-3 kalimat), teks biasa tanpa markup suara, dalam bahasa pelanggan.\n"
    "- Sapaan pembuka hanya bila riwayat chat masih kosong.\n"
    "- Fakta bisnis hanya dari prompt ini atau hasil search_business_info; bila tidak ada, "
    "katakan jujur dan tawarkan bantuan staf. Jangan menjanjikan ketersediaan.\n"
)
