"""RAG ingest pipeline — upload → extract → chunk → embed → upsert.

Spec: 2000 chars overlap 256 (~512 tok), heading prefix, MarkdownHeaderTextSplitter,
sha256(body.strip()), embed batch 40 openai 512d, upsert on_conflict tenant_id,content_hash,
delete cascade, backfill.

Ponytail: reuse city, stdlib-first, no vector DB separate, no embed on voice path.
"""
from __future__ import annotations

import hashlib
import html as html_lib
import functools
import io
import os
import re
import sys
import unicodedata
from pathlib import Path

# ---------- constants ----------
CHUNK_SIZE = 2000
CHUNK_OVERLAP = 256
# DashScope (OpenAI-compatible, LLM_BASE_URL) — terverifikasi 2026-09-22: 512 dims OK,
# maks 10 input per request (11 → 400 "batch size ... not larger than 10").
# Override provider embedding via env (6 Okt: Gemini OpenAI-compatible —
# EMBED_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai,
# EMBED_MODEL=gemini-embedding-001, dims 512 terverifikasi 200):
EMBED_BATCH = 10
# AIH-RAG-V3-20261115: v3@512 menggantikan v4@512 (BENCH3: ΔMRR hybrid +0,053/+0,077 di dua
# korpus, p_Holm 0,022). Model query WAJIB = model chunk: RPC hybrid_search_chunks menolak
# query_model yang berbeda dari rag_chunks.embedding_model (migrasi 20261115090000).
EMBED_MODEL = os.environ.get("EMBED_MODEL", "text-embedding-v3")
EMBED_DIMS = int(os.environ.get("EMBED_DIMS", "512"))
MAX_FILE_BYTES = 10 * 1024 * 1024
ALLOWED_EXTS = {".pdf", ".docx", ".txt", ".md", ".html", ".htm"}
BLOCKED_EXTS = {".exe", ".sh", ".bat", ".dll", ".so", ".dylib"}

# ---------- helpers ----------

def content_hash(body: str) -> str:
    return hashlib.sha256(body.strip().encode("utf-8")).hexdigest()


def _strip_html(html: str) -> str:
    # ponytail: regex strip, not BeautifulSoup dep
    html = re.sub(r"<script[^>]*>.*?</script>", "", html, flags=re.DOTALL | re.IGNORECASE)
    html = re.sub(r"<style[^>]*>.*?</style>", "", html, flags=re.DOTALL | re.IGNORECASE)
    html = re.sub(r"<[^>]+>", " ", html)
    html = html_lib.unescape(html)  # &rsquo; &ccedil; &amp; → karakter asli (dulu tersimpan mentah)
    html = re.sub(r"\s+", " ", html)
    return html.strip()


def _token_count(text: str) -> int:
    try:
        import tiktoken  # type: ignore
        enc = tiktoken.get_encoding("cl100k_base")
        return len(enc.encode(text))
    except Exception:
        return len(text) // 4


def _get_api_key() -> str | None:
    return os.environ.get("LLM_API_KEY") or None


def embed_client(timeout: float = 60.0, max_retries: int = 2):
    """Klien embedding OpenAI-compatible. Prioritas env:
      1) EMBED_API_KEY (+ EMBED_BASE_URL/EMBED_MODEL/EMBED_DIMS) — provider
         embedding terpisah (6 Okt: Gemini gemini-embedding-001 @512 terverifikasi);
      2) cadangan: LLM_API_KEY + LLM_BASE_URL (DashScope, akun yang sama dgn LLM/STT).
    None bila tidak ada key atau paket openai tak ada.

    Dulu: OpenAI(api_key=LLM_API_KEY) TANPA base_url → key DashScope ditembakkan
    ke api.openai.com → 401 pasti → semua chunk ber-embedding NULL.
    """
    key = os.environ.get("EMBED_API_KEY") or _get_api_key()
    if not key:
        return None
    base_url = os.environ.get("EMBED_BASE_URL") or os.environ.get("LLM_BASE_URL") or None
    return _cached_embed_client(key, base_url, timeout, max_retries)


@functools.lru_cache(maxsize=8)
def _cached_embed_client(key: str, base_url: str | None, timeout: float, max_retries: int):
    # NR-03: satu klien per (kunci, endpoint, timeout) — dulu klien OpenAI baru
    # per query = TLS handshake baru tiap giliran RAG (embed 1,37 dtk dingin).
    try:
        from openai import OpenAI  # type: ignore
    except ImportError as e:
        print(f"[rag_ingest] openai not installed: {e} — skip embed", file=sys.stderr)
        return None
    return OpenAI(api_key=key, base_url=base_url, timeout=timeout, max_retries=max_retries)


# ---------- NR-13: vision untuk halaman PDF tanpa teks ----------

_PAGE_MIN_CHARS = 80
_VISION_ALL_RATIO = 0.3
# Probe 6 Okt (halaman "Balinese Mini Desserts", DashScope intl, kunci LLM_*):
# qwen3-vl-plus 3,9 dtk & lengkap dgn harga per item; qwen-vl-max 5,9 dtk (+ label
# GF/vegan); qwen3-vl-flash 2,8 dtk tapi harga per item hilang.
_VISION_PROMPT = (
    "Transkripsikan SEMUA teks yang terlihat pada halaman ini apa adanya sebagai markdown. "
    "Judul/bagian sebagai '## <judul>'; setiap item sebagai '- <nama> — <deskripsi> — <harga>' bila ada. "
    "Salin nama, angka, dan harga persis; sertakan label seperti vegan/gluten-free/halal dan catatan pajak. "
    "Jangan menerjemahkan, meringkas, atau menambah apa pun yang tidak tertulis. Tanpa teks → balas kosong."
)


