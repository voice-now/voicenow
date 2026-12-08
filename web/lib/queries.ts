'use client';

import { keepPreviousData, useQuery, useMutation, useQueryClient, useInfiniteQuery } from '@tanstack/react-query';
import { apiFetch, buildApiUrl } from './api';
import { getSelectablePersonas } from './persona-cards';
import { fetchCredits } from './credits';
import { normalizeVoices } from './voices';

// Types — mirror backend contracts

export type Metrics = {
  t_e2e_p50: number;
  t_e2e_p95: number;
  total_calls: number;
  tool_success_rate: number;
  halusinasi_count: number;
};

export type Reservation = {
  id: number | string;
  nama: string;
  tanggal: string;
  pax: number;
  malam: number;
  call_id?: string;
  catatan?: string;
  status?: string;
  ticket_id?: number;
  created_at?: string;
  // Proyeksi tiket (INBOX-FOLLOWUP-20261103): data terstruktur + asal berbukti.
  customer_name?: string | null;
  caller_label?: string | null;
  date?: string | null;
  date_said?: string | null;
  date_basis?: 'explicit' | 'relative' | 'unclear' | 'missing';
  time?: string | null;
  time_said?: string | null;
  tz?: string;
  kebutuhan?: string | null;
  ticket_status?: string;
  origin?: 'call' | 'call_unlinked' | 'chat' | 'manual';
  call_started_at?: string | null;
};

export type Ticket = {
  id: number;
  vertical: string;
  status: string;
  call_id?: string;
  slots_json: string;
  created_at: string;
  updated_at: string;
  notes?: string;
  escalation_reason?: string | null;
  ai_summary?: string | null;
};

export type OpsState = {
  active_calls?: unknown[];
  open_tickets?: unknown[];
  escalated?: unknown[];
  recent_tickets?: unknown[];
  calls?: unknown[];
};

// Query keys
export const qk = {
  metrics: () => ['metrics'] as const,
  // LF-066: tanpa parameter = PREFIKS (['x']) sehingga invalidasi qk.x() mengenai semua
  // query x berparameter; dulu ['x', undefined] tidak cocok satu pun query aktif.
  reservations: (filters?: Record<string, string>) => (filters ? ['reservations', filters] as const : ['reservations'] as const),
  tickets: (filters?: Record<string, string>) => (filters ? ['tickets', filters] as const : ['tickets'] as const),
  ticket: (id: string) => ['ticket', id] as const,
  ticketReplay: (id: string) => ['ticket', id, 'replay'] as const,
  // N02 — intent pesan WhatsApp tiket
  ticketWaIntents: (id: string) => ['ticket', id, 'waIntents'] as const,
  opsState: () => ['opsState'] as const,
  knowledge: () => ['knowledge'] as const,
  ttsConfig: () => ['ttsConfig'] as const,
  // INT-14 additive — dipakai dashboard; INT-15/16 reuse (jangan ubah bentuk existing di atas)
  agentMe: () => ['agentMe'] as const,
  calls: (params?: Record<string, string>) => (params ? ['calls', params] as const : ['calls'] as const),
  analytics: (range?: string) => (range ? ['analytics', range] as const : ['analytics'] as const),
  integrations: () => ['integrations'] as const,
  businessSettings: () => ['businessSettings'] as const,
  // C-ADMIN — admin demo traffic & analytics
  adminTraffic: (days: string) => ['adminTraffic', days] as const,
  adminDemoSessions: (params?: Record<string, string>) => (params ? ['adminDemoSessions', params] as const : ['adminDemoSessions'] as const),
  adminDemoSession: (id: string) => ['adminDemoSession', id] as const,
  // LF-098 — Log Aktivitas; tanpa kategori = prefiks (pola LF-066).
  audit: (category?: string) => (category ? ['audit', category] as const : ['audit'] as const),
};

// Hooks

export function useMetrics() {
  return useQuery({
    queryKey: qk.metrics(),
    queryFn: () => apiFetch<Metrics>('/api/metrics'),
    refetchInterval: 10_000,
    retry: (count: number, err: any) => (err?.status === 401 || err?.status === 403 ? false : count < 2),
    refetchOnWindowFocus: false,
  });
}

export function useReservations(filters?: { nama?: string; tanggal?: string; limit?: string; ticket?: string; call?: string }, enabled = true) {
  return useQuery({
    queryKey: qk.reservations(filters as Record<string, string>),
    queryFn: () =>
      apiFetch<Reservation[]>('/api/reservations', {
        params: filters as Record<string, string>,
      }),
    enabled,
  });
}

export function useTickets(filters?: { vertical?: string; status?: string; nama?: string; q?: string; date_from?: string; date_to?: string; limit?: string }) {
  return useQuery({
    queryKey: qk.tickets(filters as Record<string, string>),
    queryFn: () =>
      apiFetch<Ticket[]>('/api/tickets', {
        params: filters as Record<string, string>,
      }),
    retry: (count: number, err: any) => (err?.status === 401 || err?.status === 403 ? false : count < 2),
    // §6.2 — papan permintaan menyegarkan diri; agen mencatat tiket saat panggilan
    // berjalan, jadi 20 detik cukup rapat tanpa membebani API.
    refetchInterval: 20_000,
    refetchOnWindowFocus: true,
  });
}

export function useTicket(id: string) {
  return useQuery({
    queryKey: qk.ticket(id),
    queryFn: () => apiFetch<Ticket>(`/api/tickets/${id}`),
    enabled: !!id,
  });
}

