/**
 * Client for the version-2 graph form editor.
 *
 * The server owns validation (`src/flow/graph/validate.py`); this module only
 * carries the document and turns the error envelope into a list the panel can
 * map onto fields. `parseGraphErrors` is pure so the error envelope contract
 * is tested without a browser or a live tenant.
 */
import { apiFetch } from '@/lib/api';
import type { GraphDoc, GraphView, MigrateResult, ServerError } from './graph-types';

/** Read `{errors: [{path, message}]}` from an ApiError's raw body. */
export function parseGraphErrors(error: unknown): ServerError[] {
  const raw = (error as { detail?: unknown } | null)?.detail;
  const text = typeof raw === 'string' ? raw : '';
  if (!text) return [];
  let body: unknown;
  try {
    body = JSON.parse(text);
  } catch {
    return [];
  }
  const detail = (body as { detail?: unknown } | null)?.detail;
  const list = (detail && typeof detail === 'object'
    ? (detail as { errors?: unknown }).errors
    : (body as { errors?: unknown } | null)?.errors);
  if (!Array.isArray(list)) return [];
  const found: ServerError[] = [];
  for (const item of list) {
    if (!item || typeof item !== 'object') continue;
    const path = (item as { path?: unknown }).path;
    const message = (item as { message?: unknown }).message;
    if (typeof path !== 'string' || typeof message !== 'string') continue;
    found.push({ path, message });
  }
  return found;
}

/** A 400 without a machine-readable envelope still has to say something. */
export function graphErrorFallback(error: unknown, fallback: string): string {
  const detail = (error as { detail?: unknown } | null)?.detail;
  return typeof detail === 'string' && detail.trim() ? detail.trim().slice(0, 300) : fallback;
}

export async function fetchFlowGraph(): Promise<GraphView> {
  return apiFetch<GraphView>('/api/agents/me/flow', { params: { format: 'graph' } });
}

export async function saveFlowGraph(graph: GraphDoc): Promise<GraphDoc> {
  return apiFetch<GraphDoc>('/api/agents/me/flow', {
    method: 'PATCH',
    body: JSON.stringify({ flow_graph: graph }),
    fullErrorBody: true,
  });
}

export async function migrateFlowGraph(apply: boolean): Promise<MigrateResult> {
  return apiFetch<MigrateResult>('/api/agents/me/flow/migrate', {
    method: 'POST',
    body: JSON.stringify({ apply }),
    fullErrorBody: true,
  });
}
