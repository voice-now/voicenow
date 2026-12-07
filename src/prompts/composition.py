"""Komposisi prompt bersama (B2 VOICE-REFACTOR-20261107).

Precedence eksplisit: contoh tenant MENANG atas global; contoh wajib (mis.
CONTOH_DIALOG_S2S — NFX-07: perilaku komplain/harga/robot) TIDAK pernah
dilewati; contoh tenant tidak pernah dijatuhkan ke fallback global (F4).
Keputusan budget/precedence terstruktur untuk diagnosis (dipakai B3).
"""

from __future__ import annotations

DEFAULT_CONTOH_BUDGET = 1600


def compose_contoh_dialog(
    tenant_block: str | None,
    global_block: str | None,
    budget: int = DEFAULT_CONTOH_BUDGET,
    global_mandatory: bool = False,
) -> tuple[str, list[dict]]:
    """Gabungkan blok contoh tenant + global dengan aturan deterministik.

    - Tenant selalu dipertahankan (F4: dulu tenant+global > budget → tenant
      jatuh seluruhnya ke fallback global).
    - Global wajib (NFX-07) tetap ikut walau budget terlampaui; kelebihan
      tercatat sebagai keputusan, bukan dihilangkan diam-diam.
    - Global non-wajib dilewati dengan alasan terukur bila tidak muat.

    Returns (teks_blok, keputusan) untuk diagnosis.
    """
    if tenant_block and global_block:
        if len(tenant_block) + len(global_block) + 1 <= budget:
            return tenant_block + "\n" + global_block, [
                {"name": "contoh_tenant", "included": True, "reason": ""},
                {"name": "contoh_global", "included": True, "reason": ""},
            ]
        if global_mandatory:
            # Pemendekan deterministik: PREFIX tenant pada batas baris (atau
            # batas karakter bila baris terlalu panjang), contoh wajib tetap
            # ikut; tenant tidak pernah hilang total (F4).
            g_len = len(global_block) + 1
            limit = max(budget - g_len, 80)
            nl = tenant_block.rfind("\n", 0, limit)
            if nl >= min(200, limit - 1):
                kept = tenant_block[:nl]
                dropped = tenant_block[nl + 1:].count("\n") + 1
                reason = f"dipendekan: {dropped} baris dibuang (budget)"
            else:
                kept = tenant_block[:limit].rstrip() + "…"
                reason = "dipendekan: dipotong pada batas karakter (budget)"
            return kept + "\n" + global_block, [
                {"name": "contoh_tenant", "included": True, "reason": reason},
                {"name": "contoh_global", "included": True, "reason": "contoh wajib"},
            ]
        return tenant_block, [
            {"name": "contoh_tenant", "included": True, "reason": ""},
            {"name": "contoh_global", "included": False,
             "reason": f"budget: {len(tenant_block)}+{len(global_block)} > {budget}"},
        ]
    if tenant_block:
        return tenant_block, [{"name": "contoh_tenant", "included": True, "reason": ""}]
    if global_block:
        return global_block, [{"name": "contoh_global", "included": True, "reason": "tenant kosong"}]
    return "", []
