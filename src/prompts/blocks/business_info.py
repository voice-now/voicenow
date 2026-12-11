"""Business facts block: the INFO INTI section.

Produces the concise facts an agent may answer without a tool call. The
knowledge file content changes the output; an unreadable KB renders an empty
block rather than raising into the prompt.
"""

from __future__ import annotations

from src.prompts import knowledge


def _render_info_inti(locale: str = "en") -> str:
    """HUM-06 (§6.4): INFO INTI — fakta KB yang boleh dijawab LANGSUNG tanpa
    tool (alamat, jam buka, parkir, kontak/pembayaran, menu andalan).

    ``locale`` selects the row labels; the builder passes the prompt locale so
    an English S2S prompt never mixes in Indonesian labels.
    """
    return knowledge.render_info_inti(locale=locale)


# Labels for the INFO_DASAR_BISNIS rows.
BUSINESS_INFO_LABELS: dict[str, dict[str, str]] = {
    "en": {
        "about": "About the business",
        "hours": "Opening hours",
        "services": "Main services/products",
    },
    "id": {
        "about": "Tentang bisnis",
        "hours": "Jam buka",
        "services": "Layanan/produk utama",
    },
}