export function useTicketReplay(id: string) {
  return useQuery({
    queryKey: qk.ticketReplay(id),
    queryFn: () => apiFetch<{ ticket: Ticket; call: unknown; transcript: unknown[] }>(`/api/tickets/${id}/replay`),
    enabled: !!id,
  });
}

// ---------------------------------------------------------------------------
// N02 — intent pesan WhatsApp tiket (kontrak runs/N02-TICKET-WHATSAPP).
// Status transport: pending → sent | failed | unknown. `sent` = klik kirim di
// WhatsApp Web selesai — BUKAN bukti diterima handset; UI wajib menampilkan
// label itu apa adanya (docs/16 Trust & Control).
// ---------------------------------------------------------------------------

export type TicketWaIntentEvent = {
  id: number;
  intent_id: number;
  ts: string;
  kind: string;
  detail: string | null;
};

export type TicketWaIntent = {
  id: number;
  tenant_id: string;
  ticket_id: number | null;
  ticket_call_id: string;
  action: string;
  revision: number;
  message: string;
  recipient: string | null;
  status: 'pending' | 'sent' | 'failed' | 'unknown';
  detail: string | null;
  created_by: string | null;
  idempotency_key: string;
  /** true = pesan minta klarifikasi, bukan konfirmasi final (tidak menaikkan status tiket). */
  clarification: boolean;
  /** unknown: rekonsiliasi staf baru dapat disimpan setelah waktu ini (lease pengirim). */
  reconcile_after?: string;
  created_at: string;
  updated_at: string;
  events?: TicketWaIntentEvent[];
};

export type TicketWaSenderInfo = { enabled: boolean; wa_status: string };

export type TicketWaRecipientStatus = 'verified' | 'number_unverified' | 'label_only' | 'missing';

export type TicketWaDraft = {
  message: string;
  clarification: boolean;
  needs_body: boolean;
  missing?: string[];
  clarify_message?: string;
  recipient?: string | null;
  /** Penerima sama dengan yang dipakai pengirim (authority container). */
  recipient_status?: TicketWaRecipientStatus;
  send_blocker?: 'official_window_closed';
  recipient_label?: string | null;
  hours_state?: 'inside' | 'outside' | 'unknown';
  authority?: 'container' | 'host';
};

export type TicketWaIntentsResponse = {
  intents: TicketWaIntent[];
  sender: TicketWaSenderInfo;
  /** Pesan masuk terakhir di thread nomor penerima (tanpa gema); absen = tidak dapat diperiksa. */
  customer_last_message_at?: string | null;
};

export function useTicketWaDraft(id: string, action: string, body: string = '', enabled = true) {
  return useQuery({
    queryKey: ['ticketWaDraft', id, action, body] as const,
    queryFn: () =>
      apiFetch<TicketWaDraft>(`/api/tickets/${id}/wa-draft`, {
        params: { action, body: body || undefined },
      }),
    enabled: !!id && enabled,
    retry: (count: number, err: any) => (err?.status === 401 || err?.status === 403 ? false : count < 2),
  });
}

export function useTicketWaIntents(id: string) {
  return useQuery({
    queryKey: qk.ticketWaIntents(id),
    queryFn: () => apiFetch<TicketWaIntentsResponse>(`/api/tickets/${id}/wa-intents`),
    enabled: !!id,
    retry: (count: number, err: any) => (err?.status === 401 || err?.status === 403 ? false : count < 2),
    refetchOnWindowFocus: false,
  });
}

export function useCreateTicketWaIntent() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      id,
      action,
      message,
      idempotencyKey,
      clarification,
    }: {
      id: string | number;
      action: string;
      message: string | null;
      idempotencyKey: string;
      clarification?: boolean;
    }) =>
      apiFetch<{ intent: TicketWaIntent; clarification: boolean; duplicate: boolean; sender: TicketWaSenderInfo }>(
        `/api/tickets/${id}/wa-intents`,
        {
          method: 'POST',
          body: JSON.stringify({ action, message, idempotency_key: idempotencyKey, clarification }),
        },
      ),
    onSuccess: (_data, vars) => {
      qc.invalidateQueries({ queryKey: qk.ticketWaIntents(String(vars.id)) });
      qc.invalidateQueries({ queryKey: qk.ticket(String(vars.id)) });
      qc.invalidateQueries({ queryKey: qk.tickets() });
      qc.invalidateQueries({ queryKey: qk.opsState() });
      qc.invalidateQueries({ queryKey: ['reservations'] });
    },
  });
}

export function useReviseTicketWaIntent() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, intentId, message }: { id: string | number; intentId: number; message: string }) =>
      apiFetch<{ intent: TicketWaIntent }>(`/api/tickets/${id}/wa-intents/${intentId}`, {
        method: 'PATCH',
        body: JSON.stringify({ message }),
      }),
    onSuccess: (_data, vars) => {
      qc.invalidateQueries({ queryKey: qk.ticketWaIntents(String(vars.id)) });
    },
  });
}

export function useResolveTicketWaIntent() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      id,
      intentId,
      outcome,
      note,
    }: {
      id: string | number;
      intentId: number;
      outcome: 'sent' | 'failed';
      note?: string;
    }) =>
      apiFetch<{ ok: boolean; intent: TicketWaIntent }>(`/api/tickets/${id}/wa-intents/${intentId}/resolve`, {
        method: 'POST',
        body: JSON.stringify({ outcome, note }),
      }),
    onSuccess: (_data, vars) => {
      qc.invalidateQueries({ queryKey: qk.ticketWaIntents(String(vars.id)) });
    },
  });
}

