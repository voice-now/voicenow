"""ONB-R2 — gerbang kualitas ekstraksi KB: teks sampah ditolak di pintu.

Insiden 6 Okt (prod): PDF "Menu" via URL terekstrak sebagai stream biner
(/FlateDecode + base64) → 51 chunk sampah tersimpan dengan token_count 1,9jt,
retrieval kembali sampah, agen mengarang jawaban menu. Kontrak:
1. assess_extract_quality menandai hasil biner/sampah sebagai tidak layak;
2. route upload menolak file/URL tak terbaca dengan 422 + kode kb_unreadable;
3. sumber yang sehat tetap diterima (upsert terpanggil).
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.storage.rag_ingest import assess_extract_quality

# Sampel dari chunk produksi tenant "This is Bali" (rag_chunks, 6 Okt)
_GARBAGE_PDF = (
    "/BitsPerComponent 4/Colors 1/Columns 522>>/Filter/FlateDecode"
    "/DecodeParms<</K -1/Columns 522>>/Filter/FlateDecode/Length 1 0 R>> stream\n"
    "cnZ6fkqOkpaanqKmqq6ytrq+AgIKio6Skn56doqOko6Wpr56eoaGjqaKlp6OqoqSko6al\n" * 40
)

_REAL_MENU = (
    "Menu Sarapan\n"
    "Nasi Goreng Spesial Rp 25.000\n"
    "Mie Goreng Bali Rp 22.000\n"
    "Roti Bakar Keju Rp 18.000\n"
    "Kopi Susu Gula Aren Rp 15.000\n"
    "Teh Panas Rp 8.000\n"
    "Jus Mangga Rp 20.000\n"
    "Semua harga sudah termasuk pajak. Tersedia pilihan vegetarian."
)


# ------------------------------------------------- 1: fungsi kualitas


def test_sampah_pdf_biner_ditolak():
    q = assess_extract_quality(_GARBAGE_PDF)
    assert not q["ok"], f"chunk biner wajib ditolak: {q}"
    assert q["binary_like"], "marker /FlateDecode wajib terdeteksi"


def test_base64_token_raksasa_ditolak_tanpa_marker():
    text = "\n".join("cnZ6fkqOkpaanqKmqq6ytrqAgIKio6Skn56doqOko6Wpr56eoaGj" for _ in range(30))
    q = assess_extract_quality(text)
    assert not q["ok"], "base64 (token >25 char) wajib ditolak meski tanpa marker"


def test_menu_sehat_diterima():
    q = assess_extract_quality(_REAL_MENU)
    assert q["ok"], f"menu teks nyata wajib lolos: {q}"


def test_kosong_dan_terlalu_pendek_ditolak():
    assert not assess_extract_quality("")["ok"]
    assert not assess_extract_quality("halo")["ok"]


# ------------------------------------------------- 2: route upload


def _patch_route(monkeypatch, *, url_text: str):
    from fastapi.testclient import TestClient

    from src import unified_server_rag_routes as rr
    from src.unified_server import app

    # LR-05/dev escape + JWT middleware: SUPABASE_URL ada di .env lokal, jadi
    # middleware menuntut token — palsukan verifikatornya (identitas tenant
    # rute sudah dipalsukan terpisah lewat _rag_tenant_id).
    monkeypatch.setenv("ALLOW_OPEN_API", "1")
    monkeypatch.setattr("src.unified_server._verify_jwt", lambda token: {"sub": "test-user"})
    monkeypatch.setattr(rr, "_rag_tenant_id", lambda request: "11111111-2222-3333-4444-555555555555")
    # The tenant fixture represents available storage; uploads below are
    # intercepted by fake_upsert, with no network or real DB access.
    monkeypatch.setattr(rr, "_rag_supabase", lambda: object())
    monkeypatch.setattr("src.storage.rag_ingest.extract_text_from_url", lambda url, meta=None: url_text)
    monkeypatch.setattr("src.storage.rag_ingest._get_api_key", lambda: "test-key")
    upserts: list[dict] = []

    def fake_upsert(**kw):
        upserts.append(kw)
        return {"document_id": "doc-1", "chunks": 3, "skipped": 0, "checksum": "abc"}

    monkeypatch.setattr("src.storage.rag_ingest.upsert_document", fake_upsert)
    return TestClient(app), upserts


def test_route_menolak_url_biner_422_kb_unreadable(monkeypatch):
    client, upserts = _patch_route(monkeypatch, url_text=_GARBAGE_PDF)
    r = client.post("/api/knowledge/upload", data={"url": "https://example.com/menu.pdf", "title": "Menu"}, headers={"Authorization": "Bearer test"})
    assert r.status_code == 422, r.text
    body = r.json()
    assert body["detail"]["code"] == "kb_unreadable", body
    assert not upserts, "chunk sampah tidak boleh sampai tersimpan"


def test_route_menerima_url_sehat(monkeypatch):
    client, upserts = _patch_route(monkeypatch, url_text=_REAL_MENU)
    r = client.post("/api/knowledge/upload", data={"url": "https://example.com/menu", "title": "Menu"}, headers={"Authorization": "Bearer test"})
    assert r.status_code == 200, r.text
    assert len(upserts) == 1
    j = r.json()
    assert j["status"] == "SUCCEEDED" and j["chunks"] == 3


def test_route_paste_tidak_digerbangi_kualitas(monkeypatch):
    # Paste = ketikan user; pendek pun sah (mis. jam buka) — tidak boleh ditolak gerbang.
    client, upserts = _patch_route(monkeypatch, url_text="")
    r = client.post("/api/knowledge/upload", data={"paste": "Senin-Jumat 09.00-17.00", "title": "Jam"}, headers={"Authorization": "Bearer test"})
    assert r.status_code == 200, r.text
    assert len(upserts) == 1
