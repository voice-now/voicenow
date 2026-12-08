"""Business facts block: the INFO INTI section.

Produces the concise facts an agent may answer without a tool call. The
knowledge file content changes the output; an unreadable KB renders an empty
block rather than raising into the prompt.
"""

from __future__ import annotations

from src.prompts import knowledge

def _render_info_inti() -> str:
    """HUM-06 (§6.4): INFO INTI — fakta KB yang boleh dijawab LANGSUNG tanpa
    tool (alamat, jam buka, parkir, kontak/pembayaran, menu andalan)."""
    return knowledge.render_info_inti()