export function useOpsState() {
  return useQuery({
    queryKey: qk.opsState(),
    queryFn: () => apiFetch<OpsState>('/api/ops/state'),
    refetchInterval: 10_000,
    retry: (count: number, err: any) => (err?.status === 401 || err?.status === 403 ? false : count < 2),
    refetchOnWindowFocus: false,
  });
}

/** OPS-24 — hitungan antrean Inbox untuk badge rail: percakapan yang menunggu
 *  staf (`mode = needs_human`). Endpoint sama dengan layar Inbox; kegagalan
 *  atau 503 bukan crash, badge cukup tidak tampil (bukan angka karangan). */
export function useInboxQueue() {
  return useQuery({
    queryKey: ['inboxQueue'] as const,
    queryFn: async () => {
      const value = await apiFetch<{ items?: { mode?: string }[] }>('/api/inbox/conversations');
      const items = Array.isArray(value?.items) ? value.items : [];
      return items.filter((c) => c?.mode === 'needs_human').length;
    },
    refetchInterval: 20_000,
    retry: noAuthRetry,
    refetchOnWindowFocus: false,
  });
}

// INT-14 — tipe mirror backend (unified_server_agent_routes.py)

export type AgentConfigDraft = Record<string, any>;

export type WorkflowConfig = {
  template?: 'restoran' | 'villa' | 'klinik' | 'retail' | 'kustom';
  auto_routing?: boolean;
  intents?: { faq?: boolean; reservation?: boolean; escalation?: boolean };
  timeout_seconds?: number;
  fallback?: string;
  closing?: string;
};

export type ReadinessItem = { id: string; label: string; done: boolean };

export type AgentMe = {
  tenant_id: string | null;
  name: string | null;
  status: string | null;
  draft: AgentConfigDraft;
  published: AgentConfigDraft;
  workflow: WorkflowConfig;
  provider_published_at?: string | null;
  published_at: string | null;
  dirty: boolean;
  readiness: ReadinessItem[];
  wa_status: string;
};

export type CallSource = 'elevenlabs' | 'archive';

export type CallItem = {
  call_id: string;
  started_at: string | null;
  ended_at: string | null;
  caller: string | null;
  turns: number | null;
  e2e_median_ms: number | null;
  duration_s: number | null;
  result: 'reservasi' | 'terjawab' | 'tidak_terjawab';
};

export type CallEntryCount = { entry: string; count: number };
export type CallsPage = { items: CallItem[]; total: number; limit: number; offset: number; by_entry?: CallEntryCount[]; summary?: Pick<AnalyticsSummary, 'total_panggilan' | 'terjawab'> };

export type AnalyticsSummary = {
  range: string;
  total_panggilan: number;
  terjawab: number;
  durasi_rata_rata_s: number;
  reservasi_dibuat: number;
  dialihkan: number;
  per_hari: { tanggal: string; panggilan: number; terjawab: number }[];
};

export type Integrations = {
  whatsapp: { status: string; connected: boolean };
  webrtc: { enabled: boolean };
  pos: { status: string };
  calendar: {
    status: string;
    enabled: boolean;
    calendar_id: string | null;
    draft: { enabled: boolean; calendar_id: string | null; tz_offset: string | null } | null;
  };
  webhook_url: string;
};

export function agentDraftDirty(draft: unknown, published: unknown): boolean {
  const canon = (v: unknown): string => {
    if (v === null || v === undefined) return '{}';
    if (Array.isArray(v)) return `[${v.map(canon).join(',')}]`;
    if (typeof v === 'object')
      return `{${Object.keys(v as object)
        .sort()
        .map((k) => `${JSON.stringify(k)}:${canon((v as Record<string, unknown>)[k])}`)
        .join(',')}}`;
    return JSON.stringify(v) ?? 'null';
  };
  try {
    return canon(draft) !== canon(published);
  } catch {
    return false;
  }
}

const noAuthRetry = (count: number, err: any) =>
  err?.status === 401 || err?.status === 403 ? false : count < 2;

export function useAgentMe() {
  return useQuery({
    queryKey: qk.agentMe(),
    queryFn: () => apiFetch<AgentMe>('/api/agents/me'),
    retry: noAuthRetry,
    refetchOnWindowFocus: false,
  });
}

export function useCallsList(params?: { limit?: string; offset?: string; result?: string; source?: CallSource }) {
  return useQuery({
    queryKey: qk.calls(params as Record<string, string>),
    queryFn: () => apiFetch<CallsPage>('/api/calls', { params: params as Record<string, string> }),
    retry: noAuthRetry,
    refetchOnWindowFocus: false,
  });
}

export function useAnalyticsSummary(range: '7d' | '30d' = '7d') {
  return useQuery({
    queryKey: qk.analytics(range),
    queryFn: () => apiFetch<AnalyticsSummary>('/api/analytics/summary', { params: { range } }),
    placeholderData: keepPreviousData,
    retry: noAuthRetry,
    refetchOnWindowFocus: false,
  });
}

// CH-07 dihapus (D-24): `/api/tenant/chats` tidak ada lagi; Inbox membaca
// `/api/inbox/*` (conversations, messages, status) lewat halaman Inbox.

export function useIntegrations() {
  return useQuery({
    queryKey: qk.integrations(),
    queryFn: () => apiFetch<Integrations>('/api/integrations'),
    retry: noAuthRetry,
    refetchOnWindowFocus: false,
  });
}

// INT-15 additive — konfigurasi agen (jangan ubah hooks di atas)

