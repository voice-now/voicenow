"""Embed, upsert, delete and backfill rag_documents/rag_chunks rows.

Part of the :mod:`src.storage.rag_ingest` split; the facade re-exports every name here.
"""
from __future__ import annotations

import sys

from src.storage.parts.rag_ingest.chunk import chunk_document
from src.storage.parts.rag_ingest.config import (
    EMBED_BATCH,
    EMBED_DIMS,
    EMBED_MODEL,
    content_hash,
    embed_client,
)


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
