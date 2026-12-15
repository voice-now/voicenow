'use client';

import { useEffect, useRef, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Button } from '@/components/ui/button';
import { apiFetch, ApiError } from '@/lib/api';
import { useT } from '@/lib/i18n/use-t';
import { metaSignupLabel, metaSignupError, type MetaSignupLabel } from '@/lib/i18n/dictionaries/meta-signup';
import { readSignupEvent, type SignupAssets } from '@/lib/meta-signup-events';
import type { MetaSignupMode } from '@/components/integrations/meta-channel-mode';

/** Satu langkah sinkronisasi kontak/riwayat dari Meta (META-COEXISTENCE-20261127 §4). */
type SyncItem = {state: 'requested' | 'completed' | 'failed'; requested_at?: string | null;
  completed_at?: string | null; last_error?: string | null};
type Sync = {contacts: SyncItem | null; history: SyncItem | null};
type Checks = {checked_at: string; permissions: Record<string, boolean | null>; subscribed: boolean | null;
  phone_status: string | null; calling: 'ENABLED' | 'DISABLED' | null; onboarding_mode?: string | null};
type Status = {available: boolean; bound: boolean | null; binding_key?: string; checks: Checks | null;
  mode?: MetaSignupMode | null; calling_supported?: boolean | null; sync?: Sync | null;
  next_required_action?: 'sync_contacts' | null};
type Session = {state: string; app_id: string; config_id: string; graph_version: string; expires_at: string;
  mode?: MetaSignupMode; feature_type?: string | null};
type SDK = {init: (config: object) => void;
  login: (callback: (result: {authResponse?: {code?: string}}) => void, config: object) => void};
type Template = {id: string; name: string; category: string; language: string; status: string};
const root = '/api/integrations/meta';
const sdkWindow = () => window as Window & {FB?: SDK};

/** Label status sinkronisasi gabungan dari `status.sync`: gagal > berjalan > selesai.
 *  Item yang belum pernah diminta (`null`) tidak dihitung. Riwayat yang ditolak pelanggan
 *  tercatat `completed` + `last_error='customer_declined_history:*'` (bukan gagal), jadi
 *  ditampilkan sebagai status netral khusus, bukan "sudah tersalin". */
function syncLabel(items: Array<SyncItem | null | undefined>): MetaSignupLabel | null {
  const present = items.filter((item): item is SyncItem => Boolean(item));
  if (present.length === 0) return null;
  if (present.some(item => item.state === 'failed')) return 'syncFailed';
  if (present.some(item => item.state === 'requested')) return 'syncRunning';
  if (present.some(item => item.state === 'completed' &&
    typeof item.last_error === 'string' && item.last_error.startsWith('customer_declined_history'))) {
    return 'syncHistoryDeclined';
  }
  return 'syncDone';
}

async function loadSdk(session: Session): Promise<SDK> {
  let sdk = sdkWindow().FB;
  if (!sdk) {
    await new Promise<void>((resolve, reject) => {
      const existing = document.querySelector<HTMLScriptElement>('script[data-vn-meta-sdk]');
      const script = existing || document.createElement('script');
      let timer: ReturnType<typeof setTimeout>;
      const cleanup = () => {
        clearTimeout(timer); script.removeEventListener('load', loaded); script.removeEventListener('error', failed);
      };
      const loaded = () => { cleanup(); resolve(); };
      const failed = () => { cleanup(); script.remove(); reject(new Error('sdkLoad')); };
      timer = setTimeout(failed, 12000);
      script.addEventListener('load', loaded); script.addEventListener('error', failed);
      if (!existing) {
        script.async = true; script.crossOrigin = 'anonymous'; script.dataset.vnMetaSdk = '1';
        script.src = 'https://connect.facebook.net/en_US/sdk.js'; document.head.appendChild(script);
      }
    });
    sdk = sdkWindow().FB;
  }
  if (!sdk) throw new Error('sdkMissing');
  sdk.init({appId: session.app_id, version: session.graph_version, autoLogAppEvents: false, xfbml: false});
  return sdk;
}

export type PreparedMetaSignup = { session: Session; sdk: SDK };