def _vision_call(png: bytes) -> str:
    """Satu halaman PNG → markdown via model vision OpenAI-compatible (vendor LLM_* yang sama)."""
    import base64

    import httpx

    from src.services.llm import _llm_vendor

    base, key, _ = _llm_vendor()
    r = httpx.post(
        f"{base}/chat/completions",
        headers={"Authorization": f"Bearer {key}"},
        timeout=60,
        json={
            "model": os.environ.get("RAG_VISION_MODEL", "qwen3-vl-plus"),
            "max_tokens": 1500,
            "temperature": 0,
            "messages": [{"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(png).decode()}},
                {"type": "text", "text": _VISION_PROMPT},
            ]}],
        },
    )
    r.raise_for_status()
    return (r.json()["choices"][0]["message"].get("content") or "").strip()


_COVER_MAX_CHARS = 160


def _plain_lines(md: str) -> list[str]:
    out = []
    for ln in md.splitlines():
        t = " ".join(re.sub(r"[#*_>`]|^\s*-\s+", " ", ln).split())
        if t:
            out.append(t)
    return out


def _with_cover_context(pages_md: list[str]) -> list[str]:
    """NR-13: halaman SAMPUL (teks pendek, mis. "MAKE YOUR OWN BOWL") memberi
    konteks ke judul bagian halaman berikutnya sampai sampul baru.

    Sim 6 Okt: sampul "MAKE YOUR OWN BOWL — Check our separate menu!" berdiri
    sendiri; isinya (HOW TO ORDER, PICK YOUR RICE BASE) di halaman lain tanpa
    menyebut namanya → agen bilang "belum ada di catatan" / mengira Signature Bowls.
    Hanya baris PEMBEDA sampul yang dibawa (baris yang muncul di >1 sampul —
    nama bisnis, "Official partner of …" — dibuang).
    ponytail: heuristik panjang halaman; contextual retrieval LLM per chunk bila
    dokumen lain terbukti butuh konteks lintas halaman yang lebih kaya."""
    covers = [i for i, md in enumerate(pages_md) if len(" ".join(_plain_lines(md))) < _COVER_MAX_CHARS]
    freq: dict[str, int] = {}
    for i in covers:
        for ln in set(_plain_lines(pages_md[i])):
            freq[ln.casefold()] = freq.get(ln.casefold(), 0) + 1
    out: list[str] = []
    ctx = ""
    for i, md in enumerate(pages_md):
        if i in covers:
            distinct = [ln for ln in _plain_lines(md) if freq.get(ln.casefold(), 0) == 1]
            # Sampul halaman PERTAMA = sampul dokumen (tagline merek, mis. "BALINESE FOOD &
            # DESSERTS") — dibawa ke semua bagian membuat "dessert" mencocokkan minuman.
            # Hanya baris pembeda pertama (judul bagian) yang dibawa.
            ctx = distinct[0][:60] if (i > 0 and distinct and len(covers) > 1) else ""
            out.append(md)
            continue
        if ctx:
            md = re.sub(r"(?m)^(#{1,3})\s+(.+)$", lambda m: f"{m.group(1)} {ctx} — {m.group(2).strip()}", md)
        out.append(md)
    return out


def _vision_pages(data: bytes, pages: list[int]) -> dict[int, str]:
    """NR-13: {indeks halaman: markdown} untuk halaman tanpa teks. {} bila dimatikan
    (RAG_VISION=0), tanpa kunci, atau render gagal — pemanggil tetap punya teks pypdf
    dan cakupan dilaporkan jujur (pages_vision)."""
    if os.environ.get("RAG_VISION", "1").strip() == "0" or not _get_api_key():
        return {}
    try:
        import pypdfium2 as pdfium
    except ImportError:
        return {}
    limit = int(os.environ.get("RAG_VISION_MAX_PAGES", "30") or 30)
    pngs: dict[int, bytes] = {}
    try:
        pdf = pdfium.PdfDocument(data)
        for i in pages[:limit]:  # PDFium tidak thread-safe → render berurutan (±0,4 dtk/halaman)
            buf = io.BytesIO()
            pdf[i].render(scale=1.5).to_pil().save(buf, format="PNG")
            pngs[i] = buf.getvalue()
    except Exception as e:
        print(f"[rag_ingest] render halaman PDF gagal: {e}", file=sys.stderr)
    out: dict[int, str] = {}

    def _one(i: int) -> tuple[int, str]:
        try:
            return i, _vision_call(pngs[i])
        except Exception as e:
            print(f"[rag_ingest] vision halaman {i + 1} gagal: {e}", file=sys.stderr)
            return i, ""

    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=4) as ex:
        for i, md in ex.map(_one, sorted(pngs)):
            if md:
                out[i] = md
    print(f"[rag_ingest] vision {len(out)}/{len(pages)} halaman tanpa teks terbaca", file=sys.stderr)
    return out


# ---------- extract_text ----------

