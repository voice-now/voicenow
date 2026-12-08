'use client';
import Link from 'next/link';
import { useCallback, useEffect, useRef, useState } from 'react';
import { Checkbox } from '@/components/ui/checkbox';
import { Label } from '@/components/ui/label';
import { getSupabase } from '@/lib/supabase';
import { useT } from '@/lib/i18n/use-t';

// CNS-04: gate persetujuan sebelum nomor WhatsApp tersambung.
// CNS-05 (keputusan user 2026-09-23) memindahkannya ke LANGKAH 5: kartu ini kini
// komponen terkendali tanpa tombol sendiri — tombol utama WizardNav langkah 5
// ("Setuju & terbitkan agen") yang menjadi aksinya (satu primary action per area,
// docs/16 §5), dan langkah 6 kembali murni QR.
// Kenapa ada: pelanggan menautkan nomor bisnisnya ke layanan yang — menurut ketentuan
// kami sendiri (docs /terms v1.3) — bisa ditinjau atau dibatasi Meta tanpa pengembalian
// dana. Sampai CNS-04, fakta itu tidak pernah tampil di titik keputusan.
//
// Versi yang dicatat ke public.consents adalah versi teks yang BENAR-BENAR tampil,
// bukan "yang terbaru" — mengubah copy consent di kamus WAJIB menaikkan DOC_VERSION.
// c1.1 (24 Sep): checkbox dipersingkat jadi "Saya telah membaca dan menyetujui
// ketentuan di atas" — klausul materialnya (bukan layanan resmi Meta, WhatsApp
// dapat meninjau/membatasi nomor) tetap tampil penuh di §5 dokumen yang wajib
// digulir sebelum checkbox aktif, jadi tidak ada fakta yang hilang dari titik keputusan.
// c1.3 (21 Okt): identitas baru untuk copy consent yang diubah setelah c1.2 dipin
// (9dafa0e2); isi c1.2 lama diarsip di docs/legal/archive/.
// c1.4 (26 Okt): §3 direkonsiliasi dengan N02 — agen tidak pernah mengirim sendiri;
// satu-satunya kirim = pesan status pemesanan yang disetujui staf satu per satu,
// hanya ke penelepon bisnis, bila fitur aktif dan sesi tersambung. Isi c1.3
// diarsip di docs/legal/archive/.
import { POLICY_DEFAULT, policyFailureMessage, readPolicy, type AcknowledgedSnapshot, type PolicyResult } from '@/lib/policy';
import { usePolicy } from '@/lib/queries';
import { projectUrl } from '@/lib/project-site';

export async function policySnapshot(): Promise<PolicyResult> {
  const read = await readPolicy();
  if (read.ok) return read.result;
  return { policy: POLICY_DEFAULT, source: 'fallback' };
}

const SCROLL_EPS = 8;

// ponytail: cukup untuk menandai **tebal** di copy consent — bukan renderer markdown.
function bold(s: string) {
  return s.split('**').map((part, i) => (i % 2 ? <strong key={i} className="font-semibold text-foreground">{part}</strong> : part));
}

/** Catat bukti persetujuan. Melempar bila gagal — pemanggil WAJIB tidak melanjutkan
 *  penerbitan, karena tanpa catatan gate ini tidak ada gunanya.
 *  Fail-closed (UI-R1): snapshot = versi yang DITAMPILKAN & diakui user (bukan
 *  refetch baru); metadata gagal/fallback = tidak boleh INSERT. Versi berubah
 *  antara baca & tulis = tulis ulang hanya setelah baca-ulang & akui ulang.
 *  c1.5 (AIH-INBOX-20261103): satu persetujuan gabungan — setelah baris consents
 *  tercatat, bukti consent Inbox dicatat dari accept yang sama (notice kanonis
 *  per-locale; teks i18n inboxDisclosure = teks kanonis, dipin test). Gagal di
 *  tahap kedua mempertahankan bukti panggilan, tetapi menghentikan publish dan
 *  meminta pengguna membaca/menyetujui ulang. Tidak ada retry persetujuan diam-diam. */
