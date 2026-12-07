"""KB FTS layer — extracted from src/storage.py (no behavior change).

Preserves FTS5 `porter unicode61` tokenize exactly.
"""

from __future__ import annotations

import logging
import re
import sqlite3

log = logging.getLogger(__name__)


def _probe_fts5() -> bool:
    try:
        c = sqlite3.connect(":memory:")
        try:
            c.execute("CREATE VIRTUAL TABLE _fts5_probe USING fts5(x)")
            c.execute("DROP TABLE _fts5_probe")
            return True
        finally:
            c.close()
    except sqlite3.OperationalError:
        return False


_FTS5_AVAILABLE = _probe_fts5()
if not _FTS5_AVAILABLE:
    log.warning("FTS5 not compiled; kb search will use LIKE fallback (slower)")


_KB_SCHEMA_FTS = (
    "CREATE VIRTUAL TABLE kb_search USING fts5("
    "section, pointer_line, body_text, tokenize='porter unicode61')"
)
_KB_SCHEMA_LIKE = "CREATE TABLE kb_search (section TEXT, pointer_line TEXT, body_text TEXT)"


def _connect() -> sqlite3.Connection:
    # Import lazily to stay in sync with src.storage.DB_PATH (tests mutate it)
    # and to avoid top-level circular import (storage.py imports from this module).
    from src.storage import DB_PATH

    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    return conn


def index_kb_chunk(section: str, pointer_line: str, body_text: str) -> None:
    """Insert satu chunk KB ke index. Idempotent tidak dijamin (caller's job).
    ponytail: no init_db() here — rebuild_kb_index owns table lifecycle to avoid
    recursion init_db → rebuild → index → init_db.
    """
    conn = _connect()
    try:
        conn.execute(
            "INSERT INTO kb_search(section, pointer_line, body_text) VALUES (?, ?, ?)",
            (section, pointer_line, body_text),
        )
        conn.commit()
    finally:
        conn.close()


def _yaml_mtime() -> str:
    from src.prompts import knowledge as _k

    try:
        return str(_k.default_path().stat().st_mtime_ns)
    except OSError:
        return ""


def _rebuild_if_stale() -> None:
    """Indeks mengikuti knowledge.yaml lintas proses (penanda mtime di SQLite).

    Dulu indeks hanya dibangun saat tabel kb_search belum ada: provision menimpa
    yaml lewat docker exec SETELAH container hidup, dan PUT /api/knowledge tak
    me-reindex — pencarian bisa terus memakai isi yaml lama (KB bawaan image).
    """
    conn = _connect()
    try:
        row = conn.execute("SELECT v FROM kb_meta WHERE k = 'yaml_mtime'").fetchone()
    except sqlite3.OperationalError:
        row = None  # DB lama tanpa kb_meta → bangun ulang sekali
    finally:
        conn.close()
    if row is None or row[0] != _yaml_mtime():
        try:
            rebuild_kb_index()
        except Exception as e:  # dua proses rebuild bersamaan → pakai indeks yang ada
            log.warning("kb reindex skipped: %s", e)


def rebuild_kb_index() -> int:
    """DROP + CREATE kb_search (FTS5 or plain) + re-index dari data/knowledge.yaml.

    Returns jumlah chunk ter-index. Mencatat mtime yaml di kb_meta supaya
    _raw_search_kb membangun ulang saat yaml berubah (lihat _rebuild_if_stale).

    P0-2: menolak membangun indeks dari yaml host bila proses ini melayani
    tenant lain — yaml host adalah KB demo Voice Now; mengindeksnya lalu
    mencarinya = info bisnis bocor lintas tenant (insiden 2026-09-22).
    Tenant efektif dibaca dari orchestrator.tenant_id_var (di-set per
    panggilan); default "unknown"/kosong = demo → tetap bangun.
    """
    # D-24: `src.call_context` (context var per panggilan pipeline Qwen) dihapus.
    # Di control plane stateless tidak ada konteks panggilan di thread ini, jadi
    # tenant efektif = kosong (jalur demo host) seperti perilaku default lama.
    try:
        from src.call_context import tenant_id_var as _tvar

        _eff = (_tvar.get() or "").strip() or None
    except Exception:  # noqa: BLE001 - modul legacy sudah tidak ada
        _eff = None

    from src.storage.rag import kb_is_local
    if not kb_is_local(_eff):
        log.warning("kb rebuild skipped: yaml host bukan milik tenant %r", _eff)
        return 0
    conn = _connect()
    try:
        conn.execute("DROP TABLE IF EXISTS kb_search")
        conn.execute(_KB_SCHEMA_FTS if _FTS5_AVAILABLE else _KB_SCHEMA_LIKE)
        conn.execute("CREATE TABLE IF NOT EXISTS kb_meta (k TEXT PRIMARY KEY, v TEXT)")
        conn.execute("INSERT OR REPLACE INTO kb_meta (k, v) VALUES ('yaml_mtime', ?)", (_yaml_mtime(),))
        conn.commit()
    finally:
        conn.close()
    try:
        from src.prompts.knowledge import load_yaml

        data = load_yaml()
    except Exception as e:
        log.warning("knowledge.yaml load skipped during rebuild: %s", e)
        return 0
    n = 0
    ident = data.get("identity") or {}
    if ident:
        body = " · ".join(f"{k}={v}" for k, v in ident.items())
        index_kb_chunk("IDENTITY", str(ident.get("name", "Identity")), body)
        n += 1
    for o in data.get("offerings") or []:
        bits = [str(o["name"])]
        if o.get("pax") is not None:
            bits.append(f"{o['pax']} orang")
        if o.get("price") is not None:
            unit = o.get("unit") or "malam"
            bits.append(f"harga Rp {o['price']:,}".replace(",", ".") + f"/{unit}")
        if o.get("pool"):
            bits.append("kolam pribadi" if o["pool"] == "private" else "kolam bersama")
        if o.get("desc"):
            bits.append(str(o["desc"]))
        body = " · ".join(bits)
        index_kb_chunk("PENAWARAN", " · ".join(bits[:2]), body)
        n += 1
    pol = data.get("policies") or {}
    if pol:
        body = " · ".join(f"{k}={v}" for k, v in pol.items())
        index_kb_chunk("POLICY", "House rules", body)
        n += 1
    for item in data.get("faq") or []:
        q = str(item.get("q", ""))
        a = str(item.get("a", ""))
        index_kb_chunk("FAQ", q[:80], f"{q} → {a}")
        n += 1
    return n


