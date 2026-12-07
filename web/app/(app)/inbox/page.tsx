'use client';

import { PromiseReplySetup, ThreadPromiseLinks } from '@/components/operations/ticket-promise';

import { SetupEmptyState } from '@/components/dashboard/setup-empty-state';
import { Suspense, useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { useMutation, useQuery, useQueryClient, type UseMutationResult, type UseQueryResult } from '@tanstack/react-query';
import { toast } from 'sonner';
import { AlertTriangle, ArrowLeft, Download, Info, MessageSquare, RefreshCw, Search } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Switch } from '@/components/ui/switch';
import { Textarea } from '@/components/ui/textarea';
import { StatusBadge } from '@/components/vn/status-badge';
import { ConsoleEmptyIllustration } from '@/components/vn/console-state';
import { ApiError, apiFetch } from '@/lib/api';
import { useActivation } from '@/lib/dashboard/use-activation';
import { csvDateTime, useCsvExport, zonedHeader } from '@/lib/csv';
import { getSupabase } from '@/lib/supabase';
import { useBusinessSettings, useTicket, useUpdateTicket } from '@/lib/queries';
import { fetchTeamSelf } from '@/lib/team';
import { ConsentDialog } from '@/components/consent/consent-dialog';
import { useWaStatus } from '@/lib/use-wa-status';
import { useT } from '@/lib/i18n/use-t';
import { useFmt } from '@/lib/i18n/use-fmt';
import type { ChatsDict } from '@/lib/i18n/dictionaries/chats.id';

type Mode = 'ai' | 'needs_human' | 'human';
type Listener = 'active' | 'paused_call' | 'detached' | 'stale' | 'unknown';
type Capabilities = { ready: boolean; whatsapp_status?: 'connected' | 'disconnected' | 'unknown'; reason?: string; identity_configured?: boolean; identity_mode?: string; history_complete: boolean; can_change_mode: boolean; can_reconcile?: boolean; media_policy?: string; listener_status?: Listener; listener_seen_at?: string | null };
type Handoff = { reason: string; ticket_id: number; ticket_status?: string | null; created_at?: string | null };
type Conversation = { conversation_id: string; title?: string | null; key_kind?: 'name' | 'number' | null; mode: Mode; generation: number; updated_at: string; last_message?: string | null; last_message_at?: string | null; last_sender?: 'customer' | 'ai' | 'human' | null; handoff?: Handoff | null; ai_disabled?: boolean; opt_out?: boolean; ambiguous?: boolean };
type DispatchStatus = 'pending' | 'cancelled' | 'unknown' | 'sent' | 'failed';
type Message = { message_id: string; content: string; created_at: string; direction: 'incoming' | 'outgoing'; sender?: 'customer' | 'ai' | 'human'; kind?: string; dispatch_status?: DispatchStatus | null; provider_receipt?: 'accepted' | 'delivered' | 'read'; matches_outgoing?: boolean; call_id?: string | null };
type Related = { call_id: string; kind: string; dispatch_status: string; created_at: string };
type ListResponse = { items: Conversation[]; complete: boolean };
type MessageResponse = { items: Message[]; complete: boolean; related_requests?: Related[] };
type PendingUnknownItem = { conversation_id: string; message_id: string; content: string; kind: string; title?: string | null; created_at: string };
type PendingUnknown = { items: PendingUnknownItem[]; summary: { unknown: number } };

// Bentuk respons divalidasi penuh. complete=false = server hanya mengirim 100 terbaru:
// ditampilkan apa adanya dengan catatan jujur, bukan sebagai error.
function validList(value: ListResponse): boolean {
  return typeof value?.complete === 'boolean' && Array.isArray(value.items) && value.items.every((x) => x && typeof x.conversation_id === 'string' && !!x.conversation_id && ['ai', 'human', 'needs_human'].includes(x.mode) && Number.isInteger(x.generation) && typeof x.updated_at === 'string' && !Number.isNaN(Date.parse(x.updated_at)) && (x.title == null || typeof x.title === 'string') && (x.last_message == null || typeof x.last_message === 'string') && (x.handoff == null || (typeof x.handoff.reason === 'string' && Number.isInteger(x.handoff.ticket_id))));
}
function validMessages(value: MessageResponse): boolean {
  return typeof value?.complete === 'boolean' && Array.isArray(value.items) && value.items.every((x) => x && typeof x.message_id === 'string' && typeof x.content === 'string' && typeof x.created_at === 'string' && !Number.isNaN(Date.parse(x.created_at)) && ['incoming', 'outgoing'].includes(x.direction) && (x.sender == null || ['customer', 'ai', 'human'].includes(x.sender)) && (x.direction === 'incoming' ? x.dispatch_status == null : ['pending', 'cancelled', 'unknown', 'sent', 'failed'].includes(x.dispatch_status ?? '')));
}

type Copy = ChatsDict;

type AuthIdentity = { userId: string; accessToken: string };
type AuthHeader = { Authorization: string };

function phone(id: string): string {
  const d = id.replace(/\D/g, '');
  if (d.startsWith('62') && d.length >= 10) return `+62 ${d.slice(2, 5)}-${d.slice(5, 9)}-${d.slice(9)}`;
  return d ? `+${d}` : id;
}
/** Label tersimpan terpisah dari nomor terverifikasi; kunci name: hanya data lama. */
const isSaved = (c: Conversation) => c.key_kind === 'name' || c.conversation_id.startsWith('name:');
/** Judul chat WhatsApp; bila belum ada, nomor terformat atau nama dari kunci. */
function nameOf(c: Conversation) {
  const title = c.title?.trim();
  if (title && title !== c.conversation_id) return title;
  return c.conversation_id.startsWith('name:') ? c.conversation_id.slice(5) : phone(c.conversation_id);
}
/** Filter chip + pencarian (judul, pesan terakhir, digit nomor) — sama untuk daftar dan CSV. */
function matchesConversation(item: Conversation, filter: string, q: string): boolean {
  const digits = q.replace(/\D/g, '');
  return (filter === 'all' || item.mode === filter)
    && (!q || [nameOf(item), item.last_message].some((v) => v?.toLocaleLowerCase().includes(q)) || (!!digits && item.conversation_id.includes(digits)));
}
function initials(c: Conversation) {
  if (!isSaved(c)) return c.conversation_id.replace(/\D/g, '').slice(-2) || '#';
  // Array.from: emoji di awal kata tidak terpotong setengah.
  return nameOf(c).split(/\s+/).slice(0, 2).map((w) => Array.from(w)[0] ?? '').join('').toUpperCase();
}
/** Kode status balasan → kalimat bisnis; selain 409/422/503/404 hasilnya belum pasti (koneksi/server). */
function replyError(e: unknown, c: Copy): string {
  const x = c.composer.errors;
  const status = e instanceof ApiError ? e.status : 0;
  if (e instanceof ApiError && e.detail.includes('idempotency_key_conflict')) return x.alreadyQueued;
  return status === 409 ? x.notVerified : status === 422 ? x.empty : status === 503 ? x.unavailable : status === 404 ? x.notAvailable : x.other;
}

export default function InboxPage() {
  const [identity, setIdentity] = useState<AuthIdentity | null>(null);
  useEffect(() => {
    let active = true;
    let changes = 0;
    const auth = getSupabase().auth;
    const apply = (session: { user?: { id?: string }; access_token?: string } | null) => {
      if (!active) return;
      const userId = session?.user?.id;
      const accessToken = session?.access_token;
      setIdentity(userId && accessToken ? { userId, accessToken } : null);
    };
    const { data } = auth.onAuthStateChange((_event, session) => { changes += 1; apply(session); });
    void auth.getSession().then(({ data: initial }) => { if (changes === 0) apply(initial.session); }).catch(() => { if (changes === 0) apply(null); });
    return () => { active = false; data.subscription.unsubscribe(); };
  }, []);
  // Keyed subtree clears selection, filters, notices and pending mutations on account switch.
  return identity ? <Suspense fallback={null}><InboxWorkspace key={identity.userId} identity={identity} /></Suspense> : null;
}