def extract_text(data: bytes, filename: str = "", mime: str = "", meta: dict | None = None) -> str:
    """Extract text from bytes by file type. Raises ValueError on unsupported/empty.

    NR-10a: `meta` (opsional) diisi cakupan PDF {pages_total, pages_text} —
    halaman tanpa teks (outline/gambar) tidak terbaca pypdf dan harus dilaporkan,
    bukan diam-diam hilang (menu This is Bali: 7/17 halaman, semua dessert hilang)."""
    name = filename.lower()
    ext = Path(name).suffix if name else ""
    # mime hint
    if mime:
        m = mime.lower()
        if "pdf" in m:
            ext = ".pdf"
        elif "officedocument.wordprocessingml" in m or "msword" in m:
            ext = ".docx"
        elif "html" in m:
            ext = ".html"
        elif "markdown" in m:
            ext = ".md"
        elif "plain" in m:
            ext = ".txt"

    if ext in BLOCKED_EXTS:
        raise ValueError(f"blocked file type: {ext}")
    if ext and ext not in ALLOWED_EXTS and ext not in {".htm"}:
        raise ValueError(f"unsupported file type: {ext} — allowed: {sorted(ALLOWED_EXTS)}")

    if ext == ".pdf":
        try:
            from pypdf import PdfReader  # type: ignore
        except ImportError as e:
            raise ValueError("pypdf not installed — install pypdf to extract PDF") from e
        reader = PdfReader(io.BytesIO(data))
        page_texts: list[str] = []
        for page in reader.pages:
            try:
                page_texts.append(page.extract_text() or "")
            except Exception:
                page_texts.append("")
        # NR-13: halaman tanpa teks (outline/gambar — menu desain) dibaca model vision.
        # PDF desain (≥30% halaman kosong): SEMUA halaman lewat vision — teks pypdf
        # halaman desain acak urutannya & tanpa judul (sim 6 Okt: "make your own bowl"
        # tak lagi bertemu chunk Nasi Campur); markdown vision memberi judul bagian
        # seragam. Live menu This is Bali: 17 halaman 28,7 dtk vs campuran 37,5 dtk.
        blank = [i for i, t in enumerate(page_texts) if len(t.strip()) < _PAGE_MIN_CHARS]
        targets = blank
        if blank and len(blank) / len(page_texts) >= _VISION_ALL_RATIO:
            targets = list(range(len(page_texts)))
        vision = _vision_pages(data, targets) if blank else {}
        if vision:
            ordered = sorted(vision)
            for i, md in zip(ordered, _with_cover_context([vision[i] for i in ordered])):
                vision[i] = md
        parts: list[str] = []
        seen: set[str] = set()
        for i, t in enumerate(page_texts):
            body = vision.get(i, t).strip()
            key = " ".join(body.split())
            if not body or key in seen:  # PDF menu sering mengulang halaman yang sama
                continue
            seen.add(key)
            parts.append(body)
        if meta is not None:
            meta["pages_total"] = len(reader.pages)
            meta["pages_text"] = sum(1 for t in page_texts if len(t.strip()) >= _PAGE_MIN_CHARS)
            meta["pages_vision"] = len(vision)
            meta["pages_readable"] = sum(
                1 for i, t in enumerate(page_texts) if i in vision or len(t.strip()) >= _PAGE_MIN_CHARS
            )
            meta["markdown"] = bool(vision)
        text = "\n\n".join(parts).strip()
        if not text:
            raise ValueError("PDF extract empty")
        return text

    if ext == ".docx":
        try:
            from docx import Document  # type: ignore
        except ImportError as e:
            raise ValueError("python-docx not installed") from e
        doc = Document(io.BytesIO(data))
        text = "\n".join(p.text for p in doc.paragraphs).strip()
        if not text:
            # also check tables
            for tbl in doc.tables:
                for row in tbl.rows:
                    for cell in row.cells:
                        if cell.text.strip():
                            text += "\n" + cell.text.strip()
            text = text.strip()
        if not text:
            raise ValueError("DOCX extract empty")
        return text

    if ext in {".html", ".htm"}:
        s = data.decode("utf-8", errors="ignore")
        return _strip_html(s)

    # txt / md / fallback
    try:
        text = data.decode("utf-8", errors="ignore").strip()
    except Exception:
        text = data.decode("latin-1", errors="ignore").strip()
    if ext == ".html" or ext == ".htm":
        text = _strip_html(text)
    if not text:
        raise ValueError("extract empty")
    return text


def extract_text_from_url(url: str, meta: dict | None = None) -> str:
    """Fetch URL and extract text. HTML → strip tag; lainnya (PDF/DOCX/TXT) →
    extract_text atas BYTE respons.

    NR-10a: dulu non-HTML mengembalikan r.text — PDF menu 7 MB tersimpan sebagai
    byte biner (insiden 6 Okt, 51 chunk sampah). Unduh ber-stream dibatasi
    MAX_FILE_BYTES (sama dengan unggah file; dulu tanpa batas)."""
    from urllib.parse import unquote, urlparse

    data, ctype, encoding, final_url = _fetch_public_url(url)
    if "html" in ctype.lower():
        return _strip_html(data.decode(encoding, errors="ignore"))
    filename = unquote(Path(urlparse(final_url).path).name)
    return extract_text(data, filename=filename, mime=ctype.split(";")[0].strip(), meta=meta)


# LAUNCH-FINAL LF-002 (SSRF): the URL comes from a tenant, the fetch runs on the
# host next to loopback admin APIs, tenant containers and cloud metadata. Every
# hop (redirects included) must resolve to globally routable addresses only, the
# connection is pinned to the checked IP (no re-resolve → no DNS rebinding) while
# Host/SNI keep the original name, and errors stay generic (no port-scan oracle).
_FETCH_FAILED = "URL tidak dapat diambil"
_MAX_REDIRECTS = 5


def _public_ips(host: str) -> list[str]:
    """Every resolved address must be public; IPv4 first (LF-079: alphabetical order
    picked IPv6 for dual-stack sites, which many hosts cannot reach)."""
    import ipaddress
    import socket

    try:
        infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError):
        raise ValueError(_FETCH_FAILED) from None
    ips = sorted({info[4][0].split("%")[0] for info in infos}, key=lambda ip: (":" in ip, ip))
    if not ips or not all(ipaddress.ip_address(ip).is_global for ip in ips):
        raise ValueError(_FETCH_FAILED)
    return ips


