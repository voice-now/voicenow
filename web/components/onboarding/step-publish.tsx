'use client';
import { useMemo, useState } from 'react';
import { useRouter } from 'next/navigation';
import { getSupabase } from '@/lib/supabase';
import { ApiError, apiFetch } from '@/lib/api';
import WizardNav from '@/components/onboarding/wizard-nav';
import ConsentCard, { recordConsent } from '@/components/onboarding/consent-card';
import { focusFirstField } from '@/components/ui/field-error';
import type { AcknowledgedSnapshot } from '@/lib/policy';
import { friendlyErr } from '@/lib/onboarding-provision';
import { useT } from '@/lib/i18n/use-t';
import { usePersonas } from '@/lib/queries';

/** Sinyal lead dari landing (?plan=) — BUKAN pilihan paket dan tidak pernah menagih (TRL-03). */
function leadIntent(): string {
  if (typeof window === 'undefined') return 'trial';
  const raw = localStorage.getItem('plan_intent');
  return raw === 'starter' || raw === 'pro' || raw === 'business' ? raw : 'trial';
}

// Langkah 5: Terbitkan & sambungkan WhatsApp. TRL-03 menghapus pemilih paket dari
// SELURUH onboarding (docs/14 §1 baris 3b, keputusan user 2026-09-23): setiap akun
// otomatis dapat trial fitur Pro 50 menit, jamnya mulai saat QR tersambung, tidak ada
// tagihan otomatis, dan paket dipilih nanti di /billing dari pemakaian nyata.
// CNS-05 (keputusan user 2026-09-23): layar ini = LAYAR PERSETUJUAN + tindakan terbit.
// ONB-L2 (keputusan user 6 Okt 2026): layar ini HANYA consent → draft → RPC publish
// (cepat, detik) lalu langsung pindah ke langkah 6. Provision container yang lama
// (1–2 menit) dijalankan DI langkah 6 dengan panel interaktif in-page — tombol
// "Menerbitkan…" tidak lagi menggantung menutupi seluruh durasi provision.
// Alur: recordConsent (WAJIB lebih dulu — gagal = tidak menerbitkan apa pun) →
// plan_intent (sinyal lead) + onboarding_step=6 → tulis draft
// (agent_config_draft/workflow_config) → RPC /api/agents/me/publish → onPublished()
// (wizard lanjut ke langkah 6 yang menjalankan provisionDraftTenant).
export default function StepPublish({
  tenant,
  onBack,
  onPublished,
}: {
  tenant?: any;
  onBack?: () => void;
  onPublished?: () => void;
}) {
  const { t, locale } = useT();
  const tp = t.onboarding.publish;
  const router = useRouter();
  const [submitting, setSubmitting] = useState(false);
  const [err, setErr] = useState('');
  const [errDetail, setErrDetail] = useState('');
  const [consentReady, setConsentReady] = useState(false);
  const [consentAck, setConsentAck] = useState<AcknowledgedSnapshot | null>(null);
  const [consentFailed, setConsentFailed] = useState(false);
  // FU01-A: server (RPC publish) menolak consent — versi berubah/baris tak tercatat.
  const [consentStale, setConsentStale] = useState(false);
  // UIF03-RECOVERY: bumped when recordConsent fails so the card refetches and
  // the user rereads + re-checks the fresh snapshot; the failed write left
  // zero consent/publish rows, so the same CTA is a safe explicit retry.
  const [recoveryNonce, setRecoveryNonce] = useState(0);

  const cfg = tenant?.agent_config || {};
  const bizName = tenant?.name || cfg.agent_name || '—';
  const agentLang = String(cfg.language || 'id');
  const langLabel = t.common.agentLanguage[agentLang === 'en' ? 'en' : agentLang === 'auto' ? 'auto' : 'id'];
  // Alias vertical lama (restaurant/clinic) menunjuk label template yang sama.
  const templateLabels: Record<string, string> = {
    ...t.common.template,
    restaurant: t.common.template.restoran,
    clinic: t.common.template.klinik,
  };
  // Template mengikuti jenis bisnis (temuan uji 20 Sep #1) — fallback derivasi
  // bila workflow_template belum tersimpan.
  const TEMPLATE_BY_VERTICAL: Record<string, string> = {
    villa: 'villa',
    restaurant: 'restoran',
    clinic: 'klinik',
    retail: 'retail',
    properti: 'kustom',
    logistik: 'kustom',
  };
  const templateKey = String(
    cfg.workflow_template || cfg.template || TEMPLATE_BY_VERTICAL[String(tenant?.vertical || cfg.vertical || '')] || 'restoran',
  );
  const templateLabel = templateLabels[templateKey] || '—';
  // DP-07 — persona = satu-satunya sumber suara (docs/25 D1/D6): ringkasan
  // menampilkan NAMA persona terpilih (agent_config.persona_id), bukan
  // voice_id legacy yang tak lagi diisi tenant baru.
  const { data: personasResp } = usePersonas();
  const voiceLabel = useMemo(() => {
    const pid = String(cfg.persona_id || '');
    if (!pid) return '—';
    return (personasResp?.personas ?? []).find((p) => p.id === pid)?.name || '—';
  }, [personasResp, cfg.persona_id]);

  function fail(e: unknown) {
    const raw = e instanceof Error ? e.message : String(e);
    const friendly = friendlyErr(raw, tp.error);
    setErr(friendly);
    setErrDetail(raw !== friendly ? raw : '');
  }

  async function handlePublish() {
    if (submitting) return;
    // FORM-UX (1 Nov 2026): tombol tidak lagi disabled — klik tanpa consent
    // menampilkan ALASANNYA + fokus ke checkbox (dulu disabled bisu, guard
    // setConsentFailed tak pernah terjangkau lewat UI).
    if (!consentReady || !consentAck) {
      // LF-084: the reason belongs to this screen (not the QR step's "go back" copy), and
      // focus goes where the user can act — the terms box while the checkbox is locked.
      // The card shows a policy error (with Retry) when its metadata failed to load.
      const policyBlocked = !!document.querySelector('[data-testid="consent-policy-error"]');
      const box = document.getElementById('consent-accept') as HTMLButtonElement | null;
      setErr(policyBlocked ? tp.error.consentPolicyUnavailable : tp.error.consentMissing);
      focusFirstField(policyBlocked ? ['consent-policy-retry', 'consent-scrollbox']
        : box?.disabled ? ['consent-scrollbox'] : ['consent-accept']);
      return;
    }
    setSubmitting(true);
    setErr('');
    setErrDetail('');
    setConsentFailed(false);
    setConsentStale(false);
    try {
      const supabase = getSupabase();
      const { data: { session } } = await supabase.auth.getSession();
      if (!session) throw new Error(tp.error.sessionExpired);
      if (!tenant?.id) throw new Error(tp.error.tenantMissing);

      const { data: fresh, error: fetchErr } = await supabase.from('tenants').select('*').eq('id', tenant.id).single();
      if (fetchErr) throw fetchErr;
      if (!fresh) throw new Error(t.onboarding.nav.tenantNotFound);

      // Recovery idempoten (kasus user 20 Sep: backend sudah tuntas tapi UI
      // macet/error → klik ulang tidak boleh menabrak guard agent_config).
      // Non-draft = sudah terbit/provisioning → lanjut saja ke langkah QR.
      if (String(fresh.status || 'draft') !== 'draft') {
        onPublished?.();
        return;
      }

      // (0) CATAT PERSETUJUAN DULU. Tanpa catatan, gate ini tidak ada gunanya —
      // jadi gagal = tidak menerbitkan apa pun, tombol tetap bisa dicoba lagi.
      // consentReady = tergulir sampai dasar DAN tercentang (tombol ini terkunci
      // sampai keduanya benar), jadi nilainya = scrolled_to_end yang sejujurnya.
      try {
        await recordConsent(tenant.id, consentReady, consentAck, {
          text: t.onboarding.consent.inboxDisclosure,
          locale: locale === 'en' ? 'en' : 'id',
        });
      } catch (e) {
        // Consent failure = ZERO publish: nothing below runs (no draft write,
        // no RPC). The same button retries after reread + re-ack.
        setConsentFailed(true);
        // The consent alert already offers a localized retry. Do not expose
        // backend errors (including plain objects) as a second raw detail.
        setRecoveryNonce((n) => n + 1);
        return;
      }

      // (1) plan_intent + onboarding_step=6 (kolom aman saat draft — guard
      // tenants_agent_config_guard hanya memblokir tenant non-draft). plan_intent
      // = sinyal lead dari landing saja (TRL-02 tidak lagi menagih dari kolom ini);
      // tanpa niat yang valid → 'trial'.
      const merged = { ...(fresh.agent_config || {}), onboarding_step: 6 };
      const { error: updErr } = await supabase
        .from('tenants')
        .update({ plan_intent: leadIntent(), agent_config: merged, updated_at: new Date().toISOString() })
        .eq('id', tenant.id);
      if (updErr) throw updErr;

      // (2) tulis DRAFT (agent_config_draft + workflow_config) — base diambil
      // LAGI setelah (1): fix clobber 20 Sep — draft lama dibangun dari fetch
      // stale (step=5) sehingga RPC publish menimpa onboarding_step balik ke 5.
      const { data: fresh2 } = await supabase.from('tenants').select('*').eq('id', tenant.id).single();
      const base = ((fresh2?.agent_config || merged) as Record<string, unknown>) || {};
      const style = String((base as any).voice_style || 'ramah').toLowerCase();
      const baseLang = String((base as any).language || 'id');
      const lang: 'id' | 'en' | 'auto' = baseLang === 'en' ? 'en' : baseLang === 'auto' ? 'auto' : 'id';
      const bizLabel = String(base.agent_name || fresh.name);
      // persona/greeting/closing = DATA yang diucapkan & disimpan agen — ikut
      // bahasa default tenant (auto = Indonesia, sama seperti provision).
      const en = lang === 'en';
      const draft = {
        ...base,
        language: lang,
        onboarding_step: 6, // kunci eksplisit: draft = sumber yang disalin RPC publish
        agent_name: base.agent_name || fresh.name,
        address: (base as any).address,
        business_hours: (base as any).business_hours,
        persona: en
          ? 'Formal, polite, and to the point.'
          : (base as any).personality === 'formal'
            ? 'Formal, sopan, dan lugas.'
            : (base as any).personality === 'antusias'
              ? 'Energik, antusias, dan proaktif menawarkan bantuan.'
              : 'Hangat, santai, dan membantu.',
        greeting: en
          ? `Hello! Thank you for contacting ${bizLabel}. How can I help you?`
          : `Halo! Terima kasih menghubungi ${bizLabel}. Ada yang bisa saya bantu?`,
        voice: { style, fallback_voice_id: null },
        rules: { collect: { name: true, phone: true, pax: true }, unsure: 'escalate', human_request: 'transfer', after_hours: 'answer_note' },
      };
      const TEMPLATE_BY_VERTICAL_PUB: Record<string, string> = {
        villa: 'villa',
        restaurant: 'restoran',
        clinic: 'klinik',
        retail: 'retail',
        properti: 'kustom',
        logistik: 'kustom',
      };
      const templateRaw = String(
        (base as any).workflow_template ||
          (base as any).template ||
          TEMPLATE_BY_VERTICAL_PUB[String(fresh.vertical || (base as any).vertical || '')] ||
          'restoran',
      ).toLowerCase();
      const workflow = {
        template: (['restoran', 'villa', 'klinik', 'retail', 'kustom'] as string[]).includes(templateRaw) ? templateRaw : 'restoran',
        auto_routing: true,
        intents: { faq: true, reservation: true, escalation: true },
        timeout_seconds: 8,
        fallback: 'offer_staff',
        closing: en
          ? `Thank you for contacting ${bizLabel}.`
          : `Terima kasih telah menghubungi ${bizLabel}.`,
      };
      const { error: draftErr } = await supabase
        .from('tenants')
        .update({ agent_config_draft: draft, workflow_config: workflow, updated_at: new Date().toISOString() })
        .eq('id', tenant.id);
      if (draftErr) throw draftErr;

      // (3) TERBITKAN via API (RPC atomik draft → published) — cepat (detik).
      // Provision container dipindah ke langkah 6 (ONB-L2): wizard langsung
      // pindah sehingga pengguna melihat panel "Menyiapkan agen…" yang hidup,
      // bukan tombol yang menggantung 1–2 menit.
      const pub: any = await apiFetch('/api/agents/me/publish', { method: 'POST' });
      if (!pub?.ok) throw new Error(tp.error.publishFailed);

      onPublished?.();
    } catch (e: unknown) {
      if (e instanceof ApiError && e.status === 409 && e.detail.includes('consent_required')) {
        // Tidak ada yang terbit: kartu dimuat ulang, pengguna baca ulang + setuju ulang.
        setConsentFailed(true);
        setConsentStale(true);
        setRecoveryNonce((n) => n + 1);
        return;
      }
      fail(e);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div data-testid="wizard-step-publish" className="flex flex-col flex-1 min-h-0">
      <div className="flex-1 space-y-3 px-6 pb-6 sm:space-y-4 sm:px-8">
        {/* Temuan uji mobile 24 Sep: strip ringkasan + judul + sub + kotak trial = 4 blok
            bertumpuk sebelum dokumen persetujuan terlihat. Dipadatkan jadi DUA blok —
            konteks bisnis menempel di bawah judul, trial jadi satu baris polos
            (docs/16 Clarity First: jangan tumpuk elemen dengan prioritas visual sama;
            penekanan hijau disisakan untuk tombol utama saja). Testid dipertahankan. */}
        <div>
          <h3 className="text-sm font-semibold">{tp.headline}</h3>
          <p className="mt-0.5 text-xs leading-relaxed text-muted-foreground" data-testid="publish-summary">
            <span className="font-medium text-foreground" data-testid="publish-sum-biz">{bizName}</span>
            <span className="hidden sm:inline" aria-hidden> · </span>
            <span className="hidden sm:inline">{tp.summaryTemplate}: <span className="font-medium text-foreground" data-testid="publish-sum-template">{templateLabel}</span></span>
            <span className="hidden sm:inline" aria-hidden> · </span>
            <span className="hidden sm:inline">{tp.summaryVoice}: <span className="font-medium text-foreground" data-testid="publish-sum-voice">{voiceLabel}</span></span>
            <span className="hidden sm:inline" aria-hidden> · </span>
            <span className="hidden sm:inline">{tp.summaryLanguage}: <span className="font-medium text-foreground" data-testid="publish-sum-language">{langLabel}</span></span>
            <span aria-hidden> — </span>
            {tp.sub}
          </p>
        </div>

        <div data-testid="publish-order" className="text-sm">
          <div className="leading-snug">
            <span className="text-muted-foreground">{tp.todayLabel} </span>
            <span className="font-semibold" data-testid="publish-today-value">{tp.todayValue}</span>{' '}
            <details className="inline text-xs text-muted-foreground">
              <summary className="inline cursor-pointer list-none text-primary hover:underline [&::-webkit-details-marker]:hidden">{tp.trialDetailToggle}</summary>
              <p className="mt-1 leading-relaxed" data-testid="publish-trial-note">{tp.trialNote}</p>
            </details>
          </div>
        </div>

        {/* CNS-05: dokumen persetujuan — isi "Sebelum memindai QR" dan "Kenapa scan QR"
            ada di dalamnya, jadi ringkasan terpisah dibuang (duplikasi). Tanpa tombol
            sendiri: tombol utama di bar bawah yang membuka kunci dari sini. */}
        {tenant?.id && <ConsentCard tenantId={String(tenant.id)} onReadyChange={setConsentReady} onSnapshotChange={setConsentAck} recoveryNonce={recoveryNonce} />}

        {/* Gagal mencatat = TIDAK ada yang diterbitkan; tombol utama di bawah = tombol coba lagi. */}
        {consentFailed && (
          <p role="alert" data-testid="consent-error" className="rounded-md border border-destructive/40 bg-destructive/5 px-3 py-2 text-sm text-destructive">
            {consentStale ? tp.error.consentStale : t.onboarding.consent.saveError}
            <button
              type="button"
              data-testid="consent-reread"
              onClick={() => setRecoveryNonce((n) => n + 1)}
              className="ml-2 font-medium underline underline-offset-2"
            >
              {t.onboarding.consent.reread}
            </button>
          </p>
        )}

        {err && <p className="text-sm text-destructive" role="alert" data-testid="publish-error">{err}</p>}
        {errDetail && <p className="text-xs text-muted-foreground break-all" data-testid="publish-error-detail">{errDetail}</p>}
      </div>
      <WizardNav
        onBack={onBack}
        nextLabel={tp.submit}
        onNext={handlePublish}
        loading={submitting}
        loadingLabel={tp.submitting}
        nextTestId="publish-next"
        tertiary={{ label: tp.seePlans, onClick: () => router.push('/billing'), testId: 'publish-see-plans' }}
      />
    </div>
  );
}