export type VoiceItem = {
  id: string;
  label: string;
  provider: string;
  default?: boolean;
  gender?: string | null;
  lang?: string | null;
};

export type VoicesResponse = { voices: VoiceItem[]; count: number; source: string };

// VP-06 additive — persona suara (docs/24 §3; mirror src/services/voice_personas.py)

export type PersonaLanguage = { locale: 'id' | 'en'; boost: string; quality: 'native' | 'accented' };

export type Persona = {
  id: string;
  slug: string;
  name: string;
  description: string;
  voice_id: string;
  voice_label: string;
  /** D-24 Adendum 5 Des 2026 — katalog Persona global. */
  provider?: 'elevenlabs' | 'qwen';
  scope?: 'tenant' | 'demo';
  model: string;
  gender: 'female' | 'male';
  native_locale: 'id' | 'en';
  languages: PersonaLanguage[];
  speed: number;
  volume: number;
  pitch: number;
  emotion: string;
  is_active: boolean;
  sort_order: number;
  // UI-A04 — avatar visual key (UI-A03): nullable registry id
  // (`persona-v1-NN` / `portrait-*` / `voice-neutral-v1`). Optional so legacy
  // callers that never send/read the field stay compatible; omitted = keep
  // server value.
  avatar_key?: string | null;
  // PERS-01/PERS-02 — additive relative display path from the canonical
  // avatar catalog (`personas/portraits/*.jpg` or `personas/vectors/*.svg`).
  // `avatar_key` stays the stored identity; the path only aids rendering.
  avatar_path?: string | null;
  // Opsi C 1 Nov 2026: fallback default locale (rizky/jennifer default) —
  // hapus ditolak server (422); UI memakai ini untuk badge + disable tombol.
  is_locale_default?: boolean;
};

export type PersonasResponse = { personas: Persona[] };

// UI-A04 — avatar display catalog (GET /api/persona-avatars, UI-A03).
// Safe metadata only; <img> fallback chain stays in web/lib/persona-avatar.ts.

export type PersonaAvatarOption = {
  id: string;
  label: string;
  path: string;
  version?: string;
  credit?: string;
};

export type PersonaAvatarsResponse = { avatars: PersonaAvatarOption[] };

/** Global avatar catalog for the admin editor gallery (any logged-in role). */
export function usePersonaAvatars() {
  return useQuery({
    queryKey: ['personaAvatars'] as const,
    queryFn: () => apiFetch<PersonaAvatarsResponse>('/api/persona-avatars'),
    retry: noAuthRetry,
    refetchOnWindowFocus: false,
    staleTime: 60_000,
  });
}

/** Customer and demo share the active canonical Omni catalog and query cache. */
export function usePersonas() {
  return useQuery({
    queryKey: ['personas'] as const,
    queryFn: () => apiFetch<PersonasResponse>('/api/personas'),
    select: (response) => ({ ...response, personas: getSelectablePersonas(response.personas ?? []) }),
    retry: noAuthRetry,
    refetchOnWindowFocus: false,
    staleTime: 30_000,
  });
}

/** FUP-05 — identitas satu persona (UUID/slug, TERMASUK nonaktif) via
 *  GET /api/personas/{id}. Dipakai dashboard/Uji Agen saat katalog aktif
 *  tidak menemukan published.persona_id (persona dinonaktifkan admin tetap
 *  punya identitas terbit yang sah). `enabled` dikontrol pemanggil. */
export type PersonaIdentity = {
  id: string;
  slug: string | null;
  name: string;
  description?: string | null;
  avatar_key?: string | null;
  // PERS-01/PERS-02 — additive display path (portrait JPG or vector SVG).
  avatar_path?: string | null;
  is_active: boolean;
  native_locale?: 'id' | 'en';
};

export function usePersonaIdentity(personaId: string | null | undefined, enabled: boolean) {
  return useQuery({
    queryKey: ['personaIdentity', personaId] as const,
    queryFn: () => apiFetch<PersonaIdentity>(`/api/personas/${encodeURIComponent(String(personaId))}`),
    enabled: enabled && Boolean(personaId),
    retry: noAuthRetry,
    refetchOnWindowFocus: false,
    staleTime: 30_000,
    gcTime: 60_000,
  });
}

/** Section PATCH yang diizinkan backend (PatchBody extra=forbid → field asing 422).
 *  persona_id = VP-05/VP-06 — persona suara per agen (docs/24 §3: agent_config.persona_id).
 *  language = bahasa default agen (menentukan greeting). */
export type AgentPatchSection = {
  persona_id?: string;
  language?: 'id' | 'en' | 'auto';
  address_register?: 'kak' | 'netral' | 'profesional' | 'bapak_ibu';
  persona?: string;
  greeting?: string;
  voice?: { style?: string; speed?: number; nuance?: string; voice_id?: string; fallback_voice_id?: string };
  rules?: {
    collect?: { name?: boolean; phone?: boolean; pax?: boolean };
    unsure?: string;
    human_request?: string;
    after_hours?: string;
  };
  workflow?: {
    template?: string;
    auto_routing?: boolean;
    intents?: { faq?: boolean; reservation?: boolean; escalation?: boolean };
    timeout_seconds?: number;
    fallback?: string;
    closing?: string;
  };
};

export function useVoices() {
  return useQuery({
    queryKey: ['voices'] as const,
    queryFn: () => apiFetch<VoicesResponse>('/api/voices'),
    retry: noAuthRetry,
    refetchOnWindowFocus: false,
  });
}