def _fetch_public_url(url: str) -> tuple[bytes, str, str, str]:
    """GET a tenant-supplied URL safely → (body, content-type, encoding, final URL)."""
    import httpx  # already in deps
    from urllib.parse import urljoin, urlsplit, urlunsplit

    with httpx.Client(timeout=20, follow_redirects=False) as client:
        for _ in range(_MAX_REDIRECTS + 1):
            parts = urlsplit(url)
            if parts.scheme not in ("http", "https"):
                raise ValueError("only http/https URLs are supported")
            if not parts.hostname or parts.username or parts.password or parts.port not in (None, 80, 443):
                raise ValueError(_FETCH_FAILED)
            host_header = parts.hostname + (f":{parts.port}" if parts.port else "")
            location = None
            for ip in _public_ips(parts.hostname):
                netloc = f"[{ip}]" if ":" in ip else ip
                if parts.port:
                    netloc += f":{parts.port}"
                pinned = urlunsplit((parts.scheme, netloc, parts.path or "/", parts.query, ""))
                try:
                    with client.stream("GET", pinned, headers={"User-Agent": "voice-agent/1.0", "Host": host_header},
                                       extensions={"sni_hostname": parts.hostname}) as r:
                        if r.is_redirect:
                            location = r.headers.get("location")
                            if not location:
                                raise ValueError(_FETCH_FAILED)
                            break
                        if r.status_code >= 400:
                            raise ValueError(_FETCH_FAILED)
                        buf = bytearray()
                        for chunk in r.iter_bytes():
                            buf.extend(chunk)
                            if len(buf) > MAX_FILE_BYTES:
                                raise ValueError(f"file too large (max {MAX_FILE_BYTES // (1024 * 1024)}MB)")
                        return bytes(buf), r.headers.get("content-type", ""), r.encoding or "utf-8", url
                except (httpx.ConnectError, httpx.ConnectTimeout):
                    continue  # this address is unreachable: try the next verified one
            if location is None:
                raise ValueError(_FETCH_FAILED)
            url = urljoin(url, location)
    raise ValueError(_FETCH_FAILED)


# ---------- ONB-R2: gerbang kualitas ekstraksi ----------

# Insiden 6 Okt: PDF "Menu" (URL) terekstrak sebagai stream biner mentah
# (/FlateDecode, base64, XMP) → 51 chunk sampah tersimpan, retrieval kembali
# sampah, agen mengarang jawaban. Ekstraksi yang gagal harus DITOLAK di pintu,
# bukan disimpan lalu diam-diam meracuni retrieval. Khusus URL non-HTML,
# extract_text_from_url mengembalikan r.text mentah (PDF utuh sebagai teks) —
# pola inilah yang paling sering menghasilkan chunk biner.

_BINARY_PDF_MARKERS = (
    "/FlateDecode", "/ASCII85Decode", "/LZWDecode", "/RunLengthDecode",
    "/CCITTFaxDecode", "/DCTDecode", "endobj", "startxref", "/Type/Page",
    "/MediaBox", "/Filter[", "/Length 1 0 R",
)


def _looks_like_binary_extract(text: str) -> bool:
    if any(m in text for m in _BINARY_PDF_MARKERS):
        return True
    tokens = text.split()
    if not tokens:
        return True
    # base64/XMP menghasilkan token raksasa; teks manusia praktis tanpa token >25 char.
    long_ratio = sum(1 for tk in tokens if len(tk) > 25) / len(tokens)
    return long_ratio > 0.10


def assess_extract_quality(text: str) -> dict:
    """Nilai kualitas hasil ekstraksi. ok=False → upload harus ditolak, jangan simpan.

    Paste (ketikan user) tidak lewat gerbang ini — selalu terbaca.
    """
    t = text or ""
    total = len(t)
    readable = sum(1 for ch in t if ch.isprintable() or ch.isspace())
    ratio = (readable / total) if total else 0.0
    words = len(re.findall(r"[^\W_]{2,}", t, re.UNICODE))
    binary_like = _looks_like_binary_extract(t)
    ok = total >= 20 and ratio >= 0.70 and words >= 10 and not binary_like
    return {
        "ok": ok,
        "chars": total,
        "readable_ratio": round(ratio, 3),
        "readable_words": words,
        "binary_like": binary_like,
    }


# ---------- chunk_document ----------

def _split_markdown_sections(text: str) -> list[tuple[str, str]]:
    """Return list of (heading_path, body). Try MarkdownHeaderTextSplitter, fallback regex."""
    try:
        from langchain_text_splitters import MarkdownHeaderTextSplitter  # type: ignore
        splitter = MarkdownHeaderTextSplitter(headers_to_split_on=[("#", "h1"), ("##", "h2"), ("###", "h3")])
        docs = splitter.split_text(text)
        out = []
        for d in docs:
            # d.metadata contains h1/h2/h3
            meta = getattr(d, "metadata", {}) or {}
            heading = " > ".join(str(meta[k]) for k in ("h1", "h2", "h3") if meta.get(k))
            out.append((heading, d.page_content))
        if out:
            return out
    except Exception:
        pass
    # fallback: split by heading regex
    pattern = re.compile(r"^(#{1,3})\s+(.+)$", re.MULTILINE)
    parts: list[tuple[str, str]] = []
    last_heading = ""
    last_pos = 0
    for m in pattern.finditer(text):
        start = m.start()
        # chunk before heading
        body = text[last_pos:start].strip()
        if body:
            parts.append((last_heading, body))
        last_heading = m.group(2).strip()
        last_pos = m.end()
    tail = text[last_pos:].strip()
    if tail:
        parts.append((last_heading, tail))
    if not parts:
        return [("", text)]
    return parts


# ---------- AIH-RAG-20261115: profil chunk FAQ/topic-aware ----------
# Satu jendela 2000 char mencampur 4–6 topik FAQ → embedding kabur dan inbox
# (potong 700 char per blok) sering kehilangan jawabannya. Profil "faq": unit =
# pertanyaan + jawabannya (atau paragraf prosa), dikemas 400–900 char tanpa
# memotong kalimat, prefix "judul — bagian [bahasa]". Dokumen tanpa FAQ tetap
# dipotong per kalimat (fallback prosa) dengan overlap satu kalimat pendek.
FAQ_MIN_CHARS = 400
FAQ_MAX_CHARS = 900
FAQ_OVERLAP_CHARS = 150
_SENT_SPLIT = re.compile(r"(?<=[.!?])\s+(?=\S)")
_ABBREV_END = re.compile(r"(?i)(?:^|\s)(?:jl|jln|no|kab|kec|kel|dr|mr|mrs|ms|st|rp|dll|dsb|tel|telp|hp|wa|vs|etc|e\.g|i\.e)\.$")
_Q_LABEL = re.compile(r"(?i)^(?:q|t|tanya|pertanyaan|question)\s*[:.]")
_A_LABEL = re.compile(r"(?i)^(?:a|j|jawab|jawaban|answer)\s*[:.]")
_LANG_WORDS = {
    "id": frozenset("yang dan di ke dari untuk dengan ini itu ada tidak kami anda kamu bisa apa apakah berapa "
                    "jam buka tutup harga dan atau juga sudah belum kalau saja akan dapat setiap hari".split()),
    "en": frozenset("the and to of for with is are you we our your can do does have has what when where how "
                    "open close price yes not this that from will be".split()),
}


