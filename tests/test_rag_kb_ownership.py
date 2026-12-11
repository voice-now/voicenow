"""KB lokal (knowledge.yaml / kb_search) hanya boleh menjawab tenant pemiliknya.

Regresi 2026-09-22: preview onboarding di host menjawab dari yaml host (KB demo
Voice Now) — "berapa biayanya" untuk tenant Acai Queen → "Mulai Rp 99.000/bulan",
dan dokumen tenant tak pernah dicari karena fast-path selalu menang.
"""
import src.tools as tools_mod
import src.tools.knowledge as knowledge_tools
from src.storage import rag as rag_mod

TENANT = "7232e87f-fefb-4e23-9df9-bf133c3b1d73"


def _route(monkeypatch, *, tenant_env: str | None, doc_tokens: int, query: str = "harga espresso", tenant: str | None = TENANT):
    if tenant_env is None:
        monkeypatch.delenv("TENANT_ID", raising=False)
    else:
        monkeypatch.setenv("TENANT_ID", tenant_env)
    monkeypatch.setattr(tools_mod, "init_db", lambda: None, raising=False)
    monkeypatch.setattr(rag_mod, "doc_token_count", lambda _t=None: doc_tokens)
    monkeypatch.setattr(rag_mod, "kb_token_count", lambda _t=None: 1000 + doc_tokens)
    taken: list[str] = []
    # The retrieval paths live in src.tools.knowledge; patch them where the
    # lookup resolves them (the package only re-exports the names).
    monkeypatch.setattr(knowledge_tools, "_fast_path", lambda *a, **kw: (taken.append("fast") or ([], False, 0)))
    monkeypatch.setattr(knowledge_tools, "_hybrid_search", lambda *a, **kw: (taken.append("hybrid") or ([], False, 0, 40, 0.0)))
    args = {"query": query}
    if tenant:
        args["__tenant_id__"] = tenant
    r = tools_mod._search_business_info(args)
    return taken, r


def test_kb_is_local():
    assert rag_mod.kb_is_local(None)
    assert rag_mod.kb_is_local(rag_mod.DUMMY_TENANT)


def test_preview_host_tanpa_dokumen_tidak_menyentuh_kb_lokal(monkeypatch):
    taken, r = _route(monkeypatch, tenant_env=None, doc_tokens=0)
    assert taken == [], "tenant lain tanpa dokumen tak boleh dijawab dari yaml host"
    assert r == {"ok": True, "results": [], "truncated": False}


def test_preview_host_dengan_dokumen_mencari_dokumen(monkeypatch):
    taken, _ = _route(monkeypatch, tenant_env=None, doc_tokens=3753)
    assert taken == ["hybrid"], "query 2 kata tetap harus mencari dokumen tenant, bukan fast-path"


def test_container_dengan_dokumen_mencari_dokumen_dulu(monkeypatch):
    taken, _ = _route(monkeypatch, tenant_env=TENANT, doc_tokens=3753)
    assert taken == ["hybrid"]


def test_container_tanpa_dokumen_tetap_fast_path(monkeypatch):
    taken, _ = _route(monkeypatch, tenant_env=TENANT, doc_tokens=0)
    assert taken == ["fast"]


def test_demo_tanpa_tenant_tetap_fast_path(monkeypatch):
    taken, _ = _route(monkeypatch, tenant_env=None, doc_tokens=0, tenant=None)
    assert taken == ["fast"]


def test_hybrid_kosong_tidak_jatuh_ke_kb_lokal_tenant_lain(monkeypatch):
    monkeypatch.delenv("TENANT_ID", raising=False)
    import src.storage.kb as kb_mod

    dipanggil: list[str] = []
    monkeypatch.setattr(kb_mod, "_raw_search_kb", lambda q, n: dipanggil.append(q) or [{"body_text": "Voice Now Rp 99.000", "section": "FAQ", "pointer_line": "x"}])
    monkeypatch.setattr(rag_mod, "_get_supabase", lambda: None)  # RPC tak tersedia → dulu fallback yaml host
    monkeypatch.setattr(rag_mod, "_embed_query", lambda _q: None)
    assert rag_mod.hybrid_search_chunks("berapa biayanya", None, TENANT) == []
    results, *_ = tools_mod._hybrid_search("berapa biayanya", "berapa biayanya", TENANT, 5, 2400, 5000, 40)
    assert results == [] and dipanggil == [], "KB demo Voice Now bocor ke tenant lain"


def test_fts_query_buang_kata_tanya_indonesia():
    assert rag_mod.fts_query("berapa harga americano?") == "harga americano?"
    assert rag_mod.fts_query("apakah ada kopi") == "kopi"
    assert rag_mod.fts_query("apa itu") == "apa itu", "semua stopword → query asli, bukan kosong"


def test_kb_search_ikut_yaml_yang_ditimpa(tmp_path, monkeypatch):
    """Provision menimpa knowledge.yaml via docker exec SETELAH container hidup;
    indeks lama (KB bawaan image) dulu tetap dipakai sampai tabel hilang."""
    import os
    import src.storage as storage
    from src.prompts import knowledge as kmod
    from src.storage import kb as kb_mod

    def _yaml(nama: str) -> str:
        return f"identity:\n  name: {nama}\noffering" + "s: []\npolicies: {}\nfaq:\n  - q: Siapa kami?\n    a: Kami {nama}\n"

    yp = tmp_path / "knowledge.yaml"
    yp.write_text(_yaml("VoiceNowBawaan"), encoding="utf-8")
    monkeypatch.setattr(kmod, "DEFAULT_PATH", yp)
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "kb.db")
    kb_mod.rebuild_kb_index()
    assert kb_mod._raw_search_kb("VoiceNowBawaan", 5)

    yp.write_text(_yaml("AcaiQueen"), encoding="utf-8")
    st = yp.stat()
    os.utime(yp, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000_000))
    assert kb_mod._raw_search_kb("AcaiQueen", 5), "indeks tidak mengikuti yaml baru"
    assert not kb_mod._raw_search_kb("VoiceNowBawaan", 5)


def test_ekstraksi_bersih_entitas_html_dan_ligatur():
    from src.storage.rag_ingest import _strip_html, chunk_document

    assert _strip_html("<p>you&rsquo;re in paradise &amp; A&ccedil;a&iacute;</p>") == "you’re in paradise & Açaí"
    body = chunk_document("no artiﬁcial ingredients, coconut ﬂakes")[0]["body"]
    assert "artificial" in body and "flakes" in body