export function usePatchAgentConfig() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (section: AgentPatchSection) =>
      apiFetch<Partial<AgentMe> & { ok: boolean }>('/api/agents/me/config', {
        method: 'PATCH',
        body: JSON.stringify(section),
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: qk.agentMe() }),
  });
}

export async function publishAgent() {
  const receipt = await apiFetch<{
    ok: boolean; provider_synced: boolean; published_at: string; dirty: boolean; published: AgentConfigDraft;
  }>('/api/agents/me/publish', { method: 'POST' });
  // A self-hosted core ships without a realtime voice provider: the draft is
  // still published locally (`provider_synced: false`) and the receipt carries
  // published_at. Only a missing receipt means the publication did not land.
  if (!receipt.ok || !receipt.published_at) {
    throw new Error('Agent publication has not been confirmed');
  }
  return receipt;
}

export function usePublishAgent() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: publishAgent,
    onSuccess: () => qc.invalidateQueries({ queryKey: qk.agentMe() }),
  });
}

// INT-16 additive — halaman calls/integrations/settings/billing (jangan ubah hooks di atas)

export type TurnMetric = {
  turn_id?: number;
  t_user_stop?: number;
  t_stt_final?: number;
  t_llm_first?: number;
  t_tts_first?: number;
  t_audio_out?: number;
  t_e2e?: number;
};

export type CallDetail = CallItem & {
  tenant_id?: string;
  has_reservation: boolean | null;
  turn_metrics: TurnMetric[];
  has_recording: boolean;
};

export function useCallDetail(callId: string | null, source: CallSource | 'auto' = 'archive') {
  return useQuery({
    queryKey: ['callDetail', callId, source] as const,
    queryFn: () => apiFetch<CallDetail>(`/api/calls/${callId}`, { params: { source } }),
    enabled: !!callId,
    retry: noAuthRetry,
    refetchOnWindowFocus: false,
  });
}

export type BusinessSettings = {
  tenant_id: string;
  name: string | null;
  vertical: string | null;
  status: string | null;
  address: string | null;
  business_hours: string | null;
  services?: string[];
  /** LF-011: owner email notifications; a missing key means on. */
  notify_prefs?: Partial<Record<NotifyKind, boolean>>;
  /** Batch 3: "Jeda agen" — calls and chats are not answered while true. */
  agent_paused?: boolean;
  /** Batch 3: AI Inbox answers every 1:1 chat ('all') or only unsaved numbers. */
  inbox_reply_scope?: 'all' | 'unsaved';
};

export type NotifyKind = 'escalation' | 'wa_disconnected' | 'quota';

/** Field yang diizinkan PATCH /api/settings/business (di luar ini → 422). */
export type BusinessPatch = {
  name?: string;
  // B-02: taksonomi vertical = 6 use case /use-case (+ sales_meeting kompat)
  vertical?: 'villa' | 'restaurant' | 'clinic' | 'sales_meeting' | 'retail' | 'properti' | 'logistik';
  address?: string;
  business_hours?: string;
  services?: string[];
  notify_prefs?: Partial<Record<NotifyKind, boolean>>;
  /** Batch 3: "Jeda agen" — calls and chats are not answered while true. */
  agent_paused?: boolean;
  /** Batch 3: AI Inbox answers every 1:1 chat ('all') or only unsaved numbers. */
  inbox_reply_scope?: 'all' | 'unsaved';
};

// TRL-04 — kuota & status trial, satu fetch untuk banner + dashboard + paywall.

/** Mirror GET /api/billing/quota (src/unified_server_billing_routes.py).
 *  Tiga field terakhir baru sejak TRL-02 — opsional supaya bundle web yang lebih
 *  baru dari API (jeda deploy) tidak error, cukup diam. */
export type Quota = {
  remaining: number;
  raw: number;
  used_total: number;
  allocated: number;
  used_percent: number;
  grace_minutes: number;
  cutoff: boolean;
  plan_minutes: number;
  trial_ends_at?: string | null;
  tenant_status?: string | null;
  plan_code?: string | null;
};

/** Sisa menit + status trial tenant milik user. tenant_id dari useAgentMe(). */
export function useQuota() {
  const { data: me } = useAgentMe();
  const tenantId = me?.tenant_id || '';
  return useQuery({
    queryKey: ['quota', tenantId] as const,
    queryFn: () => apiFetch<Quota>('/api/billing/quota', { params: { tenant_id: tenantId } }),
    enabled: !!tenantId,
    retry: noAuthRetry,
    refetchOnWindowFocus: false,
  });
}

/** D-24 — saldo kredit terpadu siklus berjalan (`GET /api/billing/credits`).
 *  Endpoint ditulis paralel: 503/4xx/5xx bukan crash, `data` tetap `undefined`
 *  sehingga UI menampilkan keadaan "belum dapat dimuat" yang jujur. */
export function useCredits(tenantIdOverride?: string) {
  const { data: me } = useAgentMe();
  const tenantId = tenantIdOverride || me?.tenant_id || '';
  return useQuery({
    queryKey: ['credits', tenantId] as const,
    queryFn: () => fetchCredits(tenantId),
    enabled: !!tenantId,
    retry: noAuthRetry,
    refetchOnWindowFocus: false,
  });
}

/** D-24 — katalog suara kurasi ElevenLabs (`GET /api/agents/voices`). Gagal/kosong
 *  dikembalikan sebagai daftar kosong supaya layar memakai fallback jujur. */
