"""RAG routes — extracted from unified_server.py (task-20).

6 endpoints + tenant helper via get_bearer_token.
Must NOT change: 10MB limit, blocked file types.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from src.auth import get_bearer_token, verify_jwt

router = APIRouter(tags=["rag"])

# Must NOT change limits
MAX_RAG_UPLOAD_BYTES = 10 * 1024 * 1024

# alias for test monkeypatch compat (todo-11: pakai get_bearer_token)
_verify_jwt = verify_jwt


def _rag_supabase():
    from src.supabase_client import get_supabase_client

    return get_supabase_client()


def _rag_tenant_id(request: Request) -> str:
    """Resolve tenant_id: claim tenant_id > draft lookup via owner_id > TENANT_ID env > dummy."""
    tid = os.environ.get("TENANT_ID", "").strip()
    try:
        token = get_bearer_token(request)
        if token:
            import sys as _sys
            _us = _sys.modules.get("src.unified_server")
            _vf = _verify_jwt
            _sf = _rag_supabase
            if _us is not None:
                _pv = getattr(_us, "_verify_jwt", None)
                if _pv is not None and _pv is not _verify_jwt:
                    _vf = _pv
                _ps = getattr(_us, "_rag_supabase", None)
                if _ps is not None and _ps is not _rag_supabase:
                    _sf = _ps
            payload = _vf(token)
            claim = payload.get("tenant_id") or (payload.get("app_metadata") or {}).get("tenant_id")
            if claim:
                tid = str(claim).strip()
            else:
                sub = payload.get("sub")
                if sub:
                    sub = str(sub).strip()
                    if sub:
                        client = _sf()
                        if client is not None:
                            try:
                                resp = client.table("tenants").select("id").eq("owner_id", sub).eq("status", "draft").order("updated_at", desc=True).limit(1).execute()
                                rows = getattr(resp, "data", None) or []
                                if rows and rows[0].get("id"):
                                    tid = str(rows[0]["id"]).strip()
                            except Exception as e:
                                print(f"[server] suppressed exception: {e}", file=sys.stderr)
    except Exception as e:
        print(f"[server] suppressed exception: {e}", file=sys.stderr)
    import re as _re2

    if tid and _re2.match(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-", tid):
        return tid
    if not os.environ.get("SUPABASE_URL", "").strip():
        # dev/demo tanpa Supabase: KB lokal proses (kb_is_local) memakai id dummy.
        return tid or "00000000-0000-0000-0000-000000000000"
    # LF-012: tanpa tenant terverifikasi JANGAN jatuh ke satu tenant dummy bersama
    # (semua user tanpa tenant dulu berbagi satu bucket dokumen).
    raise HTTPException(status_code=409, detail="tenant not created yet — finish the business step first")


@router.get("/api/knowledge/documents")
def rag_list_documents(request: Request) -> dict:
    tenant_id = _rag_tenant_id(request)
    client = _rag_supabase()
    if client is None:
        return {"documents": [], "warning": "supabase not configured — dry-run empty"}
    try:
        resp = client.table("rag_documents").select("id, tenant_id, title, source_type, source_id, checksum, token_count, created_at").eq("tenant_id", tenant_id).order("created_at", desc=True).limit(100).execute()
        docs = resp.data or []
        for d in docs:
            try:
                c = client.table("rag_chunks").select("id", count="exact").eq("document_id", d["id"]).execute()
                d["chunk_count"] = c.count if hasattr(c, "count") else len(c.data or [])
            except Exception:
                d["chunk_count"] = 0
        return {"documents": docs}
    except Exception as e:
        return JSONResponse({"detail": f"rag list failed: {e}"}, status_code=500)


@router.post("/api/knowledge/upload")
async def rag_upload(
    request: Request,
    file: object = None,
):
    tenant_id = _rag_tenant_id(request)
    form = await request.form()
    upload_file = form.get("file")
    url = (form.get("url") or "").strip() if form.get("url") else ""
    paste = (form.get("paste") or "").strip() if form.get("paste") else ""
    title = (form.get("title") or "").strip() if form.get("title") else ""

    text = ""
    source_type = ""
    source_id = None
    filename = ""
    is_markdown = False
    meta: dict = {}  # NR-10a: cakupan PDF {pages_total, pages_text}
    from fastapi.concurrency import run_in_threadpool

    provided = sum(bool(x) for x in [upload_file is not None and getattr(upload_file, "filename", ""), url, paste])
    if provided == 0:
        raise HTTPException(status_code=400, detail="provide file, url, or paste")
    if provided > 1:
        raise HTTPException(status_code=400, detail="provide only one of file, url, paste")

    if upload_file is not None and getattr(upload_file, "filename", ""):
        filename = getattr(upload_file, "filename", "") or "upload"
        try:
            data = await upload_file.read()  # type: ignore
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"read file failed: {e}")
        if len(data) > MAX_RAG_UPLOAD_BYTES:
            raise HTTPException(status_code=400, detail=f"file too large (max {MAX_RAG_UPLOAD_BYTES // (1024*1024)}MB)")
        if len(data) == 0:
            raise HTTPException(status_code=400, detail="empty file")
        ext = Path(filename).suffix.lower()
        if ext in {".exe", ".sh", ".bat", ".dll", ".so", ".dylib"}:
            raise HTTPException(status_code=400, detail=f"blocked file type: {ext}")
        if ext and ext not in {".pdf", ".docx", ".txt", ".md", ".html", ".htm"}:
            raise HTTPException(status_code=400, detail=f"unsupported file type: {ext}")
        mime = getattr(upload_file, "content_type", "") or ""
        try:
            from src.storage.rag_ingest import extract_text
            # NR-10a: pypdf sinkron ±9 dtk untuk PDF menu 7 MB — di threadpool,
            # bukan di event loop (pola insiden beku 5 Okt).
            text = await run_in_threadpool(extract_text, data, filename=filename, mime=mime, meta=meta)
        except ValueError as e:
            msg = str(e)
            if "blocked" in msg.lower() or "unsupported" in msg.lower():
                raise HTTPException(status_code=400, detail=msg)
            raise HTTPException(status_code=400, detail=msg)
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"extract failed: {e}")
        source_type = "file"
        source_id = filename
        is_markdown = ext == ".md" or bool(meta.get("markdown"))  # NR-13: halaman vision = markdown
        title = title or Path(filename).stem
    elif url:
        if not url.startswith(("http://", "https://")):
            raise HTTPException(status_code=400, detail="url must start with http:// or https://")
        try:
            from src.storage.rag_ingest import extract_text_from_url
            text = await run_in_threadpool(extract_text_from_url, url, meta=meta)
        except ValueError as e:
            # rag_ingest messages are user-safe (generic fetch failure / size limit).
            raise HTTPException(status_code=400, detail=f"fetch url failed: {e}")
        except Exception:
            # Transport details (resolved IPs, upstream errors) stay server-side.
            raise HTTPException(status_code=400, detail="fetch url failed: the URL could not be fetched")
        if not text.strip():
            raise HTTPException(status_code=400, detail="url extract empty")
        source_type = "url"
        source_id = url
        # NR-10a: nama berkas, bukan url[:80] — judul jadi prefiks setiap chunk.
        from urllib.parse import unquote, urlparse
        title = title or Path(unquote(urlparse(url).path)).stem or urlparse(url).netloc
        is_markdown = bool(meta.get("markdown"))  # NR-13: halaman vision = markdown
    else:
        text = paste
        if len(text.encode("utf-8")) > MAX_RAG_UPLOAD_BYTES:
            raise HTTPException(status_code=400, detail="paste too large (max 10MB)")
        if not text.strip():
            raise HTTPException(status_code=400, detail="paste empty")
        source_type = "paste"
        source_id = None
        title = title or (text[:60].strip() or "paste")
        is_markdown = False

    # ONB-R2: gerbang kualitas — file/URL bisa menghasilkan "teks" biner sampah
    # (PDF scan/stream mentah) yang meracuni retrieval secara senyap (insiden
    # 6 Okt: 51 chunk biner tersimpan sebagai "Menu"). Tolak di pintu; paste
    # adalah ketikan user (selalu terbaca) dan tidak digerbangi.
    if source_type in {"file", "url"}:
        from src.storage.rag_ingest import assess_extract_quality

        _q = assess_extract_quality(text)
        if not _q.get("ok"):
            print(
                f"[rag_upload] reject unreadable source={source_type} chars={_q.get('chars')} "
                f"words={_q.get('readable_words')} ratio={_q.get('readable_ratio')} binary={_q.get('binary_like')}",
                file=sys.stderr,
            )
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "kb_unreadable",
                    "message": "Teks tidak dapat dibaca dari sumber ini (kemungkinan PDF hasil scan/gambar atau berkas biner). Unggah PDF berbasis teks atau DOCX, tempel teksnya langsung, atau gunakan URL halaman web.",
                    "readable_words": _q.get("readable_words", 0),
                },
            )

    try:
        from src.storage.rag_ingest import _get_api_key
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"rag module missing: {e}")

    api_key = _get_api_key()
    if not api_key:
        require_embed = request.headers.get("x-require-embed", "").lower() in {"1", "true"}
        if require_embed:
            return JSONResponse({"detail": "LLM_API_KEY missing — embedding unavailable"}, status_code=503)

    is_dummy = tenant_id == "00000000-0000-0000-0000-000000000000"
    try:
        storage_client = _rag_supabase()
    except Exception:
        storage_client = None
    if not is_dummy and storage_client is None:
        raise HTTPException(status_code=503, detail={"code": "rag_storage_unavailable",
            "message": "Penyimpanan dokumen belum tersedia. Dokumen belum diproses."})
    storage_path = None
    if source_type == "file" and storage_client is not None and not is_dummy:
        try:
            client_st = storage_client
            import uuid as _uuid
            storage_path = f"{tenant_id}/{_uuid.uuid4().hex}_{filename}"
            await run_in_threadpool(client_st.storage.from_("documents").upload, storage_path, data, {"content-type": getattr(upload_file, 'content_type', 'application/octet-stream')})  # type: ignore
            source_id = storage_path
        except Exception as e:
            print(f"[rag_upload] storage upload skipped ({type(e).__name__})", file=sys.stderr)

    from src.storage.rag_ingest import upsert_document
    dry_run = is_dummy
    try:
        # upsert_document = httpx SYNK (ratusan request Supabase utk dokumen besar).
        # Wajib di threadpool — async def + sync httpx membekukan event loop
        # seluruh API (insiden 5 Okt: healthz tak terjawab 15 menit).
        result = await run_in_threadpool(
            upsert_document,
            tenant_id=tenant_id if not is_dummy else "00000000-0000-0000-0000-000000000000",
            title=title,
            source_type=source_type,
            source_id=source_id,
            text=text,
            is_markdown=is_markdown,
            dry_run=dry_run,
        )
    except Exception:
        raise HTTPException(status_code=500, detail={"code": "rag_write_unknown",
            "message": "Hasil penyimpanan belum pasti. Periksa daftar dokumen sebelum mencoba lagi."})

    if not is_dummy and result.get("dry_run"):
        raise HTTPException(status_code=503, detail={"code": "rag_storage_unavailable",
            "message": "Penyimpanan dokumen belum tersedia. Periksa daftar dokumen sebelum mencoba lagi."})
    if result.get("write_status") in ("unknown", "incomplete"):
        raise HTTPException(status_code=500, detail={
            "code": "rag_write_unknown" if result["write_status"] == "unknown" else "rag_document_incomplete",
            "message": "Dokumen mungkin tersimpan tidak lengkap. Periksa daftar dokumen sebelum mencoba lagi.",
            "document_id": result.get("document_id"),
        })

    status = "SUCCEEDED" if result.get("chunks", 0) > 0 or result.get("skipped", 0) > 0 else "FAILED"
    if result.get("skipped", 0) > 0 and result.get("chunks", 0) == 0:
        status = "SUCCEEDED"
    resp = {
        "id": result.get("document_id"),
        "title": title,
        "source_type": source_type,
        "status": status,
        "chunks": result.get("chunks", 0),
        "skipped": result.get("skipped", 0),
        "checksum": result.get("checksum"),
        "warning": None if api_key else "embedding skipped — LLM_API_KEY missing, retrieval will use FTS fallback",
        "dry_run": is_dummy,
    }
    if meta.get("pages_total"):
        resp["pages_total"] = meta["pages_total"]
        resp["pages_text"] = meta.get("pages_text", 0)
        resp["pages_vision"] = meta.get("pages_vision", 0)
        readable = meta.get("pages_readable", resp["pages_text"])
        if readable < resp["pages_total"]:
            # NR-10a: halaman gambar/outline tak terbaca — dilaporkan, bukan hilang diam-diam.
            missing = resp["pages_total"] - readable
            resp["warning"] = (resp["warning"] + "; " if resp["warning"] else "") + (
                f"{missing} dari {resp['pages_total']} halaman berupa gambar dan belum terbaca"
            )
        print(f"[rag_upload] cakupan PDF teks={resp['pages_text']} vision={resp['pages_vision']} total={resp['pages_total']} title={title!r}", file=sys.stderr)
    return JSONResponse(resp, status_code=200)


@router.delete("/api/knowledge/documents/{doc_id}")
def rag_delete_document(doc_id: str, request: Request) -> dict:
    tenant_id = _rag_tenant_id(request)
    import re as _re3
    if not _re3.match(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-", doc_id):
        raise HTTPException(status_code=400, detail="invalid document id")
    client = _rag_supabase()
    if client is None:
        return {"ok": True, "dry_run": True}
    try:
        existing = client.table("rag_documents").select("id, source_id").eq("id", doc_id).eq("tenant_id", tenant_id).execute()
        if not existing.data:
            raise HTTPException(status_code=404, detail="document not found")
        client.table("rag_chunks").delete().eq("document_id", doc_id).eq("tenant_id", tenant_id).execute()
        client.table("rag_documents").delete().eq("id", doc_id).eq("tenant_id", tenant_id).execute()
        try:
            src_id = (existing.data[0] or {}).get("source_id")
            if src_id and "/" in src_id:
                client.storage.from_("documents").remove([src_id])  # type: ignore
        except Exception as e:
            print(f"[server] suppressed exception: {e}", file=sys.stderr)
        return {"ok": True, "deleted": doc_id}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"delete failed: {e}")


@router.get("/api/knowledge/documents/{doc_id}/chunks")
def rag_document_chunks(doc_id: str, request: Request) -> dict:
    tenant_id = _rag_tenant_id(request)
    import re as _re4
    if not _re4.match(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-", doc_id):
        raise HTTPException(status_code=400, detail="invalid document id")
    client = _rag_supabase()
    if client is None:
        return {"chunks": [], "warning": "supabase not configured"}
    try:
        exist = client.table("rag_documents").select("id").eq("id", doc_id).eq("tenant_id", tenant_id).execute()
        if not exist.data:
            raise HTTPException(status_code=404, detail="document not found")
        resp = client.table("rag_chunks").select("id, document_id, body, chunk_index, token_count, content_hash").eq("document_id", doc_id).eq("tenant_id", tenant_id).order("chunk_index").limit(5).execute()
        return {"chunks": resp.data or []}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"chunks failed: {e}")


@router.post("/api/knowledge/documents/{doc_id}/reindex")
def rag_document_reindex(doc_id: str, request: Request) -> dict:
    tenant_id = _rag_tenant_id(request)
    import re as _re5
    if not _re5.match(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-", doc_id):
        raise HTTPException(status_code=400, detail="invalid document id")
    client = _rag_supabase()
    if client is None:
        return {"ok": True, "dry_run": True, "backfilled": 0}
    try:
        exist = client.table("rag_documents").select("id").eq("id", doc_id).eq("tenant_id", tenant_id).execute()
        if not exist.data:
            raise HTTPException(status_code=404, detail="document not found")
        from src.storage.rag_ingest import _get_api_key
        if not _get_api_key():
            return {"ok": True, "backfilled": 0, "warning": "LLM_API_KEY missing — reindex skipped"}
        r = client.table("rag_chunks").select("id, body").eq("document_id", doc_id).eq("tenant_id", tenant_id).limit(200).execute()
        rows = r.data or []
        if not rows:
            return {"ok": True, "backfilled": 0}
        from src.storage.rag_ingest import embed_texts, EMBED_MODEL
        texts = [row["body"] for row in rows]
        embeds = embed_texts(texts)
        n = 0
        for row, emb in zip(rows, embeds):
            if emb is None:
                continue
            try:
                client.table("rag_chunks").update({"embedding": emb, "embedding_model": EMBED_MODEL}).eq("id", row["id"]).execute()
                n += 1
            except Exception as e:
                print(f"[server] suppressed exception: {e}", file=sys.stderr)
        return {"ok": True, "backfilled": n}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"reindex failed: {e}")


@router.post("/api/knowledge/test-retrieval")
async def rag_test_retrieval(request: Request) -> dict:
    body = await request.json() if request.headers.get("content-type", "").startswith("application/json") else {}
    if not body:
        try:
            body = await request.json()
        except Exception:
            body = {}
    query = (body.get("query") or body.get("q") or "").strip()
    if not query:
        raise HTTPException(status_code=400, detail="query required")
    match_count = int(body.get("match_count") or body.get("limit") or 5)
    match_count = max(1, min(20, match_count))
    tenant_id = _rag_tenant_id(request)
    client = _rag_supabase()
    if client is None:
        return {"results": [], "query": query, "mode": "dry-run", "warning": "supabase not configured"}
    try:
        from src.storage.rag import _embed_query
        from src.storage.rag_ingest import EMBED_MODEL

        query_emb = _embed_query(query)

        if query_emb is not None:
            try:
                rpc = client.rpc("hybrid_search_chunks", {"query_text": query, "query_embedding": query_emb, "tenant_filter": tenant_id, "match_count": match_count, "query_model": EMBED_MODEL}).execute()
                rows = rpc.data or []
                results = [{"id": r.get("id"), "document_id": r.get("document_id"), "body": r.get("body"), "score": r.get("score"), "chunk_index": r.get("chunk_index")} for r in rows]
                return {"results": results, "query": query, "mode": "hybrid", "count": len(results)}
            except Exception as e:
                print(f"[test-retrieval] hybrid RPC failed, fallback fts: {e}", file=sys.stderr)

        try:
            r = client.table("rag_chunks").select("id, document_id, body, chunk_index").eq("tenant_id", tenant_id).ilike("body", f"%{query}%").limit(match_count).execute()
            data = r.data or []
            results = [{"id": d["id"], "document_id": d["document_id"], "body": d["body"], "score": 0.5, "chunk_index": d["chunk_index"]} for d in data]
            return {"results": results, "query": query, "mode": "fts-fallback", "count": len(results)}
        except Exception as e2:
            raise HTTPException(status_code=500, detail=f"retrieval failed: {e2}")
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"test-retrieval failed: {e}")