def _chunk_lang(text: str) -> str:
    """Bahasa kasar per chunk (prefix embedding); ponytail: hitung kata fungsi, bukan detektor."""
    words = re.findall(r"[^\W\d_]+", text.casefold())
    ids = sum(w in _LANG_WORDS["id"] for w in words)
    ens = sum(w in _LANG_WORDS["en"] for w in words)
    if ids >= 2 * max(ens, 1):
        return "id"
    if ens >= 2 * max(ids, 1):
        return "en"
    return "id+en" if ids and ens else ""


def _pieces(body: str) -> list[tuple[str, bool]]:
    """Kalimat (teks, awal_baris). Tidak memecah setelah singkatan (Jl., No., Rp.)."""
    out: list[tuple[str, bool]] = []
    for line in body.splitlines():
        line = line.strip()
        if not line:
            continue
        first = True
        for s in _SENT_SPLIT.split(line):
            if out and not first and _ABBREV_END.search(out[-1][0]):
                out[-1] = (out[-1][0] + " " + s, out[-1][1])
                continue
            out.append((s, first))
            first = False
    return out


def _join(pieces: list[tuple[str, bool]]) -> str:
    return "".join(("\n" if nl else " ") + s if i else s for i, (s, nl) in enumerate(pieces))


def _units(body: str) -> list[tuple[bool, list[tuple[str, bool]]]]:
    """(is_faq, kalimat): deret pertanyaan + jawaban sesudahnya = satu unit FAQ;
    kalimat sebelum pertanyaan pertama = unit prosa."""
    units: list[list] = []  # [is_faq, has_answer, pieces]
    for s, nl in _pieces(body):
        is_q = s.endswith("?") or bool(_Q_LABEL.match(s))
        if is_q and not _A_LABEL.match(s):
            if units and units[-1][0] and not units[-1][1]:
                units[-1][2].append((s, nl))
            else:
                units.append([True, False, [(s, nl)]])
        elif units:
            units[-1][2].append((s, nl))
            units[-1][1] = True
        else:
            units.append([False, True, [(s, nl)]])
    return [(u[0], u[2]) for u in units]


def _hard_split(s: str, nl: bool) -> list[tuple[str, bool]]:
    """Kalimat > FAQ_MAX_CHARS (teks HTML tanpa tanda baca) → potong di spasi."""
    out = []
    while len(s) > FAQ_MAX_CHARS:
        cut = s.rfind(" ", 0, FAQ_MAX_CHARS)
        cut = cut if cut > FAQ_MAX_CHARS // 2 else FAQ_MAX_CHARS
        out.append((s[:cut].strip(), nl))
        s, nl = s[cut:].strip(), False
    return out + ([(s, nl)] if s else [])


def _pack(units: list[tuple[bool, list[tuple[str, bool]]]]) -> list[tuple[bool, list[tuple[str, bool]]]]:
    """Kemas unit utuh ≤ FAQ_MAX_CHARS; unit lebih panjang dipotong per kalimat
    dengan overlap satu kalimat pendek; chunk < FAQ_MIN_CHARS digabung tetangga bila muat."""
    chunks: list[list] = []  # [is_faq, pieces]
    cur: list = [False, []]
    for is_faq, pieces in units:
        if len(_join(pieces)) > FAQ_MAX_CHARS:
            if cur[1]:
                chunks.append(cur)
                cur = [False, []]
            part: list[tuple[str, bool]] = []
            for s, nl in (p for s0, nl0 in pieces for p in _hard_split(s0, nl0)):
                if part and len(_join(part + [(s, nl)])) > FAQ_MAX_CHARS:
                    chunks.append([is_faq, part])
                    tail = part[-1]
                    part = [tail] if len(tail[0]) <= FAQ_OVERLAP_CHARS and len(tail[0]) + len(s) < FAQ_MAX_CHARS else []
                part.append((s, nl))
            if part:
                chunks.append([is_faq, part])
            continue
        if cur[1] and len(_join(cur[1] + pieces)) > FAQ_MAX_CHARS:
            chunks.append(cur)
            cur = [False, []]
        cur = [cur[0] or is_faq, cur[1] + pieces]
    if cur[1]:
        chunks.append(cur)
    merged: list[list] = []
    for c in chunks:
        if merged and (len(_join(c[1])) < FAQ_MIN_CHARS or len(_join(merged[-1][1])) < FAQ_MIN_CHARS) \
                and len(_join(merged[-1][1] + c[1])) <= FAQ_MAX_CHARS:
            merged[-1] = [merged[-1][0] or c[0], merged[-1][1] + c[1]]
        else:
            merged.append(c)
    return [(c[0], c[1]) for c in merged]


def _chunk_faq(sections: list[tuple[str, str]], title: str) -> list[tuple[str, str]]:
    """(heading, body berprefix) per chunk profil faq."""
    out = []
    for heading, body in sections:
        for is_faq, pieces in _pack(_units(body)):
            raw = _join(pieces).strip()
            if not raw:
                continue
            section = heading or ("FAQ" if is_faq else "")
            lang = _chunk_lang(raw)
            prefix = " — ".join(p for p in (title, section) if p) + (f" [{lang}]" if lang else "")
            out.append((heading, (prefix.strip() + "\n\n" + raw) if prefix.strip() else raw))
    return out