export function useAgentVoices() {
  return useQuery({
    queryKey: ['agentVoices'] as const,
    queryFn: async () => normalizeVoices(await apiFetch<unknown>('/api/agents/voices')),
    retry: noAuthRetry,
    refetchOnWindowFocus: false,
  });
}

export function useBusinessSettings() {
  return useQuery({
    queryKey: qk.businessSettings(),
    queryFn: () => apiFetch<BusinessSettings>('/api/settings/business'),
    retry: noAuthRetry,
    refetchOnWindowFocus: false,
  });
}

export function usePatchBusinessSettings() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (patch: BusinessPatch) =>
      apiFetch<BusinessSettings & { ok: boolean }>('/api/settings/business', {
        method: 'PATCH',
        body: JSON.stringify(patch),
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: qk.businessSettings() }),
  });
}

// B-03 — kalender per-tenant: simpan draft + terbitkan sekali klik.

export type CalendarSave = {
  enabled: boolean;
  calendar_id: string;
  tz_offset: string;
};

export function useSaveCalendar() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (cfg: CalendarSave) => {
      await apiFetch<{ ok: boolean }>('/api/agents/me/config', {
        method: 'PATCH',
        body: JSON.stringify({ calendar: cfg }),
      });
      return apiFetch<{ ok: boolean; published_at: string | null }>('/api/agents/me/publish', {
        method: 'POST',
      });
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: qk.integrations() });
      qc.invalidateQueries({ queryKey: qk.agentMe() });
    },
  });
}

// Mutations

export function useUpdateTicket() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, payload }: { id: string | number; payload: { slots?: Record<string, unknown>; status?: string } }) =>
      apiFetch(`/api/tickets/${id}`, { method: 'PATCH', body: JSON.stringify(payload) }),
    onSuccess: (_data, vars) => {
      qc.invalidateQueries({ queryKey: qk.tickets() });
      qc.invalidateQueries({ queryKey: qk.ticket(String(vars.id)) });
      qc.invalidateQueries({ queryKey: qk.opsState() });
      qc.invalidateQueries({ queryKey: ['reservations'] });
    },
  });
}

export function useDeleteTicket() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string | number) => apiFetch(`/api/tickets/${id}`, { method: 'DELETE' }),
    onSuccess: () => qc.invalidateQueries({ queryKey: qk.tickets() }),
  });
}

export function useUpdateReservation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, payload }: { id: number; payload: Partial<Reservation> }) =>
      apiFetch(`/api/reservations/${id}`, { method: 'PATCH', body: JSON.stringify(payload) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: qk.reservations() }),
  });
}

export async function useSseUrl(path: string): Promise<string> {
  const base = buildApiUrl(path);
  try {
    const { getSupabase } = await import('./supabase');
    const { data } = await getSupabase().auth.getSession();
    const token = data.session?.access_token;
    if (!token) return base;
    const sep = base.includes('?') ? '&' : '?';
    return `${base}${sep}token=${token}`;
  } catch {
    return base;
  }
}

export function useSseUrlSync(path: string): string {
  return buildApiUrl(path);
}

// C-ADMIN — admin demo traffic & analytics (halaman /admin/traffic)
// Kontrak backend: src/unified_server_agent_routes.py /api/admin/demo/* (guard _require_admin).

export type DemoTrafficSummary = {
  days: number;
  total_sessions: number;
  completed: number;
  active: number;
  errors: number;
  avg_turns: number;
  avg_duration: number;
  by_context: Record<string, number>;
  by_device: Record<string, number>;
  funnel: { pv_total: number; pv_sessions: number; demo_started: number; demo_30s: number; pct_demo: number };
};

export type DemoFunnelDay = { date: string; page_views: number; demo_started: number; completed: number };

export type DemoTraffic = {
  summary: DemoTrafficSummary;
  funnel_daily: DemoFunnelDay[];
  top_pages: { path: string; views: number; uniques: number }[];
};

export type DemoSessionRow = {
  id: string;
  started_at: string;
  ended_at: string | null;
  context: string | null;
  locale: string | null;
  device_class: string | null;
  ip_hash: string | null;
  turn_count: number | null;
  duration_sec: number | null;
  status: string;
};

export type DemoSessionsPage = { rows: DemoSessionRow[]; total: number; limit?: number; offset?: number };

export type DemoSessionEvent = {
  id?: number;
  session_id: string | null;
  session_key: string | null;
  ts: string;
  event_type: string;
  detail: string | null;
  turn_index: number | null;
};

export type DemoSessionDetail = { session: DemoSessionRow | null; events: DemoSessionEvent[] };

/** Admin reads keep JWT + no-store, using the configured deployment API.
 *  An empty API base preserves the local session's same-origin rewrites. */
async function adminFetch<T>(path: string, params?: Record<string, string | undefined>): Promise<T> {
  const url = buildApiUrl(path, params);
  const { getSupabase } = await import('./supabase');
  const { data } = await getSupabase().auth.getSession();
  const token = data.session?.access_token;
  const headers: Record<string, string> = { 'Content-Type': 'application/json' };
  if (token) headers['Authorization'] = `Bearer ${token}`;
  const res = await fetch(url, { headers, cache: 'no-store' });
  if (!res.ok) {
    let detail = '';
    try {
      detail = (await res.text()).slice(0, 300);
    } catch {}
    const err = new Error(detail ? `HTTP ${res.status} — ${detail}` : `HTTP ${res.status}`) as Error & { status: number };
    err.status = res.status;
    throw err;
  }
  return (await res.json()) as T;
}