export async function prepareMetaSignup(mode: MetaSignupMode, { headers, reconnect = false }: {
  headers?: Record<string, string>; reconnect?: boolean;
} = {}): Promise<PreparedMetaSignup> {
  const session = await apiFetch<Session>(root + '/signup/start', {
    method: 'POST', body: JSON.stringify(reconnect ? { mode, reconnect } : { mode }), headers,
  });
  if (session.mode !== mode
      || (mode === 'coexistence' && session.feature_type !== 'whatsapp_business_app_onboarding')
      || (mode === 'standard' && session.feature_type)) throw new Error('errorModeMismatch');
  return { session, sdk: await loadSdk(session) };
}

export function metaSignupPublicError(error: unknown) {
  if (error instanceof ApiError) {
    try {
      const message = JSON.parse(error.detail).detail;
      if (typeof message === 'string') return message;
    } catch { /* Non-JSON provider or proxy error. */ }
  }
  return error instanceof Error && ['sdkLoad', 'sdkMissing', 'errorModeMismatch'].includes(error.message) ? error.message : 'uncertain';
}

/** Status Embedded Signup dipakai halaman Integrasi untuk pemilih mode + badge mode aktif. */
export function useMetaSignupStatus() {
  return useQuery({
    queryKey: ['meta-signup-status'],
    queryFn: async (): Promise<Status> => {
      // Embedded Signup is not part of the OSS backend. Read the existing
      // owner Meta status instead of calling a removed /signup/status route.
      const current = await apiFetch<{
        connected?: boolean | null;
        verified?: boolean | null;
        mode?: MetaSignupMode | null;
      }>(root);
      return {
        available: false,
        bound: current?.connected === true && current?.verified !== false,
        mode: current?.mode ?? null,
        checks: null,
        calling_supported: false,
        sync: null,
        next_required_action: null,
      };
    },
    retry: false,
  });
}

