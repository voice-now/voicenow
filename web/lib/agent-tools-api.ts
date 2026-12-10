import { ApiError, apiFetch } from './api';

/**
 * Alat agen (Run 4b) — satu alat HTTP per baris, disimpan di
 * `agent_config.tools` pada baris tenant. Server yang memberi `id` dan kedua
 * stempel waktu, dan server juga pemutus akhir untuk setiap aturan validasi.
 */
export type ToolMethod = 'GET' | 'POST';

export type AgentTool = {
  id: string;
  name: string;
  description: string;
  method: ToolMethod;
  url: string;
  headers: Record<string, string>;
  enabled: boolean;
  created_at: string;
  updated_at: string;
};

/** Bentuk yang dikirim formulir: server yang mengisi `id` dan stempel waktu. */
export type AgentToolDraft = Omit<AgentTool, 'id' | 'created_at' | 'updated_at'>;

/** Aturan nama yang sama dengan server (`^[a-z][a-z0-9_]{1,40}$`). */
export const TOOL_NAME_RE = /^[a-z][a-z0-9_]{1,40}$/;
export const TOOL_DESCRIPTION_MAX = 280;

export function fetchAgentTools(): Promise<{ tools: AgentTool[] }> {
  return apiFetch<{ tools: AgentTool[] }>('/api/agents/me/tools');
}

export function createAgentTool(draft: AgentToolDraft): Promise<AgentTool> {
  return apiFetch<AgentTool>('/api/agents/me/tools', { method: 'POST', body: JSON.stringify(draft) });
}

export function updateAgentTool(id: string, draft: AgentToolDraft): Promise<AgentTool> {
  return apiFetch<AgentTool>(`/api/agents/me/tools/${encodeURIComponent(id)}`, {
    method: 'PATCH',
    body: JSON.stringify(draft),
  });
}

export function deleteAgentTool(id: string): Promise<{ deleted: boolean; id: string }> {
  return apiFetch<{ deleted: boolean; id: string }>(`/api/agents/me/tools/${encodeURIComponent(id)}`, {
    method: 'DELETE',
  });
}

/**
 * Refusal body is `{"detail": {"field": "name", "message": "…"}}`. The page
 * shows its own localized sentence for the named field, so only the field name
 * (and the status, which separates a duplicate from an invalid value) is read
 * back here. Anything else is a general failure.
 */
export function toolErrorField(error: unknown): { field: string; status: number } | null {
  if (!(error instanceof ApiError)) return null;
  try {
    const body = JSON.parse(error.detail) as { detail?: unknown };
    const detail = body?.detail;
    if (detail && typeof detail === 'object' && typeof (detail as { field?: unknown }).field === 'string') {
      return { field: (detail as { field: string }).field, status: error.status };
    }
  } catch {
    // Not a structured refusal: the page falls back to a general message.
  }
  return null;
}