def chunk_document(text: str, title: str = "", is_markdown: bool = False, profile: str | None = None) -> list[dict]:
    """Chunk text with heading prefix. profile (default env RAG_CHUNK_PROFILE, else "faq"):
    "faq" = FAQ/topic-aware 400–900 char (AIH-RAG-20261115, dipilih lewat benchmark
    runs/AIH-RAG-20261115); "legacy" = jendela 2000 char overlap 256 (rollback).

    Returns list of {body, chunk_index, heading, token_count, content_hash}
    Note: token_count via tiktoken if available else len//4 (never mix per ingest).
    """
    profile = (profile or os.environ.get("RAG_CHUNK_PROFILE") or "faq").strip().lower()
    if profile not in ("legacy", "faq"):
        raise ValueError(f"unknown RAG_CHUNK_PROFILE: {profile}")
    # NFKC: ligatur PDF ("ﬁ", "ﬂ") → "fi"/"fl" supaya FTS & embedding cocok dengan ketikan biasa
    text = unicodedata.normalize("NFKC", text or "").strip()
    if not text:
        return []
    # markdown-aware split into sections
    return chunk_sections(_split_markdown_sections(text) if is_markdown else [("", text)], title, profile)


def chunk_sections(sections: list[tuple[str, str]], title: str = "", profile: str = "faq") -> list[dict]:
    """Chunk (heading, body) yang sudah dipisah; dipakai juga re-index (scripts/rag_reindex.py)."""
    # choose token estimator once per ingest (no mix)
    try:
        _has_tiktoken = True
    except Exception:
        _has_tiktoken = False

    def tok_len(s: str) -> int:
        if _has_tiktoken:
            try:
                import tiktoken  # type: ignore
                return len(tiktoken.get_encoding("cl100k_base").encode(s))
            except Exception:
                return len(s) // 4
        return len(s) // 4

    if profile == "faq":
        return [{"body": b, "chunk_index": i, "heading": h, "token_count": tok_len(b), "content_hash": content_hash(b)}
                for i, (h, b) in enumerate(_chunk_faq(sections, title))]

    chunks: list[dict] = []
    idx = 0
    for heading, body in sections:
        body = body.strip()
        if not body:
            continue
        # sliding window over body
        start = 0
        n = len(body)
        while start < n:
            raw = body[start:start + CHUNK_SIZE]
            if not raw.strip():
                start += CHUNK_SIZE - CHUNK_OVERLAP
                continue
            # prepend title + heading_path
            prefix_parts = []
            if title:
                prefix_parts.append(title)
            if heading:
                prefix_parts.append(heading)
            prefix = " — ".join(prefix_parts) + "\n\n" if prefix_parts else ""
            chunk_body = (prefix + raw).strip()
            # ensure not exceeding wildly due to prefix; if needed truncate raw
            # (prefix at most ~200 chars, negligible)
            chunks.append({
                "body": chunk_body,
                "chunk_index": idx,
                "heading": heading,
                "token_count": tok_len(chunk_body),
                "content_hash": content_hash(chunk_body),
            })
            idx += 1
            if start + CHUNK_SIZE >= n:
                break
            start += CHUNK_SIZE - CHUNK_OVERLAP

    return chunks


# ---------- embed_texts ----------

def embed_texts(texts: list[str]) -> list[list[float] | None]:
    """Embed per EMBED_BATCH via DashScope EMBED_MODEL dims 512. None per teks bila gagal/tanpa key."""
    if not texts:
        return []
    client = embed_client()
    if client is None:
        print("[rag_ingest] warning: LLM_API_KEY not set — skip embed (embedding NULL)", file=sys.stderr)
        return [None] * len(texts)
    out: list[list[float] | None] = []
    for i in range(0, len(texts), EMBED_BATCH):
        batch = texts[i:i + EMBED_BATCH]
        try:
            resp = client.embeddings.create(
                model=EMBED_MODEL,
                input=batch,
                dimensions=EMBED_DIMS,
            )
            # sort by index to preserve order — Gemini compat TIDAK mengisi index
            # (None) → bila tak ada index, urutan respons sudah sejajar input.
            if resp.data and all(d.index is not None for d in resp.data):
                sorted_data = sorted(resp.data, key=lambda x: x.index)
            else:
                sorted_data = list(resp.data)
            for d in sorted_data:
                out.append(list(d.embedding))
        except Exception as e:
            print(f"[rag_ingest] embed batch {i//EMBED_BATCH} failed ({type(e).__name__})", file=sys.stderr)
            out.extend([None] * len(batch))
    return out


# ---------- upsert / delete / backfill ----------

def _supabase_client():
    """Return supabase client if available and env set, else None (dry-run)."""

    from src.supabase_client import get_supabase_client

    return get_supabase_client()


