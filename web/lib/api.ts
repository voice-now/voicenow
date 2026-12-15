import { getApiBase } from './env';

export async function getAuthHeader(): Promise<Record<string, string>> {
  if (typeof window === 'undefined') return {};
  try {
    const { getSupabase } = await import('./supabase');
    const client = getSupabase();
    const { data } = await client.auth.getSession();
    const token = data.session?.access_token;
    if (token) return { Authorization: `Bearer ${token}` };
  } catch {}
  return {};
}

export class ApiError extends Error {
  status: number;
  /** Body mentah dari backend (bahasa campur ID/EN) — untuk support, bukan pesan utama ke user. */
  detail: string;
  /** Parsed JSON body when the error response was JSON; safe for structured forms. */
  body?: unknown;
  constructor(status: number, message: string, detail = '', body?: unknown) {
    super(message);
    this.status = status;
    this.detail = detail;
    this.body = body;
    this.name = 'ApiError';
  }
}

type ApiFetchOpts = RequestInit & {
  params?: Record<string, string | undefined>;
  /**
   * Keep the whole error body instead of the 300-character log excerpt.
   * Form editors that map `errors[].path` onto fields need the complete JSON.
   */
  fullErrorBody?: boolean;
};

/**
 * Central typed fetch — all dashboard pages should use this instead of raw fetch.
 * Prepends the runtime API base (falling back to NEXT_PUBLIC_API_BASE_URL),
 * handles query params, JSON, and typed errors.
 */
export async function apiFetch<T>(path: string, opts: ApiFetchOpts = {}): Promise<T> {
  const base = getApiBase();
  const url = new URL(`${base}${path}`, typeof window !== 'undefined' ? window.location.origin : 'http://localhost');

  if (opts.params) {
    for (const [k, v] of Object.entries(opts.params)) {
      if (v) url.searchParams.set(k, v);
    }
  }

  const auth = await getAuthHeader();
  const isFormData = typeof FormData !== 'undefined' && opts.body instanceof FormData;
  let res: Response;
  try {
    res = await fetch(url.toString(), {
      ...opts,
      headers: {
        ...(isFormData ? {} : { 'Content-Type': 'application/json' }),
        ...auth,
        ...(opts.headers || {}),
      },
    });
  } catch (e) {
    if (e instanceof TypeError) {
      // status 0 = tak terjangkau; UI menerjemahkannya lewat apiErrorMessage()
      throw new ApiError(0, 'network unreachable — check PUBLIC_API_BASE_URL or the /api proxy');
    }
    throw e;
  }

  if (!res.ok) {
    let detail = '';
    let raw = '';
    try {
      raw = await res.text();
      detail = raw.slice(0, opts.fullErrorBody ? 20000 : 300);
    } catch {}
    let body: unknown;
    if (raw) {
      try {
        body = JSON.parse(raw);
      } catch {}
    }
    const structured =
      body && typeof body === 'object' && !Array.isArray(body) &&
      typeof (body as Record<string, unknown>).detail === 'string'
        ? String((body as Record<string, unknown>).detail)
        : '';
    // message tetap verbose (perilaku lama) untuk halaman yang belum di-i18n dan menampilkan
    // e.message apa adanya; halaman yang sudah di-i18n memakai apiErrorMessage(e) + detail.
    const summary = structured || detail;
    throw new ApiError(
      res.status,
      summary ? `HTTP ${res.status} — ${summary}` : `HTTP ${res.status}`,
      detail,
      body,
    );
  }

  // 204 No Content
  if (res.status === 204) return undefined as T;
  const ct = res.headers.get('content-type') || '';
  if (ct.includes('application/json')) return (await res.json()) as T;
  return (await res.text()) as unknown as T;
}

/** Blob variant of apiFetch — same auth/base/typed-error contract, for audio previews. */
export async function apiFetchBlob(path: string, opts: ApiFetchOpts = {}): Promise<Blob> {
  const base = getApiBase();
  const url = new URL(`${base}${path}`, typeof window !== 'undefined' ? window.location.origin : 'http://localhost');

  if (opts.params) {
    for (const [k, v] of Object.entries(opts.params)) {
      if (v) url.searchParams.set(k, v);
    }
  }

  const auth = await getAuthHeader();
  let res: Response;
  try {
    res = await fetch(url.toString(), {
      ...opts,
      headers: {
        // tanpa ini browser mengirim body string sebagai text/plain → FastAPI 422 dict_type
        ...(typeof opts.body === 'string' ? { 'Content-Type': 'application/json' } : {}),
        ...auth,
        ...(opts.headers || {}),
      },
    });
  } catch (e) {
    if (e instanceof TypeError) {
      throw new ApiError(0, 'network unreachable — check PUBLIC_API_BASE_URL or the /api proxy');
    }
    throw e;
  }

  if (!res.ok) {
    let detail = '';
    try {
      detail = (await res.text()).slice(0, 300);
    } catch {}
    throw new ApiError(res.status, detail ? `HTTP ${res.status} — ${detail}` : `HTTP ${res.status}`, detail);
  }

  return await res.blob();
}

export function buildApiUrl(path: string, params?: Record<string, string | undefined>): string {
  const base = getApiBase();
  const url = new URL(`${base}${path}`, typeof window !== 'undefined' ? window.location.origin : 'http://localhost');
  if (params) {
    for (const [k, v] of Object.entries(params)) if (v) url.searchParams.set(k, v);
  }
  return url.toString();
}

export type RagDoc = {
  id: string;
  title: string;
  source_type: string;
  source_id?: string | null;
  checksum?: string | null;
  token_count?: number | null;
  chunk_count?: number;
  created_at?: string;
  status?: string;
};

export type RagChunk = {
  id: string;
  document_id: string;
  body: string;
  chunk_index: number;
  token_count?: number | null;
  content_hash?: string | null;
};

export type RetrievalResult = {
  id: string;
  document_id: string;
  body: string;
  score: number | null;
  chunk_index?: number;
  citation?: string;
};

export async function listDocuments(): Promise<{ documents: RagDoc[] }> {
  return apiFetch<{ documents: RagDoc[] }>('/api/knowledge/documents');
}

export async function getDocumentChunks(docId: string): Promise<{ chunks: RagChunk[] }> {
  return apiFetch<{ chunks: RagChunk[] }>(`/api/knowledge/documents/${docId}/chunks`);
}

export async function deleteDocument(docId: string): Promise<{ ok: boolean }> {
  return apiFetch<{ ok: boolean }>(`/api/knowledge/documents/${docId}`, { method: 'DELETE' });
}

export async function reindexDocument(docId: string): Promise<{ ok: boolean; backfilled?: number }> {
  return apiFetch<{ ok: boolean; backfilled?: number }>(`/api/knowledge/documents/${docId}/reindex`, { method: 'POST' });
}

export async function uploadDocuments(form: FormData): Promise<{ id: string; title: string; status: string; chunks: number; checksum?: string }> {
  return apiFetch<{ id: string; title: string; status: string; chunks: number; checksum?: string }>('/api/knowledge/upload', {
    method: 'POST',
    body: form as unknown as BodyInit,
  });
}

export async function testRetrieval(body: { query: string; match_count?: number; threshold?: number }): Promise<{ results: RetrievalResult[]; mode: string; query: string; count?: number }> {
  return apiFetch<{ results: RetrievalResult[]; mode: string; query: string; count?: number }>('/api/knowledge/test-retrieval', {
    method: 'POST',
    body: JSON.stringify(body),
  });
}