export function useAdminDemoTraffic(days: '7' | '30' = '7') {
  return useQuery({
    queryKey: qk.adminTraffic(days),
    queryFn: () => adminFetch<DemoTraffic>('/api/admin/demo/traffic', { days }),
    retry: noAuthRetry,
    refetchOnWindowFocus: false,
  });
}

export function useAdminDemoSessions(params?: { limit?: string; offset?: string; date_from?: string; date_to?: string; status?: string }) {
  return useQuery({
    queryKey: qk.adminDemoSessions(params as Record<string, string>),
    queryFn: () => adminFetch<DemoSessionsPage>('/api/admin/demo/sessions', params as Record<string, string>),
    retry: noAuthRetry,
    refetchOnWindowFocus: false,
    placeholderData: (prev) => prev,
  });
}

export function useAdminDemoSessionDetail(id: string | null) {
  return useQuery({
    queryKey: qk.adminDemoSession(id || ''),
    queryFn: () => adminFetch<DemoSessionDetail>(`/api/admin/demo/sessions/${id}`),
    enabled: !!id,
    retry: noAuthRetry,
    refetchOnWindowFocus: false,
  });
}

export type { PolicyMetadata, PolicySource, AcknowledgedSnapshot, PolicyFailure, PolicyRead } from './policy';
export type { PolicyResult } from './policy';
export { POLICY_DEFAULT, fetchPolicy, isPolicyMetadata, policyFailureMessage, policyStatusLabel, readPolicy } from './policy';

export type PolicyState = import('./policy').PolicyResult & { failure: import('./policy').PolicyFailure | null };

async function fetchPolicyState(): Promise<PolicyState> {
  const { readPolicy: read, POLICY_DEFAULT: def } = await import('./policy');
  const readRes = await read();
  if (readRes.ok) return { ...readRes.result, failure: null };
  const err = new Error('policy unavailable') as Error & { policyFailure: import('./policy').PolicyFailure };
  err.policyFailure = readRes.failure;
  throw err;
}

export function usePolicy() {
  const queryClient = useQueryClient();
  const query = useQuery({
    queryKey: ['policy'] as const,
    queryFn: fetchPolicyState,
    retry: noAuthRetry,
    refetchOnWindowFocus: false,
    staleTime: 60_000,
  });
  // UIF03-RECOVERY: force a fresh read even inside staleTime — used after a
  // failed consent write so the card shows the policy that actually blocked.
  const refetchFresh = async () => {
    await queryClient.invalidateQueries({ queryKey: ['policy'] });
    return query.refetch();
  };
  return { ...query, refetch: refetchFresh };
}

// UI-A07 — admin tenants server query contract (GET /control/v1/admin/tenants).
// Mirror src/control_plane/admin.py: name-only search, status/vertical filter,
// sort+order (+ deterministic id tiebreak server-side), offset paging, filtered
// total. Backward-compatible: `tenants` present on old servers; total/limit/
// offset/sort/order only on new. Do NOT touch persona/avatar blocks above.

export type AdminTenantRow = {
  id: string;
  name: string;
  vertical: string;
  status: string;
  plan_code: string | null;
  minutes_used: number;
  created_at: string;
};

export type AdminTenantsParams = {
  limit?: string;
  offset?: string;
  q?: string;
  status?: string;
  vertical?: string;
  sort?: string;
  order?: string;
};

export type AdminTenantsPage = {
  tenants: AdminTenantRow[];
  total: number;
  limit: number;
  offset: number;
  sort?: string;
  order?: string;
};

/** Server-paged/filtered/sorted tenant list — UI-A08 list page consumes this.
 *  keepPreviousData agar baris halaman lama tetap tampil saat
 *  limit/offset/sort berubah (tanpa itu query key baru = isLoading murni
 *  dan daftar berkedip ke empty state walau respons 200 berisi rows). */
export function useAdminTenants(params: AdminTenantsParams = {}) {
  return useQuery({
    queryKey: ['adminTenants', params] as const,
    queryFn: () => adminFetch<AdminTenantsPage>('/control/v1/admin/tenants', params),
    retry: noAuthRetry,
    refetchOnWindowFocus: false,
    placeholderData: (prev) => prev,
    staleTime: 15_000,
  });
}

/** Server CSV export (all-filtered or selected ids, same API/predicates as list). */
export async function downloadAdminTenantsCsv(params: AdminTenantsParams & { ids?: string }): Promise<void> {
  const url = buildApiUrl('/control/v1/admin/tenants/export.csv', params);
  const { getSupabase } = await import('./supabase');
  const { data } = await getSupabase().auth.getSession();
  const token = data.session?.access_token;
  const headers: Record<string, string> = {};
  if (token) headers['Authorization'] = `Bearer ${token}`;
  const res = await fetch(url, { headers, cache: 'no-store' });
  if (!res.ok) {
    const err = new Error(`HTTP ${res.status}`) as Error & { status: number };
    err.status = res.status;
    throw err;
  }
  const blob = await res.blob();
  const truncated = res.headers.get('X-Export-Truncated') === 'true';
  const total = res.headers.get('X-Export-Total-Matching');
  const rows = res.headers.get('X-Exported-Rows');
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = `tenants-export-${new Date().toISOString().slice(0, 10)}.csv`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  if (truncated) {
    // Explicit truncation notice (v3.0 §5: export covers all filtered results).
    alert(`Diekspor ${rows} dari ${total} tenant yang cocok — persempit filter atau ekspor per pilihan ID.`);
  }
}

/** Name-pattern TEST indication — client-side heuristic, NOT a DB fact
 *  (public.tenants has no is_test column; server never hides these rows).
 *  Active tenants always count as operational. */
