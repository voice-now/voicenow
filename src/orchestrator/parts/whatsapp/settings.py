"""Orchestrator settings: logger, budgets, modes and the chat prompt rules.

Imported by ``src.orchestrator.whatsapp``; see the package docstring of
``src.orchestrator.parts.whatsapp``.
"""
from __future__ import annotations

import logging
import re
from typing import Final, Literal

log = logging.getLogger(__name__)

OrchestratorMode = Literal["pipeline", "standalone", "auto"]

# Values accepted by ``AGENT_ORCHESTRATOR``; ``elevenlabs`` is a rename alias.
_MODE_ALIASES: Final = {"elevenlabs": "pipeline"}

MAX_TOOL_ROUNDS = 3
# Total budget for one turn (the webhook is processed synchronously). A voice
# note also downloads, transcribes, synthesizes and uploads.
TEXT_BUDGET_S = 20.0
VOICE_BUDGET_S = 40.0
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

CHAT_RULES_ID = (
    "## KANAL_CHAT\n"
    "- Kamu membalas pesan WhatsApp, bukan panggilan telepon: 'penelepon' berarti pelanggan chat.\n"
    "- Jawab singkat (1-3 kalimat), teks biasa tanpa markup suara, dalam bahasa pelanggan.\n"
    "- Sapaan pembuka hanya bila riwayat chat masih kosong.\n"
    "- Fakta bisnis hanya dari prompt ini atau hasil search_business_info; bila tidak ada, "
    "katakan jujur dan tawarkan bantuan staf. Jangan menjanjikan ketersediaan.\n"
)