export async function recordConsent(
  tenantId: string,
  scrolledToEnd: boolean,
  acknowledged: AcknowledgedSnapshot | null,
  inbox?: { text: string; locale: 'id' | 'en' },
  { linkAlreadyCurrent = false }: { linkAlreadyCurrent?: boolean } = {},
): Promise<void> {
  if (!acknowledged) throw new Error('policy metadata unavailable — retry before consent');
  if (!scrolledToEnd) throw new Error('scroll to end before consent');
  const read = await readPolicy();
  if (!read.ok) throw new Error(policyFailureMessage(read.failure, 'id'));
  const current = read.result.policy;
  const shown = acknowledged.policy;
  if (
    current.terms_version !== shown.terms_version ||
    current.privacy_version !== shown.privacy_version ||
    current.consent_version !== shown.consent_version ||
    current.status !== shown.status ||
    current.effective_at !== shown.effective_at
  ) {
    throw new Error('policy changed since reading — reread and re-acknowledge');
  }
  const supabase = getSupabase();
  const { data: { session } } = await supabase.auth.getSession();
  const userId = session?.user?.id;
  if (!userId) throw new Error('no session');
  if (!linkAlreadyCurrent) {
    const { error } = await supabase.from('consents').insert({
      tenant_id: tenantId,
      user_id: userId,
      kind: 'whatsapp_link',
      doc_version: shown.consent_version,
      terms_version: shown.terms_version,
      privacy_version: shown.privacy_version,
      scrolled_to_end: scrolledToEnd,
      user_agent: navigator.userAgent,
    });
    if (error) throw error;
  }
  if (inbox && inbox.text) {
    const { apiFetch, getAuthHeader } = await import('@/lib/api');
    const auth = await getAuthHeader();
    const notice = await apiFetch<{ tenant_id: string; revision: string; version: string }>(
      '/api/inbox/consent',
      { params: { locale: inbox.locale }, headers: { ...auth } },
    );
    if (notice.tenant_id !== tenantId) throw new Error('tenant changed during consent');
    await apiFetch('/api/inbox/consent', {
      method: 'POST',
      headers: { ...auth, 'Content-Type': 'application/json' },
      body: JSON.stringify({
        tenant_id: tenantId,
        expected_revision: notice.revision,
        version: notice.version,
        displayed_text: inbox.text,
        explicit_opt_in: true,
        locale: inbox.locale,
      }),
    });
  }
}

