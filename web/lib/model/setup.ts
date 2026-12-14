import { ApiError, apiFetch } from '@/lib/api';

/**
 * Optional AI model setup contract (first-run onboarding).
 *
 * The server owns the allow-list of destinations: this module can only send a
 * `provider_id`, a bounded `model` and (when the provider needs one) the API
 * key. A `base_url` is sent only for the two custom destinations, whose whole
 * point is an owner-supplied endpoint. It never sends a header, a tenant id or
 * any of the business fields. The key lives in React state for the one request
 * and is never written to localStorage, sessionStorage, a URL or a cookie.
 *
 * Readiness is a real `/models` catalog read on the server. It proves the
 * endpoint answered and lists the model; it is not an inference test, and the
 * copy says so.
 */

export type ModelState =
  | 'verified'
  | 'not_configured'
  | 'unreachable'
  | 'loading'
  | 'invalid_key'
  | 'model_missing';

export type ModelSource = 'operator' | 'saved' | 'bundled' | 'none';

export type ModelPreset = {
  id: string;
  label: string;
  requires_key: boolean;
  is_bundled: boolean;
  default_model: string;
};

export type ModelStatus = {
  ok: boolean;
  source: ModelSource;
  state: ModelState;
  provider_id: string | null;
  provider_label: string;
  adapter: string;
  configured_model: string;
  model: string;
  reason: string | null;
  /** What the server actually checked: a catalog read, never inference. */
  checked: string;
  key_saved: boolean;
  key_hint: string;
  verified_at: string | null;
  operator_managed: boolean;
  presets: ModelPreset[];
  storage: string;
  message?: string;
  needs_setup?: boolean;
  secure_storage?: boolean;
  saved?: boolean;
};

export type ModelSelection = {
  provider_id: string;
  model: string;
  api_key?: string;
  /** Only `custom_openai` / `custom_anthropic` may carry a base URL. */
  base_url?: string;
};

/** `POST /api/model/catalog` — the models a destination actually lists. */
export type ModelCatalogResponse = {
  ok: boolean;
  state: string;
  models: string[];
  message?: string;
};

export type ModelErrorCode =
  | 'invalid_request'
  | 'unknown_provider'
  | 'invalid_model'
  | 'invalid_key_format'
  | 'invalid_base_url'
  | 'catalog_unsupported'
  | 'key_required'
  | 'invalid_key'
  | 'model_missing'
  | 'unreachable'
  | 'loading'
  | 'operator_managed'
  | 'storage_unavailable'
  | 'rate_limited';

const ERROR_CODES: readonly ModelErrorCode[] = [
  'invalid_request',
  'unknown_provider',
  'invalid_model',
  'invalid_key_format',
  'invalid_base_url',
  'catalog_unsupported',
  'key_required',
  'invalid_key',
  'model_missing',
  'unreachable',
  'loading',
  'operator_managed',
  'storage_unavailable',
  'rate_limited',
];

function isModelErrorCode(value: unknown): value is ModelErrorCode {
  return typeof value === 'string' && (ERROR_CODES as readonly string[]).includes(value);
}

/** Turn an ApiError into a bounded code. Raw server detail is never rendered. */
export function errorCodeFrom(error: unknown): ModelErrorCode | 'unknown' {
  if (error instanceof ApiError) {
    if (error.status === 429) return 'rate_limited';
    try {
      const parsed = JSON.parse(error.detail) as { detail?: { code?: unknown } };
      const code = parsed?.detail?.code;
      if (isModelErrorCode(code)) return code;
    } catch {
      // Not the typed body: fall through to the generic sentence.
    }
    if (error.status === 401 || error.status === 403) return 'operator_managed';
  }
  return 'unknown';
}

/** Which field a safe error belongs to, so it can be announced next to it. */
export function errorField(code: ModelErrorCode | 'unknown'): 'key' | 'model' | 'url' | 'form' {
  if (code === 'invalid_key' || code === 'invalid_key_format' || code === 'key_required') return 'key';
  if (code === 'invalid_model' || code === 'model_missing') return 'model';
  if (code === 'invalid_base_url') return 'url';
  return 'form';
}

const opts = { cache: 'no-store' as const };

export function fetchModelStatus(refresh = false): Promise<ModelStatus> {
  return apiFetch<ModelStatus>(`/api/model/status${refresh ? '?refresh=true' : ''}`, opts);
}

export function testModelSetup(selection: ModelSelection): Promise<ModelStatus> {
  return apiFetch<ModelStatus>('/api/model/test', {
    method: 'POST',
    body: JSON.stringify(selection),
  });
}

export function saveModelSetup(selection: ModelSelection): Promise<ModelStatus> {
  return apiFetch<ModelStatus>('/api/model/save', {
    method: 'POST',
    body: JSON.stringify(selection),
  });
}

/**
 * Ask a destination which models it lists. The API key is optional and only
 * sent when the person typed one in this request; the custom base URL is the
 * only URL the browser may send and only for the two custom destinations.
 */
export function fetchModelCatalog(input: {
  provider_id: string;
  api_key?: string;
  base_url?: string;
}): Promise<ModelCatalogResponse> {
  return apiFetch<ModelCatalogResponse>('/api/model/catalog', {
    method: 'POST',
    body: JSON.stringify(input),
  });
}

/** True when the onboarding step may skip the form entirely. */
export function isModelReady(status: ModelStatus | null): boolean {
  return status?.state === 'verified';
}

/** A preset that can actually be saved from the form. */
export function savablePresets(status: ModelStatus | null): ModelPreset[] {
  if (!status || status.operator_managed) return [];
  return (status.presets ?? []).filter((preset) => Boolean(preset.id));
}