function InboxWorkspace({ identity }: { identity: AuthIdentity }) {
  const { t } = useT();
  const team = useQuery({ queryKey: ['team-self'], queryFn: fetchTeamSelf, retry: false });
  if (team.data?.actor?.role === 'staff') return <OperationalInbox identity={identity} owner={false} />;
  if (team.data?.actor?.role === 'owner') return <OwnerInbox identity={identity} />;
  return <p role="status">{team.isPending ? t.common.shell.loading : t.common.httpError.forbidden}</p>;
}

function OwnerInbox({ identity }: { identity: AuthIdentity }) {
  const { setup, loading } = useActivation();
  const { t } = useT();
  const { waStatus } = useWaStatus();
  const business = useBusinessSettings().data;
  if (setup) return <SetupEmptyState kind="inbox" pageTitle={t.common.nav.items.inbox} />;
  return <OperationalInbox identity={identity} owner ownerWa={waStatus} setupLoading={loading} business={business} />;
}

function OperationalInbox({ identity, owner, ownerWa, setupLoading = false, business }: {
  identity: AuthIdentity;
  owner: boolean;
  ownerWa?: string;
  setupLoading?: boolean;
  business?: ReturnType<typeof useBusinessSettings>['data'];
}) {
  const { t, locale } = useT();
  const en = locale === 'en';
  // Plan name, never the raw database code ('pro' → 'Pro'); 'trial' has no pricing tier.
  const planLabel = (code: string | null) =>
    code === 'trial' ? 'Trial' : t.pricing.tiers.find((x) => x.code === code)?.tier ?? '';
  const c: Copy = t.chats;
  const fmt = useFmt();
  const sp = useSearchParams();
  const client = useQueryClient();
  const auth = { Authorization: `Bearer ${identity.accessToken}` };
  const [query, setQuery] = useState('');
  const [filter, setFilter] = useState<string | null>(null);
  const [notice, setNotice] = useState('');
  const [consentOpen, setConsentOpen] = useState(false);
  // Draf balasan per percakapan di level ini: tidak hilang saat pindah percakapan atau
  // saat status Inbox sesaat gagal dimuat (thread dilepas lalu dipasang lagi).
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  // Percakapan terpilih = state lokal (awal dari ?c=), dicerminkan ke URL agar
  // reload/tautan Reservasi membuka thread yang sama.
  const [selectedId, setSelectedId] = useState<string | null>(() => sp.get('c'));
  const select = (id: string | null) => {
    setNotice('');
    setSelectedId(id);
    window.history.replaceState(null, '', id ? `/inbox?c=${encodeURIComponent(id)}` : '/inbox');
  };
  const paused = business?.agent_paused === true;
  const savedOnly = business?.inbox_reply_scope === 'unsaved';

  const capability = useQuery({ queryKey: ['inbox-capabilities', identity.userId], queryFn: () => apiFetch<Capabilities>('/api/inbox/capabilities', { headers: auth }), retry: false, refetchInterval: 10000 });
  const official = capability.data?.identity_mode === 'official';
  const pendingUnknown = useQuery({ queryKey: ['inbox-pending-unknown', identity.userId], queryFn: async () => {
    const value = await apiFetch<PendingUnknown>('/api/inbox/pending-unknown', { headers: auth });
    if (!Array.isArray(value?.items)) throw new Error('Invalid pending list');
    return value;
  }, enabled: owner && capability.data?.ready === true && capability.data?.history_complete === true && capability.data?.can_reconcile === true, retry: false, refetchInterval: 15000 });
  const status = useQuery({ queryKey: ['inbox-plan-status', identity.userId], queryFn: async ({ signal }) => {
    const value = await apiFetch<unknown>('/api/inbox/status', { signal, headers: auth });
    const item = (value && typeof value === 'object' ? value : {}) as Record<string, unknown>;
    if (typeof item.plan_entitled !== 'boolean') throw new Error('Invalid plan status');
    return { plan_entitled: item.plan_entitled, plan_code: typeof item.plan_code === 'string' && item.plan_code ? item.plan_code : null, consent_accepted: item.consent_accepted === true };
  }, enabled: owner, retry: false, refetchInterval: 30000 });
  const ready = !capability.isError && capability.data?.ready === true && capability.data?.history_complete === true;
  const conversations = useQuery({ queryKey: ['inbox-conversations', identity.userId], queryFn: async () => {
    const value = await apiFetch<ListResponse>('/api/inbox/conversations', { headers: auth });
    if (!validList(value)) throw new Error('Invalid conversation list');
    return value;
  }, enabled: ready, retry: false, refetchInterval: 10000 });
  const items = conversations.data?.items ?? [];
  const partial = conversations.data?.complete === false;
  const counts: Record<string, number> = { all: items.length, needs_human: 0, human: 0, ai: 0 };
  for (const item of items) counts[item.mode] += 1;
  const activeFilter = filter ?? (counts.needs_human ? 'needs_human' : 'all');
  const q = query.trim().toLocaleLowerCase();
  const shown = items
    .filter((item) => matchesConversation(item, activeFilter, q))
    .sort((a, b) => Number(b.mode === 'needs_human') - Number(a.mode === 'needs_human'));
  const selected = items.find((item) => item.conversation_id === selectedId);

  // CSV = daftar percakapan sesuai chip + pencarian saat klik, data segar (≤100 terbaru, tanpa
  // paging di API; complete=false → pemberitahuan "hanya N terbaru"). Sengaja TANPA isi pesan
  // (last_message): CSV keluar dari kendali persetujuan/pencabutan AI Inbox, dan satu
  // cuplikan terakhir bukan catatan percakapan. Jumlah pesan tidak tersedia di API daftar.
  const exportCsv = useCsvExport('inbox', async (signal) => {
    const value = await apiFetch<ListResponse>('/api/inbox/conversations', { headers: auth, signal });
    if (!validList(value)) throw new Error('Invalid conversation list');
    const k = c.csv;
    return {
      header: [k.number, k.name, zonedHeader(k.lastActivity), k.status],
      rows: value.items.filter((item) => matchesConversation(item, activeFilter, q)).map((item) => [
        isSaved(item) ? '' : phone(item.conversation_id),
        isSaved(item) ? nameOf(item) : '',
        csvDateTime(item.last_message_at ?? item.updated_at),
        c.mode[item.mode],
      ]),
      capped: value.complete ? undefined : value.items.length,
    };
  });

  const messages = useQuery({ queryKey: ['inbox-messages', identity.userId, selectedId], queryFn: async () => {
    const value = await apiFetch<MessageResponse>('/api/inbox/messages', { params: { conversation_id: selectedId ?? undefined, include_team: '1' }, headers: auth });
    if (!validMessages(value)) throw new Error('Invalid message history');
    return value;
  }, enabled: ready && !!selected && !conversations.isError, retry: false, refetchInterval: 10000 });

  const changeMode = useMutation({ mutationFn: async (mode: 'ai' | 'human') => {
    if (!selected) throw new Error('No conversation');
    const result = await apiFetch<Conversation>('/api/inbox/mode', { method: 'POST', headers: auth, body: JSON.stringify({ conversation_id: selected.conversation_id, mode, expected_generation: selected.generation }) });
    if (result?.conversation_id !== selected.conversation_id || result.mode !== mode || !Number.isInteger(result.generation) || result.generation <= selected.generation) throw new Error('Unconfirmed mode change');
    return result;
  }, onSuccess: async (result) => { setNotice(result.mode === 'human' ? c.tookOver : c.resumed); await client.invalidateQueries({ queryKey: ['inbox-conversations', identity.userId] }); },
  onError: () => { setNotice(c.failed); void client.invalidateQueries({ queryKey: ['inbox-conversations', identity.userId] }); } });
  const reconcileItem = useMutation({ mutationFn: async ({ item, outcome }: { item: PendingUnknownItem; outcome: 'sent' | 'cancelled' }) => {
    const value = await apiFetch<{ status: string }>('/api/inbox/reconcile', { method: 'POST', headers: auth,
      body: JSON.stringify({ conversation_id: item.conversation_id, message_id: item.message_id, outcome }) });
    if (value?.status !== outcome) throw new Error('Unconfirmed review');
  }, onSuccess: async () => { await Promise.all([
    client.invalidateQueries({ queryKey: ['inbox-pending-unknown', identity.userId] }),
    client.invalidateQueries({ queryKey: ['inbox-messages', identity.userId] }),
    client.invalidateQueries({ queryKey: ['inbox-conversations', identity.userId] }),
  ]); }, onError: () => toast.error(c.unknownQueue.error) });
  const reconcile = useMutation({ mutationFn: async ({ message, outcome }: { message: Message; outcome: 'sent' | 'cancelled' }) => {
    if (!selected || !message.message_id.startsWith('out:') || message.dispatch_status !== 'unknown') throw new Error('Message unavailable');
    const result = await apiFetch<{ status: string }>('/api/inbox/reconcile', { method: 'POST', headers: auth, body: JSON.stringify({ conversation_id: selected.conversation_id, message_id: message.message_id.slice(4), outcome }) });
    if (result?.status !== outcome) throw new Error('Unconfirmed review');
  }, onSuccess: async () => { setNotice(c.rec.success); await client.invalidateQueries({ queryKey: ['inbox-messages', identity.userId] }); },
  onError: () => { setNotice(c.rec.error); void client.invalidateQueries({ queryKey: ['inbox-messages', identity.userId] }); } });

  const waStatus = ownerWa ?? (capability.data?.whatsapp_status === 'connected' ? 'logged_in'
    : capability.data?.whatsapp_status === 'disconnected' ? 'offline' : 'unknown');
  const listener = capability.data?.listener_status;
  const healthAlert = !official && waStatus === 'offline' ? { title: c.health.waOff, body: '' }
    : !official && waStatus === 'qr_pending' ? { title: c.health.waQr, body: '' }
    : ready && (listener === 'stale' || listener === 'unknown' || listener === 'detached') ? { title: c.health.staleTitle, body: capability.data?.listener_seen_at && listener !== 'unknown' ? c.health.stale.replace('{t}', fmt.dateTime(capability.data.listener_seen_at)) : c.health.staleUnknown }
    : null;
  const plan = owner ? status.data : undefined;
  // Alasan Inbox tertutup diambil dari status paket/persetujuan nyata; tanpa data itu tidak ditebak.
  const why = !plan ? 'default' : !plan.plan_entitled ? 'plan' : !plan.consent_accepted ? 'consent' : 'default';
  const channelReason = capability.data?.reason;
  const readinessFailed = channelReason === 'store_unavailable' || channelReason === 'credential_storage_unavailable';
  const showSetupIllustration = !setupLoading && !readinessFailed && !conversations.isError && items.length === 0 && (
    channelReason === 'channel_unbound' || capability.data?.whatsapp_status === 'disconnected' || why === 'consent'
  );
  const showEmptyIllustration = !setupLoading && conversations.data?.complete === true
    && items.length === 0 && activeFilter === 'all' && !q;



  return (
    <div className="flex flex-col gap-3">
      {!healthAlert && capability.data?.identity_configured === true && (
        <div className="flex flex-wrap items-center justify-between gap-2 px-0.5">
          <p className="text-xs text-muted-foreground">
            {en
              ? 'Customer conversations handled by the agent and your team.'
              : 'Percakapan pelanggan yang ditangani agen dan tim Anda.'}
          </p>
          <p className="hidden flex-wrap items-center gap-x-2 text-xs text-muted-foreground lg:flex" aria-live="polite" data-testid="inbox-health">
            <span>{listener === 'paused_call' ? c.health.paused : (official || waStatus === 'logged_in') && ready && listener === 'active' ? c.health.ok : ''}</span>
            {plan && <span>{plan.plan_entitled ? `${c.plan.replace('{p}', planLabel(plan.plan_code))}, ${plan.consent_accepted ? c.consentOk : c.consentMissing}` : c.planMissing.replace('{p}', planLabel(plan.plan_code ?? 'trial'))}</span>}
            {plan && !plan.consent_accepted && (
              <button type="button" className="inline-flex min-h-11 items-center font-medium text-primary underline underline-offset-4 [@media(pointer:fine)]:min-h-0" onClick={() => setConsentOpen(true)} disabled={!business?.tenant_id}>
                {c.manage}
              </button>
            )}
          </p>
        </div>
      )}


      {ready && capability.data?.media_policy === 'handoff' && (
        <p className="flex items-start gap-2 rounded-xl border bg-white px-4 py-3 text-xs leading-relaxed text-muted-foreground" data-testid="inbox-media-policy">
          <Info className="mt-0.5 size-3.5 shrink-0" aria-hidden />{c.media.note}
        </p>
      )}

      {owner && ready && pendingUnknown.data && pendingUnknown.data.items.length > 0 && (
        <section className="rounded-xl border border-warning-solid/30 bg-warning-soft px-4 py-3.5 text-sm" data-testid="inbox-unknown-queue">
          <p>
            <strong className="font-medium text-warning">{c.unknownQueue.title.replace('{n}', String(pendingUnknown.data.items.length))}</strong>{' '}
            {c.unknownQueue.body}
          </p>
          <ul className="mt-3 space-y-2">
            {pendingUnknown.data.items.slice(0, 3).map((item) => (
              <li key={item.message_id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-white/70 px-3 py-2">
                <span className="min-w-0 flex-1 truncate text-xs">{item.title ? `${item.title}: ` : ''}{item.content}</span>
                <span className="flex gap-1.5">
                  <Button size="sm" variant="outline" className="min-h-11 [@media(pointer:fine)]:h-9 [@media(pointer:fine)]:min-h-0" disabled={reconcileItem.isPending} onClick={() => reconcileItem.mutate({ item, outcome: 'sent' })}>{c.unknownQueue.sent}</Button>
                  <Button size="sm" variant="ghost" className="min-h-11 [@media(pointer:fine)]:h-9 [@media(pointer:fine)]:min-h-0" disabled={reconcileItem.isPending} onClick={() => reconcileItem.mutate({ item, outcome: 'cancelled' })}>{c.unknownQueue.cancelled}</Button>
                </span>
              </li>
            ))}
          </ul>
          {pendingUnknown.data.items.length > 3 && (
            <p className="mt-2 text-xs text-muted-foreground">{c.unknownQueue.more.replace('{n}', String(pendingUnknown.data.items.length - 3))}</p>
          )}
        </section>
      )}

      {ready && capability.data?.identity_configured !== true && (
        <div role="alert" className="rounded-xl border border-warning-solid/30 bg-warning-soft px-4 py-3 text-sm" data-testid="inbox-identity-alert">
          <strong className="font-medium">{c.health.identityTitle}</strong>{' '}{c.health.identityBody}
        </div>
      )}

      {healthAlert && (
        <div role="alert" className="flex gap-2.5 rounded-xl border border-warning-solid/30 bg-warning-soft px-4 py-3 text-sm" data-testid="inbox-health-alert">
          <AlertTriangle className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden />
          <p className="min-w-0">
            <strong className="font-medium text-warning">{healthAlert.title}</strong>
            {healthAlert.body && <> {healthAlert.body}</>}
            {waStatus === 'logged_in' && <span className="text-muted-foreground"> {c.health.staleStep}</span>}{' '}
            {owner && <Link className="inline-flex min-h-11 items-center font-medium text-primary underline underline-offset-4 [@media(pointer:fine)]:min-h-0" href={official ? '/integrations' : '/connect'}>{official ? t.common.nav.items.integrations : c.health.reconnect}</Link>}
          </p>
        </div>
      )}

      {ready && paused && (
        <p role="status" className="flex items-start gap-2 rounded-xl border bg-white px-4 py-3 text-sm" data-testid="inbox-agent-paused">
          <Info className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />{c.agentPaused}
        </p>
      )}

      {capability.isPending ? (
        <p role="status" className="rounded-xl border bg-white p-6 text-sm">{c.loading}</p>
      ) : capability.isError ? (
        <div role="alert" className="rounded-xl border bg-white p-6">
          <p>{c.error}</p>
          <Button variant="outline" className="mt-3 min-h-11" onClick={() => capability.refetch()}><RefreshCw aria-hidden />{c.retry}</Button>
        </div>
      ) : !ready ? (
        <section className="rounded-xl border bg-white p-6">
          <div className={`flex items-start gap-3 ${showSetupIllustration ? 'flex-col sm:flex-row sm:items-center sm:gap-5' : ''}`}>
            {showSetupIllustration ? <ConsoleEmptyIllustration kind="empty" /> : (
              <MessageSquare className="mt-0.5 size-5 text-muted-foreground" aria-hidden />
            )}
            <div>
              <h2 className="font-semibold">{c.unavailable}</h2>
              <p className="mt-2 max-w-xl text-sm text-muted-foreground">{c.unavailableReason[why]}</p>
              <div className="mt-4 flex flex-wrap gap-2">
                <Button variant="outline" className="min-h-11" onClick={() => capability.refetch()}><RefreshCw aria-hidden />{c.retry}</Button>
                {why === 'consent' && <Button className="min-h-11" onClick={() => setConsentOpen(true)} disabled={!business?.tenant_id}>{c.manage}</Button>}
                {why === 'plan' && <Button className="min-h-11" asChild><Link href="/billing">{c.viewPlans}</Link></Button>}
              </div>
            </div>
          </div>
        </section>
      ) : (
        // Workspace empat pane: filter, daftar, percakapan, detail pelanggan.
        // Kepala tiap pane setinggi 52 agar garis horizontalnya sejajar.
        <section className="panel inbox-workspace" data-testid="inbox-workspace">
          <div className="inbox-grid" data-mobile={selected ? 'thread' : 'list'}>
            {/* Pane 1: filter tampilan, kanal, dan pencarian live. Satu tempat,
                tidak ada chip filter kedua di pane daftar. */}
            <aside className="inbox-pane inbox-filters" aria-label={c.filterLabel}>
              <div className="inbox-pane__head">{c.filterLabel}</div>
              <div className="inbox-pane__body">
                <div className="p-3 space-y-4">
                  <div className="search-input">
                    <Search size={14} aria-hidden />
                    <input
                      type="search"
                      aria-label={c.search}
                      placeholder={c.search}
                      value={query}
                      onChange={(e) => setQuery(e.target.value)}
                    />
                  </div>
                  <div className="space-y-1">
                    <p className="text-xs font-medium text-muted-foreground">{c.filterLabel}</p>
                    {(['needs_human', 'human', 'ai', 'all'] as const).map((key) => (
                      <button
                        key={key}
                        type="button"
                        className="filter-option"
                        aria-pressed={activeFilter === key}
                        data-active={activeFilter === key ? 'true' : 'false'}
                        onClick={() => setFilter(key)}
                        data-testid={`inbox-filter-${key}`}
                      >
                        <span>{c.filters[key]}</span>
                        <span className="vn-tnum text-muted-foreground">{fmt.num(counts[key])}</span>
                      </button>
                    ))}
                  </div>
                  <div className="space-y-1">
                    <p className="text-xs font-medium text-muted-foreground">{en ? 'Channel' : 'Kanal'}</p>
                    <p className="flex items-center gap-2 text-xs text-muted-foreground">
                      <span>WhatsApp</span>
                      <span className="pill" data-tone={waStatus === 'logged_in' ? 'success' : 'neutral'}>
                        {waStatus === 'logged_in' ? t.common.waStatus.connected : t.common.waStatus.unknown}
                      </span>
                    </p>
                  </div>
                  {partial && (
                    <p className="text-[11px] leading-snug text-muted-foreground" data-testid="inbox-partial-list">
                      {c.partialList.replace('{n}', fmt.num(items.length))}
                    </p>
                  )}
                </div>
              </div>
              <div className="panel-foot" style={{ flexDirection: 'column', alignItems: 'stretch', gap: 'var(--space-2)' }}>
                <p id="inbox-export-hint" className="text-[11px] leading-snug text-muted-foreground">
                  {c.csv.hint.replace('{n}', String(shown.length))}
                </p>
                <p role="status" className="text-[11px] font-medium text-foreground">{exportCsv.notice}</p>
                <button
                  type="button"
                  className="btn btn--sm btn--block"
                  onClick={() => void exportCsv.start()}
                  disabled={exportCsv.busy || shown.length === 0}
                  aria-describedby="inbox-export-hint"
                >
                  {exportCsv.busy ? t.ops.csvExport.busy : t.ops.csvExport.button}
                </button>
              </div>
            </aside>

            {/* Pane 2: daftar percakapan */}
            <section className="inbox-pane inbox-pane--list" aria-label={c.title}>
              <div className="inbox-pane__head">
                <span>{en ? 'Conversations' : 'Percakapan'}</span>
                <span className="ml-auto vn-tnum text-muted-foreground">{fmt.num(shown.length)}</span>
              </div>
              <div className="inbox-pane__body">
                {conversations.isPending ? (
                  <div className="p-3 space-y-2">
                    <span className="skeleton skeleton--row" style={{ display: 'block' }} />
                    <span className="skeleton skeleton--row" style={{ display: 'block' }} />
                    <span className="skeleton skeleton--row" style={{ display: 'block' }} />
                  </div>
                ) : conversations.isError ? (
                  <div className="p-3 text-sm" role="alert">
                    <p>{c.listError}</p>
                    <button type="button" className="btn btn--sm mt-2" onClick={() => void conversations.refetch()}>{c.retry}</button>
                  </div>
                ) : shown.length === 0 ? (
                  <div className={`space-y-3 p-3 text-sm text-muted-foreground ${showEmptyIllustration ? 'py-8 text-center' : ''}`}>
                    {showEmptyIllustration && <ConsoleEmptyIllustration kind="empty" className="mx-auto" />}
                    <p>{items.length === 0 ? c.noData : activeFilter === 'needs_human' && !q ? c.noNeeds : c.noMatch}</p>
                    {items.length > 0 && (
                      <button
                        type="button"
                        className="btn btn--sm"
                        onClick={() => { setQuery(''); setFilter('all'); }}
                      >
                        {c.clear}
                      </button>
                    )}
                  </div>
                ) : (
                  shown.map((item) => {
                    const at = item.last_message_at ?? item.updated_at;
                    return (
                      <button
                        type="button"
                        key={item.conversation_id}
                        className="inbox-thread"
                        data-active={selectedId === item.conversation_id ? 'true' : 'false'}
                        aria-current={selectedId === item.conversation_id ? 'true' : undefined}
                        onClick={() => select(item.conversation_id)}
                      >
                        <span className="inbox-thread__top">
                          <span className="inbox-thread__name">{nameOf(item)}</span>
                          <time className="inbox-thread__time" dateTime={at} title={fmt.dateTime(at)}>{shortWhen(at, fmt)}</time>
                        </span>
                        <span className="flex items-center gap-1.5">
                          <ModeTag mode={item.mode} c={c} />
                        </span>
                        {item.last_message && (
                          <span className="inbox-thread__snippet">
                            {item.last_sender && item.last_sender !== 'customer' ? `${c.sender[item.last_sender]}: ` : ''}
                            {item.last_message}
                          </span>
                        )}
                      </button>
                    );
                  })
                )}
              </div>
            </section>

            {/* Pane 3: percakapan */}
            <section className="inbox-pane inbox-pane--chat">
              {selected && !conversations.isError ? (
                <Thread
                  key={selected.conversation_id}
                  c={c}
                  conversation={selected}
                  messages={messages}
                  canChange={capability.data?.can_change_mode === true}
                  canCompose={capability.data?.identity_configured === true}
                  owner={owner}
                  canReconcile={owner && capability.data?.can_reconcile === true}
                  notice={notice}
                  onBack={() => select(null)}
                  changeMode={changeMode}
                  reconcile={reconcile}
                  auth={auth}
                  userId={identity.userId}
                  paused={paused}
                  savedOnly={savedOnly}
                  draft={drafts[selected.conversation_id] ?? ''}
                  onDraft={(text) => setDrafts((d) => ({ ...d, [selected.conversation_id]: text }))}
                />
              ) : (
                <div className="flex flex-1 flex-col">
                  <div className="inbox-pane__head">{en ? 'Conversation' : 'Percakapan'}</div>
                  <div className="flex flex-1 items-center justify-center p-6 text-center text-sm leading-relaxed text-muted-foreground">
                    {selectedId && conversations.data
                      ? (partial ? c.notInList.replace('{n}', fmt.num(items.length)) : c.noMatch)
                      : c.select}
                  </div>
                </div>
              )}
            </section>

            {/* Pane 4: detail pelanggan dan permintaan tercatat */}
            <aside className="inbox-pane inbox-pane--inspector" aria-label={en ? 'Customer detail' : 'Detail pelanggan'}>
              <div className="inbox-pane__head">{en ? 'Customer detail' : 'Detail pelanggan'}</div>
              <div className="inbox-pane__body">
                <CustomerInspector
                  conversation={selected ?? null}
                  messages={messages}
                  c={c}
                  en={en}
                  fmt={fmt}
                  canChange={capability.data?.can_change_mode === true}
                />
              </div>
            </aside>
          </div>
        </section>
      )}
      {owner && <ConsentDialog open={consentOpen} onOpenChange={setConsentOpen} tenantId={business?.tenant_id ?? null}
        onAccepted={() => { void client.invalidateQueries({ queryKey: ['inbox-capabilities', identity.userId] }); void client.invalidateQueries({ queryKey: ['inbox-plan-status', identity.userId] }); void client.invalidateQueries({ queryKey: ['inbox-conversations', identity.userId] }); }} />}
    </div>
  );
}

function shortWhen(iso: string, fmt: ReturnType<typeof useFmt>): string {
  const d = new Date(iso);
  return d.toDateString() === new Date().toDateString() ? fmt.time(iso) : fmt.date(iso, { day: 'numeric', month: 'short' });
}

function ModeTag({ mode, c }: { mode: Mode; c: Copy }) {
  return <span className={`shrink-0 rounded px-1.5 py-px text-[10px] font-semibold ${mode === 'needs_human' ? 'bg-warning-soft text-warning' : 'bg-info-soft text-info'}`}>{c.mode[mode]}</span>;
}

function Thread({ c, conversation, messages, owner, canChange, canCompose, canReconcile, notice, onBack, changeMode, reconcile, auth, userId, paused, savedOnly, draft, onDraft }: {
  c: Copy; conversation: Conversation; messages: UseQueryResult<MessageResponse>; owner: boolean; canChange: boolean; canCompose: boolean; canReconcile: boolean; notice: string; onBack: () => void;
  changeMode: UseMutationResult<Conversation, Error, 'ai' | 'human'>; reconcile: UseMutationResult<void, Error, { message: Message; outcome: 'sent' | 'cancelled' }>;
  auth: AuthHeader; userId: string; paused: boolean; savedOnly: boolean; draft: string; onDraft: (text: string) => void;
}) {
  const fmt = useFmt();
  const client = useQueryClient();
  const id = conversation.conversation_id;
  const sorted = [...(messages.data?.items ?? [])].sort((a, b) => Date.parse(a.created_at) - Date.parse(b.created_at));
  const related = messages.data?.related_requests ?? [];
  const next = conversation.mode === 'human' ? 'ai' : 'human';
  const dayOf = (m: Message) => fmt.date(m.created_at, { weekday: 'long', day: 'numeric', month: 'long' });
  const [reviewing, setReviewing] = useState<string | null>(null);
  // Riwayat menempel ke pesan terbaru (buka thread / pesan baru) selama staf
  // tidak sedang menggulir ke atas membaca riwayat lama.
  const scrollRef = useRef<HTMLDivElement>(null);
  const stick = useRef(true);
  useEffect(() => {
    const el = scrollRef.current;
    if (el && stick.current) el.scrollTop = el.scrollHeight;
  }, [sorted.length]);
  const action = 'min-h-11 [@media(pointer:fine)]:h-9 [@media(pointer:fine)]:min-h-0';
  const listKey = ['inbox-conversations', userId];
  // "AI membalas percakapan ini": posisi baru tampil selama permintaan berjalan; toast dan
  // nilai daftar berubah hanya setelah server mengonfirmasi.
  const aiSwitch = useMutation({
    mutationFn: async (disabled: boolean) => {
      const result = await apiFetch<{ conversation_id: string; ai_disabled: boolean }>('/api/inbox/ai-switch', { method: 'POST', headers: auth, body: JSON.stringify({ conversation_id: id, disabled }) });
      if (result?.conversation_id !== id || result.ai_disabled !== disabled) throw new Error('Unconfirmed AI switch');
      return disabled;
    },
    onSuccess: (disabled) => {
      toast.success(disabled ? c.aiSwitch.off : c.aiSwitch.on);
      client.setQueryData<ListResponse>(listKey, (old) => old && { ...old, items: old.items.map((x) => (x.conversation_id === id ? { ...x, ai_disabled: disabled } : x)) });
    },
    onError: (e) => { toast.error(e instanceof ApiError && e.status === 404 ? c.aiSwitch.unavailable : c.aiSwitch.failed); },
    onSettled: () => { void client.invalidateQueries({ queryKey: listKey }); },
  });
  // Mode saja tidak menjamin AI menjawab: STOP dan kontak tak terbukti tidak pernah dijawab AI,
  // sakelar per percakapan dan jeda agen menahannya. Cakupan 'unsaved': chat kontak tersimpan
  // sama sekali tidak dibaca (pesan barunya tidak masuk).
  const hint = !canChange ? c.noControl
    : !canCompose ? c.health.identityTitle
    : savedOnly && isSaved(conversation) ? c.aiOff.saved
    : conversation.opt_out || conversation.ambiguous ? c.aiOff.other
    : conversation.ai_disabled ? c.aiOff.disabled
    : conversation.mode !== 'ai' ? c.modeHint[conversation.mode]
    : paused ? c.aiOff.other
    : c.modeHint.ai;
  return (
    <section className="inbox-chat" aria-label={nameOf(conversation)}>
      <div className="inbox-pane__head inbox-chat-head">
        <Button variant="ghost" size="icon" className="size-11 shrink-0 min-[901px]:hidden" aria-label={c.back} onClick={onBack}><ArrowLeft aria-hidden /></Button>
        <div className="flex min-w-0 flex-1 items-center gap-2">
          <h2 className="truncate text-[15px] font-semibold" style={{ margin: 0 }}>{nameOf(conversation)}</h2>
          <StatusBadge variant={conversation.mode === 'needs_human' ? 'amber' : conversation.mode === 'human' ? 'blue' : 'green'} className="shrink-0">{c.mode[conversation.mode]}</StatusBadge>
        </div>
        {canChange && messages.data && !messages.isError && (
          <div className="flex shrink-0 items-center">
            <button
              type="button"
              className={conversation.mode === 'ai' ? 'btn btn--sm' : 'btn btn--sm btn--primary'}
              disabled={changeMode.isPending || messages.isFetching}
              onClick={() => changeMode.mutate(next)}
              data-testid="inbox-mode-action"
            >
              {changeMode.isPending && changeMode.variables === next ? c.changing : next === 'ai' ? c.resume : c.takeover}
            </button>
          </div>
        )}
      </div>
      {/* Baris lebar penuh: petunjuk bisa panjang dan tidak dipotong (390px tetap terbaca). */}
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b px-3 py-2 sm:px-4" data-testid="inbox-ai-row">
        <p className="min-w-0 flex-1 basis-60 py-1 text-xs leading-snug text-muted-foreground" data-testid="inbox-mode-hint">{hint}</p>
        {conversation.opt_out && <StatusBadge variant="amber" className="whitespace-normal rounded-lg">{c.flags.optOut}</StatusBadge>}
        {conversation.ambiguous && <StatusBadge variant="gray" className="whitespace-normal rounded-lg">{c.flags.ambiguous}</StatusBadge>}
        {/* STOP dan kontak tak terbukti tidak pernah dijawab AI: sakelar tidak berpengaruh di sana. */}
        {owner && canChange && !conversation.opt_out && !conversation.ambiguous && (
          <label className="flex min-h-11 cursor-pointer items-center gap-2 text-xs font-medium [@media(pointer:fine)]:min-h-9">
            <Switch checked={aiSwitch.isPending ? !aiSwitch.variables : !conversation.ai_disabled} disabled={aiSwitch.isPending}
              onCheckedChange={(on) => aiSwitch.mutate(!on)} data-testid="inbox-ai-switch" />
            {c.aiSwitch.label}
          </label>
        )}
      </div>
      {conversation.mode === 'needs_human' && (
        <div className="takeover-banner" data-testid="inbox-handoff">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div className="min-w-0 flex-1 space-y-0.5">
              <p><strong className="font-medium text-warning">{c.handoffTitle}{conversation.handoff?.created_at ? `, ${c.since.replace('{t}', fmt.dateTime(conversation.handoff.created_at))}` : ''}:</strong>{' '}
                {conversation.handoff ? c.reasons[conversation.handoff.reason] ?? c.reasonOther : c.reasonOther}</p>
              <p className="text-muted-foreground">{c.handoffStep}</p>
            </div>
            {canChange && messages.data && !messages.isError && (
              <button
                type="button"
                className="btn btn--sm shrink-0"
                disabled={changeMode.isPending || messages.isFetching}
                onClick={() => changeMode.mutate('ai')}
                data-testid="inbox-mode-resume"
              >
                {changeMode.isPending && changeMode.variables === 'ai' ? c.changing : c.resume}
              </button>
            )}
          </div>
        </div>
      )}
      <ThreadPromiseLinks conversation={id} />
      {related.length > 0 && (
        <div className="vn-scroll flex items-center gap-x-3 overflow-x-auto whitespace-nowrap border-b px-3 py-2 text-xs sm:px-4" data-testid="inbox-related">
          <span className="shrink-0 font-medium text-muted-foreground">{c.related}:</span>
          {related.map((r) => (
            <Link key={r.call_id} className="inline-flex min-h-11 shrink-0 items-center font-medium text-primary underline underline-offset-4 [@media(pointer:fine)]:min-h-0" href={`/reservations?call=${encodeURIComponent(r.call_id)}`}>
              {c.kind[r.kind] ?? r.kind}, {fmt.dateTime(r.created_at)}
            </Link>
          ))}
        </div>
      )}
      {notice && <p role="status" className="border-b bg-muted/40 px-3 py-2 text-xs font-medium sm:px-4">{notice}</p>}
      <div ref={scrollRef} onScroll={(e) => { const el = e.currentTarget; stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80; }}
        className="vn-scroll inbox-pane__body">
        {messages.data?.complete === false && !messages.isError && (
          <p className="pt-2 text-center text-[11px] text-muted-foreground" data-testid="inbox-partial-thread">{c.partialThread.replace('{n}', fmt.num(messages.data.items.length))}</p>
        )}
        <ol className="space-y-1.5" aria-live="polite">
          {messages.isPending ? <li role="status" className="pt-3 text-sm text-muted-foreground">{c.loading}</li>
            : messages.isError ? <li role="alert" className="pt-3 text-sm"><p>{c.historyError}</p><Button variant="outline" className="mt-2 min-h-11" onClick={() => messages.refetch()}>{c.retry}</Button></li>
            : sorted.length === 0 ? <li className="pt-3 text-sm text-muted-foreground">{c.emptyHistory}</li>
            : sorted.map((m, index) => {
              const day = dayOf(m);
              const showDay = index === 0 || dayOf(sorted[index - 1]) !== day;
              const out = m.direction === 'outgoing';
              const who = c.sender[m.sender ?? (out ? 'ai' : 'customer')];
              const canReview = m.dispatch_status === 'unknown' && canReconcile && m.message_id.startsWith('out:');
              return (
                <li key={m.message_id} className={out ? 'flex flex-col items-end' : 'flex flex-col items-start'}>
                  {showDay && <p className="chat-day">{day}</p>}
                  <article className={`bubble ${out ? 'bubble--out' : 'bubble--in'}`}>
                    <p className="whitespace-pre-wrap break-words leading-snug">{m.content}</p>
                    <p className="mt-1 flex flex-wrap items-center justify-end gap-x-1.5 text-[11px] text-muted-foreground">
                      <span className="font-medium text-foreground/80">{who}{m.kind && c.kind[m.kind] ? `, ${c.kind[m.kind]}` : ''}</span>
                      <time dateTime={m.created_at} className="tabular-nums" title={fmt.dateTime(m.created_at)}>{fmt.time(m.created_at)}</time>
                      {m.dispatch_status && <span className={m.dispatch_status === 'failed' ? 'font-medium text-destructive' : m.dispatch_status === 'unknown' ? 'font-medium text-warning' : ''}>({m.provider_receipt ? c.providerReceipt[m.provider_receipt] : c.dispatch[m.dispatch_status]})</span>}
                      {canReview && (
                        <button type="button" className="inline-flex min-h-11 items-center font-medium text-primary underline underline-offset-2 [@media(pointer:fine)]:min-h-0" aria-expanded={reviewing === m.message_id}
                          onClick={() => setReviewing(reviewing === m.message_id ? null : m.message_id)}>{c.reviewSend}</button>
                      )}
                    </p>
                    {m.matches_outgoing && <p className="mt-1 flex items-start gap-1 text-[11px] leading-snug text-muted-foreground" title={c.echo}><Info className="mt-px size-3 shrink-0" aria-hidden />{c.echoShort}</p>}
                    {canReview && reviewing === m.message_id && (
                      <div className="mt-1.5 space-y-1.5 border-t pt-1.5">
                        <p className="text-[11px] text-muted-foreground">{c.dispatch.unknown}</p>
                        <div className="flex flex-wrap gap-1.5">
                          {(['sent', 'cancelled'] as const).map((outcome) => (
                            <Button key={outcome} size="sm" variant="outline" className={action} disabled={reconcile.isPending || messages.isFetching}
                              onClick={() => { if (window.confirm(outcome === 'sent' ? c.rec.confirmSent : c.rec.confirmCancel)) reconcile.mutate({ message: m, outcome }); }}>
                              {c.rec[outcome]}
                            </Button>
                          ))}
                        </div>
                      </div>
                    )}
                  </article>
                </li>
              );
            })}
        </ol>
      </div>
      {canChange && canCompose ? (
        <Composer key={conversation.conversation_id} incoming={messages.data?.items.filter(m=>m.direction==='incoming' && !m.matches_outgoing).slice().sort((a,b)=>b.created_at.localeCompare(a.created_at))[0]} c={c} conversation={conversation} auth={auth} userId={userId} draft={draft} onDraft={onDraft}
          ready={!!messages.data && !messages.isError} onSent={() => { stick.current = true; }} />
      ) : (
        <p className="border-t px-3 py-2 text-[11px] text-muted-foreground sm:px-4" data-testid="inbox-reply-note">{c.composer.note}</p>
      )}
    </section>
  );
}

/**
 * Inspector kanan Inbox: detail pelanggan, permintaan tercatat, dan catatan tim.
 *
 * Status permintaan memakai `PATCH /api/tickets/:id` yang sudah ada; tidak ada
 * endpoint penanggung jawab atau label per percakapan, jadi dua hal itu tidak
 * dikarang. Yang ditampilkan adalah keadaan nyata: siapa memegang percakapan
 * (mode AI/staf) dan catatan yang tersimpan pada permintaan.
 */
function CustomerInspector({ conversation, messages, c, en, fmt, canChange }: {
  conversation: Conversation | null;
  messages: UseQueryResult<MessageResponse>;
  c: Copy; en: boolean; fmt: ReturnType<typeof useFmt>; canChange: boolean;
}) {
  const { t } = useT();
  const ticketId = conversation?.handoff?.ticket_id ?? null;
  const ticketQ = useTicket(ticketId != null ? String(ticketId) : '');
  const updateTicket = useUpdateTicket();
  const related = messages.data?.related_requests ?? [];

  if (!conversation) {
    return <p className="text-sm text-muted-foreground">{en ? 'Pick a conversation to see its details.' : 'Pilih percakapan untuk melihat detailnya.'}</p>;
  }

  const status = ticketQ.data?.status ?? null;
  const statusKeys = ['open', 'confirmed', 'escalated', 'cancelled', 'completed'] as const;

  return (
    <div className="space-y-5">
      <section className="settings-section" style={{ padding: 0, border: 0 }}>
        <h3 className="text-xs font-medium text-muted-foreground">{en ? 'Customer' : 'Pelanggan'}</h3>
        <p className="text-sm font-semibold">{nameOf(conversation)}</p>
        <dl className="kv">
          <dt>{en ? 'Contact' : 'Kontak'}</dt>
          <dd>{phone(conversation.conversation_id)}</dd>
          <dt>{en ? 'Handled by' : 'Ditangani oleh'}</dt>
          <dd>{c.mode[conversation.mode]}</dd>
          <dt>{en ? 'Updated' : 'Diperbarui'}</dt>
          <dd>{fmt.dateTime(conversation.last_message_at ?? conversation.updated_at)}</dd>
        </dl>
        {conversation.opt_out ? <p className="pill" data-tone="warning">{c.flags.optOut}</p> : null}
      </section>

      <section style={{ borderTop: 'var(--rule) solid hsl(var(--hairline))', paddingTop: 'var(--space-4)' }} className="space-y-2">
        <h3 className="text-xs font-medium text-muted-foreground">{en ? 'Recorded request' : 'Permintaan tercatat'}</h3>
        {ticketId == null ? (
          <p className="text-sm text-muted-foreground">
            {en ? 'No request was recorded from this conversation.' : 'Belum ada permintaan yang tercatat dari percakapan ini.'}
          </p>
        ) : (
          <div className="space-y-2">
            <Link href={`/reservations?ticket=${ticketId}`} className="text-sm font-medium underline">
              {en ? `Request #${ticketId}` : `Permintaan #${ticketId}`}
            </Link>
            {ticketQ.isPending ? (
              <span className="skeleton skeleton--text" style={{ display: 'block', width: '70%' }} />
            ) : ticketQ.isError ? (
              <p className="text-xs text-muted-foreground">{en ? "Request details couldn't be loaded." : 'Rincian permintaan belum dapat dimuat.'}</p>
            ) : (
              <>
                <label className="field">
                  <span className="field__label">{en ? 'Status' : 'Status'}</span>
                  <select
                    className="select"
                    value={status ?? 'open'}
                    disabled={updateTicket.isPending}
                    onChange={(e) => updateTicket.mutate({ id: ticketId, payload: { status: e.target.value } }, {
                      onSuccess: () => toast.success(en ? 'Request status saved.' : 'Status permintaan tersimpan.'),
                      onError: () => toast.error(en ? 'Status could not be saved.' : 'Status belum dapat disimpan.'),
                    })}
                  >
                    {statusKeys.map((key) => (
                      <option key={key} value={key}>{t.common.ticketStatus[key]}</option>
                    ))}
                  </select>
                </label>
                {ticketQ.data?.notes ? <p className="text-xs text-muted-foreground">{ticketQ.data.notes}</p> : null}
              </>
            )}
          </div>
        )}
        {related.length > 0 ? (
          <ul className="space-y-1">
            {related.map((r) => (
              <li key={r.call_id} className="text-xs">
                <Link href={`/reservations?call=${encodeURIComponent(r.call_id)}`} className="underline">
                  {c.kind[r.kind] ?? r.kind} · {fmt.dateTime(r.created_at)}
                </Link>
              </li>
            ))}
          </ul>
        ) : null}
      </section>

      <section style={{ borderTop: 'var(--rule) solid hsl(var(--hairline))', paddingTop: 'var(--space-4)' }} className="space-y-2">
        <h3 className="text-xs font-medium text-muted-foreground">{en ? 'Team notes' : 'Catatan tim'}</h3>
        <p className="text-xs leading-relaxed text-muted-foreground">
          {en
            ? 'Notes are stored with the request, not on the conversation. Open the request to read or add one.'
            : 'Catatan tersimpan pada permintaan, bukan pada percakapan. Buka permintaan untuk membaca atau menambah catatan.'}
        </p>
        {ticketId != null ? (
          <Link href={`/reservations?ticket=${ticketId}`} className="btn btn--sm">
            {en ? 'Open request' : 'Buka permintaan'}
          </Link>
        ) : null}
        {!canChange ? (
          <p className="lock-strip">
            {en ? 'Taking over this conversation is disabled for this account.' : 'Pengambilalihan percakapan dinonaktifkan untuk akun ini.'}
          </p>
        ) : null}
      </section>
    </div>
  );
}

/** Balasan staf → POST /api/inbox/reply; tampil seketika sebagai "Menunggu dikirim", lalu riwayat dimuat ulang. */
function Composer({ c, conversation, auth, userId, draft, onDraft, ready, onSent, incoming }: {
  incoming?:Message;
  c: Copy; conversation: Conversation; auth: AuthHeader; userId: string; draft: string; onDraft: (text: string) => void; ready: boolean; onSent: () => void;
}) {
  const client = useQueryClient();
  const id = conversation.conversation_id;
  const historyKey = ['inbox-messages', userId, id];
  const submitting = useRef(false);
  const [review, setReview] = useState<{ text: string; incoming?: Message } | null>(null);
  const [approved, setApproved] = useState<{ text: string; anchor: string; ticket: number | null } | null>(null);
  // Dua tab: balasan pelanggan (kontrak kirim nyata) dan catatan internal.
  // Catatan internal belum punya endpoint; tabnya menjelaskan itu, tidak mengarang.
  const [tab, setTab] = useState<'reply' | 'note'>('reply');
  const noteMode = tab === 'note';
  const anchor = incoming?.message_id ?? '';
  const text = draft.trim();
  const promisesUpdate = /(?:\b(?:saya|kami|aku|kita)\s+(?:akan\s+|mau\s+)?(?:cek|periksa|check)\b|\bcek dulu\b|\blet me check\b|\bi(?:.ll| will) check\b)/i.test(draft);
  const intents = useRef(new Map<string, string>());
  const send = useMutation({
    mutationFn: async ({ text, scope }: {text: string; scope: string}) => {
      const tracked = scope.startsWith('ticket:');
      const bytes = new TextEncoder().encode(JSON.stringify([tracked ? 'promise-check' : userId, id, scope, text]));
      const digest = Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', bytes)),
        (byte) => byte.toString(16).padStart(2, '0')).join('');
      const storageKey = `vn-staff-intent:${digest}`;
      // An acknowledged check of this ticket survives browser restarts and
      // concurrent tabs; normal free-text replies keep their per-send key.
      let intent = tracked ? 'promise-check:' + digest : intents.current.get(storageKey);
      try { intent ??= sessionStorage.getItem(storageKey) ?? undefined; } catch { /* Private storage can be disabled. */ }
      intent ??= crypto.randomUUID();
      intents.current.set(storageKey, intent);
      try { sessionStorage.setItem(storageKey, intent); } catch { /* Retain it for retry in this composer. */ }
      const result = await apiFetch<{ message_id: string; status: DispatchStatus }>('/api/inbox/reply', { method: 'POST', headers: auth,
        body: JSON.stringify({ conversation_id: id, text, idempotency_key: intent }) });
      if (typeof result?.message_id !== 'string' || !result.message_id || !['pending', 'sent', 'cancelled', 'unknown'].includes(result.status)) throw new Error('Unconfirmed reply');
      intents.current.delete(storageKey);
      try { sessionStorage.removeItem(storageKey); } catch { /* The earlier write may have been unavailable. */ }
      return { message_id: `out:${result.message_id}`, text, status: result.status };
    },
    onSuccess: ({ message_id, text, status }) => {
      onDraft('');
      onSent();
      setApproved(null); setReview(null);
      const mine: Message = { message_id, content: text, created_at: new Date().toISOString(), direction: 'outgoing', sender: 'human', kind: 'staff', dispatch_status: status };
      client.setQueryData<MessageResponse>(historyKey, (old) => old && { ...old, items: [mine, ...old.items.filter((m) => m.message_id !== message_id)] });
    },
    // Balasan staf mengambil alih percakapan (mode → human): riwayat & daftar dimuat ulang,
    // juga setelah gagal (balasan bisa saja sudah tersimpan sebelum koneksi putus).
    onSettled: () => {
      submitting.current = false;
      void client.invalidateQueries({ queryKey: historyKey });
      void client.invalidateQueries({ queryKey: ['inbox-conversations', userId] });
    },
  });
  function confirmReview(ticket: number | null) {
    if (!review) return;
    setApproved({text: review.text, anchor: review.incoming?.message_id ?? '', ticket});
    setReview(null);
  }
  const takeover = conversation.mode === 'ai';
  return (
    <>
    {review && review.text === text && <PromiseReplySetup conversation={id} incoming={review.incoming}
      onReady={confirmReview} onSkip={() => confirmReview(null)} />}
    {approved?.ticket && approved.text === text && approved.anchor === anchor &&
      <p className="px-3 pt-2 text-xs" role="status">{c.composer.promiseRecorded}</p>}
    <form className="composer" onSubmit={(e) => {
      if (noteMode) { e.preventDefault(); return; }
      e.preventDefault();
      if (text && promisesUpdate && (approved?.text !== text || approved.anchor !== anchor)) {
        setReview({text, incoming}); return;
      }
      if (text && ready && !submitting.current) {
        submitting.current = true;
        const scope = promisesUpdate ? (approved?.ticket ? 'ticket:' + approved.ticket : 'message:' + anchor) : 'general';
        send.mutate({text, scope});
      }
    }}>
      <div className="composer__tabs" role="tablist" aria-label={c.composer.label}>
        <button
          type="button"
          role="tab"
          className="composer__tab"
          aria-selected={!noteMode}
          data-mode="reply"
          onClick={() => setTab('reply')}
        >
          {c.composer.tabReply}
        </button>
        <button
          type="button"
          role="tab"
          className="composer__tab"
          aria-selected={noteMode}
          data-mode="note"
          onClick={() => setTab('note')}
        >
          {c.composer.tabNote}
        </button>
      </div>
      {takeover && !noteMode && <p id="inbox-composer-takeover" className="text-xs leading-snug text-muted-foreground">{c.composer.takeover}</p>}
      {noteMode ? (
        <div className="space-y-2">
          <Textarea
            value={draft}
            onChange={(e) => onDraft(e.target.value)}
            maxLength={4000}
            rows={2}
            data-mode="note"
            aria-label={c.composer.noteLabel}
            placeholder={c.composer.notePlaceholder}
            className="max-h-32 min-h-11 resize-none text-base [field-sizing:content] sm:text-sm"
          />
          <p className="lock-strip" data-testid="inbox-note-unavailable">
            {c.composer.noteUnavailable}
          </p>
          <a href={conversation.handoff?.ticket_id ? `/reservations?ticket=${conversation.handoff.ticket_id}` : '/reservations'} className="btn btn--sm">
            {c.composer.noteOpenRequest}
          </a>
        </div>
      ) : (
      <div className="flex items-end gap-2">
        <Textarea value={draft} onChange={(e) => onDraft(e.target.value)} readOnly={send.isPending} maxLength={4000} rows={2}
          aria-label={c.composer.label} placeholder={c.composer.placeholder} aria-describedby={takeover ? 'inbox-composer-takeover' : undefined}
          className="max-h-32 min-h-11 resize-none text-base [field-sizing:content] sm:text-sm" data-testid="inbox-composer" />
        <Button type="submit" className="min-h-11 shrink-0" loading={send.isPending} disabled={!text || !ready} data-testid="inbox-send">
          {send.isPending ? c.composer.sending : c.composer.send}
        </Button>
      </div>
      )}
      {send.isError && <p role="alert" className="text-xs font-medium text-destructive" data-testid="inbox-send-error">{replyError(send.error, c)}</p>}
      <p className="text-[11px] text-muted-foreground" data-testid="inbox-reply-note">{c.composer.note}</p>
    </form>
    </>
  );
}