// tenantId sengaja tetap wajib meski INSERT-nya pindah ke recordConsent: kartu ini
// hanya sah untuk satu tenant, jadi pemanggil tetap harus menyebutkan yang mana.
export default function ConsentCard({ tenantId, onReadyChange, onSnapshotChange, recoveryNonce, flat = false, readOnly = false }: {
  tenantId: string;
  onReadyChange: (ready: boolean) => void;
  onSnapshotChange?: (snap: AcknowledgedSnapshot | null) => void;
  recoveryNonce?: number;
  flat?: boolean;
  readOnly?: boolean;
}) {
  const { t, locale } = useT();
  const tc = t.onboarding.consent;
  const lang: 'id' | 'en' = locale === 'en' ? 'en' : 'id';
  const { data: policyResp, isLoading: policyLoading, isError: policyQueryError, error: policyQueryErr, refetch: refetchPolicy } = usePolicy();
  const policy = policyResp?.policy ?? POLICY_DEFAULT;
  const policySource = policyResp?.source ?? 'fallback';
  const policyFailure = policyResp?.failure ?? (policyQueryErr as unknown as { policyFailure?: import('@/lib/policy').PolicyFailure } | null)?.policyFailure ?? null;
  const metadataBlocked = policyLoading || policyQueryError || policySource !== 'api' || policyFailure !== null;
  const boxRef = useRef<HTMLDivElement>(null);
  const onSnapshotChangeRef = useRef(onSnapshotChange);
  onSnapshotChangeRef.current = onSnapshotChange;
  const [atEnd, setAtEnd] = useState(false);
  const [checked, setChecked] = useState(false);
  const [ack, setAck] = useState<AcknowledgedSnapshot | null>(null);
  const [progress, setProgress] = useState(0);

  // Identity of the DISPLAYED document: tenant + locale + exact metadata.
  // Any change (or unavailability) clears reading progress + ack so the user
  // must reread and re-check — never a tick carried over onto a new snapshot.
  const docKey = `${tenantId}|${lang}|${policy.terms_version}|${policy.privacy_version}|${policy.consent_version}|${policy.status}|${policy.effective_at ?? ''}|${policySource}`;
  const mountedRef = useRef(false);
  useEffect(() => {
    if (!mountedRef.current) {
      mountedRef.current = true;
      if (metadataBlocked) {
        setChecked(false);
        setAck(null);
      }
      return;
    }
    setAtEnd(false);
    setChecked(false);
    setAck(null);
    setProgress(0);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [docKey]);
  useEffect(() => {
    if (metadataBlocked) {
      setChecked(false);
      setAck(null);
    }
  }, [metadataBlocked]);
  // UIF03-RECOVERY: parent requests a fresh reread after a failed consent
  // write (policy moved under us). Refetch, then the docKey change clears
  // ready/ack so the user must scroll + explicitly re-check the NEW snapshot.
  useEffect(() => {
    if (recoveryNonce) {
      setAtEnd(false);
      setChecked(false);
      setAck(null);
      setProgress(0);
      if (boxRef.current) boxRef.current.scrollTop = 0;
      void refetchPolicy();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [recoveryNonce]);

  // Sekali true tetap true: pembaca sudah sampai dasar, mengecilkan jendela tidak
  // membatalkan fakta itu.
  const syncAtEnd = useCallback(() => {
    const el = boxRef.current;
    if (!el) return;
    // RUX-V5: elemen tersembunyi melaporkan clientHeight 0 → tanpa penjaga ini gate
    // bisa terbuka sendiri sebelum dokumen benar-benar terlihat.
    if (el.clientHeight < 24) return;
    const max = el.scrollHeight - el.clientHeight;
    setProgress(max <= 0 ? 100 : Math.min(100, Math.round((el.scrollTop / max) * 100)));
    if (el.scrollTop + el.clientHeight >= el.scrollHeight - SCROLL_EPS) setAtEnd(true);
  }, []);
  useEffect(syncAtEnd, [syncAtEnd]);

  // ready = tergulir sampai dasar DAN tercentang DAN metadata valid DAN ada
  // snapshot diakui untuk dokumen yang DITAMPILKAN. Dilaporkan ke langkah 5,
  // yang memakainya untuk membuka tombol utama. Metadata gagal = tombol tetap
  // terkunci. ready ⇒ scrolled_to_end + snapshot diakui.
  const ready = !readOnly && atEnd && checked && !metadataBlocked && ack !== null;
  useEffect(() => { onReadyChange(ready); }, [ready, onReadyChange]);
  useEffect(() => {
    onSnapshotChangeRef.current?.(ack);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ack]);

  return (
    <div data-testid="consent-card" className={flat ? "space-y-3" : "space-y-3 rounded-xl border bg-card p-3 sm:space-y-4 sm:p-5"}>
      <h2 className="text-sm font-semibold tracking-tight sm:text-base">{tc.title}</h2>

      {/* RUX-V5: garis kemajuan membaca — memberi tahu seberapa jauh dari akhir,
          menggantikan tombol "Lanjut ke bawah" melayang yang bisa menutupi baris
          terakhir dan menembus gate. */}
      <div className="h-[3px] w-full overflow-hidden rounded-full bg-muted" role="progressbar"
        aria-label={tc.readingProgress} aria-valuemin={0} aria-valuemax={100} aria-valuenow={atEnd ? 100 : progress}>
        <span className="block h-full rounded-full bg-primary transition-[width] duration-200" style={{ width: `${atEnd ? 100 : progress}%` }} />
      </div>

      <div className="relative">
        <div
          ref={boxRef}
          onScroll={syncAtEnd}
          tabIndex={0}
          role="region"
          aria-label={tc.scrollboxAria}
          id="consent-scrollbox"
          data-testid="consent-scrollbox"
          className={flat ? "h-[min(56dvh,560px)] overflow-y-auto pr-2 text-sm leading-relaxed text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-1 sm:h-[min(52dvh,560px)]" : "h-[min(60dvh,520px)] overflow-y-auto rounded-lg border bg-background px-3 py-3 text-sm leading-relaxed text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-1 sm:h-[min(46dvh,420px)] sm:px-5 sm:py-4"}
        >
          <div className="space-y-3 [&>h3]:pt-2 [&>h3]:text-sm [&>h3]:font-semibold [&>h3]:text-foreground">
            <p>{tc.intro}</p>

            <h3>{tc.s1Title}</h3>
            <p>{bold(tc.s1a)}</p>
            <p>{tc.s1b}</p>

            <h3>{tc.s2Title}</h3>
            <p>{tc.s2a}</p>
            <p>{tc.s2b}</p>

            <h3>{tc.s3Title}</h3>
            <p>{tc.s3a}</p>
            <p>{tc.s3b}</p>

            <h3 data-testid="consent-inbox-title">{tc.inboxTitle}</h3>
            <p data-testid="consent-inbox-disclosure">{tc.inboxDisclosure}</p>

            <h3>{tc.s4Title}</h3>
            <p>{tc.s4a}</p>
            <p>{tc.s4b}</p>

            <h3>{tc.s5Title}</h3>
            <p>{bold(tc.s5a)}</p>
            <p>{bold(tc.s5b)}</p>
            <p>{tc.s5c}</p>
            <p>{bold(tc.s5d)}</p>
            <p>{bold(tc.s5e)}</p>
            <p>{tc.s5f}</p>

            <h3>{tc.s6Title}</h3>
            <p>{bold(tc.s6a)}</p>
            <p>{bold(tc.s6b)}</p>
            <p>{tc.s6c}</p>
            <p>{bold(tc.s6d)}</p>
            <p className="text-xs italic">{tc.s6note}</p>

            <h3>{tc.s7Title}</h3>
            <p>{tc.s7a}</p>
            <p>{bold(tc.s7b)}</p>
            <p>{bold(tc.s7c)}</p>

            <h3>{tc.s8Title}</h3>
            <p>{bold(tc.s8a)}</p>
            <p>{bold(tc.s8b)}</p>

            <h3>{tc.s9Title}</h3>
            <p>{tc.s9a}</p>

            <p className="pt-2">
              {tc.closingPre}
              <Link href={projectUrl('/terms')} target="_blank" rel="noreferrer" className="font-medium text-primary underline underline-offset-2">
                {tc.termsLink}
              </Link>
              {tc.closingMid}
              <Link href={projectUrl('/privacy')} target="_blank" rel="noreferrer" className="font-medium text-primary underline underline-offset-2">
                {tc.privacyLink}
              </Link>
              {tc.closingPost}
            </p>
          </div>
        </div>

      </div>

      {!atEnd ? (
        <button
          type="button"
          data-testid="consent-scroll-down"
          onClick={() => {
            const el = boxRef.current;
            if (!el) return;
            const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
            el.scrollTo({ top: el.scrollHeight, behavior: reduce ? 'auto' : 'smooth' });
            syncAtEnd();
          }}
          className="inline-flex min-h-11 items-center text-sm font-medium text-primary underline underline-offset-2"
        >
          {tc.scrollDown}
        </button>
      ) : null}

      {metadataBlocked ? (
        <p role="alert" data-testid="consent-policy-error" className="rounded-md border border-destructive/40 bg-destructive/5 px-3 py-2 text-sm text-destructive">
          {policyLoading
            ? (lang === 'en' ? 'Loading policy metadata…' : 'Memuat metadata kebijakan…')
            : policyFailure
              ? policyFailureMessage(policyFailure, lang)
              : (lang === 'en'
                ? 'Policy metadata unavailable. Retry — consent stays blocked.'
                : 'Metadata kebijakan tidak tersedia. Coba lagi — persetujuan tetap diblokir.')}
          {!policyLoading ? (
            <button
              type="button"
              id="consent-policy-retry"
              data-testid="consent-policy-retry"
              onClick={() => void refetchPolicy()}
              className="ml-2 font-medium underline underline-offset-2"
            >
              {lang === 'en' ? 'Retry' : 'Coba lagi'}
            </button>
          ) : null}
        </p>
      ) : null}
      <div className="flex items-start gap-3">
        <Checkbox
          id="consent-accept"
          data-testid="consent-checkbox"
          disabled={readOnly || !atEnd || metadataBlocked}
          checked={checked}
          onCheckedChange={(v) => {
            const next = v === true;
            setChecked(next);
            // The ack binds the EXACT immutable DISPLAYED snapshot to this
            // explicit checkbox event — checking an old tick onto a refetched
            // policy is impossible: any metadata change already cleared this.
            setAck(next && !metadataBlocked
              ? { policy: { ...policy }, acknowledgedAt: new Date().toISOString() }
              : null);
          }}
          className="mt-0.5 h-5 w-5"
        />
        <span className="min-w-0 space-y-1">
          <Label htmlFor="consent-accept" className={`block text-sm leading-relaxed ${atEnd ? 'text-foreground' : 'text-muted-foreground'}`}>
            {tc.checkboxLabel}
          </Label>
        </span>
      </div>
    </div>
  );
}
