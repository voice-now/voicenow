'use client';

import { useEffect, useRef, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { MessageSquareText } from 'lucide-react';
import { toast } from 'sonner';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { SectionHead } from '@/components/vn/section-head';
import { ApiError, apiFetch } from '@/lib/api';
import { getSupabase } from '@/lib/supabase';
import { apiErrorMessage } from '@/lib/i18n/errors';
import { useT } from '@/lib/i18n/use-t';
import { useBusinessSettings, usePatchBusinessSettings } from '@/lib/queries';

type Identity = { id: string; token: string };
type Consent = { tenant_id: string; revision: string; version: string; text: string; accepted: boolean; activation_allowed: boolean };
type Agreement = { owner: string; tenant: string; revision: string; version: string; text: string };
type RevocationState = { tenant_id: string; revision: string };
type RevocationConfirmation = { owner: string; tenant: string; revision: string };
type ResultMessage = 'saved' | 'revoked' | 'unknown' | 'verify' | 'conflict';

/** inbox_reply_scope: a saved contact is a chat titled with a name, not a number; with 'unsaved'
 *  those chats are never opened, read or stored (src/inbox_wa.py admitted()). */
const REPLY_SCOPES = [
  {
    value: 'all',
    label: { id: 'Semua chat 1:1 (termasuk kontak tersimpan)', en: 'All 1:1 chats (including saved contacts)' },
    hint: {
      id: 'AI juga membalas kontak yang tersimpan di ponsel bisnis, misalnya keluarga atau rekan kerja.',
      en: 'The AI also replies to contacts saved on the business phone, such as family or colleagues.',
    },
  },
  {
    value: 'unsaved',
    label: { id: 'Hanya nomor yang belum tersimpan', en: 'Only numbers not saved as contacts' },
    hint: {
      id: 'Pesan baru dari kontak tersimpan tidak dibaca atau dibalas AI dan tidak masuk ke Inbox Chat. Balas chat itu langsung dari WhatsApp di ponsel bisnis.',
      en: 'New messages from saved contacts are not read or answered by the AI and do not reach Chat Inbox. Reply to them in WhatsApp on the business phone.',
    },
  },
] as const;

function parseRevocationState(value: unknown): RevocationState {
  if (!value || typeof value !== 'object') throw new Error('Invalid consent response');
  const item = value as Record<string, unknown>;
  if (typeof item.tenant_id !== 'string' || !/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(item.tenant_id) ||
      typeof item.revision !== 'string' || !/^(0|[1-9][0-9]{0,29})$/.test(item.revision)) throw new Error('Invalid consent response');
  return { tenant_id: item.tenant_id, revision: item.revision };
}

function parseConsent(value: unknown): Consent {
  const state = parseRevocationState(value);
  const item = value as Record<string, unknown>;
  if (typeof item.version !== 'string' || item.version.length < 1 || item.version.length > 120 ||
      typeof item.text !== 'string' || item.text.length < 1 || item.text.length > 20000 ||
      typeof item.accepted !== 'boolean' || typeof item.activation_allowed !== 'boolean') {
    throw new Error('Invalid consent response');
  }
  return { ...state, version: item.version, text: item.text, accepted: item.accepted,
    activation_allowed: item.activation_allowed };
}

/** Consent evidence is separate from activation and is scoped to the authenticated owner. */
export function InboxConsent() {
  const { t, locale } = useT();
  const client = useQueryClient();
  const en = locale === 'en';
  const [identity, setIdentity] = useState<Identity | null>(null);
  const [sessionReady, setSessionReady] = useState(false);
  const [agreement, setAgreement] = useState<Agreement | null>(null);
  const [confirmRevoke, setConfirmRevoke] = useState<Agreement | null>(null);
  const [fallbackConfirm, setFallbackConfirm] = useState<RevocationConfirmation | null>(null);
  const [pending, setPending] = useState(false);
  const [result, setResult] = useState<ResultMessage | null>(null);
  const owner = useRef<string | null>(null);
  const operation = useRef<symbol | null>(null);
  const generation = useRef(0);

  useEffect(() => {
    let active = true;
    let changes = 0;
    const apply = (session: { user?: { id?: string }; access_token?: string } | null) => {
      if (!active) return;
      const next = session?.user?.id && session.access_token
        ? { id: session.user.id, token: session.access_token } : null;
      if (owner.current !== next?.id) {
        owner.current = next?.id ?? null;
        generation.current += 1;
        operation.current = null;
        setPending(false);
        setAgreement(null);
        setConfirmRevoke(null);
        setFallbackConfirm(null);
        setResult(null);
      }
      setIdentity(next);
      setSessionReady(true);
    };
    try {
      const auth = getSupabase().auth;
      const { data } = auth.onAuthStateChange((_event, session) => { changes += 1; apply(session); });
      void auth.getSession().then(({ data: initial, error }) => {
        if (changes === 0) apply(error ? null : initial.session);
      }).catch(() => { if (changes === 0) apply(null); });
      return () => { active = false; owner.current = null; generation.current += 1; data.subscription.unsubscribe(); };
    } catch {
      void Promise.resolve().then(() => apply(null));
      return () => { active = false; owner.current = null; generation.current += 1; };
    }
  }, []);

  const notice = useQuery({
    queryKey: ['inbox-consent', identity?.id],
    enabled: !!identity,
    retry: false,
    staleTime: 0,
    queryFn: async ({ signal }) => parseConsent(await apiFetch<unknown>('/api/inbox/consent', {
      signal, headers: { Authorization: `Bearer ${identity!.token}` },
    })),
  });
  const plan = useQuery({
    queryKey: ['inbox-plan-status', identity?.id],
    enabled: !!identity,
    retry: false,
    staleTime: 0,
    queryFn: async ({ signal }) => {
      const value = await apiFetch<unknown>('/api/inbox/status', { signal, headers: { Authorization: `Bearer ${identity!.token}` } });
      if (!value || typeof value !== 'object') throw new Error('Invalid plan status');
      const item = value as Record<string, unknown>;
      if (typeof item.plan_entitled !== 'boolean') throw new Error('Invalid plan status');
      return { plan_entitled: item.plan_entitled, plan_code: typeof item.plan_code === 'string' && item.plan_code ? item.plan_code : null };
    },
  });
  const revokeState = useQuery({
    queryKey: ['inbox-consent-revocation-state', identity?.id],
    enabled: !!identity && notice.isError,
    retry: false,
    staleTime: 0,
    queryFn: async ({ signal }) => parseRevocationState(await apiFetch<unknown>('/api/inbox/consent/revocation-state', {
      signal, headers: { Authorization: `Bearer ${identity!.token}` },
    })),
  });
  // Plan name, never the raw database code; 'trial' has no pricing tier. Unknown code → no name.
  const planCode = plan.data?.plan_code ?? null;
  const planName = planCode === 'trial' ? 'Trial' : t.pricing.tiers.find((x) => x.code === planCode)?.tier;
  // The consent POST answers 403 below Pro/Business, so the accept controls stay hidden there.
  const planClosed = plan.data?.plan_entitled === false;
  const biz = useBusinessSettings();
  const scopePatch = usePatchBusinessSettings();
  // Saved value; while saving, the choice being saved. Only the toast reports the outcome.
  const scope = scopePatch.isPending ? scopePatch.variables?.inbox_reply_scope : biz.data?.inbox_reply_scope ?? 'all';
  function saveScope(value: 'all' | 'unsaved') {
    if (scopePatch.isPending || value === scope) return;
    scopePatch.mutate({ inbox_reply_scope: value }, {
      onSuccess: () => toast.success(en ? 'AI reply setting saved.' : 'Pengaturan balasan AI disimpan.'),
      onError: (error) => toast.error(apiErrorMessage(error, t.common.httpError)),
    });
  }
  const data = notice.data;
  const checked = !!identity && !!data && agreement?.owner === identity.id &&
    agreement.tenant === data.tenant_id && agreement.revision === data.revision &&
    agreement.version === data.version && agreement.text === data.text;
  const revokeConfirmed = !!identity && !!data && confirmRevoke?.owner === identity.id &&
    confirmRevoke.tenant === data.tenant_id && confirmRevoke.revision === data.revision &&
    confirmRevoke.version === data.version && confirmRevoke.text === data.text;
  const busy = pending || notice.isFetching;

  async function revokeWithoutNotice() {
    const actor = identity;
    const snapshot = revokeState.data;
    if (!actor || !snapshot || !notice.isError || revokeState.isError || revokeState.isFetching || busy || operation.current ||
        fallbackConfirm?.owner !== actor.id || fallbackConfirm.tenant !== snapshot.tenant_id ||
        fallbackConfirm.revision !== snapshot.revision || owner.current !== actor.id) return;
    const requestId = Symbol();
    const startedAtGeneration = generation.current;
    operation.current = requestId;
    setPending(true);
    setResult(null);
    let requestSucceeded = false;
    let conflict = false;
    try {
      const raw = await apiFetch<unknown>('/api/inbox/consent/revoke', {
        method: 'POST', headers: { Authorization: `Bearer ${actor.token}` },
        body: JSON.stringify({ tenant_id: snapshot.tenant_id, expected_revision: snapshot.revision }),
      });
      if (!raw || typeof raw !== 'object' || typeof (raw as Record<string, unknown>).receipt !== 'string' ||
          typeof (raw as Record<string, unknown>).activation_allowed !== 'boolean') throw new Error('Invalid receipt');
      requestSucceeded = true;
    } catch (error) {
      conflict = error instanceof ApiError && error.status === 409;
    }
    if (owner.current !== actor.id || generation.current !== startedAtGeneration) return;
    setFallbackConfirm(null);
    const checkedAgain = await revokeState.refetch();
    if (owner.current === actor.id && generation.current === startedAtGeneration) {
      if (checkedAgain.isError || !checkedAgain.data) setResult('verify');
      else if (conflict) setResult('conflict');
      else if (!requestSucceeded || checkedAgain.data.tenant_id !== snapshot.tenant_id ||
        checkedAgain.data.revision === snapshot.revision) setResult('unknown');
      else setResult('revoked');
      setPending(false);
    }
    if (operation.current === requestId) operation.current = null;
  }

  async function change(kind: 'accept' | 'revoke') {
    const snapshot = data;
    const actor = identity;
    if (!actor || !snapshot || owner.current !== actor.id || notice.isError || busy || operation.current ||
        (kind === 'accept' && (snapshot.accepted || !checked)) ||
        (kind === 'revoke' && (!snapshot.accepted || !revokeConfirmed))) return;
    const requestId = Symbol();
    const startedAtGeneration = generation.current;
    operation.current = requestId;
    setPending(true);
    setResult(null);
    const headers = { Authorization: `Bearer ${actor.token}` };
    let requestSucceeded = false;
    let conflict = false;
    try {
      const raw = await apiFetch<unknown>(kind === 'accept' ? '/api/inbox/consent' : '/api/inbox/consent/revoke', {
        method: 'POST', headers,
        body: JSON.stringify(kind === 'accept'
          ? { tenant_id: snapshot.tenant_id, expected_revision: snapshot.revision, version: snapshot.version,
              displayed_text: snapshot.text, explicit_opt_in: true }
          : { tenant_id: snapshot.tenant_id, expected_revision: snapshot.revision }),
      });
      if (!raw || typeof raw !== 'object' || typeof (raw as Record<string, unknown>).receipt !== 'string' ||
          typeof (raw as Record<string, unknown>).activation_allowed !== 'boolean') throw new Error('Invalid receipt');
      requestSucceeded = true;
    } catch (error) {
      conflict = error instanceof ApiError && error.status === 409;
      // The server may have committed before the connection failed. Verify instead of retrying the write.
    }
    if (owner.current !== actor.id || generation.current !== startedAtGeneration) return;
    setAgreement(null);
    setConfirmRevoke(null);
    const checkedAgain = await notice.refetch();
    if (owner.current === actor.id && generation.current === startedAtGeneration) {
      if (checkedAgain.isError || !checkedAgain.data) setResult('verify');
      else if (conflict) setResult('conflict');
      else if (!requestSucceeded || checkedAgain.data.tenant_id !== snapshot.tenant_id ||
        checkedAgain.data.revision === snapshot.revision || checkedAgain.data.version !== snapshot.version || checkedAgain.data.text !== snapshot.text ||
        checkedAgain.data.accepted !== (kind === 'accept')) setResult('unknown');
      else setResult(kind === 'accept' ? 'saved' : 'revoked');
      setPending(false);
    }
    if (operation.current === requestId) operation.current = null;
    if (requestSucceeded) {
      void client.invalidateQueries({ queryKey: ['inbox-capabilities', actor.id] });
      void client.invalidateQueries({ queryKey: ['inbox-plan-status', actor.id] });
      void client.invalidateQueries({ queryKey: ['inbox-status', actor.id] });
      void client.invalidateQueries({ queryKey: ['inbox-conversations', actor.id] });
    }
  }

  return (
    <Card className="shadow-none" data-testid="inbox-consent">
      <CardContent className="p-5 xl:p-6">
        <SectionHead icon={MessageSquareText} title={en ? 'WhatsApp AI consent (calls + inbox)' : 'Persetujuan WhatsApp AI (panggilan + inbox)'}
          sub={en ? 'Your connection consent covers AI calls and AI Inbox together. Withdrawing here stops inbox replies only.' : 'Persetujuan penyambungan Anda mencakup AI panggilan dan AI Inbox sekaligus. Pencabutan di sini hanya menghentikan balasan inbox.'} className="mb-4" />
        {plan.data && (
          <p className="mb-4 rounded-md bg-muted/40 px-3 py-2 text-sm" data-testid="inbox-plan-status">
            {planName ? (en ? `${planName} plan — ` : `Paket ${planName} — `) : ''}
            {plan.data.plan_entitled
              ? (en ? 'AI Inbox included.' : 'AI Inbox termasuk.')
              : (en ? 'AI Inbox is available while a Pro or Business plan is active. Consent can be recorded once your plan includes AI Inbox.'
                : 'AI Inbox tersedia selama paket Pro atau Bisnis aktif. Persetujuan dapat dicatat setelah paket Anda mencakup AI Inbox.')}
          </p>
        )}
        {plan.data?.plan_entitled && biz.data ? (
          <fieldset className="mb-4 min-w-0 space-y-2 border-b pb-4" aria-describedby="inbox-scope-note" aria-busy={scopePatch.isPending} data-testid="inbox-reply-scope">
            <legend className="mb-2 text-sm font-medium">{en ? 'Chats the AI replies to' : 'Chat yang dibalas AI'}</legend>
            {REPLY_SCOPES.map((option) => (
              <label key={option.value} className={`flex min-h-11 cursor-pointer items-start gap-3 rounded-lg border px-3 py-2.5 text-sm ${scope === option.value ? 'border-primary bg-success-soft' : 'bg-background'}`}>
                <input type="radio" name="inbox-reply-scope" value={option.value} checked={scope === option.value}
                  onChange={() => saveScope(option.value)} className="mt-0.5 size-4 shrink-0 accent-[hsl(var(--brand))]"
                  data-testid={`inbox-reply-scope-${option.value}`} />
                <span className="min-w-0">
                  <span className="block font-medium">{option.label[locale]}</span>
                  <span className="mt-0.5 block text-xs text-muted-foreground">{option.hint[locale]}</span>
                </span>
              </label>
            ))}
            <p id="inbox-scope-note" className="text-xs text-muted-foreground">
              {en ? 'Groups, status updates and channels are never answered by the AI. To switch the AI off for one conversation only, open it in Chat Inbox; your team can still reply there. This choice is saved right away.'
                : 'Grup, status, dan saluran tidak pernah dibalas AI. Untuk mematikan AI di satu percakapan saja, buka percakapan itu di Inbox Chat; tim Anda tetap dapat membalas di sana. Pilihan ini langsung tersimpan.'}
              {' '}<span role="status">{scopePatch.isPending ? (en ? 'Saving…' : 'Menyimpan…') : ''}</span>
            </p>
          </fieldset>
        ) : null}
        {!sessionReady ? <p role="status" className="text-sm text-muted-foreground">{en ? 'Checking session…' : 'Memeriksa sesi…'}</p>
          : !identity ? <p role="alert" className="text-sm text-destructive">{en ? 'Your session could not be verified. Sign in again.' : 'Sesi tidak dapat diverifikasi. Masuk kembali.'}</p>
          : notice.isPending ? <p role="status" className="text-sm text-muted-foreground">{en ? 'Loading notice…' : 'Memuat pemberitahuan…'}</p>
          : notice.isError || !data ? <div className="space-y-3 text-sm">
              <p role="alert" className="text-destructive">{en ? 'The notice and consent status could not be verified. You cannot give consent until the notice is available.' : 'Pemberitahuan dan status persetujuan tidak dapat diperiksa. Persetujuan baru tidak dapat diberikan sampai pemberitahuan tersedia.'}</p>
              <Button variant="outline" className="min-h-11 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2" disabled={pending || notice.isFetching} onClick={() => void notice.refetch()}>{en ? 'Retry notice' : 'Coba muat pemberitahuan'}</Button>
              <p className="text-muted-foreground">{en ? 'You can still request withdrawal if your account can be verified. Your current consent status is unknown.' : 'Anda tetap dapat meminta pencabutan jika akun dapat diverifikasi. Status persetujuan saat ini tidak diketahui.'}</p>
              {result && <p role="status" className={result === 'revoked' ? '' : 'text-destructive'}>
                {result === 'revoked' ? (en ? 'Withdrawal was recorded. Consent status is still unavailable.' : 'Pencabutan tercatat. Status persetujuan masih tidak dapat diperiksa.')
                  : result === 'conflict' ? (en ? 'The status changed. Review and confirm withdrawal again.' : 'Status berubah. Tinjau dan konfirmasi pencabutan kembali.')
                  : result === 'verify' ? (en ? 'The current state could not be checked. Retry before another action.' : 'Status terkini belum dapat diperiksa. Coba lagi sebelum tindakan lain.')
                  : (en ? 'The result is uncertain and may still change. Wait and check again before another action.' : 'Hasil tindakan belum pasti dan masih dapat berubah. Tunggu dan periksa kembali sebelum tindakan lain.')}
              </p>}
              {revokeState.isPending ? <p role="status" className="text-muted-foreground">{en ? 'Checking whether withdrawal is available…' : 'Memeriksa apakah pencabutan tersedia…'}</p>
                : revokeState.isError || !revokeState.data ? <div className="space-y-2">
                    <p role="alert" className="text-destructive">{en ? 'The account and current revision could not be verified. Withdrawal is unavailable for now.' : 'Akun dan status terkini belum dapat diverifikasi. Pencabutan belum tersedia saat ini.'}</p>
                    <Button variant="outline" className="min-h-11" disabled={pending || revokeState.isFetching} onClick={() => void revokeState.refetch()}>{en ? 'Retry withdrawal check' : 'Coba periksa pencabutan lagi'}</Button>
                  </div>
                : fallbackConfirm?.owner === identity.id && fallbackConfirm.tenant === revokeState.data.tenant_id && fallbackConfirm.revision === revokeState.data.revision
                  ? <div className="flex flex-wrap gap-2"><p className="w-full">{en ? 'Request withdrawal even though the current consent status is unknown?' : 'Minta pencabutan meskipun status persetujuan saat ini tidak diketahui?'}</p>
                      <Button variant="destructive" className="min-h-11" disabled={pending || notice.isFetching || revokeState.isFetching} onClick={() => void revokeWithoutNotice()}>{pending ? (en ? 'Saving…' : 'Menyimpan…') : (en ? 'Yes, request withdrawal' : 'Ya, minta pencabutan')}</Button>
                      <Button variant="outline" className="min-h-11" disabled={pending} onClick={() => setFallbackConfirm(null)}>{en ? 'Cancel' : 'Batal'}</Button>
                    </div>
                  : <Button variant="outline" className="min-h-11" disabled={pending || notice.isFetching || revokeState.isFetching}
                      onClick={() => setFallbackConfirm({ owner: identity.id, tenant: revokeState.data!.tenant_id, revision: revokeState.data!.revision })}>{en ? 'Request withdrawal' : 'Minta pencabutan'}</Button>}
            </div>
          : <div className="space-y-4">
              <p className="text-sm font-medium" role="status">{data.activation_allowed
                ? (en ? 'Activation status cannot yet be confirmed here.' : 'Status pengaktifan belum dapat dipastikan di sini.')
                : (en ? 'WhatsApp Inbox AI is not active.' : 'WhatsApp Inbox AI belum aktif.')}</p>
              <p className="text-sm text-muted-foreground">{en ? 'Consent is recorded separately. AI Inbox still needs an active Pro/Business plan and a healthy WhatsApp session.' : 'Persetujuan dicatat terpisah. AI Inbox tetap memerlukan paket Pro/Bisnis yang aktif dan sesi WhatsApp yang sehat.'}</p>
              <div className="rounded-lg border bg-muted/30 p-3 sm:p-4">
                <p className="mb-2 text-xs font-medium text-muted-foreground">{en ? 'Notice version' : 'Versi pemberitahuan'}: {data.version}</p>
                <p className="whitespace-pre-wrap break-words text-sm leading-relaxed" data-testid="inbox-consent-notice">{data.text}</p>
              </div>
              <p className="text-sm">{result === 'unknown' || result === 'verify'
                ? (en ? 'Last observed status (which may still change): ' : 'Status terakhir yang terlihat (masih dapat berubah): ')
                : ''}{data.accepted ? (en ? 'Consent for this notice is recorded.' : 'Persetujuan untuk pemberitahuan ini sudah tercatat.') : (en ? 'Consent for this notice has not been given.' : 'Pemberitahuan ini belum disetujui.')}</p>
              {result && <p className={result === 'saved' || result === 'revoked' ? 'text-sm' : 'text-sm text-destructive'} role="status">
                {result === 'saved' ? (en ? 'Consent recorded.' : 'Persetujuan tercatat.')
                  : result === 'revoked' ? (en ? 'Consent withdrawn.' : 'Persetujuan dicabut.')
                  : result === 'verify' ? (en ? 'The current status could not be verified. Retry before taking further action.' : 'Status terkini belum dapat diperiksa. Coba lagi sebelum mengambil tindakan.')
                  : result === 'conflict' ? (en ? 'Consent changed while you were reviewing it. Review the current status and confirm again.' : 'Status persetujuan berubah saat Anda meninjau. Periksa status terbaru dan konfirmasi kembali.')
                  : (en ? 'The result could not be confirmed and may still change. Wait and check the status again before taking another action.' : 'Hasil tindakan belum dapat dipastikan dan masih dapat berubah. Tunggu dan periksa kembali status sebelum mengambil tindakan lain.')}
              </p>}
              {!data.accepted ? (!planClosed && <div className="space-y-3">
                <label className="flex min-h-11 items-start gap-3 text-sm">
                  <input type="checkbox" className="mt-1 h-4 w-4 shrink-0" checked={checked} disabled={busy}
                    onChange={(event) => setAgreement(event.target.checked && identity
                      ? { owner: identity.id, tenant: data.tenant_id, revision: data.revision, version: data.version, text: data.text } : null)} />
                  <span>{en ? 'I have read and agree to the notice above.' : 'Saya telah membaca dan menyetujui pemberitahuan di atas.'}</span>
                </label>
                <Button className="min-h-11" disabled={busy || !checked} onClick={() => void change('accept')}>
                  {pending ? (en ? 'Saving…' : 'Menyimpan…') : (en ? 'Record consent' : 'Catat persetujuan')}
                </Button>
                {!checked && <p className="text-xs text-muted-foreground">{en ? 'Tick the box after reading to record consent.' : 'Centang kotak setelah membaca untuk mencatat persetujuan.'}</p>}
              </div>) : <div className="space-y-2">
                {!revokeConfirmed ? <Button variant="outline" className="min-h-11" disabled={busy} onClick={() => identity && setConfirmRevoke({ owner: identity.id, tenant: data.tenant_id, revision: data.revision, version: data.version, text: data.text })}>{en ? 'Withdraw consent' : 'Cabut persetujuan'}</Button>
                  : <div className="flex flex-wrap items-center gap-2"><p className="w-full text-sm">{en ? 'Withdraw your consent for WhatsApp Inbox AI?' : 'Cabut persetujuan WhatsApp Inbox AI?'}</p>
                    <Button variant="destructive" className="min-h-11" disabled={busy} onClick={() => void change('revoke')}>{pending ? (en ? 'Saving…' : 'Menyimpan…') : (en ? 'Yes, withdraw' : 'Ya, cabut')}</Button>
                    <Button variant="outline" className="min-h-11" disabled={busy} onClick={() => setConfirmRevoke(null)}>{en ? 'Cancel' : 'Batal'}</Button>
                  </div>}
              </div>}
            </div>}
      </CardContent>
    </Card>
  );
}