def _raw_search_kb(q: str, fetch: int) -> list[dict]:
    """Untruncated search. FTS5 if compiled, LIKE fallback otherwise.
    Returns [{section, pointer_line, body_text}] sorted by BM25 (or unsorted LIKE).

    ponytail: pass raw multi-word query to FTS5 (AND-mode implicit beats wrapping
    in quotes, which would treat the whole phrase as literal text). Syntax
    errors from special chars ('(', '"', '*') → LIKE fallback catches them.
    """
    _rebuild_if_stale()
    conn = _connect()
    try:
        if _FTS5_AVAILABLE:
            try:
                sql = ("SELECT section, pointer_line, body_text FROM kb_search "
                       "WHERE kb_search MATCH ? ORDER BY rank LIMIT ?")
                rows = conn.execute(sql, (q, fetch)).fetchall()
                # Implicit AND misses model queries whose words span rows
                # ("privasi data pihak ketiga" → 0, so the agent said it could
                # not confirm). Retry as OR; BM25 still ranks fuller matches first.
                words = re.findall(r"\w+", q)
                if not rows and len(words) > 1:
                    rows = conn.execute(sql, (" OR ".join(f'"{w}"' for w in words), fetch)).fetchall()
                return [dict(r) for r in rows]
            except sqlite3.OperationalError:
                pass
        like = f"%{q}%"
        cur = conn.execute(
            "SELECT section, pointer_line, body_text FROM kb_search "
            "WHERE body_text LIKE ? OR pointer_line LIKE ? LIMIT ?",
            (like, like, fetch),
        )
        return [dict(r) for r in cur.fetchall()]
    finally:
        conn.close()


def _cap_hits(rows: list[dict], max_chars: int, top_k: int) -> list[dict]:
    """Cap row count + total snippet chars. Each hit: {section, pointer_line, snippet}."""
    out: list[dict] = []
    total = 0
    for r in rows:
        body = r.get("body_text") or ""
        if total + len(body) > max_chars:
            remain = max_chars - total
            if remain > 0:
                body = body[:remain]
            else:
                break
        out.append({"section": r["section"], "pointer_line": r["pointer_line"], "snippet": body})
        total += len(body)
        if len(out) >= top_k:
            break
    return out


def search_kb(query: str, top_k: int = 5, max_chars: int = 2400) -> list[dict]:
    """FTS5 (or LIKE fallback) KB search. Returns capped list of
    {section, pointer_line, snippet}. Total snippet chars <= max_chars.

    ponytail: callers needing truncation metadata should call _raw_search_kb
    directly + trim — keeps the public list[dict] signature stable.
    """
    q = (query or "").strip()
    if not q:
        return []
    # Lazy import to avoid circular top-level dependency (storage imports from kb)
    from src.storage import init_db

    init_db()
    raw = _raw_search_kb(q, top_k * 4)
    return _cap_hits(raw, max_chars, top_k)


def search_kb_like(query: str, top_k: int = 5, max_chars: int = 2400) -> list[dict]:
    """LIKE-based KB search. Same signature as search_kb — usable directly when
    FTS5 unavailable, or as fallback when FTS5 raises on malformed query."""
    q = (query or "").strip()
    if not q:
        return []
    from src.storage import init_db

    init_db()
    conn = _connect()
    try:
        like = f"%{q}%"
        cur = conn.execute(
            "SELECT section, pointer_line, body_text FROM kb_search "
            "WHERE body_text LIKE ? OR pointer_line LIKE ? LIMIT ?",
            (like, like, top_k * 4),
        )
        rows = [dict(r) for r in cur.fetchall()]
    finally:
        conn.close()
    return _cap_hits(rows, max_chars, top_k)
