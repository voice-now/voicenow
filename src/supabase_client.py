"""Singleton Supabase client — single cached factory (T-40 guarded-fallback contract).

Kontrak fallback (NOT a pip dep — supabase/ folder is CLI migrations):
- Import `supabase` is guarded: `from supabase import create_client # type: ignore`
  inside try/except → None. No `supabase` in pyproject.toml; `import supabase`
  resolves to local `supabase/` dir (no __init__.py, so AttributeError on
  create_client) or missing pip package.
- LR-20 (2026-09-16): dry-run None mematikan RAG/knowledge, preview RPC, dan
  tenant lookup /offer diam-diam saat env SUPABADA ada. Kini: bila paket tidak
  tersedia TAPI env ada → RestSupabaseClient (httpx, subset API yang dipakai
  kode). Env kosong → tetap None (dry-run, kontrak lama).
- Caller contract: `get_supabase_client() -> Client | None`. None hanya bila
  env Supabase tidak diset: RAG/storage paths return empty ([]/warning),
  middleware skips JWT when SUPABASE_URL unset, /api/tenants/mine falls back
  to PostgREST via httpx (_tenants_mine_rest). Never raises on missing config.
- Menambah paket pip `supabase` akan tetap dibayangi folder lokal `supabase/`
  (precedence sys.path saat `python -m` dari root) — REST fallback-lah jalannya.

Rantai env SERVICE_ROLE→ANON + try/except→None SAMA PERSIS dengan
3 factory sebelumnya (unified_server._rag_supabase, storage/rag._get_supabase,
storage/rag_ingest._supabase_client). Import guarded, tidak menambah dep
ke pyproject.toml.
"""

from __future__ import annotations

import os

import httpx

# NR-03: satu klien keep-alive untuk semua panggilan REST. Dulu httpx.get/post
# per panggilan = TLS handshake baru ke Supabase tiap query (jalur RAG panas:
# token count + RPC hybrid + title lookup per giliran).
_HTTP = httpx.Client(timeout=15.0, limits=httpx.Limits(max_keepalive_connections=10, max_connections=20))

_cached_client = None  # type: ignore[assignment]
_cached_url: str | None = None
_cached_key: str | None = None


def get_supabase_client():  # type: ignore[untyped-def]
    """Return cached supabase client, REST fallback, or None (dry-run).

    - SERVICE_ROLE diprioritaskan, fallback ANON.
    - SUPABASE_URL_TEST fallback untuk isolation tests (hanya bila URL utama kosong).
    - Guarded import: bila paket `supabase` tersedia → client resmi; bila TIDAK
      (import dibayangi folder lokal `supabase/` — LR-20) tapi env ada →
      RestSupabaseClient (httpx). Env kosong → None (dry-run).
    - Module-level cache: 1 proses = 1 client (per url,key).
    """
    global _cached_client, _cached_url, _cached_key

    # LF-001: a tenant container never talks to Supabase directly (no keys are
    # forwarded); its reads go through src.tenant_bridge.
    if os.environ.get("VN_TENANT_RUNTIME", "") == "1":
        return None
    url = os.environ.get("SUPABASE_URL", "").strip()
    key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip() or os.environ.get(
        "SUPABASE_ANON_KEY", ""
    ).strip()
    # isolation tests: allow TEST project when main URL empty (preserves rag.py behavior)
    if not url and os.environ.get("SUPABASE_URL_TEST"):
        url = os.environ.get("SUPABASE_URL_TEST", "").strip()
        key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY_TEST", "").strip() or os.environ.get(
            "SUPABASE_ANON_KEY_TEST", ""
        ).strip()
    if not url or not key:
        return None
    if _cached_client is not None and _cached_url == url and _cached_key == key:
        return _cached_client
    if _real_client_available():
        try:
            from supabase import create_client  # type: ignore

            client = create_client(url, key)
            _cached_client = client
            _cached_url = url
            _cached_key = key
            return client
        except Exception:
            pass
    client = RestSupabaseClient(url, key)
    _cached_client = client
    _cached_url = url
    _cached_key = key
    return client


def _real_client_available() -> bool:
    """True hanya bila `from supabase import create_client` benar-benar bisa jalan."""
    try:
        from supabase import create_client  # type: ignore

        return callable(create_client)
    except Exception:
        return False


class _RestResponse:
    """Mirip postgrest-py response: .data, .count, .text."""

    def __init__(self, data: object = None, count: int | None = None, text: str = ""):
        self.data = data
        self.count = count
        self.text = text