export const ADMIN_TEST_NAME_RE = /test|setup villa|^villa a$|^b villa$|usage-/i;

export function isAdminTestIndication(t: Pick<AdminTenantRow, 'name' | 'status'>): boolean {
  if (t.status.toLowerCase() === 'active') return false;
  return ADMIN_TEST_NAME_RE.test(t.name);
}

// UI-A09 — admin overview + ops (read-only contracts, honest period/source).
// Mirror src/control_plane/admin.py::admin_overview
// (all-tenant counts, latest-20 containers, usage total/30d, paid invoices
// ALL-TIME) and src/unified_server_ops_routes.py::admin_ops
// ({file: nullable cron snapshot + live 24h summary}). Do NOT touch
// persona/avatar/tenant blocks above.

export type AdminOverview = {
  tenants: { total: number; by_status: Record<string, number> };
  containers: {
    by_state: Record<string, number>;
    rows: { name: string; state: string; port: string | number; last_heartbeat_at: string | null }[];
  };
  usage: { minutes_total: number; minutes_30d: number };
  invoices: { paid_count: number; paid_amount_idr: number };
};

// /api/metrics = local-process SQLite stats, NOT platform-wide (verified
// src/unified_server_ops_routes.py:243 — `range` accepted but no date/tenant
// filter in SQL). tool_success_rate = non-escalated ticket share,
// halusinasi_count = escalated tickets. UI labels MUST say so.
export type AdminLocalMetrics = {
  total_calls: number;
  t_e2e_p50: number;
  t_e2e_p95: number;
  tool_success_rate?: number;
  halusinasi_count?: number;
};

export function useAdminOverview() {
  return useQuery({
    queryKey: ['adminOverview'] as const,
    queryFn: () => adminFetch<AdminOverview>('/control/v1/admin/overview'),
    retry: noAuthRetry,
    refetchOnWindowFocus: false,
    staleTime: 30_000,
  });
}

export function useAdminLocalMetrics() {
  return useQuery({
    queryKey: ['adminLocalMetrics'] as const,
    // Shared admin routing uses the configured API (local rewrites when empty).
    queryFn: () => adminFetch<AdminLocalMetrics>('/api/metrics'),
    retry: noAuthRetry,
    refetchOnWindowFocus: false,
    staleTime: 30_000,
  });
}

// Real ops alert kinds — D-24: kredit terpadu (usage/credit guardrail) dan tagihan.
// Nama prototipe lama (wa_stale/awaiting_qr) sudah tidak berlaku; kind yang tidak
// dikenal ditampilkan apa adanya dengan status "belum dikenal", bukan ditebak.
export const ADMIN_OPS_REAL_KINDS = [
  'usage_24h',
  'ai_paused_quota',
  'invoice_failed',
  'invoice_expired',
  'invoice_overdue',
] as const;

export const ADMIN_OPS_PROTOTYPE_KIND_MAP: Record<string, string> = {
  quota: 'usage_24h',
};

export type AdminOpsAlert = {
  kind: string;
  tenant_id?: string | null;
  tenant_name?: string | null;
  detail: string;
  severity: string;
};

export type AdminOpsSnapshot = {
  generated_at: string;
  alerts: AdminOpsAlert[];
  summary: {
    tenants?: number;
    tenants_active?: number;
    usage_24h_total?: number;
    usage_24h_total_minutes?: number;
    alerts_total?: number;
    by_severity?: Record<string, number>;
  };
};

export type AdminOpsLiveTenant = {
  tenant_id: string;
  name: string | null;
  minutes: number;
  plan_code: string | null;
  minutes_quota: number | null;
  percent: number | null;
};

export type AdminOps = {
  file: AdminOpsSnapshot | null;
  live: {
    tenants: number;
    tenants_active: number;
    usage_24h_total: number;
    usage_24h_total_minutes: number;
    per_tenant: AdminOpsLiveTenant[];
  };
};

export function useAdminOps() {
  return useQuery({
    queryKey: ['adminOps'] as const,
    queryFn: () => adminFetch<AdminOps>('/api/admin/ops'),
    retry: noAuthRetry,
    refetchOnWindowFocus: false,
    staleTime: 15_000,
  });
}

// LF-098 — Log Aktivitas. Mirror src/audit.py GET /api/audit: newest first,
// paging by next_before; categories are the backend contract (never translated).

export const AUDIT_CATEGORIES = ['reservations', 'inbox', 'agent', 'knowledge', 'settings', 'billing', 'account'] as const;
export type AuditCategory = (typeof AUDIT_CATEGORIES)[number];

export type AuditEvent = {
  id: string;
  created_at: string;
  /** Selalu pemilik bisnis (server hanya mencatat pemilik); null bila email tidak ada di sesi. */
  actor_email: string | null;
  action: string;
  /** "ticket:12", "template:3", "document:<uuid>", "invoice:<uuid>" … */
  target: string | null;
  /** Hanya field non-pribadi yang di-whitelist server. */
  detail: Record<string, unknown>;
};

export type AuditPage = { events: AuditEvent[]; next_before: string | null };

export function useAuditEvents(category?: AuditCategory) {
  return useInfiniteQuery({
    queryKey: qk.audit(category),
    queryFn: ({ pageParam }) =>
      apiFetch<AuditPage>('/api/audit', { params: { limit: '50', category, before: pageParam } }),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => last.next_before ?? undefined,
    retry: noAuthRetry,
    refetchOnWindowFocus: false,
  });
}