export function MetaSignup({ mode, prepared, compact = false, reconnect = false }: {
  mode?: MetaSignupMode | null;
  prepared?: PreparedMetaSignup;
  compact?: boolean;
  reconnect?: boolean;
} = {}) {
  const { locale } = useT();
  const label = (key: MetaSignupLabel) => metaSignupLabel(key, locale);
  const permissionLabel = (value?: boolean | null) => label(value == null ? 'unknown' : value ? 'granted' : 'notGranted');
  const status = useMetaSignupStatus();
  const queryClient = useQueryClient();
  const [session,setSession] = useState<Session | null>(prepared?.session ?? null);
  const [busy,setBusy] = useState(false);
  const [syncBusy,setSyncBusy] = useState(false);
  const [inPopup,setInPopup] = useState(false);
  const [error,setError] = useState('');
  const [pin,setPin] = useState('');
  const [registration,setRegistration] = useState(false);
  const [templates,setTemplates] = useState<Template[] | null>(null);
  const [cursor,setCursor] = useState<string | null>(null);
  const sdk = useRef<SDK | null>(prepared?.sdk ?? null);
  const preparing = useRef(false);
  const cleanup = useRef<(() => void) | null>(null);
  const mounted = useRef(true);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; cleanup.current?.(); }; }, []);
  const bound = status.data;
  const mayOpenSignup = !status.isError && !!bound?.available && (reconnect || bound.bound === false);
  const checks = bound?.checks;
  // `mode` adalah pilihan dari pemilih di halaman: `null` = belum dipilih (pemilih yang
  // memandu). Tanpa prop sama sekali, komponen tetap berjalan sebagai alur standar.
  const selectedMode: MetaSignupMode | null = mode === undefined ? 'standard' : mode;
  // Saat sudah tertaut, server adalah sumber kebenaran mode; sebelum tertaut, pilihan pemilih
  // di halaman (prop) dipakai dan dikonfirmasi lagi oleh respons `/signup/start`.
  const activeMode: MetaSignupMode = bound?.bound
    ? (bound.mode ?? selectedMode ?? 'standard')
    : (session?.mode ?? selectedMode ?? 'standard');
  const coexistence = activeMode === 'coexistence';
  const boundCoexistence = Boolean(bound?.bound) && activeMode === 'coexistence';
  const syncState = boundCoexistence ? syncLabel([bound?.sync?.contacts, bound?.sync?.history]) : null;
  const checkRows: Array<[string, string]> = [
    [label('management'), permissionLabel(checks?.permissions.whatsapp_business_management)],
    [label('messaging'), permissionLabel(checks?.permissions.whatsapp_business_messaging)],
    [label('numberStatus'), checks?.phone_status || label('unknown')],
    [label('subscription'), checks?.subscribed == null ? label('unknown') : checks.subscribed ? label('subscribed') : label('notSubscribed')],
  ];
  // Panggilan telepon AI bukan kapabilitas nomor coexistence — jangan tampilkan sebagai baris izin.
  if (!coexistence) checkRows.push(['Calling API', checks?.calling || label('unknown')]);

  async function prepare() {
    if (!selectedMode || preparing.current || !mayOpenSignup) return;
    preparing.current = true;
    setBusy(true); setError(''); setSession(null);
    try {
      const next = await prepareMetaSignup(selectedMode, { reconnect });
      if (mounted.current) {
        sdk.current = next.sdk;
        setSession(next.session);
      }
    } catch (err) {
      if (mounted.current) setError(metaSignupPublicError(err));
    } finally {
      preparing.current = false;
      if (mounted.current) setBusy(false);
    }
  }

  function cancelSession() {
    cleanup.current?.(); setSession(null); setInPopup(false);
  }

  function openPopup() {
    if (!session || !sdk.current || inPopup || cleanup.current || !mayOpenSignup) return;
    if (Date.parse(session.expires_at) <= Date.now()) {
      setError('expired'); setSession(null); return;
    }
    const popupMode = session.mode ?? selectedMode ?? 'standard';
    let code = '';
    let assets: SignupAssets | null = null;
    let closed = false;
    let timer: ReturnType<typeof setTimeout>;
    function release() {
      closed = true; clearTimeout(timer); window.removeEventListener('message', onMessage);
      code = ''; assets = null; cleanup.current = null;
    }
    function stop(message: string) {
      if (closed) return;
      release(); setInPopup(false); setSession(null); setError(message);
    }
    function finishIfReady() {
      if (!assets || !code || closed || !session) return;
      // `event` asli dari postMessage ikut dikirim agar backend bisa mencocokkan mode sesi.
      const payload = {state: session.state, code, ...assets};
      release(); setInPopup(false); setBusy(true); setSession(null);
      void apiFetch(root+'/signup/finish', {method:'POST', body:JSON.stringify(payload)})
        .then(() => Promise.all([status.refetch(), queryClient.invalidateQueries({ queryKey: ['meta-channel'] })]))
        .catch(err => { if (mounted.current) setError(metaSignupPublicError(err)); })
        .finally(() => { if (mounted.current) setBusy(false); });
    }
    function waitForOtherPart() {
      clearTimeout(timer);
      timer = setTimeout(() => stop('incomplete'), 24000);
    }
    function onMessage(event: MessageEvent) {
      if (closed || !event.source || event.source === window) return;
      const result = readSignupEvent(event.origin, event.data);
      if (!result) return;
      if (result.kind === 'cancel') return stop('cancelled');
      if (result.kind === 'error') return stop('unfinished');
      if (result.kind !== 'assets') return stop('unsupported');
      assets = result.assets; waitForOtherPart(); finishIfReady();
    }
    setError(''); setInPopup(true);
    cleanup.current = release;
    window.addEventListener('message', onMessage);
    timer = setTimeout(() => stop('expired'), Math.max(1, Date.parse(session.expires_at)-Date.now()));
    try {
      // This call stays inside the click gesture so browser popup controls work.
      sdk.current.login(response => {
        if (closed) return;
        if (!response?.authResponse?.code) return stop('missingGrant');
        code = response.authResponse.code; waitForOtherPart(); finishIfReady();
      }, {config_id:session.config_id, response_type:'code', override_default_response_type:true,
        extras: popupMode === 'coexistence'
          ? {setup:{}, featureType:'whatsapp_business_app_onboarding'}
          : {setup:{}}});
    } catch { stop('blockedPopup'); }
  }

  async function setup(action: 'refresh' | 'subscribe' | 'register') {
    if (!bound?.binding_key) return;
    setBusy(true); setError('');
    try {
      await apiFetch(root+'/signup/'+action, {method:'POST',body:JSON.stringify({
        binding_key:bound.binding_key, ...(action==='register'? {pin}:{}),
      })});
      setRegistration(false); await status.refetch();
    } catch (err) { setError(metaSignupPublicError(err)); } finally { setPin(''); setBusy(false); }
  }
  async function requestSync() {
    if (!bound?.binding_key) return;
    setSyncBusy(true); setError('');
    let failure = '';
    // Tombol "Salin kontak & riwayat" meminta kedua jenis sinkronisasi. Backend mengizinkan
    // satu permintaan per jenis; setelahnya tidak ada tombol coba lagi (status dibaca ulang).
    for (const syncType of ['contacts', 'history'] as const) {
      try {
        await apiFetch(root+'/signup/sync', {method:'POST',body:JSON.stringify({
          binding_key:bound.binding_key, sync_type:syncType,
        })});
      } catch (err) {
        // Kegagalan Graph tetap dicatat backend sebagai `failed`; baca ulang agar status jujur.
        failure = failure || metaSignupPublicError(err);
      }
    }
    if (mounted.current) {
      if (failure) setError(failure);
      await status.refetch();
      setSyncBusy(false);
    }
  }
  // Sebelum mode dipilih, bagian ini tidak punya aksi: pemilih mode di halaman yang memandu.
  if (bound?.available === true && bound.bound === false && !selectedMode) return null;

  async function readTemplates(after: string | null = null) {
    setBusy(true); setError('');
    try {
      const list = await apiFetch<{items:Template[];next_cursor:string|null}>(root+'/templates'+
        (after ? '?after='+encodeURIComponent(after) : ''));
      setTemplates(old => after ? [...(old || []), ...list.items] : list.items); setCursor(list.next_cursor);
    } catch (err) { setError(metaSignupPublicError(err)); } finally { setBusy(false); }
  }
  if (compact) return (
    <div className="space-y-3">
      {status.isPending ? <p role="status" className="text-sm text-muted-foreground">{label('checking')}</p>
        : status.isError ? <p role="alert" className="text-sm text-destructive">{label('connectUncertain')}</p>
        : !mayOpenSignup ? <p role="status" className="text-sm text-muted-foreground">{label('connectSetupBlocked')}</p>
        : <>
            <p className="text-sm text-muted-foreground">{label('connectHandoff')}</p>
            {session ? <Button type="button" disabled={busy || inPopup} onClick={openPopup}>
              {inPopup ? label('waitingPopup') : label('connectOpen')}
            </Button> : <Button type="button" disabled={busy} onClick={() => void prepare()}>
              {busy ? label('connectPending') : label('prepare')}
            </Button>}
          </>}
      {error && <p role="alert" className="text-sm text-destructive">{metaSignupError(error, locale)}</p>}
    </div>
  );

  return <section className="space-y-3 rounded-xl border border-border bg-card p-4">
    <div className="flex flex-wrap items-center gap-2">
      <h2 className="text-base font-semibold">WhatsApp Cloud API</h2>
      {bound?.bound && bound.mode
        ? <span className="inline-flex items-center whitespace-nowrap rounded-full bg-secondary px-2.5 py-0.5 text-xs font-semibold text-muted-foreground">
          {label(bound.mode === 'coexistence' ? 'modeCoexistenceBadge' : 'modeStandardBadge')}
        </span>
        : null}
    </div>
    {status.isPending ? <p role="status">{label('checking')}</p>
      : status.isError ? <p role="alert">{metaSignupError(metaSignupPublicError(status.error), locale)} <Button onClick={() => void status.refetch()}>{label('retry')}</Button></p>
      : !bound?.available ? <p className="text-sm text-muted-foreground">{label('pending')}</p>
      : !bound.bound ? (selectedMode ? <>
        {coexistence ? (
          // §3 — konsekuensi mode coexistence dibaca sebelum jendela Meta terbuka.
          <fieldset className="space-y-2 rounded-lg border border-border p-3">
            <legend className="font-medium">{label('modeCoexistenceTitle')}</legend>
            <ol className="list-decimal space-y-1 pl-5 text-sm">
              {(['coexistStep1','coexistStep2','coexistStep3','coexistStep4','coexistStep5'] as const)
                .map(step => <li key={step}>{label(step)}</li>)}
            </ol>
            <div className="flex flex-wrap gap-2">
              {session ? <>
                <Button disabled={inPopup || busy} onClick={openPopup}>{inPopup ? label('waitingPopup') : label('openPopup')}</Button>
                <Button variant="outline" onClick={cancelSession}>{label('coexistCancel')}</Button>
              </> : <Button disabled={busy} onClick={() => void prepare()}>{label('prepare')}</Button>}
            </div>
          </fieldset>
        ) : (
          // Standard mode mewajibkan akun WhatsApp Business di HP dihapus lebih dulu (perilaku Meta).
          <fieldset className="space-y-2 rounded-lg border border-border p-3">
            <legend className="font-medium">{label('modeStandardTitle')}</legend>
            <p className="text-sm text-muted-foreground">{label('intro')}</p>
            <ol className="list-decimal space-y-1 pl-5 text-sm">
              {(['standardStep1','standardStep2'] as const).map(step => <li key={step}>{label(step)}</li>)}
            </ol>
            <div className="flex flex-wrap gap-2">
              {session ? <>
                <Button disabled={inPopup || busy} onClick={openPopup}>{inPopup ? label('waitingPopup') : label('openPopup')}</Button>
                <Button variant="outline" onClick={cancelSession}>{label('cancel')}</Button>
              </> : <Button disabled={busy} onClick={() => void prepare()}>{label('prepare')}</Button>}
            </div>
          </fieldset>
        )}
      </> : null) : <>
        <p className="text-sm">{label(coexistence ? 'statusCoexistence' : 'statusStandard')}</p>
        <dl className="grid gap-2 text-sm sm:grid-cols-2">
          {checkRows.map(([term,value]) => <div key={term}><dt className="text-muted-foreground">{term}</dt><dd>{value}</dd></div>)}
        </dl>
        {coexistence
          ? <p className="text-sm">{label('callingInactive')}</p>
          : checks?.calling === 'DISABLED' && <p className="text-sm">{label('callingOff')}</p>}
        {boundCoexistence && (syncState !== null || bound?.next_required_action === 'sync_contacts') && <div className="space-y-2">
          {syncState && <p className="text-sm">{label(syncState)}</p>}
          {bound?.next_required_action === 'sync_contacts' &&
            <Button disabled={busy || syncBusy} onClick={() => void requestSync()}>{label('syncContacts')}</Button>}
        </div>}
        {checks?.checked_at && <p className="text-xs text-muted-foreground">{label('checked')} {new Date(checks.checked_at).toLocaleString(locale === 'en' ? 'en-US' : 'id-ID')}</p>}
        <div className="flex flex-wrap gap-2">
          <Button disabled={busy} variant="outline" onClick={() => void setup('refresh')}>{label('refresh')}</Button>
          {checks?.subscribed === false && <Button disabled={busy} onClick={() => void setup('subscribe')}>{label('subscribe')}</Button>}
          {['PENDING','DISCONNECTED'].includes(checks?.phone_status || '') &&
            <Button disabled={busy} variant="outline" onClick={() => setRegistration(!registration)}>{label('register')}</Button>}
          <Button disabled={busy} variant="outline" onClick={() => void readTemplates()}>{label('templates')}</Button>
        </div>
        {registration && <fieldset className="space-y-2 rounded-lg border border-border p-3">
          <legend className="font-medium">{label('registerTitle')}</legend>
          <p className="text-sm">{label('registerHelp')}</p>
          <label className="grid gap-1 text-sm">{label('pin')}
            <input type="password" inputMode="numeric" autoComplete="new-password" maxLength={6} value={pin}
              className="min-h-11 rounded-lg border border-input bg-background px-3" onChange={e=>setPin(e.target.value)} /></label>
          <Button disabled={busy || !/^[0-9]{6}$/.test(pin)} onClick={() => void setup('register')}>{label('confirmRegistration')}</Button>
        </fieldset>}
        {templates && <div className="space-y-2"><h3 className="font-medium">{label('catalogue')}</h3>
          {templates.length===0 ? <p className="text-sm">{label('emptyCatalogue')}</p> : <ul className="divide-y divide-border">
            {templates.map(item=><li className="py-2 text-sm" key={item.id}><strong>{item.name}</strong> · {item.language} · {item.category} · {item.status}</li>)}</ul>}
          {cursor && <Button disabled={busy} variant="outline" onClick={() => void readTemplates(cursor)}>{label('more')}</Button>}
        </div>}
      </>}
    {error && <p role="alert" className="text-sm text-destructive">{metaSignupError(error, locale)}</p>}
  </section>;
}