class _RestQueryBuilder:
    """Subset fluent API postgrest-py lewat PostgREST (httpx).

    Pola yang dipakai kode: select(…, count=…)/eq/neq/order/limit → execute();
    insert/upsert(on_conflict=…)/update/delete → execute().
    """

    def __init__(self, parent: "RestSupabaseClient", table: str):
        self._parent = parent
        self._table = table
        self._params: dict = {}
        self._prefer: list[str] = []
        self._method = "GET"
        self._json = None

    def select(self, cols: str = "*", count: str | None = None):
        self._params["select"] = cols
        if count:
            self._prefer.append(f"count={count}")
        return self

    def eq(self, col: str, val):
        self._params[col] = f"eq.{val}"
        return self

    def neq(self, col: str, val):
        self._params[col] = f"neq.{val}"
        return self

    def in_(self, col: str, values):
        # NR-03: dipakai title lookup RAG (rag.py) — dulu AttributeError tertelan → judul selalu "".
        self._params[col] = "in.(" + ",".join(f'"{v}"' for v in values) + ")"
        return self

    def ilike(self, col: str, pattern: str):
        self._params[col] = f"ilike.{pattern}"
        return self

    def or_(self, filters: str):
        self._params["or"] = f"({filters})"
        return self

    def order(self, col: str, desc: bool = False):
        self._params["order"] = f"{col}.{'desc' if desc else 'asc'}"
        return self

    def limit(self, n: int):
        self._params["limit"] = str(n)
        return self

    def offset(self, n: int):
        """Paging offset (PostgREST `offset`) — dipakai tenant scan persona_usage."""
        self._params["offset"] = str(n)
        return self

    def insert(self, payload, **_kw):
        self._method = "POST"
        self._json = payload
        self._prefer.append("return=representation")
        return self

    def upsert(self, payload, on_conflict: str | None = None, **_kw):
        self._method = "POST"
        self._json = payload
        if on_conflict:
            self._params["on_conflict"] = on_conflict
        self._prefer.extend(["resolution=merge-duplicates", "return=representation"])
        return self

    def update(self, payload, **_kw):
        self._method = "PATCH"
        self._json = payload
        self._prefer.append("return=representation")
        return self

    def delete(self):
        self._method = "DELETE"
        return self

    def execute(self, timeout: float = 15.0):
        url = f"{self._parent.url}/rest/v1/{self._table}"
        headers = dict(self._parent.headers)
        if self._prefer:
            headers["Prefer"] = ",".join(dict.fromkeys(self._prefer))
        if self._method == "GET":
            r = _HTTP.get(url, params=self._params, headers=headers, timeout=timeout)
            r.raise_for_status()
            data = r.json()
            count = None
            cr = r.headers.get("content-range")
            if cr and "/" in cr and cr.split("/")[-1].isdigit():
                count = int(cr.split("/")[-1])
            return _RestResponse(data=data, count=count, text=r.text)
        if self._method == "POST":
            r = _HTTP.post(url, params=self._params, headers=headers, json=self._json, timeout=timeout)
        elif self._method == "PATCH":
            r = _HTTP.patch(url, params=self._params, headers=headers, json=self._json, timeout=timeout)
        else:
            r = _HTTP.delete(url, params=self._params, headers=headers, timeout=timeout)
        r.raise_for_status()
        try:
            data = r.json()
        except Exception:
            data = []
        return _RestResponse(data=data, text=r.text)


class _RestStorageBucket:
    """Subset storage3: upload(path, data, opts) / remove([paths])."""

    def __init__(self, parent: "RestSupabaseClient", bucket: str):
        self._parent = parent
        self._bucket = bucket

    def upload(self, path: str, data: bytes, opts: dict | None = None, timeout: float = 30.0):
        url = f"{self._parent.url}/storage/v1/object/{self._bucket}/{path}"
        headers = dict(self._parent.headers)
        if opts and isinstance(opts, dict):
            mime = opts.get("content-type")
            if mime:
                headers["Content-Type"] = mime
        r = _HTTP.post(url, headers=headers, content=data, timeout=timeout)
        r.raise_for_status()
        return _RestResponse(text=r.text)

    def remove(self, paths: list, timeout: float = 30.0):
        url = f"{self._parent.url}/storage/v1/object/{self._bucket}"
        r = _HTTP.delete(url, headers=self._parent.headers, json=paths, timeout=timeout)
        r.raise_for_status()
        return _RestResponse(text=r.text)


class _RestStorage:
    def __init__(self, parent: "RestSupabaseClient"):
        self._parent = parent

    def from_(self, bucket: str) -> _RestStorageBucket:
        return _RestStorageBucket(self._parent, bucket)


class _RestRpcBuilder:
    def __init__(self, parent: "RestSupabaseClient", fn: str, args: dict):
        self._parent = parent
        self._fn = fn
        self._args = args

    def execute(self, timeout: float = 15.0):
        url = f"{self._parent.url}/rest/v1/rpc/{self._fn}"
        r = _HTTP.post(url, headers=self._parent.headers, json=self._args, timeout=timeout)
        r.raise_for_status()
        try:
            data = r.json()
        except Exception:
            data = r.text
        return _RestResponse(data=data, text=r.text)


class RestSupabaseClient:
    """Client REST minimal (httpx) — fallback LR-20.

    Melayani subset API yang dipakai kodebase: .table(), .rpc(), .storage.from_().
    Service key dipakai untuk apikey + Authorization (pemanggilan sisi server).
    """

    def __init__(self, url: str, key: str):
        self.url = url.rstrip("/")
        self.headers = {"apikey": key, "Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        self.storage = _RestStorage(self)

    def table(self, name: str) -> _RestQueryBuilder:
        return _RestQueryBuilder(self, name)

    def rpc(self, fn: str, args: dict) -> _RestRpcBuilder:
        return _RestRpcBuilder(self, fn, args)