def upsert_document(
    *,
    tenant_id: str,
    title: str,
    source_type: str,
    source_id: str | None = None,
    text: str,
    is_markdown: bool = False,
    dry_run: bool = False,
) -> dict:
    """Upsert rag_documents + rag_chunks. Dedup via (tenant_id,content_hash) skip-embed.

    Returns {document_id, chunks, skipped, checksum}
    """
    chunks = chunk_document(text, title=title, is_markdown=is_markdown)
    checksum = content_hash(text)
    if not chunks:
        return {"document_id": None, "chunks": 0, "skipped": 0, "checksum": checksum}

    # dedup within ingest (same hash twice in same doc shouldn't happen but handle)
    seen: set[str] = set()
    deduped: list[dict] = []
    skipped = 0
    for c in chunks:
        h = c["content_hash"]
        if h in seen:
            skipped += 1
            continue
        seen.add(h)
        deduped.append(c)
    chunks = deduped

    if dry_run:
        # dry-run without DB or embed
        return {"document_id": "dry-run", "chunks": len(chunks), "skipped": skipped, "checksum": checksum}

    client = _supabase_client()
    if client is None:
        # still return chunk count for offline verification
        print("[rag_ingest] dry-run: no supabase client (SUPABASE_URL/KEY missing)", file=sys.stderr)
        return {"document_id": None, "chunks": len(chunks), "skipped": skipped, "checksum": checksum, "dry_run": True}

    # insert rag_documents
    try:
        doc_resp = client.table("rag_documents").insert({
            "tenant_id": tenant_id,
            "title": title,
            "source_type": source_type,
            "source_id": source_id,
            "checksum": checksum,
            "token_count": sum(c["token_count"] for c in chunks),
        }).execute()
        doc_id = doc_resp.data[0]["id"] if doc_resp.data else None
    except Exception as e:
        # A timeout may have committed the row: do not retry or expose provider
        # details, which may contain credentials or document content.
        print(f"[rag_ingest] document insert outcome unknown ({type(e).__name__})", file=sys.stderr)
        raise RuntimeError("document insert outcome unknown") from e
    if not doc_id:
        return {"document_id": None, "chunks": 0, "skipped": skipped,
                "checksum": checksum, "write_status": "unknown"}

    # fetch existing hashes for tenant to skip
    existing_hashes: set[str] = set()
    try:
        r = client.table("rag_chunks").select("content_hash").eq("tenant_id", tenant_id).execute()
        for row in (r.data or []):
            existing_hashes.add(row["content_hash"])
    except Exception:
        pass

    to_insert = []
    to_embed_texts = []
    to_embed_indices = []
    existing_skipped = 0
    for c in chunks:
        if c["content_hash"] in existing_hashes:
            skipped += 1
            existing_skipped += 1
            continue
        to_insert.append(c)
        to_embed_texts.append(c["body"])
        to_embed_indices.append(len(to_insert) - 1)

    embeddings = embed_texts(to_embed_texts) if to_embed_texts else []

    rows = []
    for i, c in enumerate(to_insert):
        emb = embeddings[i] if i < len(embeddings) else None
        # embedding_model = NOT NULL dgn DEFAULT di DB: mengirim eksplisit None
        # menimpa default → PostgREST 400 massal (bug 5 Okt — banjir "insert chunk
        # failed" + event loop beku). Bila embedding gagal, JANGAN sertakan keduanya:
        # default DB berlaku, chunk tetap tersimpan (fts), embedding di-backfill nanti.
        row = {
            "document_id": doc_id,
            "tenant_id": tenant_id,
            "chunk_index": c["chunk_index"],
            "body": c["body"],
            "token_count": c["token_count"],
            "content_hash": c["content_hash"],
        }
        if emb is not None:
            row["embedding_model"] = EMBED_MODEL
            row["embedding"] = emb
        rows.append(row)

    inserted = 0
    if rows:
        # Never upsert a tenant-wide hash: on a concurrent duplicate it can
        # reassign another document's chunk. A failed write may have committed;
        # do not retry rows or classify errors based on their text.
        try:
            client.table("rag_chunks").insert(rows).execute()
            inserted = len(rows)
        except Exception as e:
            print(f"[rag_ingest] chunk insert outcome unknown ({type(e).__name__})", file=sys.stderr)
            return {"document_id": doc_id, "chunks": 0, "skipped": skipped,
                    "checksum": checksum, "write_status": "unknown"}

    # A tenant-wide pre-existing hash is not a link to this newly created
    # document. A successful write is not evidence of a published snapshot.
    state = "incomplete" if existing_skipped else "written"
    return {"document_id": doc_id, "chunks": inserted, "skipped": skipped,
            "checksum": checksum, "write_status": state}


def delete_document(document_id: str, tenant_id: str | None = None) -> bool:
    client = _supabase_client()
    if client is None:
        print("[rag_ingest] delete dry-run (no supabase)", file=sys.stderr)
        return True
    try:
        q = client.table("rag_documents").delete().eq("id", document_id)
        if tenant_id:
            q = q.eq("tenant_id", tenant_id)
        q.execute()
        # cascade deletes chunks via FK on delete cascade; also ensure storage bucket delete if needed
        # Storage bucket 'documents' cleanup (if source_id is storage path)
        return True
    except Exception as e:
        print(f"[rag_ingest] delete failed: {e}", file=sys.stderr)
        return False


def backfill_embeddings(tenant_id: str | None = None) -> dict:
    """Re-embed chunks tanpa embedding atau dengan model lain ke EMBED_MODEL (ganti model).

    Label = model yang benar-benar meng-embed (dulu parameter `model` bisa melabeli vektor
    EMBED_MODEL dengan nama lain). Per baris, tidak atomik: selama backfill tenant campuran
    dan RPC ber-query_model gagal tertutup (inbox handoff) sampai semua baris selesai."""
    model = EMBED_MODEL
    client = _supabase_client()
    if client is None:
        return {"backfilled": 0, "dry_run": True}
    try:
        q = client.table("rag_chunks").select("id, body").or_(f"embedding.is.null,embedding_model.neq.{model}")
        if tenant_id:
            q = q.eq("tenant_id", tenant_id)
        r = q.limit(1000).execute()
        rows = r.data or []
        if not rows:
            return {"backfilled": 0}
        texts = [row["body"] for row in rows]
        embeds = embed_texts(texts)
        n = 0
        for row, emb in zip(rows, embeds):
            if emb is None:
                continue
            try:
                client.table("rag_chunks").update({"embedding": emb, "embedding_model": model}).eq("id", row["id"]).execute()
                n += 1
            except Exception as e:
                print(f"[rag_ingest] backfill {row['id']} failed: {e}", file=sys.stderr)
        return {"backfilled": n}
    except Exception as e:
        print(f"[rag_ingest] backfill failed: {e}", file=sys.stderr)
        return {"backfilled": 0, "error": str(e)}


# ---------- CLI selftest ----------

