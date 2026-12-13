"""``extract_text`` / ``extract_text_from_url`` and the SSRF-safe fetch.

Part of the :mod:`src.storage.rag_ingest` split; the facade re-exports every name here.
"""
from __future__ import annotations

import io
from pathlib import Path

from src.storage.parts.rag_ingest.config import (
    ALLOWED_EXTS,
    BLOCKED_EXTS,
    MAX_FILE_BYTES,
    _strip_html,
)
from src.storage.parts.rag_ingest.vision import (
    _PAGE_MIN_CHARS,
    _VISION_ALL_RATIO,
    _vision_pages,
    _with_cover_context,
)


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