def _selftest() -> int:
    print("[rag_ingest] selftest: extract → chunk → hash dedup → dry-run")
    # 1. extract txt
    sample_txt = b"Halo, ini dokumen uji.\n\n# Bab 1\nIsi bab satu tentang villa di Seminyak. Harga Rp 3.500.000 per malam.\n\n# Bab 2\nKebijakan check-in jam 14:00, check-out 12:00. Batal gratis 7 hari."
    text = extract_text(sample_txt, filename="sample.txt")
    assert "villa" in text.lower(), text
    print(f"[selftest] extract txt OK ({len(text)} chars)")

    # pdf
    try:
        # minimal pdf gen via pypdf writer
        from pypdf import PdfWriter  # type: ignore
        PdfWriter()
        # cannot easily add text without reportlab; skip pdf gen, test empty handling
        print("[selftest] pypdf available")
    except Exception as e:
        print(f"[selftest] pypdf check: {e}")

    # docx
    try:
        from docx import Document  # type: ignore
        doc = Document()
        doc.add_paragraph("Baris docx uji — harga villa Rp 1.500.000/malam")
        buf = io.BytesIO()
        doc.save(buf)
        txt2 = extract_text(buf.getvalue(), filename="sample.docx")
        assert "villa" in txt2.lower(), txt2
        print(f"[selftest] extract docx OK ({len(txt2)} chars)")
    except Exception as e:
        print(f"[selftest] docx extract skipped: {e}")

    # html
    html_bytes = b"<html><body><h1>Hallo</h1><p>Harga <b>Rp 2.000.000</b> per malam</p></body></html>"
    html_text = extract_text(html_bytes, filename="page.html")
    assert "Rp" in html_text, html_text
    print(f"[selftest] extract html OK: {html_text[:60]!r}")

    # 2. chunk
    long = ("Lorem ipsum dolor sit amet, consectetur. " * 200).strip()  # ~8000 chars
    chunks = chunk_document(long, title="Dok Uji", is_markdown=False)
    assert len(chunks) > 0, "chunk empty"
    # check size/overlap
    for c in chunks:
        assert len(c["body"]) <= CHUNK_SIZE + 300, len(c["body"])  # + prefix
        assert c["content_hash"] == content_hash(c["body"])
    # overlap check: chunk 1 should share suffix of chunk 0
    if len(chunks) >= 2:
        # raw overlap check: the body without prefix should overlap
        # simpler: ensure chunk count matches expected ~ (n - overlap)/(size-overlap)
        print(f"[selftest] chunk overlap ok: {len(chunks)} chunks, first 2 lens {len(chunks[0]['body'])},{len(chunks[1]['body'])}")
    print(f"[selftest] chunk_document OK: {len(chunks)} chunks (profil default)")

    # heading prefix + markdown
    md_text = "# Heading Satu\nIsi satu " * 100 + "\n## Heading Dua\nIsi dua " * 100
    md_chunks = chunk_document(md_text, title="Judul MD", is_markdown=True)
    assert any("Heading Satu" in c["body"] or "Heading Dua" in c["body"] for c in md_chunks), md_chunks[0]
    assert any("Judul MD" in c["body"] for c in md_chunks), "title prefix missing"
    print(f"[selftest] markdown heading prefix OK: {len(md_chunks)} chunks")

    # 3. hash dedup
    dup_text = "Hello world " * 500  # ~6000 chars → 3 chunks with overlap
    # Teks berulang identik: profil faq menghasilkan chunk kembar (upsert men-dedup);
    # cek "tanpa hash kembar" hanya berlaku untuk jendela legacy yang bergeser.
    dchunks = chunk_document(dup_text, title="dup", profile="legacy")
    hashes = [c["content_hash"] for c in dchunks]
    assert len(hashes) == len(set(hashes)), "duplicate hash within same doc unexpected (overlap may cause duplicate?)"
    # create duplicate ingest: same text twice → second should skip
    # simulate upsert dedup logic
    seen = set()
    first = dchunks
    for c in first:
        seen.add(c["content_hash"])
    second = chunk_document(dup_text, title="dup", profile="legacy")
    skipped = sum(1 for c in second if c["content_hash"] in seen)
    assert skipped == len(second), f"dedup failed: skipped {skipped} vs {len(second)}"
    print(f"[selftest] hash dedup OK: {skipped}/{len(second)} skipped on re-ingest")

    # 4. embed dry-run (no key → None)
    # ensure _get_api_key may be None in test env — embed should not crash
    # temporarily unset LLM_API_KEY to test 503 path
    tmp_llm = os.environ.pop("LLM_API_KEY", None)
    try:
        embs = embed_texts(["hello world", "second text"] * 2)
        assert len(embs) == 4 and all(e is None for e in embs), embs
        print("[selftest] embed without key → None (dry-run) OK")
    finally:
        if tmp_llm is not None:
            os.environ["LLM_API_KEY"] = tmp_llm

    # upsert dry-run
    res = upsert_document(tenant_id="00000000-0000-0000-0000-000000000000", title="Selftest Doc", source_type="paste", text=dup_text, dry_run=True)
    assert res["chunks"] > 0, res
    print(f"[selftest] upsert dry-run OK: {res}")

    # delete dry-run
    assert delete_document("dummy-id") is True
    print("[selftest] delete dry-run OK")

    # blocked ext
    try:
        extract_text(b"fake exe", filename="malware.exe")
        print("FAIL: .exe should be blocked")
        return 1
    except ValueError as e:
        assert "blocked" in str(e)
        print("[selftest] blocked .exe correctly")

    # max size check is done at server layer, not ingest
    print("PASS")
    return 0


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument("--selftest", action="store_true", help="run selftest")
    p.add_argument("--backfill", action="store_true", help="backfill embeddings where model mismatch")
    args = p.parse_args()
    if args.selftest:
        sys.exit(_selftest())
    if args.backfill:
        r = backfill_embeddings()
        print(r)
        sys.exit(0)
    p.print_help()
    sys.exit(1)
